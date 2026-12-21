import json
import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Literal

os.environ["GDAL_PAM_ENABLED"] = "NO"
os.environ["GDAL_DISABLE_READDIR_ON_OPEN"] = "EMPTY_DIR"

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from exporter import Exporter, ExportRequest, estimate
import imagery
from imagery import local_tile
from project import WEB, Project, Survey, list_surveys, load_survey, remove_survey, resolve_source, save_survey
from vectors import Source, companions, read_vector

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
lock = threading.Lock()
exporter = Exporter()
current = None
current_id = ""


@app.middleware("http")
async def local_only(request: Request, call_next):
    if request.method == "POST":
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "Local requests only"}, 403)
        if not request.headers.get("content-type", "").startswith("application/json"):
            return JSONResponse({"detail": "Expected JSON"}, 415)
    response = await call_next(request)
    if not request.url.path.startswith("/tiles/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


def active():
    if current is None:
        raise HTTPException(409, "Open a survey first")
    return current


@app.get("/config.json")
def config():
    if current is None:
        return {"local": True}
    return {**current.manifest, "survey": current_id}


@app.get("/api/surveys")
def surveys():
    return {"surveys": list_surveys(), "active": current_id if current else ""}


@app.get("/api/surveys/{survey_id}")
def survey_options(survey_id: str):
    try:
        return {"id": survey_id, "options": load_survey(survey_id)}
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/api/surveys/{survey_id}/open")
def open_saved(survey_id: str):
    try:
        survey = load_survey(survey_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    return open_project(survey, survey_id)


@app.post("/api/surveys/{survey_id}/remove")
def forget(survey_id: str):
    """Forget saved selections only. Survey files are never touched."""
    global current, current_id
    with lock:
        try:
            remove_survey(survey_id)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc
        if survey_id == current_id:
            current_id = ""
    return {"surveys": list_surveys()}


@app.post("/api/browse/{extension}")
def browse(extension: Literal["tif", "shp", "dbf", "prj", "cpg"]):
    try:
        result = subprocess.run([sys.executable, str(Path(__file__).with_name("pick_file.py")), extension],
                                capture_output=True, check=True, timeout=300)
        return {"path": json.loads(result.stdout)}
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise HTTPException(400, "Desktop picker unavailable. Paste the file path instead.") from exc


@app.post("/api/inspect")
def inspect(source: Source):
    try:
        resolved = resolve_source(source)
        layer = read_vector(resolved, "preview")
        files = companions(resolved)
        used = []
        if ".prj" in files and not source.crs.strip():
            used.append(files[".prj"].name)
        if ".cpg" in files and layer["fields"] and not source.encoding.strip():
            used.append(files[".cpg"].name)
        return {**{k: layer[k] for k in ("fields", "values", "warnings", "polygon")},
                "companions": used, "count": len(layer["features"]), "sample": layer["features"][0]["attrs"]}
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/project")
def open_project(survey: Survey, id: str = ""):
    global current, current_id
    with lock:
        try:
            if survey.trial and not survey.land:
                raise ValueError("Add farmer boundaries to see farmer information. Farmer records are shown through plots.")
            candidate = Project(survey)
            survey_id = save_survey(survey, id)
        except Exception as exc:
            raise HTTPException(400, str(exc)) from exc
        if current and current.analysis:
            current.analysis.stop.set()
            current.analysis.tile.cache_clear()
        current, current_id = candidate, survey_id
        if current.analysis:
            current.analysis.start()
        local_tile.cache_clear()
    return {"revision": candidate.revision, "id": survey_id}


@app.get("/tiles/{revision}/{z}/{x}/{y}.webp")
def tile(revision: str, z: int, x: int, y: int):
    project = active()
    image = project.image
    if not image or revision != project.revision or not image.minzoom <= z <= image.maxzoom:
        raise HTTPException(404, "Invalid image revision or zoom")
    if not (0 <= x < 2**z and 0 <= y < 2**z):
        raise HTTPException(404, "Invalid tile")
    imagery.LAST_VIEW[0] = time.monotonic()
    return Response(local_tile(image, z, x, y), media_type="image/webp",
                    headers={"Cache-Control": "public,max-age=3600,immutable"})


def analysis_for(revision):
    project = active()
    if project.revision != revision or not project.analysis:
        raise HTTPException(404, "Refresh the survey")
    return project.analysis


@app.get("/api/analysis/{revision}")
def statistics(revision: str):
    return analysis_for(revision).status()


@app.get("/tiles/vari/{revision}/{z}/{x}/{y}.webp")
def vari_tile(revision: str, z: int, x: int, y: int, low: float, high: float, clip: bool = False):
    analysis = analysis_for(revision)
    if not (analysis.minzoom <= z <= analysis.maxzoom and 0 <= x < 2**z and 0 <= y < 2**z
            and -1e10 <= low < high <= 1e10):
        raise HTTPException(400, "Invalid VARI tile or colour range")
    imagery.LAST_VIEW[0] = time.monotonic()
    return Response(analysis.tile(z, x, y, clip, low, high), media_type="image/webp",
                    headers={"Cache-Control": "public,max-age=3600,immutable"})


@app.get("/api/export/estimate")
def estimate_size():
    try:
        return estimate(active())
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/export")
def start_export(request: ExportRequest):
    try:
        return exporter.start(active(), request)
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/export/status")
def status():
    return exporter.status.copy()


@app.post("/api/export/{job}/cancel")
def cancel(job: str):
    exporter.cancel(job)
    return status()


app.mount("/", StaticFiles(directory=WEB, html=True))

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8766))
    url = f"http://127.0.0.1:{port}"
    print(f"VARI Viewer · {url}", flush=True)
    if "--no-browser" not in sys.argv:
        threading.Timer(1, webbrowser.open, args=[url]).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
