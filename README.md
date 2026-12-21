# VARI Viewer

Open a drone orthophoto, click a farmer’s plot and inspect linked farmer information and optional VARI readings. Export a self-contained, interactive copy for a static web host.

**Survey inputs are read-only.** The viewer reads files in place. Nothing is loaded or matched from the folder automatically: every file is chosen in the survey form. Each survey you open is autosaved, with exactly those file choices, under `state/surveys/`. The viewer keeps VARI statistics caches under `state/vari/`, theme preference in browser storage and new export packages under `exports/`. These folders and `data/` are ignored by Git.

## Start the viewer

| System | Start it with |
| --- | --- |
| Windows 10 or 11 (64-bit) | Double-click `run.bat` |
| Linux | Run `./run.sh` in a terminal |

The first run installs what is missing and needs internet access. Later runs start straight away.

- **Python 3.12, 3.13 or 3.14 (64-bit)** is the only program needed besides a current browser with WebGL. On Windows, `run.bat` downloads Python 3.12 from python.org, checks its signature and installs it for the current user without administrator rights. On Linux, `run.sh` uses `apt`, `dnf` or `pacman` and may ask for your password.
- **Python packages** are listed in `requirements.txt` and installed into a private folder, `.venv-win` on Windows or `.venv` on Linux.

### Move to a new PC

1. Copy the project folder or clone the repository. Leave out `.venv` and `.venv-win`. A copied one that does not work is rebuilt.
2. Copy the survey files separately. `data/`, saved surveys in `state/` and `exports/` are not in Git. Farmer tables hold personal data, so move them privately.
3. Start the viewer, choose **New survey** and select the files. If you copied `state/`, use **Edit files** to correct any paths from the old PC.

Open [the local viewer](http://127.0.0.1:8766/). The launcher opens it automatically unless you pass `--no-browser`. Set `PORT` to change the port, for example `PORT=8769 ./run.sh`, or `set PORT=8769` and then `run.bat` in a Windows Command Prompt. Keep the terminal running during the session. Press Ctrl+C to stop the server.

## Open a survey

On launch the viewer shows a start screen with your saved surveys and **New survey**. **Open** loads a saved survey with the files it was saved with. **Edit files** opens its form prefilled, for example after replacing a file or adding a sidecar; opening it updates the same saved entry. **Remove** forgets the saved entry only and never deletes survey files. Refreshing the page keeps the open survey. **Open** in the header returns to the start screen.

In the survey form, expand **Which files do I need?** for a summary of required and optional inputs. Each file has its own row: click **Browse** for the desktop file dialog, or paste an absolute path (or a path relative to `data/`). Leave unused rows blank. Click **Open survey** to load and save it. If a saved survey's files have moved or changed, its form opens with the reason. The following selections match the Banurabad files available on 20 December 2026.

| Input | File to select | Attributes (.dbf) | Purpose |
| --- | --- | --- | --- |
| Orthophoto | `Ortho_Banurabad.tif` | — | Aerial image. Check **Hide white image margins** for Banurabad: it masks connected white borders in the photo and the VARI heatmap. |
| Farmer boundaries | `Farmer's_Land.shp` | blank | Clickable plot outlines. This survey has no land DBF or PRJ, so coordinates fall back to WGS 84. |
| Farmer information | `trial-shp.shp` | `trial-shp.dbf`, plus `trial-shp.prj` and `trial-shp.cpg` | Linked farmer records in the plot popup. These points stay off the map. |
| VARI GeoTIFF | `VARI.tif` | — | Heatmap and whole-plot statistics for the 100 farmer polygons. |
| VARI observations (alternative) | `VARI_Value.shp` | `VARI_Value.dbf` | Choose `SAMPLE_1` under **VARI 1** for Banurabad. Readings open in a separate popup. |

Choose each sidecar explicitly; the viewer never looks for files beside the SHP. If the plot DBF already contains all farmer details, leave **Farmer information** empty. Select each SHP only once.

### File requirements

- **Orthophoto** accepts a georeferenced 8-bit RGB GeoTIFF (`.tif` or `.tiff`). Tiling and overviews help with large files.
- **Geometry (.shp)** supplies polygons or points. Use polygons for boundaries. The viewer reads SHP records sequentially and can work without an SHX index.
- **Attributes (.dbf)** is optional. Leave it blank for geometry only. The table must have the same record count **and order** as its SHP. Equal counts alone cannot verify order. A count mismatch or decoding failure blocks opening.
- **Projection (.prj)** and **Text encoding (.cpg)** are optional and can have any name. A CPG requires a DBF. Without them the viewer assumes WGS 84 longitude/latitude and UTF-8. Use **Fields & coordinates** to override the CRS or encoding.
- **VARI analysis → Point or polygon data** uses existing measurements. Select up to two distinct columns under **VARI 1** and **VARI 2**. The viewer suggests field names beginning with `vari`.
- **VARI analysis → VARI GeoTIFF** accepts one georeferenced numeric band containing VARI. Browse to the TIFF or paste its path. Use a file with an embedded CRS, transform and valid NoData metadata. A rendered colour map is unsuitable. Internal overviews help large files load quickly.
- **Calculate from orthophoto** uses RGB bands 1–3 and computes (green − red) / (green + red − blue). Zero denominators are excluded. No intermediate TIFF is required.

### Raster analysis

**Plot average** is the default display when farmer polygons are loaded. Switch to **Pixel heatmap** under **Layers → VARI analysis → Display mode**. Change opacity, show or hide the legend, or adjust the colour range. Its default −0.2 to 0.6 scale is for display only. Values outside the range retain their original values in statistics. **Only inside farmer plots** clips the heatmap. Without polygons the heatmap is available on its own.

With farmer polygons loaded, the viewer calculates each plot separately in the background. Click a plot for mean, median, minimum, maximum, population standard deviation and valid pixel count. The viewer excludes NoData, nonfinite values and pixels outside a loaded orthophoto's valid footprint. Optional masking removes white image margins. Statistics use native resolution even when the map uses overviews. Results are cached in `state/vari/`.

Choose **Open survey** to load. Open the survey again from the start screen after changing any selected file. A failed import leaves the last successfully opened survey available.

## Inspect a plot

1. Use **Layers** at bottom left to toggle imagery, farmer boundaries or a loaded VARI layer. Expand a row for opacity, **Fit layer**, record selection on vectors and the active VARI legend where available.
2. Click inside a plot or choose it from the layer’s records. The heading uses the plot ID when mapped, otherwise the SHP record number, such as **Plot #1**. The card shows mapped area in hectares, plot attributes and linked farmer records. The separate **VARI analysis** popup shows readings. Close it independently and use **Show VARI** to reopen it. For plots it ends with a short **Rice near harvest** note, which is fixed text in `harvestAdvice()` in `app/web/viewer.js` and appears for every survey and export.
3. If several visible features overlap, choose the intended feature. **2 matches** under farmer information means two candidate records link to that plot. Choose one to inspect it. A spatial match alone cannot establish ownership.
4. Use **Zoom to feature** for a closer look. Click empty map space, close the card or press Escape to clear the selection.

**Shared plot ID** under **Fields & coordinates** links two sources by matching nonempty IDs when configured on both. Otherwise the viewer matches by location. A point on a shared edge can match both plots. Two polygons must overlap in area. A hidden VARI layer can still supply linked readings. Omit the source in **Open** to remove its readings.

With an orthophoto loaded, the viewer excludes VARI points outside the image, on invalid pixels or in masked white margins before linking and export. On-photo points with missing readings display **Unavailable**.

Under **Layers → VARI analysis**, check **Only inside farmer plots** to show points inside or on the boundary of a farmer plot. The filter starts off and applies to the map, legend, records and popups. Export still includes all eligible points.

Desktop coordinates appear only over visible orthophoto pixels. On small screens, Layers starts collapsed and details open at the bottom. The top-right moon/sun button switches between light and dark themes. The browser remembers the choice when storage is available.

## Export and share

1. Set the starting layer visibility, opacity and active metric on the map. Click **Export**, choose a name and include at least one map layer. Include **Farmer information** for linked details.
2. Review **Included attributes** for each source. All fields start selected in the standard presets. Remove private fields such as phone, bank and identity numbers before sharing. Included records, geometries and links are available in `config.json` even when hidden on the map. Unchecking an attribute removes that column from the package.
3. Choose **Standard**, **High** or **Full** when including imagery. The maximum zoom levels are 20, 21 and 22 respectively, capped by the source. The displayed sizes are estimates. Start the export and use **Cancel export** to stop a running job.
4. Serve the entire new folder under `exports/` over HTTP. Standard, High and Full imagery packages use `ortho.pmtiles` and/or `vari.pmtiles` and require byte-range requests returning HTTP 206. Vector-only packages omit the archive. Static viewers include the interface and theme switch. **Open** and **Export** are local tools.

### Vercel

Choose **Export → Export preset → Vercel**. The preset writes static WebP tiles up to zoom 18, limits the folder to 100 MB and omits farmer point records and extra attributes by default. If you include **Farmer information**, only records linked to an included plot are exported, with the checked fields and without their GPS points. Never publish mobile, NID or bank fields. Review the included fields and locations before publishing. Wait for plot statistics to finish. Include farmer boundaries to retain the summaries and plot-average view. All raster exports bake in the current heatmap clipping and colour range. Deploy only the generated folder under `exports/` as a static site. No Python server or source TIFF is needed on the host.

## Verification and project notes

Run the test suite from the project root after the first launch.

```sh
.venv/bin/python -m unittest discover -s tests -v
```

See the [implementation and acceptance plan](plan.md) for behavior and pending checks, and the [developer handoff](handoff.md) for architecture, survey counts and measurements.
