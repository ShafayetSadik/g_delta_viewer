import json
import os
import uuid
from itertools import combinations
from pathlib import Path

from pydantic import BaseModel, Field

from imagery import Image
from vectors import Source, companions, link_layers, read_vector, validate_fields

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
STATE = ROOT / "state" / "project.json"
WEB = ROOT / "app" / "web"
ROLES = ("land", "trial", "vari")


class Survey(BaseModel):
    title: str = Field(default="Survey", max_length=100)
    ortho: str = ""
    mask: bool = False
    land: Source | None = None
    trial: Source | None = None
    vari: Source | None = None


def resolve(name, raster=False):
    path = (DATA / name.strip().strip('"')).resolve()
    extensions = (".tif", ".tiff") if raster else (".shp",)
    if path.suffix.lower() not in extensions or not path.is_file():
        raise ValueError(f"Check file path and type · {path.name}")
    return path


def inventory():
    if not DATA.exists():
        return []
    return sorted(str(p.relative_to(DATA)) for p in DATA.rglob("*") if p.is_file()
                  and p.suffix.lower() in (".tif", ".tiff", ".shp"))


def default_survey():
    files = inventory()
    def match(phrase):
        return next((name for name in files if Path(name).name.lower() == phrase), "")
    ortho = match("ortho_banurabad.tif")
    land = match("farmer's_land.shp")
    trial = match("trial-shp.shp")
    return Survey(title="Banurabad" if ortho else "Survey", ortho=ortho, mask=bool(ortho),
                  land=Source(path=land) if land else None, trial=Source(path=trial) if trial else None)


def signature(options):
    files = []
    if options.ortho:
        files.append(resolve(options.ortho, True))
    for role in ROLES:
        src = getattr(options, role)
        if src:
            files.extend(companions(resolve(src.path)).values())
    return {str(path): (path.stat().st_mtime_ns, path.stat().st_size) for path in files}


class Project:
    def __init__(self, options):
        self.options = options
        self.files = signature(options)
        self.revision = uuid.uuid4().hex
        self.image = Image(str(resolve(options.ortho, True)), options.mask) if options.ortho else None
        layers = {}
        seen = set()
        for role in ROLES:
            src = getattr(options, role)
            if not src:
                continue
            path = str(resolve(src.path))
            if path in seen:
                raise ValueError("Choose each shapefile once. Map its VARI fields in the same row.")
            seen.add(path)
            layer = read_vector(src.model_copy(update={"path": path}), role,
                                self.image.footprint if self.image else None)
            validate_fields(layer)
            layers[role] = layer
        if not self.image and not layers:
            raise ValueError("Choose at least one survey file")
        links = []
        for left, right in combinations(layers.values(), 2):
            links.extend(link_layers(left, right))
        self.manifest = dict(version=1, revision=self.revision, local=True, title=options.title.strip() or "Survey",
                             image=self.image.config() if self.image else None, layers=layers, links=links)
        self.check()

    def check(self):
        if self.files != signature(self.options):
            raise ValueError("Survey files changed. Reopen the survey.")

    def save(self):
        STATE.parent.mkdir(exist_ok=True)
        temp = STATE.with_suffix(".tmp")
        temp.write_text(self.options.model_dump_json(indent=2), encoding="utf-8")
        os.replace(temp, STATE)
