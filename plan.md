# VARI Viewer implementation and acceptance plan

Updated 21 December 2026. The 2D viewer, saved surveys, linked records, raster VARI analysis, static export, Vercel publication and the one-click launchers are implemented. Real-data acceptance remains open for farmer identity, VARI interpretation and Windows. See the [README](README.md) for operating instructions and the [handoff](handoff.md) for the code map, API, measured results, deployment notes and test coverage.

## 1. Product scope

The primary action is clicking a plot on the orthophoto to inspect farmer information. VARI analysis supplies a map overlay (plot average or pixel heatmap), a separate popup with each plot's mean and crop-stage advice. A static export carries the selected data and viewer to an HTTP host, including a Vercel preset with strict privacy rules.

**All survey inputs are read-only.** Preserve original imagery, geometry, attributes, projections, encodings and index files. Never create sidecars beside them. Use temporary storage for median calculations, `state/` for saved surveys and cached statistics, and `exports/` for packages. Exercise destructive scenarios only on generated temporary fixtures. Geometry editing, source repair and 3D visualization are outside scope.

**Nothing loads automatically.** The user chooses every file in the survey form. A new project must therefore state which files are needed, and the form does this.

**Non-goals:** editing plots, correcting farmer data, agronomic recommendations beyond the crop-stage guide, multi-user accounts, and any server-side storage in the static export.

## 2. Reference survey (Banurabad)

### Inventory

| File in `data/` | Observed properties | Design consequence |
| --- | --- | --- |
| `VARI.tif` | 31,897,087,830 bytes, 91,375 × 87,264 pixels, one Float32 band, EPSG:32645, NoData −3.4028235e38, no overviews | Read windows directly and downsample display tiles before reprojection. Statistics run at native resolution. |
| `Ortho_Banurabad.tif` | 14,190,756,745 bytes, same grid, RGB uint8, LZW BigTIFF, 256 × 256 blocks, overviews | Read windows on demand. A full uncompressed RGB read alone would take about 23.9 GB. |
| `Farmer's_Land.shp` + `.dbf`, `.prj`, `.cpg` | 122 closed single-ring polygons, all valid, six pairs with overlapping interiors, about 23.55 ha mapped. Fields `id` and `area_m2`. WGS 84 geographic PRJ, UTF-8. Replaced on 20 December 2026. | Clickable boundaries. Resolve overlapping hits explicitly. Support the apostrophe in the filename. |
| `trial-shp.shp` + `.dbf`, `.prj`, `.cpg` | 772 point records at 723 distinct locations. 34 locations have two records, three have three and three have four. 19 DBF fields, many sensitive. WGS 84, UTF-8. | Linked farmer records in the popup. Preserve coincident records. Never publish sensitive fields. |

The orthophoto's CRS is compound: WGS 84 / UTM zone 45N (EPSG:32645) horizontally with EGM2008 heights. Ground resolution is about 2.88 cm per pixel. The enclosing geographic rectangle is approximately 89.459863–89.485868° E and 22.660103–22.683186° N. Use the horizontal CRS.

The orthophoto reports all pixels valid and no NoData value, but all four corners are white and a 512 × 512 overview sample was about 55.8% pure white. White buildings and paths may be real content, so masking is a heuristic. The VARI raster has proper NoData.

An earlier `VARI_Value.shp` (point observations with `SAMPLE_1`) is no longer in `data/` but remains a supported input.

### Spatial baseline

These counts assume both shapefiles use longitude then latitude in WGS 84, which their PRJ files declare. Recalculate after a data replacement or CRS correction.

| Check | Result |
| --- | --- |
| Farmer plots inside the image footprint | 122 of 122 |
| Farmer records inside the image footprint | 221 records at 199 locations |
| Farmer records outside the footprint | 551 |
| Plot-to-farmer links (all by location) | 134 |
| Distinct farmers linked to a plot | 133 |
| Farmer records covered by zero, one or two plots | 639, 132 and 1 |
| Plots with zero, one, two, three, four or five farmers | 20, 77, 21, 2, 1 and 1 |
| Plots with raster coverage below 100% | 3 |

None of these counts establish farmer identity or valid analysis. The point range extends from 10.27976° E to 90.8836° E. Retain remote points in the source records, fit the initial view to the image and report outside counts in the export dialog.

### VARI baseline

All 122 plots return statistics. Plot means range from −0.1237 to 0.0854 (median −0.0425). Plot #1 has 965,466 valid pixels and mean −0.10126. Of the user's rice-condition report range of −0.01 to −0.07, 70 plots fall inside it. The 213 point readings of the earlier observation layer matched raster pixels within 0.000001.

## 3. Survey workflow

### Start screen and saved surveys

| Action | Expected behaviour |
| --- | --- |
| Launch | The start screen lists saved surveys, newest first, with title, files and last-opened time, plus **New survey**. Nothing is open. First launch with none saved shows the form, which cannot be dismissed with Escape. |
| **Open** | Loads the saved survey from its file choices. The survey stays open across page refreshes. |
| **Edit files** | Opens the form prefilled (files, mask, key and value mappings). Opening updates the same saved entry. |
| **Remove** | After confirmation, forgets the entry only. No survey file is touched. |
| **New survey** | Blank form. Opening creates a new saved entry. |
| Failed open | Shows the reason. Saves nothing. Keeps the last open survey. |
| Moved or changed file | The saved survey's form opens with the reason. |
| Server restart | Starts with no survey open. |

### Survey form inputs

| Section | Input contract | Result |
| --- | --- | --- |
| Orthophoto | Georeferenced TIFF with at least three 8-bit bands, RGB in bands 1 to 3. **Hide white image margins** option. | Aerial base map |
| Farmer boundaries | Polygon SHP, optional DBF, PRJ, CPG | Clickable plots with geodesic area and any attributes |
| Farmer information | Point SHP with matching DBF, PRJ, CPG | Linked records under plot details. No map row or hit target. |
| VARI analysis | One of: VARI GeoTIFF, calculation from the orthophoto, or point or polygon SHP with measurement columns | Pixel heatmap, plot averages and statistics, or observation layer with legend |

Each vector section has separate **Geometry (.shp)**, **Attributes (.dbf)**, **Projection (.prj)** and **Text encoding (.cpg)** rows with **Browse** and a path field. The viewer never searches beside the SHP. Each SHP can fill one role. A help section, **Which files do I need?**, lists required and optional inputs.

### Import and validation

1. Resolve relative paths under `data/` and accept absolute paths. Selecting a vector shows a preview (count, geometry type, warnings, sample values). Ignore stale inspection responses.
2. Validate the SHP header, file length and record stream. Read sequentially even without SHX. Keep physical record numbers across null geometry and deleted table slots. Skip invalid geometries with diagnostics. Reject an unusable source.
3. Read attributes by physical row. A mismatched count or decoding failure blocks import. Equal counts cannot detect shuffled records.
4. Use the selected CPG for encoding and PRJ for projection. Manual overrides take precedence. Fall back to UTF-8 and WGS 84 XY. Transform to longitude/latitude, check limits and compute polygon areas geodesically.
5. Validate field names and distinct metric choices. Build a new revision and sign the inputs (size and modification time). Keep the current survey usable if the import fails.
6. Export checks the input signature at start and before publication. Reopen the survey after any source change.

### Farmer and VARI matching

- With a shared plot ID mapped on both sources, compare non-empty trimmed strings exactly. Preserve case, punctuation and leading zeros. Keep duplicates and mark spatial disagreement as **ID · location differs**. An unmatched configured key stays unmatched.
- Otherwise query the spatial index and test exact intersections. Points on boundaries can match several plots. Polygons must share interior area. Keep all candidate pairs and reverse lookups.
- Farmer and VARI links are computed separately. Choosing one farmer among several leaves the plot's VARI intact. A highlighted plot or candidate carries no ownership guarantee.
- For observation layers, map up to two distinct fields. Suggest names beginning with `vari`. Preserve zero and negative readings. Show missing values as **Unavailable**. Units, dates, missing-value codes and agronomic thresholds need confirmation from the data provider.

## 4. VARI analysis acceptance

| Behaviour | Expected result |
| --- | --- |
| Default display | **Plot average** when polygons are loaded, with every plot coloured. Without polygons, the pixel heatmap. |
| Display controls | Mode, opacity, legend toggle, **Only inside farmer plots** (off at start) and **Colour range**. The legend shows low and high values without running together. |
| Colour range | Default −0.2 to 0.6 (fixed display constant, no data-derived or documented source). Invalid or reversed ranges are refused. Statistics ignore the range. |
| Plot statistics | Background, one plot at a time, resumable from `state/vari/`. Mean, median, minimum, maximum, population standard deviation, valid pixel count and coverage. NoData, non-finite and off-footprint pixels excluded. White margins excluded when masking is on. |
| Plot popup | Heading **VARI analysis**, **Mean VARI**, provisional crop stage and advice, then the **What VARI values mean** table with the plot's row highlighted. No other statistics. Separately dismissible, reopened with **Show VARI**. A plot with no valid pixels says so. |
| Calculating | "Calculating plot statistics…" until the plot is done. |
| Crop stage | Chosen from the plot mean using `STAGES`: above +0.300, +0.150 and +0.050 the matching pre-ripening stage without harvest advice, above −0.010 early, above −0.030 active, above −0.050 late, otherwise advanced maturity. Means from −0.005 to +0.050 use early ripening and means below −0.080 use the last stage. Same for GeoTIFF and RGB-derived VARI and for exports. |

## 5. Interface acceptance

| Action | Expected behaviour |
| --- | --- |
| Open the Banurabad survey | Orthophoto, Farmer's land and VARI appear in **Layers** at bottom left. The camera fits the image. |
| Change theme | Top-right moon/sun button updates controls, dialogs, forms, legends and cards. Imagery and data colours keep their meaning. Light is the default. The saved choice returns after reload when storage works. |
| Hover over the map | Coordinates appear at top left only above visible image pixels. Hidden on pointer exit, transparent margins, missing imagery, zero opacity or hidden imagery. |
| Select a plot | Highlight the geometry. Heading such as **Plot #1**, mapped hectares, attributes, related farmer details and the separate VARI popup. |
| Select an overlap | A feature chooser for map hits and candidate pickers for linked records. Ambiguous results stay unresolved until chosen. |
| Change layer settings | Visibility, opacity and metric update. A hidden or fully transparent primary selection closes. |
| Navigate | Pan, zoom, Fit survey, Fit layer, record picker and Zoom to feature. Rotation and pitch disabled. Empty-space click, Escape and the close control dismiss the card. |
| Narrow screen | At 720 px or below Layers starts collapsed, controls move to the upper right, the cursor readout is hidden and details open in a bottom sheet. |

## 6. Imagery and distribution

The viewer reads 256 px Web Mercator tiles on demand with bilinear resampling, thread-local dataset handles and a 384-entry tile cache. The white-border mask identifies connected white regions at overview scale and tests bright pixels while rendering. Local and exported tiles share the same masking logic. VARI tiles are lossless WebP, cached per request parameters.

The local and static viewers share version 1 of the JSON manifest. The browser builds record indexes and relationships in memory. The design targets about 900 features.

### Export presets

| Preset | Maximum zoom | Ground pixel size at Banurabad | Output |
| --- | --- | --- | --- |
| Vercel | 18 | 55 cm | Static WebP tile folders, 100 MB cap, privacy filtering for farmers |
| Standard | 20 | 13.8 cm | PMTiles, about 5,698 tiles at the top zoom |
| High | 21 | 6.9 cm | PMTiles, about 22,344 tiles at the top zoom |
| Full | 22 | 3.4 cm | PMTiles, about 89,072 tiles at the top zoom |

Presets stop at the source maximum zoom. The runtime estimate samples tiles and includes viewer assets and manifest overhead.

### Export rules

- Include at least one drawable layer. Raster exports carry the current heatmap clipping, colour range and display mode.
- Plot-average exports need finished statistics, otherwise export stops.
- Every included feature and retained attribute is readable by the recipient, including hidden records. Removing attribute columns still leaves geometry, record numbers and relationships. Use synthetic private values to test redaction.
- Vercel: farmer records keep no geometry, no bounds, no outside count, and only farmers linked to an included plot through a `land`-to-`trial` link remain. Links are filtered together. Plot attributes are optional. The dialog unchecks farmer fields until the user ticks them.

### Public data policy (decided 21 December 2026)

Published fields: farmer name, village, union, WMG name, polder name, total land, area, ownership. Never published: mobile numbers, national ID, bank details, age, gender, education, GPS fields and farmer locations. Unlinked farmers are never published.

### Export lifecycle

1. Validate the revision, preset and input signature. Reject a competing job while one runs. Filter the manifest to included layers, attributes and links.
2. Lock a unique staging folder. For imagery, check free space for twice the estimate at the destination and one estimate in temporary storage. Write tiles in tile ID order (PMTiles) or static folders (Vercel). Skip imagery for vector-only exports.
3. Copy the web assets and write `config.json`. Parse it, recheck the survey and publish by renaming the staged folder. Clean up failed or cancelled jobs. Leave locked jobs alone during restart recovery.
4. Serve the folder over HTTP. PMTiles need byte-range support (HTTP 206). The static viewer works without the Python API. A source or data change needs a fresh export.

### Vercel deployment

The live site `banurabad-gdelta-vari` is deployed by the Vercel CLI from a plain folder copy outside the repository (a deploy from inside the repo is blocked by the commit author's address). The project is not connected to GitHub. After any redeploy, check one plot popup for the allowed fields only and no GPS, and confirm `/.env.local` and `/.vercel/project.json` return 404.

## 7. Distribution and setup

| Requirement | Acceptance |
| --- | --- |
| One-click start on Linux | `./run.sh` installs Python (apt, dnf or pacman) and zenity when missing, builds `.venv`, installs `requirements.txt` and starts the server. A second run skips setup. **Passed** in a clean `ubuntu:24.04` container on 21 December 2026. |
| One-click start on Windows | `run.bat` finds or installs Python 3.12 for the current user after checking its signature, creates `.venv-win`, installs the packages, starts the server and pauses on errors. **Partly verified** under Wine (Python install, environment and packages). The download step and server start are **not verified on real Windows**. |
| Broken or copied environment | Detected and rebuilt automatically. |
| Package pinning | All needed packages pinned in `requirements.txt` at the project root, including `pydantic`. |
| Line endings | `.gitattributes` keeps `*.bat` CRLF and `*.sh` LF. |
| Git | `main` holds the launchers and requirements. Data, state, exports and environments stay ignored. |

## 8. Verification and remaining work

### Operational targets

Treat these as initial targets to measure on the intended machine. Record hardware, browser, cache state and network conditions.

| Scenario | Target and measurement |
| --- | --- |
| Open a saved survey | First useful imagery and selectable overlays within 3 seconds on a warm local run. Measure cold start separately from dependency installation. |
| Select among the supplied records | Highlight within 100 ms and populate cached details within 200 ms at p95 over 100 selections. |
| Navigate repeatedly | Pan and zoom stay responsive while tiles arrive. After repeated project swaps and 200 selections, handlers, file descriptors and memory settle. |
| Export while viewing | Foreground tile requests still complete. Track peak memory, CPU, temporary disk and cancellation latency. |
| Plot statistics | Record the time to compute all plots for the real VARI raster, cold and from cache. |
| Larger surveys | Benchmark 10× and 100× synthetic record counts. If GeoJSON exceeds the browser budget, partition geometry into vector tiles and details into indexed chunks keeping the same IDs. |

The original software-rendered p95 highlight time was 153 ms against the 100 ms goal. Repeat with the current controls, linked attributes and coordinate sampling. The original measurements are in the handoff.

### Regression matrix

| Area | Checks to repeat before release |
| --- | --- |
| Supplied data | Confirm section 2 counts. Compare input hashes before and after loading, inspecting and exporting. |
| Saved surveys | Start screen with none, one and many entries. Open, Edit files, Remove, moved files, corrupt entry, refresh, server restart, survey switching, failed open. |
| Linked records | Shared edges, overlapping parcels, holes, multipart geometry, duplicate points, blank and conflicting IDs, `001` versus `1`, multiple candidates, missing values, zero and negative VARI. |
| Files | Old saved settings, each DBF mode, custom paths, apostrophes, Unicode, missing SHX, mismatched row count, deleted slots, wrong encoding, projected CRS, truncated geometry. |
| Raster analysis | Single-band and RGB modes, four-band rasters, NoData, partial coverage, plots outside the raster, masked margins, cache reuse and resume, range changes, plot-average versus heatmap. |
| Imagery | Tile edges, transparent margins, roof retention and zoom transitions against native windows. Coordinate visibility during pan, zoom and layer changes. |
| Interaction | Both themes, blocked storage, keyboard controls, overlapping hits, popup order, long and Bengali text, touch taps, desktop and mobile widths, landscape and 200% zoom. |
| Recovery | Corrupt settings, stale project requests, interrupted exports, active locks, concurrent starts, cancellation near publication, disk exhaustion and WebGL context loss. |
| Static parity | Export a small synthetic survey at each preset. Compare selections, linked fields, legends, theme controls and visibility. Inspect every file for excluded values. Test nested hosting with and without byte ranges. |
| Vercel privacy | Search the published `config.json` for values of every excluded field and for unlinked farmer names. Confirm no geometry on farmer records. Check the live popups. |
| Launchers | Run `run.sh` and `run.bat` from a clean machine, including a copied broken environment, no internet, and a changed `requirements.txt`. |

### Release status

- **Implemented and exercised:** local viewing, per-file inputs, saved surveys with a start screen, record links, raster VARI statistics and maps, theme switching, static and Vercel export with privacy filtering, basic recovery, Linux one-click setup, 24 passing tests and a published Vercel site.
- **Real-data validation pending:** confirm authoritative plot IDs, representative farmer matches, the VARI interpretation (including the colour range and the crop-stage guide) and known-good plot readings. The 122 plot means (−0.124 to 0.085) only partly overlap the user's reported range of −0.01 to −0.07.
- **Further hardening:** verify `run.bat` and the viewer on real Windows, GPU behaviour, larger datasets and full-resolution exports. Measure whether larger surveys need tiled vectors.

### Decisions awaiting the user

1. Fit the colour range to the survey's plot data, or keep −0.2 to 0.6.
2. Tick **Hide white image margins** by default when an orthophoto is chosen.
3. Provide the crop-stage advice in Bangla or make it editable per survey.
4. Rename the GitHub repository from `g_delta_viewer` to match the project name.
5. Correct the git author email, which blocks Vercel deploys from inside the repository.
6. Stop the old server on port 8766 and clear unused folders in `exports/`.
