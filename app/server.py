import os
import sys
import threading
import time
import webbrowser

os.environ["GDAL_PAM_ENABLED"] = "NO"

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from exporter import Exporter, ExportRequest, estimate
import imagery
from imagery import local_tile
from project import STATE, WEB, Project, Survey, default_survey, inventory, resolve
from vectors import Source, read_vector

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
lock = threading.Lock()
exporter = Exporter()
current = None
issue = ""
options = default_survey()


def restore():
    global current, issue, options
    try:
        if STATE.exists():
            options = Survey.model_validate_json(STATE.read_text(encoding="utf-8"))
        current = Project(options)
    except Exception as exc:
        issue = str(exc)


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
        return {"local": True, "error": issue}
    return current.manifest


@app.get("/api/project")
def settings():
    return {"files": inventory(), "options": options, "error": issue}


@app.post("/api/inspect")
def inspect(source: Source):
    try:
        source.path = str(resolve(source.path))
        layer = read_vector(source, "preview")
        return {**{k: layer[k] for k in ("fields", "values", "warnings", "polygon")},
                "count": len(layer["features"]), "sample": layer["features"][0]["attrs"]}
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/project")
def open_project(survey: Survey):
    global current, options, issue
    with lock:
        try:
            candidate = Project(survey)
            candidate.save()
        except Exception as exc:
            raise HTTPException(400, str(exc)) from exc
        current, options, issue = candidate, survey, ""
        local_tile.cache_clear()
    return {"revision": candidate.revision}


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
    restore()
    url = f"http://127.0.0.1:{port}"
    print(f"G Delta Viewer · {url}", flush=True)
    if "--no-browser" not in sys.argv:
        threading.Timer(1, webbrowser.open, args=[url]).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
