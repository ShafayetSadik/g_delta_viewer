# VARI Viewer

A light 2D viewer for drone surveys. Open an orthophoto, click a farmer's plot and see the linked farmer information and the plot's VARI (crop-greenness) readings. Export a self-contained, interactive copy for any static web host.

The viewer window is titled **Vari Analysis**. The project, folder and repository are called **VARI Viewer**. The GitHub repository is still named `g_delta_viewer`; renaming it is a GitHub-side action.

Updated 21 December 2026. Related documents: the [developer handoff](handoff.md) (architecture, API, measurements, history) and the [implementation and acceptance plan](plan.md) (scope, behaviour, open checks).

## Contents

1. [Start the viewer](#start-the-viewer)
2. [Data safety](#data-safety)
3. [Open a survey](#open-a-survey)
4. [Inspect a plot](#inspect-a-plot)
5. [VARI analysis](#vari-analysis)
6. [Export and share](#export-and-share)
7. [Publish on Vercel](#publish-on-vercel)
8. [Folders and files](#folders-and-files)
9. [Troubleshooting](#troubleshooting)
10. [Tests](#tests)

## Start the viewer

| System | Start it with |
| --- | --- |
| Windows 10 or 11 (64-bit) | Double-click `run.bat` |
| Linux | Run `./run.sh` in a terminal |

The first run installs whatever is missing and needs internet access. Later runs start straight away. Keep the window or terminal open while you work. Press Ctrl+C there to stop the server.

### What you need on a new PC

Only two things: **64-bit Python 3.12, 3.13 or 3.14** and a current browser with WebGL (Chrome, Edge or Firefox). The launcher installs the rest.

| Part | What the launcher does |
| --- | --- |
| Python | **Windows:** looks for Python 3.12 to 3.14 (`py` launcher, `python` on PATH, the per-user install folder). If none is found it downloads Python 3.12.10 from python.org, checks that the installer is signed by the Python Software Foundation and installs it for the current user only. No administrator rights are needed. **Linux:** uses `apt`, `dnf` or `pacman` to install Python, its `venv` module and `zenity`. It may ask for your password. |
| Packages | Creates a private environment (`.venv-win` on Windows, `.venv` on Linux) and installs the pinned packages in `requirements.txt`. It reinstalls only when that file changes. |
| File dialog | **Browse** buttons use `zenity` on Linux and Tk on Windows (Tk ships with the Python the launcher installs). If neither is available, paste file paths instead. |
| Broken environment | A `.venv` or `.venv-win` that was copied from another PC, or that lacks Tk on Windows, is detected and rebuilt automatically. |

Python packages (see `requirements.txt` for exact versions): fastapi, pydantic, uvicorn, rio-tiler, rasterio, pyproj, numpy, shapely, pyshp, pmtiles and morecantile. rasterio 1.5.2 has no Python 3.11 wheel, so Python 3.12 or newer is required.

### Move to a new PC

1. Copy the project folder or clone the repository. Leave out `.venv` and `.venv-win`; a copied one that does not work is rebuilt.
2. Copy the survey files separately. `data/`, saved surveys in `state/` and `exports/` are not in Git. Farmer tables hold personal data, so move them privately. Rasters in this survey are 14 GB and 32 GB.
3. Run `run.bat` or `./run.sh`, choose **New survey** and select the files. If you copied `state/surveys/`, open the survey with **Edit files** and correct any paths from the old PC.

If the repository is private, sign in to GitHub before downloading the ZIP or cloning. Extract a ZIP first; do not run `run.bat` from inside the ZIP window.

### Address and port

The viewer is served only on this PC at `http://127.0.0.1:8766/`. The launcher opens it automatically unless you pass `--no-browser`. Set `PORT` to use another port, for example `PORT=8769 ./run.sh`, or `set PORT=8769` and then `run.bat` in a Windows Command Prompt. Two viewers running from the same folder share the `state/vari/` cache and `exports/`.

## Data safety

- **Survey inputs are read-only.** The viewer reads files in place. It never edits, regenerates, renames or repairs them and never creates sidecar files beside them.
- **Nothing loads automatically.** The viewer does not scan `data/` or look for sidecars beside a shapefile. Every file is chosen in the survey form.
- **Autosaved surveys.** Every survey that opens successfully is saved under `state/surveys/` with exactly the file choices you made. **Remove** on the start screen forgets that entry only; it never deletes survey files.
- **Git ignores** `data/`, `state/`, `exports/`, `.venv*/`, `__pycache__/` and `*.pyc`, so farmer records and imagery do not reach the repository.
- **Local only.** The server listens on the loopback address and rejects browser POSTs from other origins.
- **Keep personal values out of commits, screenshots and logs.** Farmer tables hold phone numbers, bank and national ID numbers, age, gender and GPS positions.

## Open a survey

On launch the viewer shows a start screen with your saved surveys and **New survey**. Nothing opens until you choose.

| Button | Result |
| --- | --- |
| **Open** | Loads a saved survey with the files it was saved with. |
| **Edit files** | Opens the survey form prefilled, for example after replacing a file or adding a sidecar. Opening it updates the same saved entry. |
| **Remove** | Forgets the saved entry (after a confirmation). Survey files are untouched. |
| **New survey** | Opens a blank form. |

On the very first launch, with no saved surveys, the form opens straight away and cannot be dismissed with Escape. After that, **Open** in the header returns to the start screen. Refreshing the page keeps the open survey. Restarting the server starts with none open.

### The survey form

Expand **Which files do I need?** in the form for a summary. Each file has its own row with a **Browse** button (desktop file dialog) and a path box. Paste an absolute path or a path relative to `data/`. Leave unused rows blank, then click **Open survey**. After you pick a shapefile, a preview shows its record count, geometry type, warnings and a sample of field values.

If a saved survey's files have moved or changed, its form opens with the reason. A failed import saves nothing and leaves the last successfully opened survey available. Open the survey again from the start screen after changing any selected file.

### The Banurabad survey

The saved survey named **Banurabad** uses these files (all in `data/`):

| Input | File | Attributes and sidecars | Purpose |
| --- | --- | --- | --- |
| Orthophoto | `Ortho_Banurabad.tif` | none | Aerial image. Tick **Hide white image margins**: the image has white fill without NoData, and this masks the connected white border in the photo and the heatmap. |
| Farmer boundaries | `Farmer's_Land.shp` | `.dbf`, `.prj`, `.cpg` with the same name (fields `id` and `area_m2`) | 122 clickable plot polygons. |
| Farmer information | `trial-shp.shp` | `trial-shp.dbf`, `trial-shp.prj`, `trial-shp.cpg` | 772 farmer point records linked to plots by location. The points stay off the map. |
| VARI GeoTIFF | `VARI.tif` | none | Heatmap and whole-plot statistics. |

`Farmer's_Land.shp` was replaced on 20 December 2026. The new file has 122 polygons and its own DBF, PRJ and CPG, so the older "100 plots, no sidecars" description no longer applies.

### File requirements

- **Orthophoto**: a georeferenced 8-bit GeoTIFF (`.tif` or `.tiff`) with at least three bands; bands 1 to 3 are used as RGB. Tiling and overviews help with large files.
- **Geometry (.shp)**: polygons for boundaries or points for records. The viewer reads shapefile records sequentially and works without an `.shx` index. Select each SHP only once.
- **Attributes (.dbf)**: optional. Leave it blank for geometry only. The table must have the **same record count and order** as its SHP. Equal counts cannot prove equal order, so use a table that came from the same export. A count mismatch or a decoding failure blocks opening.
- **Projection (.prj)** and **Text encoding (.cpg)**: optional and may have any name. A CPG requires a DBF. Without them the viewer assumes WGS 84 longitude/latitude and UTF-8. **Fields & coordinates** lets you override the coordinate system or encoding.
- **Farmer information**: if the plot DBF already carries all farmer details, leave this empty.
- **Shared plot ID** (under **Fields & coordinates**): when two sources both have a plot ID column, the viewer links plots by matching non-empty IDs, comparing text exactly (case, punctuation and leading zeros count). Otherwise it links by location.
- **VARI analysis → VARI GeoTIFF**: one georeferenced numeric band that already contains VARI, with embedded coordinates and valid NoData. A rendered colour map is unsuitable. Internal overviews make large files load faster.
- **VARI analysis → Calculate from orthophoto**: derives VARI from RGB as (green − red) / (green + red − blue). Zero denominators are excluded. No intermediate TIFF is needed.
- **VARI analysis → Point or polygon data**: uses measurements already in a shapefile table. Choose up to two distinct columns under **VARI 1** and **VARI 2**; field names beginning with `vari` are suggested.

Choose only one VARI source: raster, RGB calculation or point/polygon data.

### When a file is missing

Every file is optional, but the form refuses an empty survey ("Choose at least one survey file"). What you get without each file:

| Missing | What happens |
| --- | --- |
| VARI analysis | Works. The orthophoto and plots show and a plot click shows the plot and farmer card. There is no VARI popup, crop stage, value guide, **Plot average** or **Pixel heatmap**. |
| Orthophoto | Works. The plots and VARI show on a blank background. **Hide white image margins** is unavailable, so statistics are not clipped to the photo. **Calculate from orthophoto** needs the orthophoto. |
| Farmer boundaries | VARI shows only as a heatmap ("Add farmer boundaries for plot statistics"). There are no plot clicks, plot averages or crop stages. |
| Farmer information | Works. Plots show only their own attributes. |
| Farmer information given without Farmer boundaries | Refused: "Add farmer boundaries to see farmer information". Farmer records appear only through plots. |

Exporting needs at least one drawable layer.

## Inspect a plot

1. **Layers** (bottom left) toggles the imagery, farmer boundaries and the VARI layer. Expand a row for opacity, **Fit layer**, record selection and the legend.
2. Click inside a plot, or pick it from the layer's record list. The card heading is the plot ID when mapped, otherwise the shapefile record number, for example **Plot #53**. It shows the mapped area in hectares, the plot's attributes and the linked farmer records.
3. The separate **VARI analysis** popup shows the plot's **Mean VARI**, its provisional crop stage and the recommended activities for that stage (see below). Close it independently and use **Show VARI** to reopen it.
4. **Zoom to feature** zooms in on the plot. Clicking empty map space, closing the card or pressing Escape clears the selection.

### Overlapping plots and several farmers

- If several visible features overlap at the click, a chooser lists them.
- **2 matches** under farmer information means two candidate records fall in that plot. Choose one. A spatial match alone cannot prove ownership.
- A point on a shared edge can match both plots. Two polygons link only if they share interior area.
- For Banurabad (current files): 134 plot-to-farmer links, 133 distinct farmers. 102 plots have at least one candidate farmer (77 with one, 21 with two, two with three, one with four, one with five), 20 have none, and one farmer point lies in two plots. These are candidate relationships. Only a confirmed shared plot ID or reference records can validate ownership.

### Crop stage and advice

The popup picks the message from the plot's mean VARI:

| Mean VARI | Crop stage (provisional) | Advice in short |
| --- | --- | --- |
| above +0.050 | Reproductive, Tillering / Flowering (above +0.150) or Vegetative / Tillering (above +0.300) | Not ripening yet. Continue crop monitoring. |
| +0.050 to above −0.010 | Early / ongoing ripening | Keep monitoring, inspect panicles and grain, plan equipment and labour. Do not cut based on VARI alone. |
| −0.010 to above −0.030 | Active ripening | Inspect grain maturity, gradually reduce irrigation, prepare drainage and harvest arrangements. |
| −0.030 to above −0.050 | Late ripening | Check for 80–85% straw-coloured grains and measure moisture. Harvest at around 20–25% if grains are firm. |
| −0.050 and below | Advanced maturity / potential harvest stage | Assess harvest readiness immediately. If mature, harvest without delay and arrange threshing, cleaning and drying. |

The supplied harvest advice covers −0.005 to −0.080 only. Means from −0.005 to +0.050 use the early ripening advice (18 Banurabad plots) and means below −0.080 use the last stage (22 plots). Eight plots are above +0.050 and get no harvest advice.

Below the advice, **What VARI values mean** lists six VARI ranges with their greenness and possible rice condition, and highlights the row for the clicked plot. The supplied ranges leave −0.01 to 0.00 unassigned; the viewer highlights the 0.00 to +0.05 row there. Means below −0.10 highlight the last row.

The same rules apply to a VARI GeoTIFF and to **Calculate from orthophoto**, in every survey and export. Both tables are for rice and do not suit another crop. Point or polygon observations have no plot mean and show their readings without a stage. The ranges and English wording are in `STAGES` and `GUIDE` in `app/web/viewer.js`.

### Other details

- With an orthophoto loaded, VARI observation points outside the image, on invalid pixels or in masked white margins are dropped before linking and export. Points on the photo with missing readings show **Unavailable**.
- **Only inside farmer plots** (under **Layers → VARI analysis**) clips the VARI display to plot boundaries. It starts off. For observation points it applies to the map, legend, records and popups; export still includes all eligible points.
- Desktop coordinates appear only over visible orthophoto pixels. On small screens Layers starts collapsed and details open in a bottom sheet.
- The moon/sun button at top right switches between light and dark themes. Light is the default. The browser remembers the choice (key `vari-viewer-theme`, with a one-time fallback to the older `g-delta-theme`).

## VARI analysis

VARI = (green − red) / (green + red − blue). Higher means greener, healthier-looking canopy. It is an index of colour, not a nutrient measurement.

### Display modes

Under **Layers → VARI analysis → Display mode**:

- **Plot average** is the default whenever farmer polygons are loaded. Each plot is coloured by its mean VARI.
- **Pixel heatmap** shows the raster at full detail. Without polygons the heatmap is the only mode.

You can change opacity, show or hide the legend, tick **Only inside farmer plots**, and set the colour range under **Colour range**.

### Colour range

The default range is **−0.2 to 0.6**, with five colours from red through orange and yellow to green. This is a fixed display setting in `app/analysis.py` (`DEFAULT_RANGE`) with no documented source. Values outside the range keep their real values in the statistics. The default range makes plots with similar values look alike. For the current survey all 122 plot means lie between −0.124 and 0.085 (median −0.042), so a narrower range shows more contrast. Fitting the range to the survey data automatically is not implemented.

### Plot statistics

With farmer polygons loaded, the viewer calculates every plot in the background and caches the results in `state/vari/`. The first calculation of the Banurabad raster takes a while; later opens are instant. The popup shows only the mean. Median, minimum, maximum, population standard deviation, valid pixel count and coverage are still calculated and kept in the cache and in exports. Until a plot is done the popup says "Calculating plot statistics…".

- Statistics use native raster resolution, even when the map uses overviews.
- They exclude NoData, non-finite values and pixels outside the orthophoto's valid footprint. With **Hide white image margins** on, masked margins are excluded too.
- Plots partly outside the raster have a stored `coverage` below 1 (three Banurabad plots).
- The cache is keyed by the input file signatures and settings. Changing a file or option starts a new calculation.

## Export and share

1. On the map, set the layer visibility, opacity and active metric you want recipients to start with.
2. Click **Export**, enter a viewer name, choose an **Export preset** and include at least one map layer. Include **Farmer information** if recipients need linked details.
3. Review **Included attributes** for each source. In the standard presets every field starts selected. Remove private fields (phone, bank, national ID, age, gender, GPS) before sharing. Everything included is readable in `config.json`, including records hidden on the map.
4. For raster presets the heatmap clipping and colour range current on screen are baked into the export. Choose **Standard**, **High** or **Full** for imagery (maximum zoom 20, 21 or 22, capped by the source). The sizes shown are estimates. **Cancel export** stops a running job.
5. The result is a new folder under `exports/`. Serve the whole folder over HTTP. PMTiles presets (`ortho.pmtiles`, `vari.pmtiles`) need a host that supports byte-range requests (HTTP 206). Vector-only packages have no archive. **Open** and **Export** are local tools and do not appear in an exported viewer.

Before a plot-average export, wait until plot statistics finish. If they are not complete the export stops with a message.

## Publish on Vercel

The **Vercel** export preset writes static WebP tile folders (`ortho/`, `vari/`) up to zoom 18 and keeps the whole folder under 100 MB. No Python server and no source TIFF are needed on the host.

### What the public site may contain

The live site carries only what appears in a plot popup:

- Farmer name, village, union, WMG name, polder name, total land, area and ownership.
- Only farmers linked to an included plot. Unlinked records are removed from the file.
- **No GPS points, bounds or location** for any farmer.
- **Never publish** mobile numbers, national ID numbers, bank details, age, gender, education or GPS fields.

The preset starts with all farmer fields unchecked. **You must tick the eight fields above yourself** in the export dialog. The dialog warns about this. The program removes farmer location and unlinked records automatically but does not know which fields are sensitive, so always review **Included attributes** before exporting. Also review the exported `config.json`.

### Deploying

The live Banurabad site is **https://banurabad-gdelta-vari.vercel.app** (Vercel project `banurabad-gdelta-vari`). The current published export is `exports/banurabad-vercel-41b933ab` (about 20 MB, 133 linked farmers).

1. Export with the **Vercel** preset and note the new folder name under `exports/`.
2. **Copy that folder to a plain location outside the git repository**, with a `.vercel/project.json` inside it that links the project. Do not deploy from inside the repository: Vercel reads the latest git commit's author email and refuses the deploy (`TEAM_ACCESS_REQUIRED`) when that address is not a team member.
3. From the copy run `npx vercel@latest deploy --prod` (Node.js required; sign in with `npx vercel login` once).
4. Open the live site and check a plot popup: farmer fields appear, no sensitive fields, no GPS.

The Vercel project is **not** connected to GitHub (it was disconnected on 21 December 2026), so pushing code does not redeploy the site. Do not run `vercel link` from inside the repository: it reconnects the git repository automatically. A deploy folder holds no secrets, but delete any `.env.local` file that `vercel` creates.

## Folders and files

| Path | Contents | In Git |
| --- | --- | --- |
| `run.bat`, `run.sh`, `requirements.txt` | Launchers and pinned packages | yes |
| `app/` | Python server and web interface | yes |
| `tests/` | Unit tests | yes |
| `README.md`, `handoff.md`, `plan.md` | Documentation | yes |
| `data/` | Survey inputs (read-only) | no |
| `state/surveys/` | One JSON file per saved survey: id, last-opened time and file choices | no |
| `state/vari/` | VARI statistics caches | no |
| `exports/` | Generated static viewers | no |
| `.venv/`, `.venv-win/` | Private Python environments | no |

## Troubleshooting

| Problem | Fix |
| --- | --- |
| Port already in use | Another viewer is running. Stop it, or start this one with a different `PORT`. |
| A **Browse** button does nothing | On Linux install `zenity` (`run.sh` does this when it can). On Windows the launcher installs Python with Tk. Otherwise paste the file path into the box. |
| Open fails with a record count error | The DBF does not match the SHP. Select the DBF exported with that SHP, or leave it blank. |
| White background around the orthophoto | The image has white fill and no NoData. Tick **Hide white image margins**, then open the survey again. It is a heuristic; check pale roofs and roads. |
| Plot popup says "Calculating plot statistics…" | The background calculation is still running. Wait; results are cached. |
| "Survey files changed. Reopen the survey." | A selected file's size or modification time changed. Open the survey again from the start screen. |
| Map is blank or very slow | The browser needs WebGL. Check the browser's graphics acceleration setting. |
| The Windows launcher stops with an error | Copy the text from its window. Windows `run.bat` has been exercised only partly (see the handoff). |
| Farmer details missing on the Vercel site | Include **Farmer information** in the export and tick the farmer fields; export and redeploy. |

## Tests

Run the suite from the project root after the first launch. It uses temporary generated data, never the survey files.

```sh
.venv/bin/python -m unittest discover -s tests -v          # Linux
.venv-win\Scripts\python -m unittest discover -s tests -v  # Windows
```

24 tests pass as of 21 December 2026.
