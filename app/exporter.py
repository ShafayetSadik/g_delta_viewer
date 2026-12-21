"""Publish a self-contained viewer from an immutable survey revision."""
import json
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from itertools import chain, groupby
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import morecantile
from pmtiles.reader import Reader
from pmtiles.tile import Compression, TileType, zxy_to_tileid
from pmtiles.writer import Writer
from pydantic import BaseModel, Field

import imagery
from analysis import DEFAULT_RANGE
from project import ROOT, WEB

OUTPUT = ROOT / "exports"
TMS = morecantile.tms.get("WebMercatorQuad")
PRESETS = {"Standard": 20, "High": 21, "Full": 22, "Vercel": 18}


class LayerChoice(BaseModel):
    visible: bool = True
    opacity: float = Field(default=1, ge=0, le=1)
    fields: list[str] = Field(default_factory=list)
    metric: str = ""
    limits: tuple[float, float] = DEFAULT_RANGE
    clip: bool = False
    mode: str = "heatmap"


class ExportRequest(BaseModel):
    revision: str
    title: str
    preset: str
    layers: dict[str, LayerChoice]


def package(project, request):
    src = project.manifest
    choices = request.layers
    result = dict(src, local=False, title=request.title.strip() or src["title"], layers={}, image=None,
                  defaults={key: dict(visible=c.visible, opacity=c.opacity, metric=c.metric if c.metric in c.fields else "")
                            for key, c in choices.items()})
    result.pop("analysis", None)
    if request.preset == "Vercel":
        result["staticTiles"] = True
    if "analysis" in choices and project.analysis:
        choice = choices["analysis"]
        low, high = choice.limits
        if not -1e10 <= low < high <= 1e10:
            raise ValueError("Invalid VARI colour range")
        status = project.analysis.status() if "land" in choices else dict(stats={}, total=0, error="")
        if status["error"] or len(status["stats"]) < status["total"]:
            raise ValueError(status["error"] or "Wait for plot statistics to finish before exporting")
        result["analysis"] = dict(src["analysis"], **status, limits=choice.limits, mode=choice.mode,
                                  clip=choice.clip, maxzoom=min(PRESETS[request.preset], project.analysis.maxzoom))
    if "ortho" in choices and project.image:
        result["image"] = dict(src["image"], maxzoom=min(PRESETS[request.preset], project.image.maxzoom))
    for key, layer in src["layers"].items():
        if key not in choices:
            continue
        fields = [f for f in layer["fields"] if f in choices[key].fields]
        features = [dict(f, attrs={k: f["attrs"].get(k) for k in fields}) for f in layer["features"]]
        result["layers"][key] = dict(layer, features=features, fields=fields, warnings=[],
                                     key=layer["key"] if layer["key"] in fields else "",
                                     values=[k for k in layer["values"] if k in fields])
    result["links"] = [link for link in src["links"] if link[0] in choices and link[2] in choices]
    farmers = result["layers"].get("trial")
    if request.preset == "Vercel" and farmers and not farmers["polygon"]:
        # Public sites carry only farmers shown in a popup, without their recorded location.
        linked = {farmer for left, _, right, farmer, _ in result["links"]
                  if left == "land" and right == "trial" and result["layers"]["land"]["polygon"]}
        result["links"] = [link for link in result["links"]
                           if (link[0] != "trial" or link[1] in linked)
                           and (link[2] != "trial" or link[3] in linked)]
        farmers.update(bounds=None, outside=0, features=[
            dict(id=f["id"], geometry=None, bounds=None, attrs=f["attrs"])
            for f in farmers["features"] if f["id"] in linked])
    if not result["image"] and not result["layers"] and not result.get("analysis"):
        raise ValueError("Include at least one layer")
    for key in ("image", "analysis"):
        if result.get(key):
            result[key]["minzoom"] = min(result[key]["minzoom"], result[key]["maxzoom"])
    return result


def tile_plan(image, z):
    tiles = []
    for t in TMS.tiles(*image.bounds, [z]):
        if len(tiles) >= 500_000:
            raise ValueError("This extent needs more than 500,000 tiles at one zoom. Choose a lower quality.")
        tiles.append((z, t.x, t.y))
    return tiles


class Heatmap:
    def __init__(self, analysis, cfg):
        self.analysis = analysis
        self.bounds, self.minzoom, self.maxzoom = analysis.bounds, analysis.minzoom, analysis.maxzoom
        self.limits = cfg["limits"]
        self.clip = cfg.get("clip", False)

    def tiles(self, coordinates):
        return [self.analysis.tile(*tile, self.clip, *self.limits) for tile in coordinates]

    def block(self, coordinates):
        return self.tiles(coordinates)


def estimate(project, preset=None, cfg=None):
    project.check()
    base = sum(p.stat().st_size for p in WEB.rglob("*") if p.is_file()) + len(json.dumps(project.manifest))
    cfg = project.manifest if cfg is None else cfg
    sources = {}
    if cfg.get("image"):
        sources["ortho"] = project.image
    if cfg.get("analysis"):
        sources["vari"] = Heatmap(project.analysis, cfg["analysis"])
    totals = {}
    # Sampling reads the orthophoto, so keep per-zoom results for the life of this revision.
    sizes = project.__dict__.setdefault("tile_sizes", {})
    for label, level in PRESETS.items():
        if preset and preset != label:
            continue
        total = base
        for kind, image in sources.items():
            for z in range(min(image.minzoom, level), min(level, image.maxzoom) + 1):
                key = (kind, z)
                if key not in sizes:
                    tiles = tile_plan(image, z)
                    stride = max(1, len(tiles) // 12)
                    sample = tiles[stride // 2::stride][:12]
                    sizes[key] = len(tiles) * (8 + sum(map(len, image.tiles(sample))) / len(sample))
                total += sizes[key]
        totals[label] = round(total)
    return totals


class Cancelled(Exception):
    pass


def hold(path):
    """Lock a file for the life of a job. Another server sharing exports/ then leaves the job alone."""
    stream = open(path, "a+b")
    try:
        if os.name == "nt":
            import msvcrt
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        stream.close()
        return None
    return stream


def release(stream):
    if stream:
        stream.close()
        Path(stream.name).unlink(missing_ok=True)


def recover():
    """Remove staging folders left by an export that stopped with its server. Return how many."""
    if not OUTPUT.is_dir():
        return 0
    removed = 0
    for staging in OUTPUT.glob(".partial-*"):
        if staging.suffix == ".lock" or not staging.is_dir():
            continue
        lock = hold(staging.with_name(staging.name + ".lock"))
        if lock:
            shutil.rmtree(staging, ignore_errors=True)
            removed += not staging.exists()
            release(lock)
    for orphan in OUTPUT.glob(".partial-*.lock"):
        if not orphan.with_suffix("").exists():
            release(hold(orphan))
    return removed


class Exporter:
    def __init__(self):
        self.lock = threading.Lock()
        self.status = {"state": "idle"}
        self.stop = threading.Event()
        if recover():
            self.status = {"state": "interrupted",
                           "error": "An earlier export stopped before it finished. Its partial files were removed."}

    def start(self, project, request):
        with self.lock:
            if self.status["state"] == "running":
                raise ValueError("An export is already running")
            if request.preset not in PRESETS or request.revision != project.revision:
                raise ValueError("Check quality and refresh the survey")
            project.check()
            cfg = package(project, request)
            self.stop.clear()
            self.status = dict(id=uuid.uuid4().hex, state="running", phase="Preparing", done=0, total=0)
            threading.Thread(target=self.run, args=(project, cfg, request.preset), daemon=True).start()
            return self.status

    def cancel(self, job):
        with self.lock:
            if self.status.get("id") == job and self.status["state"] == "running":
                self.stop.set()

    def checkpoint(self):
        if self.stop.is_set():
            raise Cancelled()

    def render(self, image, group):
        # Let the live viewer's tile requests run first, then honour cancellation per tile group.
        while time.monotonic() - imagery.LAST_VIEW[0] < 0.3 and not self.stop.is_set():
            time.sleep(0.05)
        self.checkpoint()
        return image.block(group)

    def static_tiles(self, folder, image, cfg):
        tiles = []
        for zoom in range(cfg["minzoom"], cfg["maxzoom"] + 1):
            tiles.extend(tile_plan(image, zoom))
        if not tiles or len(tiles) > 6000:
            raise ValueError("Extent unsuitable for compact hosting. Choose a smaller survey.")
        self.status.update(phase="Writing " + folder.name + " tiles", total=len(tiles), done=0)
        with ThreadPoolExecutor(4) as workers:
            for start in range(0, len(tiles), 32):
                batch = tiles[start:start+32]
                for (z, x, y), data in zip(batch, workers.map(lambda t: self.render(image, [t])[0], batch)):
                    self.checkpoint()
                    path = folder / str(z) / str(x) / f"{y}.webp"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
                    self.status["done"] += 1

    def archive(self, path, image, cfg):
        tiles = []
        for z in range(cfg["minzoom"], cfg["maxzoom"] + 1):
            self.checkpoint()
            tiles.extend(tile_plan(image, z))
        tiles.sort(key=lambda t: zxy_to_tileid(*t))
        if not tiles:
            raise ValueError("Empty imagery extent")
        title = "VARI" if isinstance(image, Heatmap) else "Orthophoto"
        self.status.update(phase="Writing " + title, total=len(tiles), done=0)
        w, s, e, n = image.bounds
        header = dict(tile_type=TileType.WEBP, tile_compression=Compression.NONE,
                      min_lon_e7=round(w * 1e7), min_lat_e7=round(s * 1e7),
                      max_lon_e7=round(e * 1e7), max_lat_e7=round(n * 1e7),
                      center_zoom=min(image.minzoom + 3, cfg["maxzoom"]),
                      center_lon_e7=round((w + e) * 5e6), center_lat_e7=round((s + n) * 5e6))
        with path.open("wb") as stream, ThreadPoolExecutor(4) as workers:
            writer = Writer(stream)
            groups = [list(group) for _, group in groupby(tiles, key=lambda t: (t[0], t[1] // 4, t[2] // 4))]
            for start in range(0, len(groups), 8):
                self.checkpoint()
                batch_groups = groups[start:start + 8]
                batch = list(chain.from_iterable(batch_groups))
                results = chain.from_iterable(workers.map(lambda group: self.render(image, group), batch_groups))
                for t, data in zip(batch, results, strict=True):
                    writer.write_tile(zxy_to_tileid(*t), data)
                self.status["done"] += len(batch)
            self.checkpoint()
            writer.finalize(header, {"format": "webp", "name": title})
        with path.open("rb") as stream:
            def read(offset, length):
                stream.seek(offset)
                return stream.read(length)
            reader = Reader(read)
            if not reader.get(*tiles[0]) or not reader.get(*tiles[-1]):
                raise ValueError("Archive validation failed")

    def run(self, project, cfg, preset):
        staging = lock = None
        try:
            OUTPUT.mkdir(parents=True, exist_ok=True)
            name = ".partial-" + uuid.uuid4().hex[:12]
            lock = hold(OUTPUT / (name + ".lock"))
            staging = OUTPUT / name
            staging.mkdir()
            self.checkpoint()
            if cfg["image"] or cfg.get("analysis"):
                self.status.update(phase="Checking disk space")
                required = estimate(project, preset, cfg)[preset]
                if shutil.disk_usage(staging).free < 2 * required or shutil.disk_usage(tempfile.gettempdir()).free < required:
                    raise ValueError("Insufficient free space for the estimated archive and temporary tiles")
                self.checkpoint()
                def publish(name, image, layer):
                    if cfg.get("staticTiles"):
                        self.static_tiles(staging / name, image, layer)
                    else:
                        self.archive(staging / (name + ".pmtiles"), image, layer)
                if cfg["image"]:
                    publish("ortho", project.image, cfg["image"])
                if cfg.get("analysis"):
                    publish("vari", Heatmap(project.analysis, cfg["analysis"]), cfg["analysis"])
            self.status.update(phase="Packaging viewer")
            shutil.copytree(WEB, staging, dirs_exist_ok=True)
            manifest = staging / "config.json"
            manifest.write_text(json.dumps(cfg, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
                                encoding="utf-8")
            json.loads(manifest.read_text(encoding="utf-8"))
            project.check()
            size = sum(p.stat().st_size for p in staging.rglob("*") if p.is_file())
            if cfg.get("staticTiles") and size > 100_000_000:
                raise ValueError("Export exceeds 100 MB. Exclude a layer or use a PMTiles host.")
            slug = re.sub("[^a-z0-9]+", "-", cfg["title"].lower()).strip("-")[:70] or "survey"
            target = OUTPUT / f"{slug}-{preset.lower()}-{self.status['id'][:8]}"
            with self.lock:
                self.checkpoint()
                if target.exists():
                    raise FileExistsError(target)
                staging.rename(target)
                staging = None
                self.status.update(state="done", path=str(target), size=size)
        except Cancelled:
            self.status.update(state="cancelled")
        except Exception as exc:
            self.status.update(state="error", error=str(exc))
        finally:
            if staging:
                shutil.rmtree(staging, ignore_errors=True)
            release(lock)
