# VARI Viewer developer handoff

Updated 20 December 2026. The local viewer and static export are implemented. Start with the [operator guide](README.md) for the Banurabad selections. Since 20 December 2026 the viewer loads only files the user selects: no Banurabad defaults and no sidecar discovery beside the SHP. Launch shows a start screen of autosaved surveys plus **New survey**; nothing opens until the user picks one. The [acceptance plan](plan.md) tracks verification and open work.

## Working rules

- **Read user inputs in place.** Never edit, regenerate indexes, rename, repair or create sidecars beside supplied survey files. Exercise corrupt files and alternative tables with generated fixtures in temporary directories. Keep the sibling `2d_twin` independent.
- Use `./run.sh --no-browser` from the project root and visit [localhost](http://127.0.0.1:8766/). Set `PORT=8769` for a separate port. Instances in the same checkout share the `state/vari/` cache and `exports/`. Restart for Python changes, refresh for web changes and re-export to update an existing static viewer in a new folder.
- `run.sh` uses `.venv` and `run.bat` uses `.venv-win`. Both find or install Python 3.12 to 3.14, rebuild a broken environment and install `requirements.txt` on setup or when it changes. Python 3.12 was used on Linux.
- Git ignores inputs, virtual environments, state, exports and Python caches. Keep personal record values out of commits, screenshots and logs.

## Banurabad snapshot

The active survey was checked on 20 December 2026. The land SHP lacks a PRJ and DBF. Its coordinates use the WGS 84 XY fallback. The farmer SHP has a WGS 84 PRJ, UTF-8 CPG and 19 DBF fields including farmer name, village, land, ownership and sensitive identifiers. A byte comparison found `trial-shp (1).shp` identical to `trial-shp.shp` at this check. Use the latter with its matching sidecars. The alternative point layer uses VARI_Value.shp and VARI_Value.dbf with SAMPLE_1. Of 772 points, 551 lie outside the footprint and two fall on masked margins. The viewer retains 219 points with 213 recorded readings and six missing values. The VARI DBF also carries farmer attributes, so review both tables when exporting.

The current raster is `VARI.tif`, a single Float32 band in EPSG:32645. It has 91,375 × 87,264 pixels, full-width scanlines and no overviews. The 213 nonempty point readings matched the corresponding raster pixels within 0.000001. All 100 plots returned statistics. Plot #1 had 965,466 valid pixels and mean −0.10126134. The raster and RGB-derived analyses use separate cache files.

| Observation | Count |
| --- | ---: |
| Valid plot polygons, all intersecting the image footprint | 100 |
| Farmer points | 772 |
| Points outside the image footprint | 551 |
| Individual farmer records linked to at least one plot | 110 |
| Plot–point links | 111 |
| Plots with no corresponding point | 17 |
| Plots with exactly one candidate | 61 |
| Plots with two candidates | 19 |
| Plots with three, four or five candidates | 1 each |

One point intersects two plots. These are candidate relationships under the current coordinate assumptions. A confirmed common plot ID or known reference records are needed to validate ownership. Recompute after replacing sources or changing the CRS or key mapping.

## Code map

| File | Responsibility |
| --- | --- |
| `app/server.py` | Loopback FastAPI service, host and origin checks, desktop file picker, project switch, revisioned tiles, export routes and static assets |
| `app/pick_file.py` | Desktop file dialog in a child process: zenity on Linux when present, otherwise Tk |
| `app/project.py` | Saved-survey store, relative and absolute paths per selected file, input signatures, survey validation and links |
| `app/vectors.py` | SHP stream validation, DBF association, field mapping, XY transforms, geodesic areas, STRtree and pairwise links |
| `app/analysis.py` | Single-band VARI and RGB tiles, plot statistics and separate disk cache |
| `app/imagery.py` | Thread-local raster readers, border mask, WebP tile cache and export blocks |
| `app/exporter.py` | Preset estimates, field filtering, static WebP and PMTiles generation, cancellation, staging locks, recovery and publication |
| `app/web/index.html`, `style.css`, `ui.js` | Page shell, theme initialization, responsive styling and shared controls |
| `app/web/workspace.js` | Four survey inputs, per-source preview, field mapping, export choices and job progress |
| `app/web/viewer.js` | MapLibre layers, selection, relationships, coordinate readout and light/dark switch |

### Compatibility details

- Keep the `land`, `trial` and `vari` role keys in saved settings and manifests. The UI calls `trial` **Farmer information**. Point records remain indexed for links and export. `mapLayers()` excludes them from rendering, controls, initial bounds and hit tests. Legacy polygon sources in this role still render as **Trial plots**. A survey containing only records needs a drawable layer.
- `Source` carries explicit `dbf`, `prj` and `cpg` paths. An empty string means none; nothing is discovered from the directory. Each path is resolved under `data/` or as absolute, and the extension is checked. A CPG without a DBF is rejected. Signatures cover every selected file and use file size and nanosecond modification time.
- Every successful open autosaves `state/surveys/<12 hex id>.json` with `id`, `opened` (epoch seconds) and the `Survey` options, by temporary file and atomic replace. Opening with `?id=` overwrites that entry; otherwise a new id is created. A failed open saves nothing. The server holds the open survey in memory, so a refresh keeps it; a restart starts with none open. The legacy `state/project.json` from the auto-matching era is ignored. Browser storage key `vari-viewer-theme` stores the theme per origin, falling back to the older `g-delta-theme` once. The default is light.
- Version 1 `config.json` contains the image descriptor, vector geometries, attributes and link tuples. Each tuple contains two roles, their physical record numbers and the match method. The client builds reverse lookups. MapLibre receives geometry, IDs and styling properties. Exported configurations add display defaults and filter attributes and links.
- The coordinate readout samples the rendered alpha channel immediately after the orthophoto and before vector drawing. Keep that order when changing map layers. Desktop checks cover the image, transparent margins, pointer exit, hidden imagery and zero opacity.
- Each export uses a locked staging directory. Four workers yield to interactive tiles and check cancellation between tile groups. The exporter rechecks sources before publishing by rename. Restart cleanup skips active locks. Previously generated folders retain their bundled code and data.

## Local HTTP interface

POST requests require JSON. Browser mutations must originate from the local viewer when an Origin header is present. The static viewer uses relative assets and the manifest without local API calls.

| Method and path | Result |
| --- | --- |
| `GET /config.json` | Current manifest or local startup error |
| `POST /api/browse/{tif,shp,dbf,prj,cpg}` | Open the desktop file dialog and return the chosen path, or an empty string if cancelled |
| `POST /api/inspect` | Vector fields, first record sample, suggested metrics, geometry type, usable count and warnings |
| `POST /api/project?id=` | Validate, activate and autosave a survey, then return the revision and saved id |
| `GET /api/surveys` | Saved surveys, newest first, and the open survey's id |
| `GET /api/surveys/{id}` | Saved options for prefilling the form |
| `POST /api/surveys/{id}/open` | Open a saved survey |
| `POST /api/surveys/{id}/remove` | Forget a saved survey; files are untouched |
| `GET /tiles/{revision}/{z}/{x}/{y}.webp` | Versioned imagery tile |
| `GET /api/analysis/{revision}` | Background plot statistics, total and errors |
| `GET /tiles/vari/{revision}/{z}/{x}/{y}.webp` | VARI tiles with low, high and clip parameters |
| `GET /api/export/estimate` | Estimated bytes per preset |
| `POST /api/export` | Start one job for the supplied revision, title, preset and layer choices |
| `GET /api/export/status` | Current or latest job state |
| `POST /api/export/{job}/cancel` | Request cancellation for the matching job |

## Verification on 20 December 2026

All 24 unit tests passed with `.venv/bin/python -m unittest discover -s tests -v`. The tests use temporary data.

- `tests/test_survey.py` covers shared edges, key conflicts, deleted slots, selected and disabled DBFs, mismatches, redaction and cancellation.
- `tests/test_analysis.py` covers raster and RGB statistics, cache, source validation, partial coverage and both static tile and PMTiles exports.
- `tests/test_recovery.py` covers invalid coordinates and null records, truncated geometry, projections, encodings, changed sidecars, invalid settings, interruption recovery, VARI coverage filtering and an end-to-end synthetic imagery export.
- Chromium checks during development covered desktop and mobile layouts, bottom-left layers, plot-only heading, linked farmer fields, paired file selectors, coordinate visibility and theme persistence. Browser checks are separate from the Python suite.
- SHA-256 comparisons before and after the DBF workflow checks matched for all nine local input files. The application uses metadata checks during normal operation.

## Phase F measurements (17 December 2026)

Measured on an i7-10610U (8 threads, 14 GB RAM) running Linux 7.0, Python 3.12.3 and Chrome for Testing 149 with SwiftShader software WebGL, against the real 14 GB orthophoto with white-margin masking on. Local loopback, warm OS file cache.

| Check | Result |
| --- | --- |
| Server start to manifest | 0.8 s |
| Page load to idle map with imagery | 1.4 s |
| Cold tile, z18 to z22 | 38 to 45 ms median, from 51 to 79 ms before keeping handles open |
| 16 tiles at 6 parallel | 250 to 300 ms |
| Click to filled card, 200 selections | 5 ms median, 9 ms p95 |
| Click to highlight painted | 107 ms median, 153 ms p95 with software rendering at about 50 ms per frame |
| Browser after 200 selections | JS heap 5.2 to 6.2 MB after GC, DOM nodes and listeners flat |
| Server across 20 project swaps with tile bursts | Swap 140 to 210 ms, RSS steady at 290 to 310 MB, 15 file descriptors |
| Size estimate | 4.1 s first, 13 ms cached per revision |
| Foreground tiles during export | 37 to 46 ms median, from 160 to 180 ms before export yielded |
| Export cancellation | 0.44 s, from 1.7 s |
| Standard export, real survey | 7,710 tiles, 39.6 MB against a 46 MB estimate, 111 s, 295 MB peak RSS |
| Exported viewer | Under a nested path with HTTP 206 and all other requests blocked: 1440 px and 360 px both load, select and open cards with no console errors |

Rasterio warns `NotGeoreferencedWarning` once per process when export workers start together. The masked output is byte-identical to serial reads, so `imagery.py` silences only that warning from `rasterio.warp`.

## Remaining limits

- Real farmer attributes load. Plot identity, field meanings and the land CRS still need confirmation. Validate real VARI against reference observations when available.
- The historical performance results predate farmer attributes, the coordinate alpha readback and theme support. Remeasure on target hardware before using them as a current baseline.
- Windows startup and `msvcrt` locking, GPU performance, WebGL context loss, 200% browser zoom and 10× or 100× record counts remain unverified.
- High and Full exports of the real survey have estimates of roughly 203 MB and 735 MB from the December 17 run. Neither has completed a full real-data verification.
