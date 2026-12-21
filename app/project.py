import json
import os
import re
import time
import uuid
from itertools import combinations
from pathlib import Path

from pydantic import BaseModel, Field

from analysis import Analysis
from imagery import Image
from vectors import Source, companions, link_layers, mark_plot_coverage, read_vector, validate_fields

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
STATE = ROOT / "state" / "surveys"
WEB = ROOT / "app" / "web"
ROLES = ("land", "trial", "vari")


class Survey(BaseModel):
    title: str = Field(default="Survey", max_length=100)
    ortho: str = ""
    mask: bool = False
    land: Source | None = None
    trial: Source | None = None
    vari: Source | None = None
    vari_raster: str = ""
    vari_rgb: bool = False


def _survey_file(survey_id):
    if not re.fullmatch(r"[0-9a-f]{12}", survey_id or ""):
        raise ValueError("Unknown survey")
    return STATE / f"{survey_id}.json"


def save_survey(options, survey_id=""):
    """Autosave exactly the files the user chose. Never written beside the inputs."""
    survey_id = survey_id or uuid.uuid4().hex[:12]
    path = _survey_file(survey_id)
    STATE.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps({"id": survey_id, "opened": time.time(), "options": options.model_dump()},
                               indent=2), encoding="utf-8")
    os.replace(temp, path)
    return survey_id


def load_survey(survey_id):
    path = _survey_file(survey_id)
    if not path.is_file():
        raise ValueError("Unknown survey")
    return Survey.model_validate(json.loads(path.read_text(encoding="utf-8"))["options"])


def list_surveys():
    entries = []
    for path in STATE.glob("*.json") if STATE.is_dir() else []:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            options = Survey.model_validate(data["options"])
            _survey_file(data["id"])
        except Exception:
            continue
        files = [options.ortho, options.vari_raster]
        files += [getattr(options, role).path for role in ROLES if getattr(options, role)]
        entries.append({"id": data["id"], "title": options.title, "opened": data.get("opened", 0),
                        "files": [Path(name).name for name in files if name]})
    return sorted(entries, key=lambda entry: -entry["opened"])


def remove_survey(survey_id):
    _survey_file(survey_id).unlink(missing_ok=True)


def resolve(name, extensions=(".shp",)):
    path = (DATA / name.strip().strip('"')).resolve()
    if path.suffix.lower() not in extensions or not path.is_file():
        raise ValueError(f"Check file path and type · {path.name}")
    return path


def resolve_source(source):
    paths = {"path": str(resolve(source.path))}
    for ext in ("dbf", "prj", "cpg"):
        name = getattr(source, ext)
        if name:
            paths[ext] = str(resolve(name, ("." + ext,)))
    return source.model_copy(update=paths)


def signature(options):
    files = []
    for name in (options.ortho, options.vari_raster):
        if not name:
            continue
        raster = resolve(name, (".tif", ".tiff"))
        files.append(raster)
    for role in ROLES:
        src = getattr(options, role)
        if src:
            resolved = resolve_source(src)
            files.extend(companions(resolved).values())
    return {str(path): (path.stat().st_mtime_ns, path.stat().st_size) for path in files}


class Project:
    def __init__(self, options):
        self.options = options
        self.files = signature(options)
        self.revision = uuid.uuid4().hex
        self.image = Image(str(resolve(options.ortho, (".tif", ".tiff"))), options.mask) if options.ortho else None
        layers = {}
        seen = set()
        for role in ROLES:
            src = getattr(options, role)
            if not src:
                continue
            source = resolve_source(src)
            if source.path in seen:
                raise ValueError("Choose each shapefile once. Map its VARI fields in the same row.")
            seen.add(source.path)
            layer = read_vector(source, role, image=self.image)
            validate_fields(layer)
            layers[role] = layer
        self.analysis = None
        if options.vari_rgb or options.vari_raster:
            if options.vari or (options.vari_rgb and options.vari_raster):
                raise ValueError("Choose one VARI source")
            if options.vari_rgb and not self.image:
                raise ValueError("Choose an orthophoto to calculate VARI")
            path = self.image.path if options.vari_rgb else str(resolve(options.vari_raster, (".tif", ".tiff")))
            land = layers.get("land")
            if land and not land["polygon"]:
                raise ValueError("Choose polygon boundaries for plot statistics")
            self.analysis = Analysis(path, self.image, options.vari_rgb, land, STATE.parent / "vari",
                                     [2, self.files, options.model_dump()])
        if not self.image and not layers and not self.analysis:
            raise ValueError("Choose at least one survey file")
        if layers.get("land", {}).get("polygon") and "vari" in layers and not layers["vari"]["polygon"]:
            mark_plot_coverage(layers["land"], layers["vari"])
        links = []
        for left, right in combinations(layers.values(), 2):
            links.extend(link_layers(left, right))
        self.manifest = dict(version=1, revision=self.revision, local=True, title=options.title.strip() or "Survey",
                             image=self.image.config() if self.image else None, layers=layers, links=links)
        if self.analysis:
            self.manifest["analysis"] = self.analysis.config()
        self.check()

    def check(self):
        if self.files != signature(self.options):
            raise ValueError("Survey files changed. Reopen the survey.")
