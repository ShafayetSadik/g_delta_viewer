# VARI Viewer implementation and acceptance plan

Updated 20 December 2026. The 2D viewer, linked records and static export are implemented. Real-data acceptance remains open for farmer identity and VARI analysis. See [README](README.md) for operating instructions and [handoff](handoff.md) for the code map, API, measured results and test coverage.

## 1. Product scope

The primary action is clicking a plot on the orthophoto to inspect farmer information. Optional VARI analysis supplies a map overlay and a separate popup with linked readings below the plot card. A static export carries the selected data and viewer to an HTTP host.

**All survey inputs are read-only.** Preserve original imagery, geometry, attributes, projections, encodings and index files. Use temporary storage for median calculations, `state/` for cached summaries and `exports/` for packages. Exercise destructive scenarios only on generated temporary fixtures. Geometry editing, source repair and 3D visualization are outside scope.

## 2. Reference survey

### Inventory

| File in `data/` | Observed properties | Design consequence |
| --- | --- | --- |
| `VARI.tif` | 31,897,087,830 bytes, 91,375 × 87,264 pixels, one Float32 band | Read windows directly and downsample display tiles before reprojection. |
| `Ortho_Banurabad.tif` | 14,190,756,745 bytes, 91,375 × 87,264 pixels, RGB uint8, LZW BigTIFF, 256 × 256 blocks, nine overview levels | Read windows on demand. A full uncompressed RGB read alone would take about 23.9 GB. |
| `Farmer's_Land.shp` | 100 distinct, closed, single-ring polygon records. All passed the geometry validity check. Seven pairs have overlapping interiors. | Use as clickable boundaries. Resolve overlapping hits explicitly. Support the apostrophe in the filename. |
| `trial-shp.shp` | 772 point records at 723 distinct locations. 34 locations have two records, three have three, and three have four. | Use as linked farmer records in the popup. Preserve coincident records. |

The TIFF has a compound CRS with WGS 84 / UTM zone 45N (EPSG:32645) as its horizontal component and EGM2008 heights. Its ground resolution is about 2.88 cm/pixel. The enclosing geographic rectangle is approximately 89.459863–89.485868° E and 22.660103–22.683186° N. Use the horizontal CRS for this viewer.

The orthophoto reports all pixels valid and no nodata value. All four corners are white. A 512 × 512 overview sample was about 55.8% pure white. The sample measures pixel color only. White buildings and paths may be real image content.

The initial 17 December inspection covered the TIFF and two geometry files. By 20 December, `trial-shp.dbf`, `trial-shp.prj`, `trial-shp.cpg`, `trial-shp.shx`, `trial-shp.qmd` and a duplicate `trial-shp (1).shp` were present. The current farmer table has 19 fields. The viewer reads the DBF, PRJ and CPG. SHX and QMD are unnecessary for this reader. Plot geometry still lacks its own DBF and PRJ. The separate VARI_Value layer supplies the SAMPLE_1 field. Only observation points on visible source pixels enter the analysis layer and its exported records.

### Spatial baseline

These counts assume both shapefiles use longitude then latitude in WGS 84. They describe the supplied bytes and should be recalculated after a data replacement or CRS correction.

| Check | Result |
| --- | --- |
| Land polygons inside projected TIFF bounds | 100 of 100 |
| Farmer records inside projected TIFF bounds | 221 records at 199 locations |
| Farmer records outside those bounds | 551 |
| Farmer records covered by zero, one or two land polygons | 662, 109 and 1 respectively |
| Land polygons covering zero, one, two, three, four or five farmer records | 17, 61, 19, 1, 1 and 1 respectively |

Reproduce footprint counts by transforming each point to EPSG:32645 and comparing against the pixel rectangle. The enclosing lon/lat rectangle admits 222 points, one extra. Use polygon `covers` on the original common coordinates for the relationship baseline. The 110 covered points yield 111 candidate pairs across 83 parcels. None of these counts establish farmer identity or valid analysis.

The point range extends from 10.27976° E to 90.8836° E. Retain remote points in the source records. Fit the initial view to the image when loaded. The export dialog reports outside counts. The readout under the desktop cursor uses visible imagery pixels, so a point inside the footprint can still lie on a masked margin.

## 3. Current survey workflow

| Open survey section | Input contract | Result |
| --- | --- | --- |
| Orthophoto | Georeferenced TIFF with at least three 8-bit bands. Use RGB for the first three. | Aerial base map with optional white-margin masking |
| Farmer boundaries | Polygon SHP and optional DBF | Clickable plots with geodesic area and any supplied attributes |
| Farmer information | Point SHP and matching DBF when details live separately | Linked records under the plot details. Points have no map row or hit target. |
| VARI observations | Point or polygon SHP with a DBF containing measurements | Analysis layer, metric selector, legend and linked readings |
| VARI raster | Single-band GeoTIFF or RGB calculation | Pixel heatmap, plot averages, coverage and native-resolution statistics |

Each vector section has separate **Geometry (.shp)**, **Attributes (.dbf)**, **Projection (.prj)** and **Text encoding (.cpg)** controls with **Browse** and a path field. Nothing is picked up from the folder: the viewer never searches beside the SHP for sidecars. Launch shows a start screen of autosaved surveys and **New survey**. A refresh keeps the open survey. Each SHP can occupy one role.

### Import and validation

1. Resolve relative paths under `data/` and accept explicit absolute paths. Selecting a vector triggers a preview of count, geometry type, warnings and sample field values. Ignore stale inspection responses.
2. Validate the SHP header, file length and physical record stream. Read sequentially even without SHX. Keep physical record numbers across null geometry and deleted table slots. Skip invalid geometries with diagnostics. Reject an unusable source.
3. Read attributes by physical row within each SHP/DBF pair. A mismatched count or decoding failure blocks import. Equal row counts cannot detect shuffled records.
4. Use the selected CPG for encoding and the selected PRJ for projection. Manual overrides take precedence. Fall back to UTF-8 and WGS 84 XY. Transform to longitude/latitude in XY order, check map limits and compute polygon areas geodesically.
5. Validate field names and distinct metric choices. Build a new revision and check input sizes and modification times. Keep the current project usable if a proposed import fails.
6. Reopen the survey after source changes. Edits to external files require reinspection. Export checks the input signature at start and before publication.

### Farmer and VARI matching

- Use the same shared plot identifier across participating sources where available. For any pair with keys selected on both, compare nonempty trimmed strings. Preserve case, punctuation and leading zeros in text IDs. Keep duplicate matches and mark spatial disagreement as **ID · location differs**. An unmatched configured key stays unmatched.
- Otherwise, query the spatial index and test exact intersections. Points on boundaries can match multiple plots. Two polygons must share interior area to link. Keep all candidate pairs, including reverse lookups for inspection.
- Plot links to farmer and VARI records are computed separately. Choosing one farmer among several matches leaves the plot’s VARI candidates intact. A highlighted plot or candidate match carries no ownership guarantee.
- Map up to two distinct fields per source. Auto-detection suggests the first names beginning with `vari`, ignoring case. Display measurements from the selected record together. Multiple dated rows require manual selection. Preserve zero and negative readings. Missing values display as **Unavailable**.
- The selected metric colors the whole analysis layer. Numeric fields use the layer’s range, categorical fields use distinct colors and missing values use gray. Measurement units, dates, missing-value codes and agronomic thresholds require confirmation from the data provider.

## 4. Interface acceptance

| Action | Expected behavior |
| --- | --- |
| Open the current Banurabad survey | Orthophoto and Farmer’s land appear in **Layers** at bottom left. The camera fits the image. Adding a separate analysis source adds its own row. |
| Change theme | Top-right moon/sun button updates controls, dialogs, forms, legends and cards. The orthophoto and data colors retain their original meaning. Light is the default. Reload restores a saved choice when browser storage works. |
| Hover over the map | Desktop coordinates appear at top left only above visible image pixels. Hide on pointer exit, transparent margins, missing imagery, zero opacity or hidden imagery. Overlays alone cannot trigger the readout. |
| Select a plot | Highlight the geometry. Show a heading such as **Plot #1**, mapped hectares, attributes, and related farmer details. Show VARI readings in a separately dismissible popup. Use the mapped ID if configured. |
| Select an overlap | Offer a feature chooser for map hits and separate candidate pickers for linked records. Keep ambiguous results unresolved until the user chooses. |
| Change layer settings | Update visibility, opacity and metric. A hidden or fully transparent primary selection closes. Related records remain available through other features. |
| Navigate | Support pan, zoom, Fit survey, Fit layer, record picker and Zoom to feature. Disable rotation and pitch. Clicking empty space, Escape and the close control dismiss the card. |
| Use a narrow screen | At 720 px or below, collapse Layers initially, move controls to the upper right, hide the cursor readout and show details in a bottom sheet. Keep theme switching accessible. |

## 5. Imagery and distribution

The viewer reads 256 px Web Mercator tiles on demand with bilinear resampling, thread-local dataset handles and a 384-entry local tile cache. The optional white border mask identifies connected white regions at overview scale and tests bright pixels during tile rendering. Both local and exported tiles use the same masking logic. Masking is a heuristic and needs visual checks around pale roofs and roads.

The local and static viewers share version 1 of the JSON manifest. The browser builds record indexes and relationships in memory. The current design targets the measured 872 features. Use the [handoff](handoff.md) for implementation paths and HTTP contracts.

### Export choices

Include at least one drawable layer. Select the farmer records explicitly when needed and review the included fields. Every included feature and retained attribute is available to the recipient, including hidden records. Removing attribute columns still leaves included geometry, record numbers and relationships accessible. Use synthetic private values to test redaction.

| Preset | Maximum zoom | Approximate ground pixel size at Banurabad | Tiles in enclosing rectangle at highest zoom alone |
| --- | --- | --- | --- |
| Vercel | 18 | 55 cm | Static WebP tiles, 100 MB cap |
| Standard | 20 | 13.8 cm | 5,698 |
| High | 21 | 6.9 cm | 22,344 |
| Full | 22 | 3.4 cm | 89,072 |

The table gives historical estimates for the Banurabad extent. Presets stop at the source maximum zoom. The runtime estimate samples tiles and includes viewer assets and manifest overhead. Actual archive sizes vary.

### Export lifecycle

1. Validate the project revision, preset and input signature. Reject a competing job while one runs. Filter the manifest to included layers, attributes and links.
2. Lock a unique staging folder. For imagery, check free space for twice the estimate at the destination and one estimate in temporary storage. Write WebP tiles to `ortho.pmtiles` and/or `vari.pmtiles` in tile ID order. The Vercel preset writes static tile folders instead. Vector-only exports skip the archive.
3. Copy the bundled web assets and write `config.json`. Parse the JSON, recheck the project and publish by renaming the staged directory to a new destination. Clean up failed or cancelled jobs. Leave locked jobs alone during restart recovery.
4. Serve the resulting folder over HTTP. Test nested paths and HTTP 206 byte ranges for PMTiles archives. The static viewer should work without the Python API. Changes to source code or survey data require a fresh export.

## 6. Verification and remaining work

### Operational targets

Treat these as initial acceptance targets to measure on the intended machine. Record hardware, browser, cache state and network conditions with results.

| Scenario | Target and measurement |
| --- | --- |
| Start saved local survey | First useful imagery and selectable overlays within 3 seconds on a warm local run. Measure cold startup separately from dependency installation. |
| Select among the supplied records | Highlight within 100 ms and populate cached details within 200 ms at the 95th percentile over 100 selections. |
| Navigate repeatedly | Keep pan and zoom responsive while tiles arrive. After repeated project swaps and 200 selections, verify that handlers, file descriptors and memory settle. |
| Export while viewing | Limit background concurrency and memory so foreground tile requests still complete. Track peak memory, CPU, temporary disk usage and cancellation latency. |
| Larger surveys | Benchmark 10× and 100× synthetic record counts. If full GeoJSON exceeds the measured browser budget, partition display geometry into vector tiles and details into indexed chunks while preserving the same IDs and card contract. |

The original software-rendered p95 highlight time was 153 ms against the 100 ms goal. Repeat measurements with the updated controls, linked attributes and coordinate sampling. The original results and test environment are in the handoff.

### Regression matrix

| Area | Checks to repeat before release |
| --- | --- |
| Supplied data | Confirm all section 2 counts under the stated CRS assumptions. Compare input hashes before and after loading, inspecting and exporting. |
| Linked records | Cover shared edges, overlapping parcels, holes, multipart geometry, duplicate points, blank and conflicting IDs, `001` versus `1`, multiple candidates, missing values, zero and negative VARI. |
| Files | Cover old saved settings, each DBF mode, custom paths, apostrophes, Unicode, missing SHX, mismatched row count, deleted slots, new sidecars, wrong encoding, projected CRS and truncated geometry. |
| Imagery | Compare tile edges, transparent margins, roof retention and zoom transitions with native image windows. Test coordinate visibility during pan, zoom and layer changes. |
| Interaction | Exercise both themes, blocked storage, keyboard controls, overlapping hits, popup order, long and Bengali text, touch taps, desktop and mobile widths, landscape and 200% zoom. |
| Recovery | Test corrupt settings, stale project requests, interrupted exports, active locks, concurrent starts, cancellation near publication, disk exhaustion and WebGL context recovery. |
| Static parity | Export a small synthetic survey at each preset. Compare selections, linked fields, legends, theme controls and visibility. Inspect all files for excluded values. Test nested hosting with and without byte ranges. |

### Release decisions

- **Implemented and exercised** — local viewing, paired SHP/DBF inputs, record links, optional analysis with fixtures, theme switching, static export and basic recovery. The full matrix above includes pending checks.
- **Real-data validation pending** — confirm the boundary CRS, authoritative plot IDs, representative farmer matches, VARI measurement definitions and known-good plot readings.
- **Further hardening** — verify Windows and target GPU behavior, benchmark larger datasets and full-resolution exports, and measure whether larger surveys require tiled vectors or indexed detail retrieval. Revisit field labels, units and dated observation grouping once real analysis data is available.
