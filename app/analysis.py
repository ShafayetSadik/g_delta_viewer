"""Read-only VARI tiles and native-resolution zonal statistics."""
import hashlib
import json
import os
import tempfile
import threading
from contextlib import ExitStack
from functools import lru_cache

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.features import geometry_window, rasterize
from rasterio.vrt import WarpedVRT
from rasterio.warp import reproject, transform_bounds
from rasterio.windows import Window, from_bounds
from rio_tiler.io import Reader
from rio_tiler.utils import render
from shapely import transform
from shapely.geometry import shape

from imagery import EMPTY

PALETTE = np.array([[200, 50, 48], [239, 134, 48], [245, 213, 75], [123, 198, 78], [9, 124, 66]], 'uint8')
DEFAULT_RANGE = (-0.2, 0.6)


def values(data, rgb, scale=1, offset=0):
    if not rgb:
        return data[0].astype('float32') * scale + offset
    red, green, blue = data[:3].astype('float32')
    denominator = green + red - blue
    return np.divide(green - red, denominator, out=np.full_like(red, np.nan), where=denominator != 0)


def mask_photo(photo, rgb, affine, crs, valid):
    if photo.mask is None:
        return
    mask, source = photo.mask
    edge = np.zeros(valid.shape, 'uint8')
    reproject(mask, edge, src_transform=source, src_crs=photo.crs,
              dst_transform=affine, dst_crs=crs)
    valid[(edge == 1) & (rgb[:3] >= 245).all(axis=0)] = False


def raster_values(ds, window, out_shape=None):
    # Let GDAL read only the required parts of uncompressed full-width strips.
    # Generating a GDAL NoData mask can otherwise read each entire scanline.
    flags = ds.mask_flag_enums[0]
    masked = any(flag in flags for flag in (rasterio.enums.MaskFlags.per_dataset, rasterio.enums.MaskFlags.alpha))
    band = ds.read(1, window=window, out_shape=out_shape, masked=masked)
    invalid = np.ma.getmaskarray(band)
    if ds.nodata is not None:
        invalid |= np.ma.getdata(band) == ds.nodata
    result = np.ma.getdata(band).astype("float32")
    result[invalid] = np.nan
    return result * ds.scales[0] + ds.offsets[0]


def raster_tile(reader, x, y, z):
    """Downsample north-up grids before warping, including large TIFFs without overviews."""
    ds = reader.dataset
    bounds = reader.tms.xy_bounds(x, y, z)
    affine = rasterio.transform.from_bounds(*bounds, 256, 256)
    grid = np.full((256, 256), np.nan, dtype="float32")
    projected = transform_bounds(3857, ds.crs, *bounds)
    region = from_bounds(*projected, transform=ds.transform)
    extent = Window(0, 0, ds.width, ds.height)
    if rasterio.windows.intersect(region, extent):
        region = region.intersection(extent)
        height = min(512, max(1, round(region.height)))
        width = min(512, max(1, round(region.width)))
        pixels = raster_values(ds, region, (height, width))
        source = ds.window_transform(region) * ds.transform.scale(region.width / width, region.height / height)
        reproject(pixels, grid, src_transform=source, src_crs=ds.crs, src_nodata=np.nan,
                  dst_transform=affine, dst_crs=3857, dst_nodata=np.nan)
    return grid, affine


class Analysis:
    def __init__(self, path, photo, rgb, land, cache, signature):
        self.path, self.photo, self.rgb = path, photo, rgb
        self.plots = {str(f['id']): shape(f['geometry']) for f in land['features']} if land else {}
        with rasterio.Env(GDAL_PAM_ENABLED='NO', GTIFF_DIRECT_IO='YES'), Reader(path) as reader:
            ds = reader.dataset
            if ds.driver != 'GTiff' or not ds.crs or (not rgb and (
                    ds.count != 1 or ds.dtypes[0].startswith('complex') or
                    ds.colorinterp[0] == rasterio.enums.ColorInterp.palette)):
                raise ValueError('Choose a georeferenced, single-band numeric VARI TIFF')
            self.scale, self.offset = ds.scales[0], ds.offsets[0]
            self.crs = photo.crs if rgb else ds.crs
            self.bounds = reader.get_geographic_bounds(rasterio.crs.CRS.from_epsg(4326))
            self.maxzoom = max(0, min(23, reader.maxzoom))
            self.minzoom = min(self.maxzoom, max(0, reader.minzoom))
        mercator = Transformer.from_crs(4326, 3857, always_xy=True)
        self.clip = [transform(p, mercator.transform, interleaved=False) for p in self.plots.values()]
        digest = hashlib.sha256(json.dumps(signature, sort_keys=True).encode()).hexdigest()
        self.cache = cache / (digest + '.json')
        self.stats = {}
        self.error = ''
        self.stop = threading.Event()
        if self.cache.is_file():
            try:
                self.stats = json.loads(self.cache.read_text())
            except (OSError, ValueError):
                pass

    def config(self):
        return dict(bounds=self.bounds, minzoom=self.minzoom, maxzoom=self.maxzoom,
                    rgb=self.rgb, palette=PALETTE.tolist(), limits=DEFAULT_RANGE)

    def status(self):
        return dict(stats=self.stats.copy(), total=len(self.plots), error=self.error)

    def start(self):
        if len(self.stats) < len(self.plots):
            threading.Thread(target=self.calculate, daemon=True).start()

    def calculate(self):
        try:
            self.cache.parent.mkdir(parents=True, exist_ok=True)
            with ExitStack() as stack:
                stack.enter_context(rasterio.Env(GDAL_PAM_ENABLED='NO', GTIFF_DIRECT_IO='YES'))
                ds = stack.enter_context(rasterio.open(self.path))
                photo = None
                if self.photo and not self.rgb:
                    photo = stack.enter_context(rasterio.open(self.photo.path))
                convert = Transformer.from_crs(4326, self.crs, always_xy=True)
                for key, plot in self.plots.items():
                    if self.stop.is_set():
                        return
                    if key in self.stats:
                        continue
                    geometry = transform(plot, convert.transform, interleaved=False)
                    result = self.summary(ds, geometry, photo)
                    if self.stop.is_set():
                        return
                    self.stats[key] = result
                    with tempfile.NamedTemporaryFile('w', dir=self.cache.parent, delete=False) as tmp:
                        json.dump(self.stats, tmp, allow_nan=False)
                    os.replace(tmp.name, self.cache)
        except Exception as exc:
            self.error = str(exc)

    def summary(self, ds, plot, photo):
        full = geometry_window(ds, [plot], boundless=True)
        empty = dict(count=0, coverage=0)
        extent = Window(0, 0, ds.width, ds.height)
        if not rasterio.windows.intersect(full, extent):
            return empty
        # Keep the exact median without retaining all raster bands in memory.
        total = count = 0
        with tempfile.TemporaryFile() as stream:
            for y in range(full.row_off, full.row_off + full.height, 1024):
                for x in range(full.col_off, full.col_off + full.width, 1024):
                    if self.stop.is_set():
                        return empty
                    w = Window(x, y, min(1024, full.col_off + full.width - x),
                               min(1024, full.row_off + full.height - y))
                    affine = ds.window_transform(w)
                    inside = rasterize([plot], (w.height, w.width), transform=affine, dtype='uint8').astype(bool)
                    total += int(inside.sum())
                    if not inside.any() or not rasterio.windows.intersect(w, extent):
                        continue
                    sub = w.intersection(extent)
                    sy, sx = sub.row_off-y, sub.col_off-x
                    inside = inside[sy:sy+sub.height, sx:sx+sub.width]
                    affine = ds.window_transform(sub)
                    if self.rgb:
                        bands = ds.read([1, 2, 3], window=sub, masked=True)
                        inside &= ~np.ma.getmaskarray(bands).any(axis=0)
                        mask_photo(self.photo, bands.data, affine, self.crs, inside)
                        data = values(bands.data, True)
                    else:
                        data = raster_values(ds, sub)
                    if photo:
                        if photo.crs == ds.crs and photo.transform == ds.transform and photo.shape == ds.shape:
                            rgb = photo.read([1, 2, 3], window=sub, masked=True)
                        else:
                            # Restrict the warp to this plot window even on coarse VARI grids.
                            with WarpedVRT(photo, crs=ds.crs, transform=affine, width=sub.width,
                                           height=sub.height,
                                           add_alpha=rasterio.enums.ColorInterp.alpha not in photo.colorinterp) as aligned:
                                rgb = aligned.read([1, 2, 3], masked=True)
                                # GDAL can leave RGB masks all-valid when alpha follows an extra band.
                                alpha = aligned.colorinterp.index(rasterio.enums.ColorInterp.alpha) + 1
                                inside &= aligned.read(alpha) > 0
                        inside &= ~np.ma.getmaskarray(rgb).any(axis=0)
                        mask_photo(self.photo, rgb.data, affine, self.crs, inside)
                    pixels = data[inside & np.isfinite(data)]
                    pixels.astype('float32', copy=False).tofile(stream)
                    count += pixels.size
            if not count:
                return empty
            a = np.memmap(stream, mode='r+', dtype='float32', shape=(count,))
            result = dict(count=count, coverage=count / total, mean=float(a.mean(dtype='float64')),
                          minimum=float(a.min()), maximum=float(a.max()), std=float(a.std(dtype='float64')))
            result['median'] = float(np.median(a, overwrite_input=True))
            return result

    @lru_cache(maxsize=256)
    def tile(self, z, x, y, clip, low, high):
        with rasterio.Env(GDAL_PAM_ENABLED='NO', GTIFF_DIRECT_IO='YES'), Reader(self.path) as reader:
            if not reader.tile_exists(x, y, z):
                return EMPTY
            ds = reader.dataset
            if not self.rgb and ds.transform.is_rectilinear and ds.transform.a > 0 and ds.transform.e < 0:
                data, affine = raster_tile(reader, x, y, z)
                valid = np.isfinite(data)
            else:
                img = reader.tile(x, y, z, tilesize=256, indexes=(1, 2, 3) if self.rgb else (1,))
                affine = img.transform
                data = values(img.data, self.rgb, self.scale, self.offset)
                valid = (img.mask > 0) & np.isfinite(data)
                if self.rgb:
                    valid &= ~np.ma.getmaskarray(img.array).any(axis=0)
                    mask_photo(self.photo, img.data, affine, img.crs, valid)
            if self.photo and not self.rgb:
                _, alpha = self.photo._read(self.photo.reader(), z, x, y, 256)
                valid &= alpha > 0
            if clip and self.clip:
                valid &= rasterize(self.clip, data.shape, transform=affine, dtype='uint8') > 0
            if not valid.any():
                return EMPTY
            positions = np.linspace(low, high, len(PALETTE))
            colors = np.array([np.interp(np.where(valid, data, low), positions, channel)
                               for channel in PALETTE.T], dtype='uint8')
            return render(colors, mask=valid.astype('uint8') * 255, img_format='WEBP', LOSSLESS=True)
