# VARI Viewer developer handoff

Updated 21 December 2026. The local viewer, saved surveys, raster VARI analysis, static export, Vercel publication and the one-click launchers are implemented and merged to `main` (commit `24d5d1d`). Start with the [operator guide](README.md) for usage and the [acceptance plan](plan.md) for scope and open checks.

## 1. State at a glance

| Item | Status |
| --- | --- |
| Project and folder | `VARI Viewer`, folder `/home/sowad/codes/ants-codes/vari_viewer` (renamed from `g_delta_viewer`). The viewer window says **Vari Analysis**. |
| Git | Branch `main`, in sync with `origin/main` on `ShafayetSadik/g_delta_viewer` (private). `main` is the only branch. The GitHub repository still has the old name. |
| Tests | 24 unit tests pass (`.venv/bin/python -m unittest discover -s tests`). |
| Linux launcher | `run.sh` tested from scratch in a clean `ubuntu:24.04` container: installs Python and zenity, builds `.venv`, installs packages, starts the server, passes the 24 tests, and a second run skips setup. |
| Windows launcher | `run.bat` **only partly verified** under Wine (silent Python 3.12.10 install, `.venv-win` creation and package install worked). The python.org download step and the server start could not be tested there. It needs one trial on a real Windows PC. |
| Live site | https://banurabad-gdelta-vari.vercel.app, serving `exports/banurabad-vercel-41b933ab`. The Vercel project is `banurabad-gdelta-vari` and is **not** connected to GitHub. |
| Open survey | The saved survey **Banurabad** (`state/surveys/6901ea54d469.json`): orthophoto with white-margin masking, 122 farmer plots, 772 farmer records, `VARI.tif`. |

## 2. Working rules

- **Read user inputs in place.** Never edit, regenerate indexes, rename, repair or create sidecars beside supplied survey files. Exercise corrupt files and alternative tables with generated fixtures in temporary directories. Keep the sibling `2d_twin` independent.
- **Load nothing automatically.** There are no Banurabad defaults and no sidecar discovery beside a SHP. Every file is chosen by the user in the form (per-file **Browse** or a path box).
- **Keep personal data out of Git, logs, screenshots and the public site.** Git ignores `data/`, `state/`, `exports/`, `.venv*/`, `__pycache__/` and `*.pyc`. Before a push, search the changed files for farmer values and secrets.
- Use `./run.sh --no-browser` from the project root and visit http://127.0.0.1:8766/. Set `PORT=8769` for a separate port. Instances in the same checkout share `state/vari/` and `exports/`. Restart for Python changes, refresh for web changes, and re-export to update an existing static viewer.
- `run.sh` uses `.venv`, `run.bat` uses `.venv-win`. Both find or install Python 3.12 to 3.14, rebuild a broken environment and install `requirements.txt` when it differs from `installed.txt` inside the environment. Python 3.12.3 was used on Linux.
- A server on port 8766 started by Codex from the old folder may still be running. It serves old code from a folder that no longer exists. Stop it before relying on that port.

## 3. Code map

| File | Responsibility |
| --- | --- |
| `run.bat`, `run.sh`, `requirements.txt` | One-click setup and start (see section 5). They are at the project root. |
| `app/server.py` | Loopback FastAPI service, host and origin checks, desktop file picker, survey store endpoints, project switch, revisioned tiles, export routes and static assets. Startup prints `VARI Viewer · {url}`. Default port 8766. |
| `app/pick_file.py` | Desktop file dialog in a child process: zenity on Linux when present, otherwise Tk. Returns an empty string when cancelled. |
| `app/project.py` | Saved-survey store, path resolution, input signatures, the `Survey` model, manifest and link building. |
| `app/vectors.py` | SHP stream validation, DBF association, field mapping, coordinate transforms, geodesic areas, STRtree and pairwise links. |
| `app/analysis.py` | Single-band VARI and RGB-derived tiles, per-plot statistics, disk cache. |
| `app/imagery.py` | Thread-local raster readers, border mask, WebP tile cache and export blocks. |
| `app/exporter.py` | Preset estimates, field filtering, Vercel farmer filtering, static WebP tiles and PMTiles, cancellation, staging locks, recovery and publication. |
| `app/web/index.html`, `style.css`, `ui.js` | Page shell, theme bootstrap, responsive styling, shared controls. The title and logo say "Vari Analysis". |
| `app/web/workspace.js` | Start screen, survey form (per-file rows, preview, field mapping), export dialog, job progress. |
| `app/web/viewer.js` | MapLibre layers, selection, VARI card with plot mean and crop-stage advice, legends, coordinate readout, theme switch. |
| `tests/test_survey.py`, `test_analysis.py`, `test_recovery.py` | 24 tests on temporary fixtures. |

### Survey model (`app/project.py`)

`Survey` fields: `title`, `ortho`, `mask`, `land`, `trial`, `vari` (vector sources), `vari_raster` (path) and `vari_rgb` (bool). A vector `Source` carries `path`, `dbf`, `prj`, `cpg`, `crs`, `encoding`, `key` and `values`. An empty string means none. A CPG without a DBF is rejected.

- `resolve()` and `resolve_source()` resolve each path under `data/` or as absolute, check the extension and reject duplicates. Choosing the same SHP twice fails.
- Signatures (`signature(options)`) cover every selected file by size and nanosecond modification time. `Project.check()` repeats it before export and publication and raises "Survey files changed. Reopen the survey."
- `Project` builds layers, the optional `Analysis`, the links (`link_layers` for each pair), and a version 1 manifest. Only one VARI source is allowed, RGB calculation requires an orthophoto, and raster statistics need polygon boundaries.

### Saved surveys

- `STATE = ROOT/"state"/"surveys"`. Each survey is `state/surveys/<12 hex id>.json` with `id`, `opened` (epoch seconds) and the `Survey` options. The id is checked against `[0-9a-f]{12}`. Writes use a temporary file and atomic replace.
- `save_survey(options, id="")`, `load_survey`, `list_surveys` (newest first; returns `id`, `title`, `opened` and basenames of `files`) and `remove_survey` (forgets the entry only).
- Opening with `?id=` overwrites that entry. Otherwise a new id is created. A failed open saves nothing and keeps the previous survey active.
- The server keeps the open survey in globals `current` and `current_id`. A page refresh keeps it. A server restart starts with none: there is no restore on startup. `GET /config.json` returns `{"local": true}` while nothing is open.
- The legacy `state/project.json` from the auto-matching era is ignored.
- The Banurabad entry was created by migrating the earlier test-saved file selections, and its paths point at the renamed folder.

### Front end behaviour

- `startScreen(canClose)` lists saved surveys with **Open**, **Edit files**, **Remove** (confirm) and **New survey**. On first launch with none saved it shows the form and cannot be closed with Escape. The header **Open** button calls `startScreen(!!cfg.layers)`.
- `openDialog(options, id, problem)` prefills the form. `vectorInput` has `set()` and restores the saved key and values (a bug that erased Shared plot ID and VARI mappings on edit was fixed).
- The default display mode is **Plot average** when plots exist (`averages` is listed first). The legend labels use separate spans (this fixed "-0.20.6").
- `plotSummary()` shows a plot's mean VARI plus the provisional crop stage and advice chosen from `STAGES` by that mean (limits 0.3, 0.15, 0.05, −0.01, −0.03, −0.05; harvest advice starts at 0.05 and below, and the last stage also covers means below −0.080). `variGuide()` adds the six-row **What VARI values mean** table from `GUIDE` and highlights the plot's row with `aria-current`. It reads the `analysis` layer, so a VARI GeoTIFF and RGB calculation behave the same. The other statistics stay in the manifest and cache but are not displayed. It replaced the fixed "Rice near harvest" note.
- The VARI card has `max-height: min(440px, 50dvh)` and scrolls.
- Theme key is `vari-viewer-theme`; the bootstrap script in `index.html` falls back once to `g-delta-theme`. The default is light.
- `attributes()` uses `f.geometry?.type` because exported farmer records have no geometry.

### Compatibility details

- Keep the role keys `land`, `trial` and `vari` in saved settings and manifests. The UI calls `trial` **Farmer information**. Point records stay indexed for links and export, but `mapLayers()` excludes them from rendering, controls, initial bounds and hit tests. A legacy polygon in this role still renders as **Trial plots**. A survey with only records needs a drawable layer, so `POST /api/project` refuses Farmer information without Farmer boundaries ("Add farmer boundaries to see farmer information"). The refusal sits in `app/server.py`, not in `Project`, so tests and exports can still build records-only projects. The `analysis` layer carries raster or RGB statistics.
- Manifest version 1 holds the image descriptor, vector geometries, attributes and link tuples `[roleA, recordA, roleB, recordB, method]`. The client builds reverse lookups. Exported manifests add display defaults and filter attributes and links.
- The coordinate readout samples the rendered alpha channel immediately after the orthophoto and before vectors. Keep that order when changing map layers.
- Each export uses a locked staging directory. Four workers yield to interactive tiles and check cancellation between tile groups. The exporter rechecks sources before publishing by rename. Restart cleanup skips active locks.

## 4. Raster analysis (`app/analysis.py`)

- `PALETTE` has five colours (red, orange, yellow, light green, dark green). `DEFAULT_RANGE = (-0.2, 0.6)` is hard-coded for display. No source for it was found. Values outside the range keep their true value in statistics.
- **Two modes.** A single-band VARI GeoTIFF (`vari_raster`) must be georeferenced, one numeric band, not a palette and not complex. `vari_rgb` computes `(G − R) / (G + R − B)` from the orthophoto bands 1 to 3 with zero denominators excluded.
- **Tiles.** `raster_tile()` downsamples north-up grids before warping, so large TIFFs without overviews stay responsive. `raster_values()` reads only the needed window and avoids GDAL generating a mask over entire scanlines. Scale and offset are applied. The tile function is cached (`lru_cache`, 256 entries). Tiles are lossless WebP. Pixels outside the orthophoto alpha, with white-margin masking, or outside plots when clipping is on become transparent.
- **Statistics.** `Analysis.calculate()` runs in a daemon thread, one plot at a time, rasterizing each polygon in 1024-pixel windows at native resolution. Valid pixels are appended to a temporary file and the exact median is computed with a memmap, so memory stays small. Results per plot: `count`, `coverage` (valid pixels over pixels in the polygon), `mean`, `minimum`, `maximum`, `std` (population) and `median`. A plot with no valid pixels returns `count 0, coverage 0`. The cache file is `state/vari/<sha256>.json` (digest of file signatures and survey options), written after every plot by atomic replace. A restart resumes from the cache.
- **Masks.** For single-band VARI with an orthophoto, pixels are dropped where the orthophoto is transparent or in a masked white margin (`mask_photo`), aligning the raster with the photo even when the grids differ (`WarpedVRT`). For RGB mode the NoData mask and white-margin mask apply.
- **Endpoints.** `GET /api/analysis/{revision}` returns `stats`, `total` and `error`. `GET /tiles/vari/{revision}/{z}/{x}/{y}.webp?low=&high=&clip=` returns tiles.

## 5. Launchers and requirements

`requirements.txt` (project root, pinned): fastapi 0.168.1, pydantic 2.14.4, uvicorn 0.58.0, rio-tiler 9.6.1, rasterio 1.5.2, pyproj 3.8.0, numpy 2.5.5, shapely 2.2.0, pyshp 2.3.1, pmtiles 3.8.2, morecantile 7.1.0. Needs 64-bit Python 3.12 to 3.14 (rasterio 1.5.2 has no 3.11 wheel). `pydantic` was added because it was only a transitive dependency before.

`.gitattributes` forces CRLF on `*.bat` and LF on `*.sh`.

**`run.sh` (Linux).** Finds `python3.12`, `python3.13`, `python3.14` or `python3` that passes the version, `venv` and `ensurepip` check, or installs Python, `python3-venv` and `zenity` through apt, dnf or pacman. Rebuilds `.venv` when it fails the check. Installs `requirements.txt` when it differs from `.venv/installed.txt`. Warns when neither zenity nor Tk is available. Finishes with `exec .venv/bin/python app/server.py "$@"`.

**`run.bat` (Windows).** Looks for Python 3.12 to 3.14 through `py -3.12` to `-3.14`, `python` and `%LocalAppData%\Programs\Python\Python312`. If none is found it downloads Python 3.12.10 from python.org, verifies the Authenticode signature (Python Software Foundation) and installs silently for the current user. Rebuilds a bad `.venv-win` (its check also requires `tkinter`), installs `requirements.txt` when it differs from `.venv-win\installed.txt`, then runs `app\server.py %*`. It pauses on errors so the window stays readable. A guard exits if the installer download is missing.

Typical new-PC problems to expect on first Windows run: antivirus blocking the download, no internet access, a corporate policy blocking per-user installs, or a PowerShell execution restriction on the download step.

## 6. Local HTTP interface

POST requests require JSON. Browser mutations must originate from the local viewer when an Origin header is present. The static viewer uses relative assets and the manifest without local API calls.

| Method and path | Result |
| --- | --- |
| `GET /config.json` | Current manifest plus `survey` id, or `{"local": true}` when no survey is open |
| `GET /api/surveys` | Saved surveys, newest first, and the open survey's id |
| `GET /api/surveys/{id}` | Saved options for prefilling the form |
| `POST /api/surveys/{id}/open` | Open a saved survey |
| `POST /api/surveys/{id}/remove` | Forget a saved survey; files are untouched |
| `POST /api/browse/{tif,shp,dbf,prj,cpg}` | Open the desktop file dialog via `pick_file.py`; returns the chosen path or an empty string |
| `POST /api/inspect` | Vector fields, first-record sample, suggested metrics, geometry type, usable count and warnings |
| `POST /api/project?id=` | Validate, activate and autosave a survey; returns the revision and saved id |
| `GET /tiles/{revision}/{z}/{x}/{y}.webp` | Versioned imagery tile |
| `GET /tiles/vari/{revision}/{z}/{x}/{y}.webp` | VARI tiles with low, high and clip parameters |
| `GET /api/analysis/{revision}` | Plot statistics, total and error |
| `GET /api/export/estimate` | Estimated bytes per preset |
| `POST /api/export` | Start one job for the supplied revision, title, preset and layer choices |
| `GET /api/export/status` | Current or latest job |
| `POST /api/export/{job}/cancel` | Request cancellation |

## 7. Export and Vercel

Presets and maximum zoom: Standard 20, High 21, Full 22, Vercel 18. Standard, High and Full write PMTiles (`ortho.pmtiles`, `vari.pmtiles`) that need HTTP 206 range support. Vercel writes static WebP tile folders (`ortho/`, `vari/`, `staticTiles: true` in `config.json`) with a 100 MB cap. Raster exports bake in the heatmap clipping, colour range and display mode (`analysis.limits`, `clip`, `mode`).

**Plot-average exports** need statistics to be complete: `package()` raises "Wait for plot statistics to finish before exporting" otherwise. Include the farmer boundaries to keep the summaries.

**Vercel privacy rules** (user decision on 21 December 2026, "Name and farm details"):

- Public fields: farmer name (`Farmer_Nam`), `Village`, `Union`, `WMG_name`, `Polder_Nam`, `Total_land`, `area` and `ownership`.
- Never publish mobile, NID, bank, age, gender, education or GPS fields.
- The preset's `restrictFields()` unchecks every field that is not a mapped value, so the user ticks the eight fields in the dialog. The code does not hard-code the approved list. The code does enforce that farmer records keep **no geometry or bounds** and that only farmers **linked to an included plot through `land` to `trial` links** survive (`linked` set in `package()`). Observation-only links do not count. Records and links are filtered together.
- Audit of the current export: 133 linked farmers of 772, exactly the eight fields, no GPS. A search of `config.json` for values of the other fields (mobile, bank, NID, GPS) and for names of unlinked farmers found nothing.
- The plot layer exports without attributes (`fields: []`), only IDs and geometry.

### Deployment notes

- Tool: `npx vercel@latest`, signed in with `npx vercel login`. Project `banurabad-gdelta-vari` (`prj_bYp4y1HEKx5lUhaX36PNSCQSdE0K`).
- **Do not deploy from inside the git repository.** Vercel attributes the latest commit's author email (the address is set in `git config`) and blocks the deploy with `TEAM_ACCESS_REQUIRED` when it does not belong to the team. The address recorded in the commits looks like a typo of the user's real one (check `git log --format=%ae`). Fix it with `git config user.email`, or keep deploying from a plain folder: copy the export outside the repo, add `.vercel/project.json` with the project and org ids, then run `npx vercel deploy --prod`.
- `vercel link` run inside the repo connected the GitHub repository automatically. That connection was removed on 21 December 2026 with `vercel git disconnect --confirm-name banurabad-gdelta-vari` (the project's `link` is now `None`). Any `.env.local` token file `vercel` wrote was deleted, and `/.env.local` and `/.vercel/project.json` return 404 on the live site.
- Published exports in `exports/`: `banurabad-vercel-4cc1775d` (first deploy), `banurabad-vercel-00c5ebdc` (approved fields), `banurabad-vercel-bc11fbb0` (rebuilt after the Codex review), `banurabad-vercel-47788ba0` (plot mean and crop-stage popup), `banurabad-vercel-41b933ab` (adds the VARI value guide; same data and tiles as `47788ba0` with the web files from commit `41b933a`, **currently live**), plus two earlier Codex exports `banurabad-rgb-vercel-5788123f` and `banurabad-vari-vercel-1f1bf03f`. They are ignored by Git and can be deleted.

## 8. Banurabad snapshot (21 December 2026)

Inputs in `data/` (a 122-polygon land SHP replaced the earlier 100-polygon one on 20 December 17:25):

| File | Notes |
| --- | --- |
| `Ortho_Banurabad.tif` | 14,190,756,745 bytes. 91,375 × 87,264 px, 3 bands uint8, EPSG:32645, no NoData value, white fill at the corners and edges. Overviews 2, 4, 8 and more. About 2.88 cm per pixel. |
| `VARI.tif` | 31,897,087,830 bytes. 91,375 × 87,264 px, one Float32 band, EPSG:32645, NoData −3.4028235e38, no overviews. |
| `Farmer's_Land.shp` + `.dbf` `.prj` `.cpg` | 122 closed single-ring polygons, WGS 84 geographic PRJ, UTF-8 CPG, all valid, six pairs with overlapping interiors, total mapped area about 23.55 ha. DBF fields `id` and `area_m2`. |
| `trial-shp.shp` + `.dbf` `.prj` `.cpg` | 772 points, WGS 84 PRJ, UTF-8 CPG, 19 DBF fields: farmer name, gender, age, education, village, union, WMG, polder, two mobile fields, two bank fields, total land, NID, three GPS fields, area and ownership. Many fields are sensitive. |

An older alternative layer `VARI_Value.shp` with the field `SAMPLE_1` is no longer in `data/`. It is still supported as VARI point observations.

| Observation | Count |
| --- | ---: |
| Farmer plots, all inside the image footprint | 122 |
| Farmer points | 772 |
| Points outside the image footprint | 551 |
| Plot–farmer links | 134 (all by location) |
| Distinct farmers linked to a plot | 133 |
| Points that fall in two plots | 1 |
| Plots with no farmer | 20 |
| Plots with 1, 2, 3, 4, 5 candidates | 77, 21, 2, 1, 1 |
| Plots with raster coverage below 100% | 3 |

VARI plot means across the 122 plots range from −0.1237 to 0.0854 with a median of −0.0425. Plot #1 has 965,466 valid pixels and mean −0.10126. The 100 earlier counts in older documents (110 linked points, 111 links, 17 plots without a point) describe the replaced land file.

Both SHPs carry a geographic WGS 84 PRJ, so the coordinates are read as longitude and latitude. These are candidate relationships by location. A confirmed shared plot ID or known reference records are needed to validate ownership. Recompute after replacing sources or changing the coordinate system or key mapping.

The user pasted a rice crop-condition report using a VARI range of −0.01 to −0.07. Only 70 of the 122 plots fall in that range (26 lower, 26 higher). The user was told.

## 9. Verification

On 21 December 2026 all 24 unit tests passed. `node --check` on `ui.js`, `viewer.js` and `workspace.js` passed. The tests use temporary data.

- `test_survey.py`: shared edges, key conflicts, deleted slots, selected and disabled DBFs, mismatches, redaction, cancellation, `test_surveys_autosave_and_start_closed`, `test_failed_open_is_not_saved`.
- `test_analysis.py`: raster and RGB statistics, cache, source validation, partial coverage, four-band raster masking, RGB heatmap against NoData, static tile and PMTiles exports, `test_vercel_farmers_are_linked_only_without_location`, `test_vercel_drops_farmers_linked_only_to_observations`.
- `test_recovery.py`: invalid coordinates and null records, truncated geometry, projections, encodings, changed sidecars, invalid settings, interruption recovery, VARI coverage filtering, MultiPoint filtering and an end-to-end synthetic imagery export.

Browser checks in Chrome against the real survey: blank start form with per-file rows; opening with all seven files (preview showed 100 polygons and 772 point records at that time); plot click with farmer info and the VARI popup; refresh keeping the survey; the start screen after a server restart; Edit files prefilled; the Plot-average default (all 122 plots coloured); no console errors. The live Vercel site showed the map, VARI popup, harvest note and farmer fields on plots #53 and #70 with no console errors.

Source files: SHA-256 comparisons before and after earlier DBF checks matched for every local input file. Normal operation uses size and modification-time checks.

### Review by Codex (21 December 2026)

A background Codex review found and fixed six bugs: Vercel farmer filtering, field mappings lost on edit, four-band raster masking, RGB heatmap versus NoData mismatch, MultiPoint filtering, and the Vercel preset being hidden for vector-only surveys. It then rebuilt and redeployed the site. Those changes were reviewed, tested and committed in `24d5d1d`.

## 10. Phase F measurements (17 December 2026)

Measured on an i7-10610U (8 threads, 14 GB RAM) running Linux 7.0, Python 3.12.3 and Chrome for Testing 149 with SwiftShader software WebGL, against the real 14 GB orthophoto with white-margin masking on. Local loopback, warm file cache. These predate farmer attributes, raster VARI, saved surveys and theme support.

| Check | Result |
| --- | --- |
| Server start to manifest | 0.8 s |
| Page load to idle map with imagery | 1.4 s |
| Cold tile, z18 to z22 | 38 to 45 ms median |
| 16 tiles at 6 parallel | 250 to 300 ms |
| Click to filled card, 200 selections | 5 ms median, 9 ms p95 |
| Click to highlight painted | 107 ms median, 153 ms p95 with software rendering |
| Browser after 200 selections | JS heap 5.2 to 6.2 MB after GC, DOM nodes and listeners flat |
| Server across 20 project swaps | Swap 140 to 210 ms, RSS steady 290 to 310 MB, 15 file descriptors |
| Size estimate | 4.1 s first, 13 ms cached per revision |
| Foreground tiles during export | 37 to 46 ms median |
| Export cancellation | 0.44 s |
| Standard export, real survey | 7,710 tiles, 39.6 MB against a 46 MB estimate, 111 s, 295 MB peak RSS |
| Exported viewer | Under a nested path with HTTP 206: 1440 px and 360 px both load, select and open cards with no console errors |

Rasterio warns `NotGeoreferencedWarning` once per process when export workers start together. The masked output equals serial reads, so `imagery.py` silences only that warning.

## 11. History

| Date | Change |
| --- | --- |
| 17 December | Light 2D viewer, linked records and static export (as "G Delta Viewer"). Phase F measurements. |
| 20 December | DBF, PRJ and CPG support. Auto-discovery removed: every file is chosen by hand with its own Browse button. VARI raster and RGB analysis added by Codex. The land SHP was replaced (122 polygons). |
| 21 December | Saved surveys and start screen. Rename to VARI Viewer (project, docs, folder, theme key) with "Vari Analysis" kept in the viewer. Plot average default. Rice-near-harvest note. First Vercel deployment and farmer details for linked plots only. Codex code review fixes. `run.bat`, `run.sh` and root `requirements.txt`. Committed, pushed and merged to `main`. GitHub disconnected from Vercel. Later: the VARI popup shows only the plot mean and stage-specific advice; exported again and redeployed to Vercel with the same eight farmer fields. |

## 12. Remaining limits and open decisions

- **Windows is unverified on real hardware**: the PowerShell download step and server start under `run.bat`, `msvcrt` file locking in the exporter, GPU performance, WebGL context loss, 200% browser zoom and 10× or 100× record counts.
- Real farmer attributes load. Plot identity and field meanings still need confirmation. Validate real VARI against reference observations when available.
- The performance numbers are old. Remeasure on target hardware.
- High and Full exports of the real survey (estimated 203 MB and 735 MB on 17 December) have not been fully verified.
- Offers made to the user and not yet decided:
  - Fit the VARI colour range to the survey's own plot data instead of the fixed −0.2 to 0.6.
  - Tick **Hide white image margins** by default whenever an orthophoto is chosen.
  - Provide the crop-stage advice in Bangla or make it configurable per survey.
  - Rename the GitHub repository from `g_delta_viewer` (done on GitHub, then update the local remote).
  - Correct the git author email (see section 7).
  - Stop the stale Codex server on port 8766.
  - Delete unused folders in `exports/`.
