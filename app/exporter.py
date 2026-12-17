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
from project import ROOT, WEB

OUTPUT = ROOT / "exports"
TMS = morecantile.tms.get("WebMercatorQuad")
PRESETS = {"Standard": 20, "High": 21, "Full": 22}


class LayerChoice(BaseModel):
    visible: bool = True
    opacity: float = Field(default=1, ge=0, le=1)
    fields: list[str] = Field(default_factory=list)
    metric: str = ""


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
    if not result["image"] and not result["layers"]:
        raise ValueError("Include at least one layer")
    return result


def tile_plan(image, z):
    tiles = []
    for t in TMS.tiles(*image.bounds, [z]):
        if len(tiles) >= 500_000:
            raise ValueError("This extent needs more than 500,000 tiles at one zoom. Choose a lower quality.")
        tiles.append((z, t.x, t.y))
    return tiles


def estimate(project, preset=None):
    project.check()
    base = sum(p.stat().st_size for p in WEB.rglob("*") if p.is_file()) + len(json.dumps(project.manifest))
    image = project.image
    totals = {}
    # Sampling reads the orthophoto, so keep per-zoom results for the life of this revision.
    sizes = project.__dict__.setdefault("tile_sizes", {})
    for label, level in PRESETS.items():
        if preset and preset != label:
            continue
        total = base
        if image:
            for z in range(image.minzoom, min(level, image.maxzoom) + 1):
                if z not in sizes:
                    tiles = tile_plan(image, z)
                    stride = max(1, len(tiles) // 12)
                    sample = tiles[stride // 2::stride][:12]
                    sizes[z] = len(tiles) * (8 + sum(map(len, image.tiles(sample))) / len(sample))
                total += sizes[z]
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

    def archive(self, path, image, cfg):
        tiles = []
        for z in range(image.minzoom, cfg["maxzoom"] + 1):
            self.checkpoint()
            tiles.extend(tile_plan(image, z))
        tiles.sort(key=lambda t: zxy_to_tileid(*t))
        if not tiles:
            raise ValueError("Empty imagery extent")
        self.status.update(phase="Writing orthophoto", total=len(tiles))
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
            writer.finalize(header, {"format": "webp", "name": "Orthophoto"})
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
            if cfg["image"]:
                self.status.update(phase="Checking disk space")
                required = estimate(project, preset)[preset]
                if shutil.disk_usage(staging).free < 2 * required or shutil.disk_usage(tempfile.gettempdir()).free < required:
                    raise ValueError("Insufficient free space for the estimated archive and temporary tiles")
                self.checkpoint()
                self.archive(staging / "ortho.pmtiles", project.image, cfg["image"])
            self.status.update(phase="Packaging viewer")
            shutil.copytree(WEB, staging, dirs_exist_ok=True)
            manifest = staging / "config.json"
            manifest.write_text(json.dumps(cfg, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
                                encoding="utf-8")
            json.loads(manifest.read_text(encoding="utf-8"))
            project.check()
            size = sum(p.stat().st_size for p in staging.rglob("*") if p.is_file())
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
