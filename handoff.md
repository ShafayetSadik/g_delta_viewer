# G Delta Viewer handoff

The user requested a light, minimal 2D survey viewer in `g_delta_viewer/` after writing `plan.md`. Implement and test it here. The sibling `2d_twin` is a reference for local tiles and PMTiles export. Leave its files and exports alone. Never rewrite source survey data.

## Run and inspect

From `g_delta_viewer`, run `app/run.sh --no-browser` then visit http://127.0.0.1:8766. Without the flag it opens the browser. Use `PORT=8769` for another instance. Python 3.12 was used on Linux. The Windows launcher is `app/run.bat`. It now falls back to the `py` launcher and pauses on errors, but it has still not been run on Windows. Restart after Python changes. Refresh for HTML, CSS and JS.

- `plan.md` records the design and measured data, with additional proposed hardening and acceptance checks. The working implementation uses a single JSON manifest with vector features, attributes and relationships for this survey size.
- `app/server.py` serves the local FastAPI app. `project.py` discovers the three default files and restores `state/project.json` after Open. Paths can be relative to data or absolute paths entered in Open. `imagery.py` handles raster windows and optional white edge masking. Each worker thread keeps one open dataset handle.
- `vectors.py` reads SHP and DBF by physical index, defaults to WGS 84 XY when PRJ is absent and links pairs by configured keys or geometry. `web/viewer.js` handles the MapLibre map, controls and inspector. `web/workspace.js` handles Open and Export.
- `exporter.py` creates a new folder under `exports/` for each job. Export workers pause while the live viewer requests tiles and check for cancellation per 16-tile group. Staging folders hold a file lock. After a restart, unlocked staging folders are removed and the Export dialog reports the interruption. The archive requires HTTP byte ranges. Test on a range server. Hidden layers are exported if included. Attribute checkboxes allow redaction. The static browser code uses the same manifest format as the local app.

## Data still needed

Only an RGB TIFF and two bare SHPs were supplied. There are 100 polygons and 772 trial points. Of these points 551 fall outside the projected image bounds. The 111 spatial links include one point covered by two plots. Preserve outliers and ambiguity.

The two DBFs, projection files and confirmed VARI fields are missing. Place matching sidecars beside the SHPs then reopen the survey. Select the shared plot ID for each participating layer in **Fields & coordinates** if available. Map up to two VARI columns on the relevant source. Use **Separate VARI layer** for a distinct analysis dataset. Two dated rows require manual observation selection. Verify real field meanings, encoding and associations against known records when supplied.

## Verification

Run `.venv/bin/python -m unittest discover -s tests -v`. `test_survey.py` covers shared edges, deleted and mismatched DBF rows, key conflicts, redaction and cancellation. `test_recovery.py` covers NaN, null and projected coordinates, truncated SHP, wrong DBF encoding, changed sidecars, a stale or corrupt saved survey, interrupted export cleanup that spares a locked job, and a full export from a generated raster with a white margin and white roof.

Earlier Chromium checks used the real survey at desktop and mobile widths, attributed fixtures with Bengali text, coincident points, separate VARI polygons, and zero and negative readings. Browser scripts live in the temporary directory `/tmp/gdelta-check`, which may not survive.

## Phase F measurements (17 December 2026)

Measured on an i7-10610U (8 threads, 14 GB RAM) running Linux 7.0, Python 3.12.3 and Chrome for Testing 149 with SwiftShader software WebGL, against the real 14 GB orthophoto with white-margin masking on. Local loopback, warm OS file cache.

| Check | Result |
| --- | --- |
| Server start to manifest | 0.8 s |
| Page load to idle map with imagery | 1.4 s |
| Cold tile, z18 to z22 | 38 to 45 ms median, from 51 to 79 ms before keeping handles open |
| 16 tiles at 6 parallel | 250 to 300 ms |
| Click to filled card, 200 selections | 5 ms median, 9 ms p95 |
| Click to highlight painted | 107 ms median, 153 ms p95 with software rendering at about 50 ms per frame. Expect far less on a GPU |
| Browser after 200 selections | JS heap 5.2 to 6.2 MB after GC, DOM nodes and listeners flat |
| Server across 20 project swaps with tile bursts | Swap 140 to 210 ms, RSS steady at 290 to 310 MB, 15 file descriptors |
| Size estimate | 4.1 s first, 13 ms cached per revision |
| Foreground tiles during export | 37 to 46 ms median, from 160 to 180 ms before export yielded |
| Export cancellation | 0.44 s, from 1.7 s |
| Standard export, real survey | 7,710 tiles, 39.6 MB against a 46 MB estimate, 111 s, 295 MB peak RSS |
| Exported viewer | Under a nested path with HTTP 206 and all other requests blocked: 1440 px and 360 px both load, select and open cards with no console errors |

Rasterio warns `NotGeoreferencedWarning` once per process when export workers start together. The masked output is byte-identical to serial reads, so `imagery.py` silences only that warning from `rasterio.warp`.

## Remaining limits

- `run.bat` is untested on Windows, and the file locks use `msvcrt` there.
- Performance has not been benchmarked at 10× or 100× record counts.
- GPU rendering, WebGL context loss and 200% browser zoom were not measured.
- High and Full exports, about 203 MB and 735 MB by estimate, have not been run to completion.
- The real farmer and VARI attributes are still missing, so agronomic data is unverified.
