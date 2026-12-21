"""Read geometry and optional dBase attributes without modifying source files."""
import codecs
import io
import struct
from pathlib import Path

import shapefile
from pydantic import BaseModel, Field
from pyproj import CRS, Geod, Transformer
from shapely import STRtree, transform
from shapely.geometry import mapping, shape
from shapely.geometry.polygon import orient

GEOD = Geod(ellps="WGS84")


class Source(BaseModel):
    path: str
    dbf: str = ""
    prj: str = ""
    cpg: str = ""
    crs: str = ""
    encoding: str = ""
    key: str = ""
    values: list[str] | None = Field(default=None, max_length=2)


def companions(source):
    files = {".shp": Path(source.path)}
    for ext in ("dbf", "prj", "cpg"):
        name = getattr(source, ext)
        if name:
            files["." + ext] = Path(name)
    if source.cpg and not source.dbf:
        raise ValueError("Choose a DBF for the selected CPG")
    return files


def attributes(files, source, count):
    dbf = files.get(".dbf")
    if not dbf:
        return [], {}
    encoding = source.encoding.strip()
    if not encoding and ".cpg" in files:
        encoding = files[".cpg"].read_text(encoding="utf-8-sig").strip()
    if encoding.isdecimal():
        encoding = "utf-8" if encoding == "65001" else "cp" + encoding
    encoding = encoding or "utf-8"
    codecs.lookup(encoding)
    with dbf.open("rb") as stream, shapefile.Reader(dbf=stream, encoding=encoding) as table:
        if table.numRecords != count:
            raise ValueError(f"DBF has {table.numRecords} rows for {count} shapes")
        names = []
        for field in table.fields[1:]:
            base = field[0] or "Field"
            name = base
            index = 2
            while name in names:
                name = f"{base} ({index})"
                index += 1
            names.append(name)
        rows = {}
        for index in range(count):
            row = table.record(index)
            if row is None:
                rows[index + 1] = None
                continue
            # Preserve exact integer identifiers, dates and leading zeros in character fields.
            rows[index + 1] = {name: str(val).strip() if val is not None else None
                               for name, val in zip(names, row)}
    return names, rows


def geometry_stream(path):
    data = path.read_bytes()
    if len(data) < 100 or struct.unpack_from(">i", data)[0] != 9994:
        raise ValueError("Invalid shapefile header")
    if struct.unpack_from(">i", data, 24)[0] * 2 != len(data):
        raise ValueError("Shapefile length mismatch")
    offset = 100
    count = 0
    while offset < len(data):
        number, words = struct.unpack_from(">ii", data, offset)
        if number != count + 1 or words < 2 or offset + 8 + words * 2 > len(data):
            raise ValueError(f"Invalid shape record at offset {offset}")
        offset += 8 + words * 2
        count += 1
    return io.BytesIO(data), count


def read_vector(source, role, footprint=None, *, image=None):
    if image is not None:
        footprint = image.footprint
    path = Path(source.path)
    files = companions(source)
    warnings = []
    if source.crs.strip():
        crs = CRS.from_user_input(source.crs.strip())
    elif ".prj" in files:
        crs = CRS.from_wkt(files[".prj"].read_text(encoding="utf-8-sig"))
    else:
        crs = CRS.from_epsg(4326)
        warnings.append("Missing .prj · assuming WGS 84 (XY)")
    convert = Transformer.from_crs(crs, 4326, always_xy=True)
    stream, count = geometry_stream(path)
    try:
        fields, rows = attributes(files, source, count)
    except (UnicodeError, LookupError, ValueError, struct.error, shapefile.ShapefileException) as exc:
        raise ValueError(f"Check selected DBF and encoding · {exc}") from exc
    values = source.values
    if values is None:
        values = [name for name in fields if name.lower().startswith("vari")][:2]
    features = []
    skipped = []
    outside = 0
    next_id = count + 1
    with shapefile.Reader(shp=stream) as reader:
        kind = reader.shapeTypeName
        if not kind.startswith(("POLYGON", "POINT", "MULTIPOINT")):
            raise ValueError("Select a polygon or point shapefile")
        polygon = kind.startswith("POLYGON")
        for number, record in enumerate(reader.iterShapes(), 1):
            if not record.shapeType or rows.get(number, {}) is None:
                skipped.append(number)
                continue
            raw = shape(record.__geo_interface__)
            geom = transform(raw, convert.transform, interleaved=False)
            if geom.is_empty or not geom.is_valid:
                skipped.append(number)
                continue
            west, south, east, north = geom.bounds
            if not (-180 <= west <= east <= 180 and -85.05113 <= south <= north <= 85.05113):
                raise ValueError(f"Check CRS for record {number} · position outside map")
            attrs = rows.get(number, {})
            # Each observation needs independent image masking, plot links and map selection.
            multipart = role == "vari" and geom.geom_type == "MultiPoint"
            observations = geom.geoms if multipart else [geom]
            for part, geom in enumerate(observations, 1):
                feature_id = number
                if part > 1:
                    feature_id = next_id
                    next_id += 1
                entry = dict(id=feature_id, geometry=mapping(geom), attrs=attrs, bounds=geom.bounds)
                if polygon:
                    parts = geom.geoms if geom.geom_type == "MultiPolygon" else [geom]
                    entry["area"] = sum(abs(GEOD.geometry_area_perimeter(orient(p))[0]) for p in parts)
                covered = footprint is None or footprint.intersects(geom)
                if covered and image is not None and (role == "vari" or values) and geom.geom_type == "Point":
                    covered = image.visible_point(geom)
                if not covered:
                    outside += 1
                    if role == "vari":
                        continue
                    entry["outside"] = True
                if multipart:
                    entry.update(recordId=number, part=part)
                features.append(entry)
    if not features and not outside:
        raise ValueError("No usable records. Check geometry and CRS.")
    if skipped:
        listed = ", ".join(f"#{n}" for n in skipped[:8]) + (" …" if len(skipped) > 8 else "")
        warnings.append(f"{len(skipped)} empty, deleted or invalid records skipped · {listed}")
    if features:
        bounds = [op(f["bounds"][i] for f in features) for i, op in enumerate([min, min, max, max])]
    else:
        bounds = footprint.bounds
    return dict(role=role, fields=fields, key=source.key, values=values,
                polygon=polygon, features=features, bounds=bounds, warnings=warnings, outside=outside)


def validate_fields(layer):
    fields = layer["fields"]
    values = layer["values"]
    if len(set(values)) != len(values):
        raise ValueError("Choose distinct VARI fields")
    for name in [layer["key"], *values]:
        if name and name not in fields:
            raise ValueError(f"Missing field {name}. Review the field mapping.")


def mark_plot_coverage(land, vari):
    """Check geometry independently of any shared IDs used for popup links."""
    plots = STRtree([shape(f["geometry"]) for f in land["features"]])
    for feature in vari["features"]:
        point = shape(feature["geometry"])
        feature["inPlot"] = bool(plots.query(point, predicate="covered_by").size)


def spatial_match(first, second):
    if first.geom_type.endswith("Polygon") and second.geom_type.endswith("Polygon"):
        return first.relate_pattern(second, "2********")
    return first.intersects(second)


def link_layers(left, right):
    """Record all candidates. A key match never falls back to an unrelated spatial hit."""
    right_geoms = [shape(f["geometry"]) for f in right["features"]]
    tree = STRtree(right_geoms)
    by_key = {}
    keyed = left["key"] and right["key"]
    if keyed:
        for index, f in enumerate(right["features"]):
            key = f["attrs"].get(right["key"])
            if key:
                by_key.setdefault(key, []).append(index)
    links = []
    for f in left["features"]:
        g = shape(f["geometry"])
        matches = by_key.get(f["attrs"].get(left["key"]), []) if keyed else tree.query(g)
        for index in sorted(matches):
            target = right["features"][index]
            intersects = spatial_match(g, right_geoms[index])
            if keyed or intersects:
                method = "Spatial" if not keyed else "ID" if intersects else "ID · location differs"
                links.append([left["role"], f["id"], right["role"], target["id"], method])
    return links
