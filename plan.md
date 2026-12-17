# G Delta Viewer implementation plan

**Status** — Design for the first release, based on the Banurabad files inspected on 17 December 2026. Only this plan has been prepared. The paths, interfaces, thresholds and layouts below are proposals unless identified as measured.

## 1. What a successful session looks like

1. Launch the viewer, choose an orthophoto, a farmer or parcel shapefile and a VARI analysis shapefile. Reopening a valid saved survey goes straight to its map.
2. See a flat, north-up aerial map framed around the survey. Switch each loaded layer on or off independently. The image stays legible through the outlines, markers and analysis overlay.
3. Click a plot or trial point. Highlight the selection and open one compact card on the right. Show the correct source attributes, related farmer record and **both VARI values** when available. Distinguish multiple observations, incomplete data and uncertain matches.
4. Change the selection without losing the map position. Inspect the same site on a phone using a compact bottom sheet.
5. Export an interactive static copy with the chosen data, layer defaults and field labels. Open it on a static HTTP host and perform the same inspection without a Python server.

The project lives entirely in `g_delta_viewer/`. Keep the reference project and raw survey assets intact. Keep the scope to 2D viewing, inspection and export. Exclude terrain, pitch, 3D models, solar planning, geometry editing and new vegetation calculations. Treat the supplied VARI results as measurements with their own metadata.

## 2. Evidence from the supplied survey

### Inventory

| File in `data/` | Observed properties | Design consequence |
| --- | --- | --- |
| `Ortho_Banurabad.tif` | 14,190,756,745 bytes, 91,375 × 87,264 pixels, RGB uint8, LZW BigTIFF, 256 × 256 blocks, nine overview levels | Read windows on demand. A full uncompressed RGB read alone would take about 23.9 GB. |
| `Farmer's_Land.shp` | 100 distinct, closed, single-ring polygon records. All passed the geometry validity check. Seven pairs have overlapping interiors. | Use as the proposed land layer. Resolve overlapping hits explicitly. Support the apostrophe in the filename. |
| `trial-shp.shp` | 772 point records at 723 distinct locations. 34 locations have two records, three have three, and three have four. | Render selectable points and preserve all records. The role of these points still needs confirmation from attributes. |

The TIFF has a compound CRS with WGS 84 / UTM zone 45N (EPSG:32645) as its horizontal component and EGM2008 heights. Its ground resolution is about 2.88 cm/pixel. The enclosing geographic rectangle is approximately 89.459863–89.485868° E and 22.660103–22.683186° N. Use the horizontal CRS for this viewer.

The raster reports all pixels valid and no nodata value. All four corners are white. A 512 × 512 overview sample was about 55.8% pure white. This is an observation about the sample, not a surveyed coverage percentage. White buildings and paths may be real image content.

### Data needed for the full information card

Only the three files above were present. Neither shapefile came with a matching `.dbf`, `.shx`, `.prj` or `.cpg`. The two `.shp` streams contain XY geometry. **Farmer names, authoritative plot IDs and the two VARI fields cannot be recovered from these geometry records.** The filenames alone do not establish that the trial points represent VARI.

| Needed for | Input or decision | Behavior until available |
| --- | --- | --- |
| Farmer details | Matching `Farmer's_Land.dbf` and any trial attributes, including the actual ID fields | Show a clearly labelled source record number, geometry and computed area or coordinates. |
| Two VARI readings | Identify the analysis dataset, both distinct fields, labels, units, dates or methods if known, and any missing-value codes | Keep analysis mapping optional. Show “VARI fields unavailable” for a loaded analysis layer with missing fields. Never invent a second measurement. |
| Confident position | Matching projection files or explicit CRS selection per layer | Offer a WGS 84 longitude/latitude preview for these files, labelled assumed. Confirm before saving authoritative matches or exporting them. |
| Reliable relationship | Documented shared identifiers or agreed spatial semantics | Show spatial candidates as such. Leave uncertain ownership unresolved. |
| Text fidelity | Matching encoding metadata or a verified sample of known names | Provide a decoding preview and correction before saving the mapping. |

The file picker should treat a shapefile and its sidecars as **one selection**. Match by exact stem within its directory, allowing case differences in extensions. If the trial file is an independent observation layer and VARI comes separately, keep the trial layer available and allow a separate analysis source through the same vector loader. The normal workflow remains three inputs. Confirm this distinction before adding a fourth permanent control.

### Spatial checks to reproduce

These counts assume both shapefiles use longitude then latitude in WGS 84. They describe the supplied bytes and should be recalculated after a data replacement or CRS correction.

| Check | Result |
| --- | --- |
| Land polygons inside projected TIFF bounds | 100 of 100 |
| Trial records inside projected TIFF bounds | 221 records at 199 locations |
| Trial records outside those bounds | 551 |
| Trial records covered by zero, one or two land polygons | 662, 109 and 1 respectively |
| Land polygons covering zero, one, two, three, four or five trial records | 17, 61, 19, 1, 1 and 1 respectively |

Reproduce footprint counts by transforming each point to EPSG:32645 and comparing against the pixel rectangle. The enclosing lon/lat rectangle admits 222 points, one extra. Use polygon `covers` on the original common coordinates for the relationship baseline. The 110 covered points yield 111 candidate pairs across 83 parcels. None of these counts establish farmer identity or valid analysis.

The trial coordinates extend west to 10.27976° and east to 90.8836°. Some remote points may be legitimate records from other sites. Preserve their original positions. Default **Fit survey** to the orthophoto, offer **Fit layer** for a full layer, and report off-survey counts in Open and Export. Keep off-survey separate from invalid geometry and from white raster pixels.

## 3. Product and interface

### Desktop

Use a full-window map with a slim white header, survey name on the left and **Open** and **Export** on the right. Put a small collapsible **Layers** panel at the upper left and the selection card at the upper right, below the header. Group zoom in, zoom out and Fit survey along the left edge below the layer control. Put a metric scale at bottom left. Preserve ample visible imagery at laptop widths.

| Component | Proposed behavior |
| --- | --- |
| Layers | One row per loaded source with swatch, label and accessible toggle. Use actual roles such as Orthophoto, Farmer’s land, Trial points or VARI. Put opacity, legend and Fit layer in an expanded row. |
| Land | Thin teal outline with a light contrasting casing and a faint fill. Make the whole interior clickable. |
| Trial points | Small indigo circles with a white halo. Keep an enlarged invisible touch target. Group coincident records visually and make each record reachable. |
| VARI | Show the active mapped field by name above a compact legend. Use a separate neutral symbol for missing values. Switching the mapped field changes the coloring and legend while keeping both measurements in the card. |
| Selection | A high-contrast outline or marker ring above visible layers. No permanent labels covering the imagery. Selection styling stays distinct from VARI colors. |
| Details | One 320–360 px wide card with a close button, short heading, key fields and optional expanded attributes. Limit height to available space and scroll the contents. Keep the header visible. |

Use warm off-white surfaces, dark slate text, subtle borders, restrained teal actions, 8 px spacing increments and a locally available font stack with Bengali support. Test color and text on crops, roofs and white margins. Use labels, symbols and focus rings as well as color. Target readable 14–16 px body text, adequate contrast and 44 px touch controls. Avoid persistent instructions, dummy statistics and decorative dashboards.

### Selection card content and states

1. **Header** — display the mapped plot or trial identifier as text. Fall back to “Land record 27” or “Trial record 63” using the physical source record number. A fallback number has no meaning across files.
2. **Farmer** — show the configured name and relevant source fields in the chosen order. Clearly distinguish computed area in hectares from a supplied area field. For a point without a related plot, keep the trial details visible.
3. **VARI** — two labelled values from the same selected observation, with supplied precision, units and date when defined. When several observations match, show the count and a record picker with stable labels. Retain the farmer context as the selection changes.
4. **Relationship** — show the join method where it affects interpretation, such as “Inside plot” or “2 possible plots”. Allow switching between candidates without changing the underlying data.
5. **More details** — expand approved extra attributes, coordinates and source record reference. Wrap long names and values. Render attribute values as plain text, including text that resembles HTML or a URL.

| Event | Expected result |
| --- | --- |
| Click an isolated visible plot | Highlight it, show farmer details and any linked VARI observations. |
| Click a trial marker on a plot | Focus the marker first, list coincident records, then resolve the selected record’s plot and analysis. Keep the underlying plot reachable. |
| Click overlapping interiors or a shared boundary | Offer the distinct hits with labels and layer names. Never resolve farmer identity by draw order. |
| Click an analysis polygon | Show its readings and any related plots. Distinguish the clicked position from plot-wide results. |
| Hide a layer | Remove its drawing and hit targets. A loaded analysis layer still supplies values to a selected land record. Close the card if its primary feature becomes hidden. |
| Remove or replace a source | Drop its mappings and relationships, invalidate pending responses and clear affected selections. |
| Click empty map, press Escape or close | Clear highlight and card. Escape closes the topmost dialog first. A pan, pinch or dismissal click must not select a feature behind the UI. |
| Missing analysis, no match, empty value or zero | Omit the section when no analysis is loaded. Otherwise distinguish “No linked observation”, “Unavailable” and numeric 0. |

### Small screens and accessibility

- Below roughly 720 px, collapse Layers to a button and show details in a bottom sheet with a compact and expanded state. Keep only one sheet expanded. Respect safe areas, browser controls, keyboard resizing and landscape orientation.
- Pan only enough to reveal a selected feature obscured by the card. Preserve zoom, respect reduced motion and keep the map centered when the card is closed. Disable rotation and pitch for mouse, touch and keyboard.
- Provide a keyboard-accessible record picker in each vector layer so inspection works without pointing at the canvas. Support arrow navigation, Enter, Escape, focus restoration and visible focus. Announce a changed selection and export status without announcing every mouse move.
- Use brief inline errors beside their inputs. Reserve toasts for transient success. Keep failure details and corrective actions available after the message disappears.

## 4. Architecture and reuse

Use a local Python service with FastAPI and Uvicorn, Rasterio and rio-tiler for imagery, pyproj for coordinate transforms, a shapefile reader supporting sequential scans (for example PyShp), Shapely for geometry operations and PMTiles for export. Use MapLibre GL JS with plain HTML, CSS and JavaScript modules. Validate compatible versions in a clean environment, then pin them and bundle browser libraries, license notices, icons and required fonts locally.

Reuse the reference viewer’s approaches to windowed tiles, project restoration, MapLibre sources, export estimates, job progress and static PMTiles. Review `../2d_twin/app/core/rasters.py`, `project.py`, `export.py`, `server.py` and `web/app.js` before adapting code. Give this app its own dependencies and launcher. Avoid runtime imports, symlinks or absolute paths into the sibling project.

| Proposed path | Responsibility |
| --- | --- |
| `data/` | Original user inputs, read-only to the app |
| `app/run.sh`, `app/run.bat`, `app/requirements.txt` | Local environment setup, configurable port and optional browser launch |
| `app/server.py` | Local routes, error responses, startup and static assets |
| `app/core/project.py` | Source inventory, validation, saved configuration, revision switching |
| `app/core/rasters.py` | Raster metadata, bounds, masks, tile reads and encoding |
| `app/core/vectors.py` | Geometry and DBF parsing, coordinate normalization, source IDs, diagnostics |
| `app/core/relations.py` | Explicit field mappings, spatial indexes, candidate links, conflicts and counts |
| `app/core/export.py` | Size estimates, frozen project snapshot, job lifecycle, packaging and validation |
| `app/web/` | Entry page, layout, map, inspector, Open and Export dialogs, shared data loader and vendor assets |
| `state/`, `cache/`, `exports/` | Machine settings, disposable derived files and finished packages in separate directories |
| `tests/` | Small synthetic fixtures, focused regression tests and browser checks |

Keep survey files, private attributes, generated output, environments and machine paths out of version control. Use an independent localhost port, proposed `8766`, with a `PORT` override. Show a clear recovery message on a port collision. Launch the browser only once the app responds. Support paths with spaces, apostrophes, Unicode and Windows drive letters.

### One data model for local and static viewing

- **Manifest** — schema version, immutable revision, mode, title, survey bounds, default view, layer descriptors, data URLs, display settings and non-sensitive diagnostic counts. Reject unsupported versions with an actionable error.
- **Layer** — stable ID, role, geometry type, display name, visibility, opacity, bounds, record count, style, field metadata, attribution if supplied, and source URL. An analysis role can be assigned to point or polygon geometry.
- **Feature** — layer-scoped ID derived from source revision and physical record number, original record number, validated geometry and a reference to attributes. Keep identifiers as strings. A single multipart feature retains one ID.
- **Details** — typed values, display labels, optional units, formatting and derived fields. Store details outside the rendered GeoJSON so MapLibre only receives IDs and styling properties. Keep raw values available locally for remapping.
- **Relationships** — both forward and reverse lists of target IDs, method, status and relevant evidence such as overlap area. Generate once from normalized source features and ship the same resolved relationships to the static viewer.
- **State** — persist project paths and field mappings locally, scoped to source signatures. Keep layer preferences in browser storage by project and revision. Recover gracefully from invalid JSON, storage restrictions and obsolete fields.

### Proposed local endpoints

| Route | Contract |
| --- | --- |
| `GET /config.json` | Return the active manifest or a first-run state with validation issues. Revalidate on reload. |
| `GET /api/browse` | List selectable files and directories under allowed survey roots. Group sidecars and indicate missing components. |
| `POST /api/inspect` | Inspect selected files without switching projects. Return metadata, role suggestions, schema samples, diagnostics and a candidate token. |
| `POST /api/project` | Validate the candidate token, roles, CRS, mappings and join settings, then commit a complete revision. Return the new manifest. |
| `GET /data/{revision}/{resource}` | Serve known vector, detail and relationship resources by manifest key. |
| `GET /tiles/{revision}/{z}/{x}/{y}.webp` | Serve a bounded, versioned image tile. Return a transparent tile for valid empty coverage. |
| `POST /api/export/estimate` | Return estimates per preset for the selected revision, layers, fields and scope. |
| `POST /api/export` | Start an idempotent job against that revision. Return its ID and reserved output name. |
| `GET /api/export/{id}`, `POST /api/export/{id}/cancel` | Report phase, totals, bytes, warnings and final result. Cancellation is safe to repeat. |

Bind to loopback, check host and request origin on local mutations, and restrict file operations to validated roots after resolving symlinks. Keep internal paths and stack traces out of public responses. Distinguish invalid input, stale revision, busy worker and read failure. A failed import leaves the previous survey usable.

## 5. Import and validation pipeline

### Open and restore

1. On first launch, scan `data/` for candidate TIFF and shapefile families. Suggest the supplied orthophoto and land layer. Label the point layer **Trial points** until its role is established. Let the user correct all suggestions. Avoid silently choosing among several plausible sources.
2. Offer three source selectors with a survey name and a compact status line per source. Allow loading a partial survey with at least one usable source. A missing optional file should leave other layers usable. A completely empty selection keeps Open active.
3. Inspect headers, bounds, schema, record counts, sidecars and encoding. Show a small preview of geometry alignment and representative records, including missing values. Only reveal advanced settings when needed.
4. Validate roles, mappings and relationships. Summarize read, usable, skipped, ambiguous, outside-coverage and unmatched counts. Allow a geometry-only session when labels are missing. Explain any blocked operation at the relevant field.
5. Stage a new project under a unique revision. Track canonical paths, file sizes, high-resolution modification times and content digests for small files including sidecars. For the large TIFF use metadata plus sampled byte fingerprints, with an explicit refresh for suspected changes. Recheck dependencies before activation.
6. Save a complete versioned project file through a temporary file and atomic replace. Switch the active revision as one operation. Discard stale requests, selections and transient hover state. Tear down old map handlers and release raster handles after existing requests finish.
7. On restart revalidate saved files. If a source moved, offer Relink and retain other valid inputs. Reinspect changed sidecars even when the `.shp` itself is unchanged. A new DBF must invalidate old attribute indexes and joins. Preserve the last good settings if a replacement fails.

### Shapefile and attribute handling

| Condition | Required handling |
| --- | --- |
| Missing or damaged SHX | Sequentially read the SHP record stream. Build any needed index in memory or the project cache. Disable automatic writing beside user files. |
| Truncated file, impossible lengths or corrupt offsets | Check declared lengths against bytes available, bound allocations and reject the damaged source if record alignment is uncertain. Identify the affected record where possible. |
| Missing DBF | Keep geometry selectable. List the expected filename and allow sidecar refresh. |
| DBF count mismatch, deleted rows or null shapes | Preserve physical positions including deleted and null slots. Attach attributes only when slot alignment is established. Quarantine a mismatched table and show counts. Never zip two filtered iterators. |
| Ambiguous companion files | Require an unambiguous family. Validate same-stem variants and flag duplicates. Equal counts alone cannot establish provenance. |
| Unknown encoding, malformed text or Bengali names | Prefer valid CPG metadata, then a known DBF code page. Attempt strict decoding with preview and allow explicit override. Flag undecodable cells. Preserve Unicode and original spelling. |
| Truncated or duplicate DBF field names | Identify columns by ordinal and original name. Show examples in the mapper, assign distinct labels and invalidate mappings if the schema changes. |
| Numbers, dates and identifiers | Preserve leading zeros and large IDs as strings. Use explicit date parsing. Keep empty, null, zero, negative values and false distinct. Serialize non-finite values as null with diagnostics. Apply sentinel codes only when configured. |
| Missing or contradictory CRS | Show coordinates, extent and overlay preview. Detect invalid ranges and possible axis reversal. Require an explicit correction before spatial matching if uncertain. Record the chosen CRS and its source. |
| Polygon holes, multipart shapes and islands | Build correct ring nesting, retain interior holes and normalize winding for GeoJSON. Use a consistent parent ID across all parts and deduplicate map hits. |
| Empty, self-crossing, degenerate or non-finite geometry | Record the source number and reason. Preview any proposed repair on a derived copy. Keep only valid components of the intended type after explicit acceptance, otherwise exclude the feature from spatial matching. |
| Z/M, multipoints, lines or unfamiliar shape types | Use XY for supported Z/M variants. Preserve all multipoint parts under one record and disclose multiple plot candidates. Report unsupported shapes explicitly. Never turn a line into a land polygon automatically. |
| Remote but valid positions | Keep records, mark them outside the image footprint and make them reachable from Fit layer or the record picker. Do not rewrite or snap them to the nearest farm. |

Transform using explicit XY order. Store source coordinates for diagnostics, WGS 84 coordinates for web display and a suitable projected CRS for site-scale areas and intersections. For Banurabad use EPSG:32645 for local metric calculations. Use geodesic area or a suitable local projection for remote features. Validate transform results and the Web Mercator latitude limit before rendering. Build spatial indexes from full-precision geometry before any display simplification.

### Mapping the two VARI fields

- Let the user choose the analysis source, parcel key, optional trial key, two value fields, readable names, optional dates or units, and the default color field. Offer name-based suggestions with a sample, valid count and value range. Save explicit mappings per schema.
- Support two columns in the same observation first. If the actual table uses multiple dated rows, require an explicit grouping key and two observation selectors. Treat duplicate rows for either selector as multiple candidates. Preserve the provenance of both readings.
- If the fields are categorical, show supplied labels and use discrete colors. For numeric fields, preserve signs and decimal precision. Percent formatting, class thresholds and unit conversions require metadata or a chosen setting. Avoid assuming that the values correspond to dates, health classes or a fixed range.
- Keep the original values alongside display formatting. Report invalid numeric strings and sentinel counts. Use a stable full-layer color domain independent of zoom. Handle a single constant value, all-missing fields and extreme outliers. Show explicit legend endpoints and a missing-value key. Use a common domain for comparable fields only when their units and meanings agree.
- Support one available reading without duplicating it. If no analysis field can be mapped, render neutral geometry and keep the layer picker usable. Deriving new VARI values from RGB imagery would require a separate specification.

## 6. Linking land, trials and analysis

Incorrect associations are the highest-impact failure in this viewer. Keep the difference between a source fact, a spatial candidate and a confirmed relationship visible in both the model and the card.

### Matching order

1. **Resolve identity within each source.** Keep an internal unique feature ID independent of business keys. Check source key completeness, uniqueness and cardinality before linking. A farmer may have several plots. A plot may have several readings.
2. **Use verified keys first.** Prefer an explicit plot or observation identifier shared by the relevant sources. Preserve leading zeros, case and punctuation unless a documented normalization is chosen. Preview collisions after trimming. Empty keys never match one another. Never join by display name, row order or arbitrary proximity.
3. **Check consistency.** If a key points to plot A and the point lies in plot B, flag a conflict. Show the recorded relationship and spatial evidence separately. A missing key match should remain unmatched unless spatial fallback is explicitly enabled.
4. **Use a spatial index for geometry relationships.** Query bounding boxes, then evaluate exact predicates on the original normalized geometries. Use polygon coverage for boundary inclusion. Identify points on shared edges or vertices and list all covering parcels. Keep a point in a hole outside the enclosing plot.
5. **Handle polygon analysis by intersection.** Measure positive-area intersections in a shared metric CRS. Report overlap area and percentage of the parcel with a clear denominator. Edge-only contact contributes zero. Keep sliver overlaps visible in diagnostics. Make any minimum threshold an explicit setting with recorded units.
6. **Keep many-to-many results.** Present all relevant observations with their original pair of values. Sort by verified observation time and stable source ID when available, otherwise by source ID. Do not average samples, choose a winning plot by area, or extrapolate a point reading to an entire plot without an agreed rule.
7. **Build reverse links and validate them.** Every link must resolve both ways. Count unmatched features, duplicate keys, ambiguous hits and conflicting pairs separately. Rebuild when CRS, geometry, key mapping, filter scope or matching policy changes.

### Click resolution

- Query only visible interactive layers. Include polygon fill layers even when the display is outline-dominant. Use a small screen-space marker tolerance, larger on touch. Keep hit tolerance separate from spatial joins.
- Deduplicate tiled copies by layer and feature ID. Prefer a directly hit marker over an underlying area and provide access to other visible hits. Use exact containment to distinguish neighboring polygons at high zoom. Offer a chooser when candidates are indistinguishable.
- Keep a monotonically increasing selection token. When a newer click, close or project change occurs, cancel obsolete fetches and ignore late results. A failed details request should retain the highlight, identify the affected section and offer Retry.
- Use feature state or a small dedicated highlight source. Avoid rebuilding the full vector dataset on every selection. Keep coincident point records independently selectable at maximum zoom. When grouping nearby markers at low zoom, zoom into a group or open its list if further zoom cannot separate them.

## 7. Imagery, performance and resilience

### Raster tile pipeline

1. Validate TIFF readability, band interpretation, horizontal georeferencing and overview availability. Support the measured RGB format first. Handle RGBA or grayscale through explicit band rules. For unexpected multiband or high-bit-depth data require a previewed mapping and stretch. Reject ungeoreferenced images with a clear reason.
2. Use the horizontal part of the CRS and transform densified edges for display bounds. Use inverse pixel transforms for exact coverage, including rotated rasters. Fit to the orthophoto even when distant points are visible. Without imagery prefer the land extent, then the chosen vector extent. Pad a single-point extent to a usable zoom.
3. Read requested 256 px Web Mercator tiles with overviews, bilinear resampling and boundless edge handling. Keep dataset handles per worker. Use a bounded work queue and a byte-limited cache keyed by revision, band and mask settings, zoom, x and y. Coalesce concurrent requests for the same tile.
4. Honor alpha, explicit masks and nodata first. For this all-valid TIFF, preview an optional border-connected white-background mask. Compute connectivity over the image footprint using an overview and refine edges with overlapping windows. Avoid per-tile flood fills and blanket removal of bright pixels. Keep the original image available with masking off.
5. Verify mask seams, white roofs, roads, shadows and survey edges at several zooms. Apply identical masking in the local and exported renderers. A read failure must remain distinguishable from a transparent tile. Surface persistent errors and allow retry.
6. Bound zoom, x and y before allocating work. Disable world copies. Keep enough low zoom imagery to locate the survey when fitting remote points. Above the maximum source zoom, overzoom existing tiles without claiming more ground detail.

### Operational targets

Treat these as initial acceptance targets to measure on the intended machine. Record hardware, browser, cache state and network conditions with results.

| Scenario | Target and measurement |
| --- | --- |
| Start saved local survey | First useful imagery and selectable overlays within 3 seconds on a warm local run. Measure cold startup separately from dependency installation. |
| Select among the supplied records | Highlight within 100 ms and populate cached details within 200 ms at the 95th percentile over 100 selections. |
| Navigate repeatedly | Keep pan and zoom responsive while tiles arrive. After repeated project swaps and 200 selections, verify that handlers, file descriptors and memory settle. |
| Export while viewing | Limit background concurrency and memory so foreground tile requests still complete. Track peak memory, CPU, temporary disk usage and cancellation latency. |
| Larger surveys | Benchmark 10× and 100× synthetic record counts. If full GeoJSON exceeds the measured browser budget, partition display geometry into vector tiles and details into indexed chunks while preserving the same IDs and card contract. |

Keep the initial implementation simple for 872 records. Load compact geometry and indexed details once per revision. Cache immutable resources by revision and keep the manifest revalidatable. On unsupported WebGL, show a clear compatibility message. On context loss, retain view and selection and rebuild map sources after restoration. Allow the orthophoto to keep working when a single vector resource fails, and vice versa.

## 8. Export and distribution

### User choices

Open Export with the survey name, destination under `exports/`, included layers, initial visibility, field selection and imagery quality. Show the number of features outside the survey before packaging. Default to all loaded records and an initial camera focused on the image. Keep layer inclusion separate from initial visibility. A hidden layer remains downloadable if included. Explicitly list the farmer fields going into the package and support excluding sensitive columns. Avoid leaking excluded values through labels, keys, diagnostics, intermediate files or map styling.

| Preset | Maximum zoom | Approximate ground pixel size at Banurabad | Tiles in enclosing rectangle at highest zoom alone |
| --- | --- | --- | --- |
| Standard | 20 | 13.8 cm | 5,698 |
| High | 21 | 6.9 cm | 22,344 |
| Full | 22 | 3.4 cm | 89,072 |

These figures use 256 px tiles. Cap presets for lower-resolution surveys. Include lower zoom levels, vectors, application assets and archive overhead in the estimate. Sample geographically distributed tiles at several scales, including white margins and detailed fields. Label uncertainty. Treat the reference viewer’s 100 MB sharing goal as a target to measure. Show a warning when the estimate exceeds the intended host budget.

### Job lifecycle

1. Validate the revision and selections, sanitize the title, reserve a unique destination, check write access and free space. Snapshot sources, settings, links and field visibility. Recheck input signatures before publishing.
2. Create a unique staging directory beside the final folder. Serialize competing starts, return the same job for a repeated request ID, and expose progress after browser refresh. Never write into the input folder or replace an earlier successful export.
3. Render imagery in bounded batches, order tiles by PMTiles ID and write WebP with transparency. Avoid mixing image formats. Support vector-only packages. Check for cancellation between batches and before publication.
4. Write the versioned static manifest, vector data, permitted details, filtered links and local browser assets. Use relative URLs for subfolder hosting. Remove local file controls and API dependencies. Never copy the source TIFF, DBFs, state files or absolute paths.
5. Validate the archive header, sample known nonempty tiles, parse JSON, verify every included relationship and check referenced assets. Publish by atomic rename. Display final path, byte count and warnings.
6. On disk failure, changed inputs, cancellation or interruption, clean only the job’s own staging files. Preserve any completed package and the active viewer. Detect interrupted jobs after restart. Report the reason, last successful phase and retry option.
7. Serve through HTTP with byte-range support. Test a partial GET returning 206 and correct Content-Range, including under a nested path. Detect unsupported hosts and show a clear hosting error. A static package must run with external network requests blocked. Export ends at a local folder unless deployment is separately requested.

## 9. Delivery sequence and acceptance tests

| Phase | Deliverable | Exit check |
| --- | --- | --- |
| A. Foundation | Standalone launcher, source discovery and data inventory | Start in a clean environment and inspect supplied assets without modifying them. |
| B. Map | Raster renderer, normalized vectors, light interface, visibility and Fit | See the correct Banurabad extent with three independently controllable layers. |
| C. Inspection | Select, cycle hits, show details, navigate remote points | Reach each coincident record, handle the overlapping plot pair and close reliably on desktop and mobile. |
| D. Attributes | Sidecars, mapping, VARI legend and linked readings | Exercise an attributed fixture with known farmer IDs and two different readings. Recheck real fields when provided. |
| E. Export | Presets, estimates, progress, cancellation and static runtime | Complete a small package, verify range requests and compare cards and toggles against the live viewer. |
| F. Hardening | Performance measurements, corruption and recovery tests | Record test environment, observed failures, fixes, remaining limits and reproducible launch instructions. |

### Test matrix

- **Supplied data** — assert the counts in section 2 under the stated CRS assumption. Verify starting extent, image alignment, missing-attribute indicators and ability to reach remote records. Compare source file sizes and timestamps before and after.
- **Synthetic identity fixture** — create adjacent and overlapping parcels, a hole, a multipart parcel, co-located markers, one shared edge and a point outside all plots. Include a repeated farmer with different plot IDs, ID 001 versus 1, conflicting keys, blank keys, duplicate dates, two different VARI values, zero, negative and missing readings. Assert exact expected links in both directions.
- **File handling** — cover apostrophes, Unicode, missing SHX, new DBF after first load, changed column order, invalid encoding, deleted record, null shape, mismatched table length, truncated geometry, projected CRS and invalid coordinate. Verify that errors cannot shift attributes to another farmer.
- **Raster** — compare control locations against native image windows, check tile dimensions, transparent bounds, zoom transitions, mask seams and a white roof. Exercise unreadable input, missing overviews and rapid project switching while tiles are in flight.
- **Interaction** — exercise all eight layer combinations with three sources, repeated clicks, zoom while selected, empty-map click, keyboard-only operation, drag release, touch taps and sheet dismissal. Test widths of 360, 768 and 1440 px, landscape and 200% zoom. Check clipping with long and Bengali text.
- **Recovery** — simulate stale configuration, invalid paths, concurrent import requests, stale click responses, blocked local storage, file removal during export, lost connection, double start, cancel near completion, disk exhaustion and restart after interruption. Verify a previous finished package remains readable.
- **Static parity** — use a small TIFF for full end-to-end tests at every preset. Compare included feature IDs, coordinate positions, displayed values, ambiguous choices, colors, opacity and toggles. Confirm redacted values are absent from the entire bundle. Check a host without ranges and an offline browser session against a local range server.

### Release decision

Ship geometry viewing once the supplied survey renders correctly and the interaction checks pass. Verify attributed operation with controlled fixtures independently. Final acceptance of the **real farmer and VARI information** requires the matching attribute tables, confirmed field meanings and a known-good sample of plot-to-observation relationships. Record any outstanding checks explicitly so a geometry-only demonstration cannot be mistaken for verified agronomic data.
