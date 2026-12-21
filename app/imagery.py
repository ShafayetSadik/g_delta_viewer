"""Windowed orthophoto reads shared by local viewing and export."""
import threading
import warnings
from functools import lru_cache

import numpy as np
import rasterio
from pyproj import CRS, Transformer
from rasterio.features import rasterize, shapes
from rasterio.warp import reproject
from rio_tiler.io import Reader
from rio_tiler.utils import render
from shapely.geometry import Polygon, box, shape

# The mask reprojection always passes explicit transforms. Rasterio still warns once per process
# when workers start together, with byte-identical output, so silence only that case.
warnings.filterwarnings("ignore", category=rasterio.errors.NotGeoreferencedWarning, module="rasterio.warp")

# GDAL handles are not thread-safe, so each worker thread keeps its own open dataset.
WORKER = threading.local()
# Monotonic time of the latest tile request from the live viewer. Exports yield to it.
LAST_VIEW = [0.0]

EMPTY = render(np.zeros((3, 256, 256), "uint8"), mask=np.zeros((256, 256), "uint8"),
               img_format="WEBP")


def border_mask(ds):
    # Restrict white removal to regions connected to the image boundary at overview scale.
    factor = max(1, max(ds.width, ds.height) / 1024)
    width, height = max(1, round(ds.width / factor)), max(1, round(ds.height / factor))
    rgb = ds.read([1, 2, 3], out_shape=(3, height, width))
    white = np.all(rgb >= 245, axis=0)
    border = box(0, 0, width, height).boundary
    regions = [geom for geom, _ in shapes(white.astype("uint8"), mask=white)
               if shape(geom).intersects(border)]
    if not regions:
        return None
    mask = rasterize(regions, (height, width), default_value=1, dtype="uint8")
    padded = np.pad(mask, 1)
    expanded = np.maximum.reduce([padded[y:y+height, x:x+width] for y in range(3) for x in range(3)])
    affine = ds.transform * ds.transform.scale(ds.width / width, ds.height / height)
    return expanded, affine


class Image:
    def __init__(self, path, mask_white):
        self.path = path
        with rasterio.Env(GDAL_PAM_ENABLED="NO"), Reader(path) as reader:
            ds = reader.dataset
            if not ds.crs or ds.count < 3 or any(t != "uint8" for t in ds.dtypes[:3]):
                raise ValueError("Choose a georeferenced 8-bit RGB orthophoto")
            crs = CRS.from_user_input(ds.crs)
            self.crs = crs.sub_crs_list[0] if crs.is_compound else crs
            ll = Transformer.from_crs(self.crs, 4326, always_xy=True)
            self.to_image = Transformer.from_crs(4326, self.crs, always_xy=True)
            corners = [(0, 0), (ds.width, 0), (ds.width, ds.height), (0, ds.height)]
            self.footprint = Polygon([ll.transform(*(ds.transform * xy)) for xy in corners])
            self.bounds = reader.get_geographic_bounds(rasterio.crs.CRS.from_epsg(4326))
            self.maxzoom = min(23, reader.maxzoom)
            self.minzoom = min(20, self.maxzoom, max(0, reader.minzoom))
            self.mask = border_mask(ds) if mask_white else None

    def config(self):
        return dict(bounds=self.bounds, minzoom=self.minzoom, maxzoom=self.maxzoom)

    def visible_point(self, point):
        """Check a survey point against the native pixel and the displayed border mask."""
        xy = self.to_image.transform(point.x, point.y)
        ds = self.reader().dataset
        row, col = ds.index(*xy)
        if not (0 <= row < ds.height and 0 <= col < ds.width):
            return False
        rgb = next(ds.sample([xy], indexes=[1, 2, 3], masked=True))
        if np.ma.is_masked(rgb):
            return False
        if self.mask is None or not (rgb >= 245).all():
            return True
        mask, affine = self.mask
        row, col = rasterio.transform.rowcol(affine, *xy)
        return not mask[row, col]

    def reader(self):
        image, reader = getattr(WORKER, "open", (None, None))
        if image is not self:
            if reader:
                reader.close()
            WORKER.open = (None, None)
            if not hasattr(WORKER, "env"):
                # A thread-owned GDAL environment lets the dataset be released quietly when the thread ends.
                WORKER.env = rasterio.Env(GDAL_PAM_ENABLED="NO")
                WORKER.env.__enter__()
            reader = Reader(self.path)
            WORKER.open = self, reader
        return reader

    def tiles(self, coordinates, quality=80):
        # The web client and estimator request individual, often distant tiles.
        reader = self.reader()
        return [self._encode(*self._read(reader, z, x, y, 256), quality) for z, x, y in coordinates]

    def block(self, coordinates):
        # A 1024px parent has exactly the same pixel grid as its 4x4 children.
        # Read and reproject once, then encode children in archive order.
        z, x, y = coordinates[0]
        if len(coordinates) < 4 or z < self.minzoom + 2:
            return self.tiles(coordinates)
        rgb, alpha = self._read(self.reader(), z - 2, x // 4, y // 4, 1024)
        output = []
        for _, tx, ty in coordinates:
            col = (tx % 4) * 256
            row = (ty % 4) * 256
            window = np.s_[row:row + 256, col:col + 256]
            output.append(self._encode(rgb[:, window[0], window[1]], alpha[window], 80))
        return output

    @staticmethod
    def _encode(rgb, alpha, quality):
        if not alpha.any():
            return EMPTY
        return render(np.ascontiguousarray(rgb), mask=np.ascontiguousarray(alpha), img_format="WEBP", QUALITY=quality)

    def _read(self, reader, z, x, y, size):
        if not reader.tile_exists(x, y, z):
            return np.zeros((3, size, size), dtype="uint8"), np.zeros((size, size), dtype="uint8")
        img = reader.tile(x, y, z, tilesize=size, resampling_method="bilinear",
                          reproject_method="bilinear")
        rgb = img.data[:3]
        alpha = img.mask.copy()
        if self.mask is not None:
            mask, affine = self.mask
            edge = np.zeros((size, size), dtype="uint8")
            reproject(mask, edge, src_transform=affine, src_crs=self.crs,
                      dst_transform=img.transform, dst_crs=img.crs)
            alpha[(edge == 1) & (rgb >= 245).all(axis=0)] = 0
        return rgb, alpha


def release_worker():
    """Close the calling thread's dataset handle."""
    _, reader = getattr(WORKER, "open", (None, None))
    if reader:
        reader.close()
    WORKER.open = (None, None)


@lru_cache(maxsize=384)
def local_tile(image, z, x, y):
    return image.tiles([(z, x, y)], quality=85)[0]
