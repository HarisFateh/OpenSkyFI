"""Streaming semantic CityGML roof extraction for OpenSkyFI.

The exporter measures geometry only. It does not infer structural capacity,
public access, aviation approval, or vertiport suitability.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

import h3
from pyproj import CRS, Transformer
from shapely.geometry import Polygon, mapping
from shapely.ops import transform as transform_geometry

CITYGML_CATALOGUE = (
    "https://avoindata.suomi.fi/data/en_GB/dataset/"
    "helsingin-3d-kaupunkimalli/resource/"
    "cd7ed6e8-fd77-4319-bc67-692f7dfc43de"
)
SOURCE_URL = (
    "https://3d.hel.ninja/data/citygml/"
    "Helsinki3D_CityGML_Kalasatama_20190326.zip"
)
ATTRIBUTION = "City of Helsinki"
LICENSE = "CC-BY-4.0"
VERTICAL_REFERENCE = "N2000"
UNIT_TAGS = {"Building", "BuildingPart"}


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def attr_local(element: ET.Element, wanted: str) -> str | None:
    for key, value in element.attrib.items():
        if local_name(key) == wanted:
            return value
    return None


def normalize_srs_name(value: str) -> str:
    match = re.search(r"EPSG(?::|::|/0/)(\d+)$", value, flags=re.IGNORECASE)
    return f"EPSG:{match.group(1)}" if match else value


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def triples_from_text(text: str | None, dimension: int) -> list[tuple]:
    if not text:
        return []
    values = [float(item) for item in text.replace(",", " ").split()]
    if dimension not in (2, 3) or len(values) % dimension:
        raise ValueError("invalid GML coordinate dimension or posList length")
    points = []
    for index in range(0, len(values), dimension):
        chunk = values[index:index + dimension]
        points.append((chunk[0], chunk[1], chunk[2] if dimension == 3 else None))
    return points


def parse_ring(ring: ET.Element) -> list[tuple]:
    pos_lists = [node for node in ring.iter() if local_name(node.tag) == "posList"]
    if pos_lists:
        if len(pos_lists) != 1:
            raise ValueError("multiple posList elements in one LinearRing are unsupported")
        node = pos_lists[0]
        dimension = int(attr_local(node, "srsDimension") or attr_local(ring, "srsDimension") or 3)
        points = triples_from_text(node.text, dimension)
    else:
        pos_nodes = [node for node in ring.iter() if local_name(node.tag) == "pos"]
        points = []
        for node in pos_nodes:
            values = [float(item) for item in (node.text or "").split()]
            dimension = int(attr_local(node, "srsDimension") or len(values))
            points.extend(triples_from_text(node.text, dimension))
    if len(points) < 3:
        raise ValueError("ring contains fewer than three positions")
    if points[0] != points[-1]:
        points.append(points[0])
    return points


def ring_area_vector(ring: list[tuple]) -> tuple[float, float, float] | None:
    if any(point[2] is None for point in ring):
        return None
    points = ring[:-1] if ring[0] == ring[-1] else ring
    nx = ny = nz = 0.0
    for index, point in enumerate(points):
        nxt = points[(index + 1) % len(points)]
        x, y, z = point
        xx, yy, zz = nxt
        nx += (y - yy) * (z + zz)
        ny += (z - zz) * (x + xx)
        nz += (x - xx) * (y + yy)
    return nx / 2.0, ny / 2.0, nz / 2.0


def vector_norm(vector: tuple[float, float, float]) -> float:
    return math.sqrt(sum(component * component for component in vector))


def polygon_source_bounds(polygon: ET.Element):
    points = []
    for node in polygon.iter():
        if local_name(node.tag) == "posList":
            dimension = int(attr_local(node, "srsDimension") or 3)
            points.extend(triples_from_text(node.text, dimension))
        elif local_name(node.tag) == "pos":
            values = [float(item) for item in (node.text or "").split()]
            dimension = int(attr_local(node, "srsDimension") or len(values))
            points.extend(triples_from_text(node.text, dimension))
    if not points:
        return None
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    zs = [point[2] for point in points if point[2] is not None]
    if not zs:
        return [min(xs), min(ys), 0.0, max(xs), max(ys), 0.0]
    return [min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)]


def ring_to_wgs84_3d(ring: list[tuple], transformer: Transformer):
    """Transform horizontal coordinates while preserving N2000 elevations."""
    coordinates = []
    for x, y, z in ring:
        if z is None:
            return None
        lon, lat = transformer.transform(x, y)
        coordinates.append((lon, lat, z))
    return coordinates


def polygon_metrics(polygon: ET.Element, transformer: Transformer, *,
                    h3_resolutions: tuple[int, ...], planarity_tolerance_m: float):
    exterior = next(
        (node for node in polygon.iter()
         if local_name(node.tag) in {"exterior", "outerBoundaryIs"}),
        None,
    )
    if exterior is None:
        raise ValueError("Polygon has no exterior ring")
    outer_ring = next(
        (node for node in exterior.iter()
         if local_name(node.tag) in {"LinearRing", "Ring"}),
        None,
    )
    if outer_ring is None:
        raise ValueError("Polygon exterior has no supported LinearRing")
    outer = parse_ring(outer_ring)

    holes = []
    for interior in (node for node in polygon.iter()
                     if local_name(node.tag) in {"interior", "innerBoundaryIs"}):
        ring_node = next(
            (node for node in interior.iter()
             if local_name(node.tag) in {"LinearRing", "Ring"}),
            None,
        )
        if ring_node is None:
            raise ValueError("Polygon interior has no supported LinearRing")
        holes.append(parse_ring(ring_node))

    z_values = (
        [point[2] for ring in [outer, *holes] for point in ring[:-1]]
        if all(point[2] is not None for ring in [outer, *holes] for point in ring[:-1])
        else []
    )
    polygon_xy = Polygon(
        [(point[0], point[1]) for point in outer],
        [[(point[0], point[1]) for point in ring] for ring in holes],
    )
    if polygon_xy.is_empty or not polygon_xy.is_valid or polygon_xy.area <= 0:
        return {
            "geometry_status": "invalid_xy_polygon",
            "plan_area_m2": None, "surface_area_3d_m2": None,
            "roof_slope_deg": None, "downslope_aspect_deg": None,
            "planarity_max_abs_dev_m": None,
            "z_min_m": min(z_values) if z_values else None,
            "z_max_m": max(z_values) if z_values else None,
            "centroid_lon": None, "centroid_lat": None,
            "h3_cells": {}, "geometry_wgs84": None,
            "geometry_wgs84_3d": None,
        }

    plan_area = float(polygon_xy.area)
    outer_vector = ring_area_vector(outer)
    all_points = [point for ring in [outer, *holes] for point in ring[:-1]]
    surface_area = slope = aspect = planarity_max = None
    geometry_status = "valid_2d_only"

    if outer_vector is not None:
        normal_length = vector_norm(outer_vector)
        if normal_length > 0:
            normal = tuple(component / normal_length for component in outer_vector)
            if normal[2] < 0:
                normal = tuple(-component for component in normal)
            anchor = outer[0]
            deviations = [
                abs((point[0] - anchor[0]) * normal[0]
                    + (point[1] - anchor[1]) * normal[1]
                    + (point[2] - anchor[2]) * normal[2])
                for point in all_points
            ]
            planarity_max = max(deviations, default=0.0)
            if planarity_max <= planarity_tolerance_m:
                hole_areas = []
                for ring in holes:
                    vector = ring_area_vector(ring)
                    hole_areas.append(vector_norm(vector) if vector else 0.0)
                candidate_area = normal_length - sum(hole_areas)
                if candidate_area > 0:
                    surface_area = candidate_area
                    slope = math.degrees(
                        math.atan2(math.hypot(normal[0], normal[1]), normal[2])
                    )
                    if slope >= 0.1:
                        aspect = math.degrees(math.atan2(normal[0], normal[1])) % 360.0
                    geometry_status = "valid_planar_3d"
                else:
                    geometry_status = "invalid_3d_area"
            else:
                geometry_status = "non_planar_3d_polygon"

    centroid = polygon_xy.centroid
    lon, lat = transformer.transform(centroid.x, centroid.y)
    if not (math.isfinite(lon) and math.isfinite(lat) and -180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError("polygon centroid transforms outside valid WGS84 longitude/latitude")
    wgs84 = transform_geometry(transformer.transform, polygon_xy)
    wgs84_3d = None
    if z_values:
        rings_3d = [ring_to_wgs84_3d(ring, transformer) for ring in [outer, *holes]]
        if all(ring is not None for ring in rings_3d):
            polygon_3d = Polygon(rings_3d[0], rings_3d[1:])
            if not polygon_3d.is_empty and polygon_3d.is_valid:
                wgs84_3d = mapping(polygon_3d)
    cells = {
        str(resolution): h3.latlng_to_cell(lat, lon, resolution)
        for resolution in h3_resolutions
    }
    return {
        "geometry_status": geometry_status,
        "plan_area_m2": plan_area,
        "surface_area_3d_m2": surface_area,
        "roof_slope_deg": slope,
        "downslope_aspect_deg": aspect,
        "planarity_max_abs_dev_m": planarity_max,
        "z_min_m": min(z_values) if z_values else None,
        "z_max_m": max(z_values) if z_values else None,
        "centroid_lon": lon, "centroid_lat": lat,
        "h3_cells": cells,
        "geometry_wgs84": mapping(wgs84),
        "geometry_wgs84_3d": wgs84_3d,
    }


def collect_roof_surfaces(unit: ET.Element) -> list[ET.Element]:
    roofs = []

    def visit(node: ET.Element):
        for child in list(node):
            name = local_name(child.tag)
            if name in UNIT_TAGS:
                continue
            if name == "RoofSurface":
                roofs.append(child)
            else:
                visit(child)

    visit(unit)
    return roofs


def write_jsonl(path: Path, rows: list[dict]):
    with path.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")


def extract_citygml(
    input_path: str | Path,
    output_dir: str | Path,
    *,
    source_crs: str = "EPSG:3879",
    vertical_crs: str = VERTICAL_REFERENCE,
    h3_resolutions: tuple[int, ...] = (9, 10),
    planarity_tolerance_m: float = 0.05,
    source_archive: str | Path | None = None,
    expected_gml_sha256: str | None = None,
    expected_archive_sha256: str | None = None,
):
    source = Path(input_path)
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    if not source.is_file():
        raise FileNotFoundError(source)
    if not h3_resolutions or any(res < 0 or res > 15 for res in h3_resolutions):
        raise ValueError("H3 resolutions must be between 0 and 15")
    if planarity_tolerance_m <= 0:
        raise ValueError("planarity tolerance must be positive")

    gml_sha = sha256_file(source)
    if expected_gml_sha256 and gml_sha.lower() != expected_gml_sha256.lower():
        raise ValueError("GML SHA-256 does not match the supplied expected checksum")
    archive_sha = None
    if source_archive:
        archive_sha = sha256_file(Path(source_archive))
        if expected_archive_sha256 and archive_sha.lower() != expected_archive_sha256.lower():
            raise ValueError("ZIP SHA-256 does not match the supplied expected checksum")

    expected = CRS.from_user_input(source_crs)
    transformer = Transformer.from_crs(expected, "EPSG:4326", always_xy=True)
    source_srs_names = Counter()
    unit_id_counts = Counter()
    surface_id_counts = Counter()
    building_rows = []
    surface_rows = []
    h3_bins = {
        resolution: defaultdict(lambda: {
            "building_keys": set(), "roof_surface_keys": set(),
            "polygon_count": 0, "plan_area_m2": 0.0,
            "surface_area_3d_m2": 0.0, "surface_area_known_count": 0,
            "slope_area_sum": 0.0, "slope_area_weight": 0.0, "slopes": [],
        })
        for resolution in h3_resolutions
    }
    counts = Counter()
    parse_error_samples = []
    roof_bounds = [math.inf, math.inf, math.inf, -math.inf, -math.inf, -math.inf]
    feature_path = output / "roof_polygons.geojson"
    feature_3d_path = output / "roof_polygons_3d.geojson"
    feature_stream = feature_path.open("w", encoding="utf-8")
    feature_3d_stream = feature_3d_path.open("w", encoding="utf-8")
    feature_stream.write('{"type":"FeatureCollection","name":"OpenSkyFI Helsinki roof polygons","features":[\n')
    feature_3d_stream.write('{"type":"FeatureCollection","name":"OpenSkyFI Helsinki 3D roof polygons","features":[\n')
    first_feature = True
    first_feature_3d = True
    member_index = 0
    unit_sequence = 0

    def emit_feature(feature, three_d=False):
        nonlocal first_feature, first_feature_3d
        stream = feature_3d_stream if three_d else feature_stream
        first = first_feature_3d if three_d else first_feature
        if not first:
            stream.write(",\n")
        json.dump(feature, stream, ensure_ascii=False, allow_nan=False)
        if three_d:
            first_feature_3d = False
        else:
            first_feature = False

    def process_unit(unit, parent_key, root_building_key, current_member):
        nonlocal unit_sequence
        unit_sequence += 1
        unit_type = local_name(unit.tag)
        source_unit_id = attr_local(unit, "id")
        if source_unit_id:
            unit_id_counts[source_unit_id] += 1
            suffix = unit_id_counts[source_unit_id]
            unit_key = source_unit_id if suffix == 1 else f"{source_unit_id}__duplicate_{suffix}"
            if suffix > 1:
                counts["duplicate_building_gml_ids"] += 1
        else:
            unit_key = f"member_{current_member:06d}_unit_{unit_sequence:06d}"
            counts["missing_building_gml_ids"] += 1
        asset_building_key = root_building_key or unit_key

        roofs = collect_roof_surfaces(unit)
        building_plan = 0.0
        building_surface = 0.0
        building_surface_known = False
        building_slopes = []
        building_z = []
        polygon_count = 0
        valid_polygon_count = 0

        for roof_index, roof in enumerate(roofs, start=1):
            source_surface_id = attr_local(roof, "id")
            if source_surface_id:
                surface_id_counts[source_surface_id] += 1
                surface_suffix = surface_id_counts[source_surface_id]
                surface_key = (
                    source_surface_id if surface_suffix == 1
                    else f"{source_surface_id}__duplicate_{surface_suffix}"
                )
                if surface_suffix > 1:
                    counts["duplicate_roof_gml_ids"] += 1
            else:
                surface_key = f"{unit_key}:roof:{roof_index:04d}"
                counts["missing_roof_gml_ids"] += 1

            roof_plan = 0.0
            roof_surface = 0.0
            roof_surface_known = False
            roof_slopes = []
            roof_polygon_total = 0
            roof_polygon_valid = 0
            polygons = [node for node in roof.iter() if local_name(node.tag) == "Polygon"]

            for polygon_index, polygon in enumerate(polygons, start=1):
                polygon_count += 1
                roof_polygon_total += 1
                counts["roof_polygons"] += 1
                try:
                    metrics = polygon_metrics(
                        polygon, transformer,
                        h3_resolutions=h3_resolutions,
                        planarity_tolerance_m=planarity_tolerance_m,
                    )
                    ext = polygon_source_bounds(polygon)
                except (ValueError, TypeError, OverflowError) as error:
                    counts["polygon_parse_errors"] += 1
                    if len(parse_error_samples) < 5:
                        parse_error_samples.append(str(error))
                    metrics = {
                        "geometry_status": "parse_error",
                        "plan_area_m2": None, "surface_area_3d_m2": None,
                        "roof_slope_deg": None, "downslope_aspect_deg": None,
                        "planarity_max_abs_dev_m": None,
                        "z_min_m": None, "z_max_m": None,
                        "centroid_lon": None, "centroid_lat": None,
                        "h3_cells": {}, "geometry_wgs84": None,
                        "geometry_wgs84_3d": None,
                        "error": str(error),
                    }
                    ext = None

                if metrics["geometry_status"] in {"valid_planar_3d", "valid_2d_only", "non_planar_3d_polygon"}:
                    valid_polygon_count += 1
                    roof_polygon_valid += 1
                else:
                    counts["invalid_or_unparsed_roof_polygons"] += 1
                if metrics["geometry_status"] == "non_planar_3d_polygon":
                    counts["non_planar_roof_polygons"] += 1
                if metrics["geometry_status"] == "valid_2d_only":
                    counts["roof_polygons_without_z"] += 1

                plan_area = metrics["plan_area_m2"] or 0.0
                surface_area = metrics["surface_area_3d_m2"]
                slope = metrics["roof_slope_deg"]
                roof_plan += plan_area
                building_plan += plan_area
                if surface_area is not None:
                    roof_surface += surface_area
                    building_surface += surface_area
                    roof_surface_known = True
                    building_surface_known = True
                if slope is not None:
                    roof_slopes.append(slope)
                    building_slopes.append(slope)
                if metrics["z_min_m"] is not None:
                    building_z.extend([metrics["z_min_m"], metrics["z_max_m"]])

                if ext:
                    for axis in range(3):
                        roof_bounds[axis] = min(roof_bounds[axis], ext[axis])
                        roof_bounds[axis + 3] = max(roof_bounds[axis + 3], ext[axis + 3])

                polygon_key = f"{surface_key}:polygon:{polygon_index:04d}"
                properties = {
                    "roof_polygon_key": polygon_key,
                    "roof_surface_key": surface_key,
                    "source_roof_gml_id": source_surface_id,
                    "building_key": asset_building_key,
                    "building_unit_key": unit_key,
                    "parent_unit_key": parent_key,
                    "source_building_gml_id": source_unit_id,
                    "unit_type": unit_type,
                    "geometry_status": metrics["geometry_status"],
                    "plan_area_m2": metrics["plan_area_m2"],
                    "surface_area_3d_m2": metrics["surface_area_3d_m2"],
                    "roof_slope_deg": metrics["roof_slope_deg"],
                    "downslope_aspect_deg": metrics["downslope_aspect_deg"],
                    "planarity_max_abs_dev_m": metrics["planarity_max_abs_dev_m"],
                    "z_min_m": metrics["z_min_m"],
                    "z_max_m": metrics["z_max_m"],
                    "vertical_crs": vertical_crs,
                    "centroid_lon": metrics["centroid_lon"],
                    "centroid_lat": metrics["centroid_lat"],
                    **{f"h3_r{resolution}": metrics["h3_cells"].get(str(resolution))
                       for resolution in h3_resolutions},
                }
                if metrics["geometry_wgs84"] is not None:
                    emit_feature({
                        "type": "Feature", "id": polygon_key,
                        "geometry": metrics["geometry_wgs84"],
                        "properties": properties,
                    })
                    counts["exported_roof_polygons"] += 1
                if metrics.get("geometry_wgs84_3d") is not None:
                    emit_feature({
                        "type": "Feature", "id": polygon_key,
                        "geometry": metrics["geometry_wgs84_3d"],
                        "properties": properties,
                    }, three_d=True)
                    counts["exported_roof_polygons_3d"] += 1

                if metrics["centroid_lon"] is not None:
                    for resolution in h3_resolutions:
                        cell = metrics["h3_cells"][str(resolution)]
                        bucket = h3_bins[resolution][cell]
                        bucket["building_keys"].add(asset_building_key)
                        bucket["roof_surface_keys"].add(surface_key)
                        bucket["polygon_count"] += 1
                        bucket["plan_area_m2"] += plan_area
                        if surface_area is not None:
                            bucket["surface_area_3d_m2"] += surface_area
                            bucket["surface_area_known_count"] += 1
                        if slope is not None and plan_area > 0:
                            bucket["slope_area_sum"] += slope * plan_area
                            bucket["slope_area_weight"] += plan_area
                            bucket["slopes"].append(slope)

            surface_rows.append({
                "roof_surface_key": surface_key,
                "source_roof_gml_id": source_surface_id,
                "building_key": asset_building_key,
                "building_unit_key": unit_key,
                "source_building_gml_id": source_unit_id,
                "unit_type": unit_type,
                "polygon_count": roof_polygon_total,
                "valid_polygon_count": roof_polygon_valid,
                "roof_plan_area_m2": round(roof_plan, 3),
                "roof_surface_area_3d_m2": round(roof_surface, 3) if roof_surface_known else None,
                "median_roof_slope_deg": round(median(roof_slopes), 3) if roof_slopes else None,
                "geometry_origin": "semantic_CityGML_RoofSurface",
                "operational_approval": False,
            })

        building_rows.append({
            "building_key": unit_key,
            "root_building_key": asset_building_key,
            "source_building_gml_id": source_unit_id,
            "unit_type": unit_type,
            "parent_unit_key": parent_key,
            "roof_surface_count": len(roofs),
            "roof_polygon_count": polygon_count,
            "valid_roof_polygon_count": valid_polygon_count,
            "roof_plan_area_m2": round(building_plan, 3),
            "roof_surface_area_3d_m2": round(building_surface, 3) if building_surface_known else None,
            "median_roof_slope_deg": round(median(building_slopes), 3) if building_slopes else None,
            "min_roof_elevation_m": round(min(building_z), 3) if building_z else None,
            "max_roof_elevation_m": round(max(building_z), 3) if building_z else None,
            "vertical_crs": vertical_crs,
            "geometry_origin": "semantic_CityGML",
            "operational_approval": False,
        })

    def walk_units(node, parent_key, root_building_key, current_member):
        current_parent = parent_key
        current_root = root_building_key
        if local_name(node.tag) in UNIT_TAGS:
            process_unit(node, parent_key, root_building_key, current_member)
            current_parent = building_rows[-1]["building_key"]
            current_root = building_rows[-1]["root_building_key"]
        for child in list(node):
            walk_units(child, current_parent, current_root, current_member)

    try:
        for event, element in ET.iterparse(source, events=("start", "end")):
            if event == "start":
                for key, value in element.attrib.items():
                    if local_name(key) == "srsName":
                        source_srs_names[value] += 1
                continue
            if local_name(element.tag) == "cityObjectMember":
                member_index += 1
                counts["city_object_members"] += 1
                walk_units(element, None, None, member_index)
                element.clear()
    finally:
        feature_stream.write("\n]}\n")
        feature_stream.close()
        feature_3d_stream.write("\n]}\n")
        feature_3d_stream.close()

    normalized_srs = {normalize_srs_name(name) for name in source_srs_names}
    for observed in normalized_srs:
        try:
            if not CRS.from_user_input(observed).equals(expected):
                raise ValueError(
                    f"CityGML srsName {observed!r} does not match requested {source_crs!r}"
                )
        except Exception as error:
            if isinstance(error, ValueError):
                raise
            raise ValueError(f"Cannot interpret CityGML srsName {observed!r}") from error

    if not building_rows or not surface_rows or counts["exported_roof_polygons"] == 0:
        raise ValueError(
            "No semantic roof polygons could be extracted: "
            f"building_units={len(building_rows)}, roof_surfaces={len(surface_rows)}, "
            f"roof_polygons={counts['roof_polygons']}, "
            f"exported={counts['exported_roof_polygons']}, "
            f"parse_errors={counts['polygon_parse_errors']}, "
            f"examples={parse_error_samples}"
        )

    write_jsonl(output / "buildings.jsonl", building_rows)
    write_jsonl(output / "roof_surfaces.jsonl", surface_rows)

    h3_outputs = {}
    for resolution, bins in h3_bins.items():
        rows = []
        for cell, bucket in sorted(bins.items()):
            rows.append({
                "cell_id": cell,
                "h3_resolution": resolution,
                "building_count": len(bucket["building_keys"]),
                "roof_surface_count": len(bucket["roof_surface_keys"]),
                "roof_polygon_count": bucket["polygon_count"],
                "roof_plan_area_m2": round(bucket["plan_area_m2"], 3),
                "roof_surface_area_3d_m2": round(bucket["surface_area_3d_m2"], 3),
                "known_3d_surface_polygon_count": bucket["surface_area_known_count"],
                "mean_roof_slope_area_weighted_deg": (
                    round(bucket["slope_area_sum"] / bucket["slope_area_weight"], 3)
                    if bucket["slope_area_weight"] else None
                ),
                "median_roof_slope_deg": (
                    round(median(bucket["slopes"]), 3) if bucket["slopes"] else None
                ),
                "data_origin": "real_derived_CityGML_roof_geometry",
                "operational_approval": False,
            })
        path = output / f"h3_roof_metrics_r{resolution}.json"
        path.write_text(json.dumps({
            "schema_version": "1.0",
            "dataset": "Kalasatama semantic roof geometry H3 aggregates",
            "h3_resolution": resolution,
            "source_crs": source_crs,
            "vertical_crs": vertical_crs,
            "source_vintage": "2019-03-26",
            "source_license": LICENSE,
            "attribution": ATTRIBUTION,
            "not_citywide": True,
            "does_not_establish_site_feasibility": True,
            "cells": rows,
        }, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")
        h3_outputs[str(resolution)] = {"cell_count": len(rows), "file": path.name}

    valid_bounds = all(math.isfinite(value) for value in roof_bounds)
    manifest = {
        "schema_version": "1.0",
        "dataset": "Helsinki Kalasatama semantic CityGML roof geometry pilot",
        "source_url": SOURCE_URL,
        "catalogue_url": CITYGML_CATALOGUE,
        "source_vintage": "2019-03-26",
        "retrieved_file": source.name,
        "source_archive_sha256": archive_sha,
        "source_gml_sha256": gml_sha,
        "source_crs": source_crs,
        "source_srs_names_observed": dict(source_srs_names),
        "vertical_crs": vertical_crs,
        "vertical_reference_note": "N2000 as specified by City of Helsinki Helsinki 3D urban data model metadata",
        "license": LICENSE,
        "attribution": ATTRIBUTION,
        "counts": {
            "city_object_members": member_index,
            "building_units": len(building_rows),
            "buildings": sum(row["unit_type"] == "Building" for row in building_rows),
            "building_parts": sum(row["unit_type"] == "BuildingPart" for row in building_rows),
            "roof_surfaces": len(surface_rows),
            "roof_polygons": counts["roof_polygons"],
            "exported_roof_polygons": counts["exported_roof_polygons"],
            "exported_roof_polygons_3d": counts["exported_roof_polygons_3d"],
            "invalid_or_unparsed_roof_polygons": counts["invalid_or_unparsed_roof_polygons"],
            "non_planar_roof_polygons": counts["non_planar_roof_polygons"],
            "roof_polygons_without_z": counts["roof_polygons_without_z"],
            "polygon_parse_errors": counts["polygon_parse_errors"],
            "missing_building_gml_ids": counts["missing_building_gml_ids"],
            "duplicate_building_gml_ids": counts["duplicate_building_gml_ids"],
            "missing_roof_gml_ids": counts["missing_roof_gml_ids"],
            "duplicate_roof_gml_ids": counts["duplicate_roof_gml_ids"],
        },
        "roof_geometry_bounds_source_crs": (
            [round(value, 3) for value in roof_bounds] if valid_bounds else None
        ),
        "planarity_tolerance_m": planarity_tolerance_m,
        "h3_outputs": h3_outputs,
        "outputs": [
            "buildings.jsonl", "roof_surfaces.jsonl", "roof_polygons.geojson",
            "roof_polygons_3d.geojson",
            *[f"h3_roof_metrics_r{resolution}.json" for resolution in h3_resolutions],
        ],
        "limitations": [
            "This is a 2019 Kalasatama pilot, not a current citywide inventory.",
            "Roof geometry does not establish structural load capacity or safe landing area.",
            "Airspace, obstacle clearance, ownership, access, noise and regulatory checks are separate.",
            "roof_polygons.geojson is 2D WGS84 for broad compatibility; roof_polygons_3d.geojson preserves N2000 elevations as third coordinates.",
            "The 3D export contains semantic roof surfaces, not complete building solids.",
            "Building-part identifiers and missing or duplicate source IDs are preserved and flagged.",
        ],
        "operational_approval": False,
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def main():
    parser = argparse.ArgumentParser(
        description="Extract semantic Helsinki CityGML roof surfaces and H3 evidence"
    )
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--source-crs", default="EPSG:3879")
    parser.add_argument("--vertical-crs", default=VERTICAL_REFERENCE)
    parser.add_argument("--h3-resolutions", default="9,10")
    parser.add_argument("--planarity-tolerance-m", type=float, default=0.05)
    parser.add_argument("--source-archive")
    parser.add_argument("--expected-gml-sha256")
    parser.add_argument("--expected-archive-sha256")
    args = parser.parse_args()
    resolutions = tuple(int(value) for value in args.h3_resolutions.split(","))
    result = extract_citygml(
        args.input, args.output_dir,
        source_crs=args.source_crs,
        vertical_crs=args.vertical_crs,
        h3_resolutions=resolutions,
        planarity_tolerance_m=args.planarity_tolerance_m,
        source_archive=args.source_archive,
        expected_gml_sha256=args.expected_gml_sha256,
        expected_archive_sha256=args.expected_archive_sha256,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
