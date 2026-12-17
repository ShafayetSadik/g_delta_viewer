# G Delta Viewer

A light 2D viewer for drone surveys. Open an orthophoto with farmer plots, trial points and VARI readings. Click any record to inspect it, and export a self-contained copy that runs on any static host.

## Run

Put the survey files in `data/`, or enter absolute paths in **Open**. Source files are only read, never changed.

| System | Command |
| --- | --- |
| Linux or macOS | `app/run.sh` |
| Windows | double-click `app\run.bat` |

The first run creates a virtual environment and installs `app/requirements.txt`. The viewer then opens at http://127.0.0.1:8766. Add `--no-browser` to skip opening a browser, and set `PORT` to choose another port. Python 3.12 is recommended.

## Data

- **Orthophoto** — georeferenced 8-bit RGB GeoTIFF. Large BigTIFFs are read in windows, so internal tiling and overviews keep it fast.
- **Shapefiles** — polygon or point `.shp`. Optional `.dbf`, `.prj` and `.cpg` sidecars must share the file name. Without a `.prj` the coordinates are read as WGS 84.
- **Links** — plots, trials and VARI records are linked by a shared ID field when one is chosen in **Fields & coordinates**, otherwise by location. Every candidate is kept and ambiguous matches are shown, never resolved silently.

## Export

**Export** writes a new folder under `exports/` containing the viewer, `config.json` and an `ortho.pmtiles` archive. Serve it from any HTTP host that supports byte ranges (status 206). Opening it straight from disk will not work. Unticked attributes are left out of the package entirely.

## Tests

```
.venv/bin/python -m unittest discover -s tests -v
```

`plan.md` holds the design and acceptance criteria. `handoff.md` records the current state, measurements and open items.
