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
    crs: str = ""
    encoding: str = ""
    key: str = ""
    values: list[str] | None = Field(default=None, max_length=2)


def companions(path):
    files = {}
    for item in path.parent.iterdir():
        ext = item.suffix.lower()
        if item.stem == path.stem and ext in (".dbf", ".prj", ".cpg", ".shp"):
            if ext in files:
                raise ValueError(f"Ambiguous {ext} files for {path.name}")
            files[ext] = item
    return files


def attributes(files, source, count, warnings):
    dbf = files.get(".dbf")
    if not dbf:
        warnings.append("Missing .dbf · geometry only")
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
            warnings.append(f"DBF has {table.numRecords} rows for {count} shapes · attributes skipped")
            return [], {}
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


def read_vector(source, role, footprint=None):
    path = Path(source.path)
    files = companions(path)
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
        fields, rows = attributes(files, source, count, warnings)
    except (UnicodeError, LookupError, ValueError, struct.error, shapefile.ShapefileException) as exc:
        warnings.append(f"Check DBF and encoding · {exc}")
        fields, rows = [], {}
    features = []
    skipped = []
    outside = 0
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
            entry = dict(id=number, geometry=mapping(geom), attrs=attrs, bounds=geom.bounds)
            if polygon:
                parts = geom.geoms if geom.geom_type == "MultiPolygon" else [geom]
                entry["area"] = sum(abs(GEOD.geometry_area_perimeter(orient(p))[0]) for p in parts)
            if footprint is not None and not footprint.intersects(geom):
                outside += 1
            features.append(entry)
    if not features:
        raise ValueError("No usable records. Check geometry and CRS.")
    if skipped:
        listed = ", ".join(f"#{n}" for n in skipped[:8]) + (" …" if len(skipped) > 8 else "")
        warnings.append(f"{len(skipped)} empty, deleted or invalid records skipped · {listed}")
    bounds = [op(f["bounds"][i] for f in features) for i, op in enumerate([min, min, max, max])]
    values = source.values
    if values is None:
        values = [name for name in fields if name.lower().startswith("vari")][:2]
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
