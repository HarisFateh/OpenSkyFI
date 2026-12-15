"""Aggregate roof-surface screening units into building-level roof candidates.

The output geometry is the union of mapped roof surfaces only. It is not a
building footprint, complete building solid, usable landing area or approval.
Metric area is taken only from positive source measurements; no area is
calculated from longitude/latitude coordinates.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from shapely.geometry import mapping, shape
from shapely.ops import unary_union


LIMITATIONS = [
    "Building geometry is the union of available roof-surface polygons, not a building footprint or complete 3D building solid.",
    "No area is calculated from WGS84 longitude/latitude coordinates.",
    "Known area sums include only positive source measurements; unknown values are never replaced with zero.",
    "Roof-surface slope summaries are summaries of surface-level median slopes, not a structural or landing-surface assessment.",
    "No structural capacity, access, ownership, airspace, obstacle clearance, noise approval or operational safety is inferred.",
    "The source is the 2019 Kalasatama pilot and is not a current citywide inventory.",
]


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as error:
                raise ValueError(f"{path}:{line_number}: invalid JSONL") from error
    return rows


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _positive_area(value, field: str, candidate_id: str) -> float | None:
    """Return a positive measured area; zero is treated as unknown."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{candidate_id}: non-numeric {field}") from error
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"{candidate_id}: invalid {field}")
    return number if number > 0 else None


def _valid_slope(value, candidate_id: str) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{candidate_id}: non-numeric median_roof_slope_deg") from error
    if not math.isfinite(number) or not 0 <= number <= 90:
        raise ValueError(f"{candidate_id}: median_roof_slope_deg outside [0,90]")
    return number


def _unique_values(rows: list[dict], field: str) -> list[str]:
    return sorted({
        str(row[field])
        for row in rows
        if row.get(field) not in (None, "")
    })


def build_building_roof_candidates(
    input_dir: str | Path,
    output_dir: str | Path,
) -> dict:
    source = Path(input_dir)
    output = Path(output_dir)
    if source.resolve() == output.resolve():
        raise ValueError("Building-level outputs must use a separate directory")

    required = {
        "summary": source / "summary.json",
        "qa": source / "qa_report.json",
        "geojson": source / "roof_surface_candidates.geojson",
        "jsonl": source / "roof_surface_candidates.jsonl",
    }
    missing = [str(path) for path in required.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError("Missing rooftop candidate inputs: " + ", ".join(missing))

    source_summary = json.loads(required["summary"].read_text(encoding="utf-8"))
    source_qa = json.loads(required["qa"].read_text(encoding="utf-8"))
    collection = json.loads(required["geojson"].read_text(encoding="utf-8"))
    rows = read_jsonl(required["jsonl"])

    if source_qa.get("qa_status") != "passed":
        raise ValueError("Source rooftop candidate QA must pass before building aggregation")
    if collection.get("type") != "FeatureCollection":
        raise ValueError("roof_surface_candidates.geojson must be a FeatureCollection")

    features = collection.get("features") or []
    if len(features) != len(rows):
        raise ValueError("GeoJSON feature count differs from JSONL row count")
    if len(features) != source_summary.get("candidate_count"):
        raise ValueError("GeoJSON feature count differs from candidate summary")

    row_by_id = {}
    for row in rows:
        candidate_id = str(row.get("candidate_id") or "")
        if not candidate_id or candidate_id in row_by_id:
            raise ValueError("JSONL contains a missing or duplicate candidate_id")
        row_by_id[candidate_id] = row

    groups: dict[str, list[tuple[dict, dict, object | None]]] = defaultdict(list)
    seen_candidate_ids = set()
    seen_surface_keys = set()

    for index, feature in enumerate(features):
        props = feature.get("properties") or {}
        candidate_id = str(props.get("candidate_id") or feature.get("id") or "")
        surface_key = str(props.get("roof_surface_key") or "")
        building_key = str(props.get("building_key") or "")
        if not candidate_id or candidate_id in seen_candidate_ids:
            raise ValueError(f"Feature {index} has a missing or duplicate candidate_id")
        if not surface_key or surface_key in seen_surface_keys:
            raise ValueError(f"{candidate_id}: missing or duplicate roof_surface_key")
        if not building_key:
            raise ValueError(f"{candidate_id}: missing building_key")
        if feature.get("id") != candidate_id:
            raise ValueError(f"{candidate_id}: feature ID is inconsistent")
        if candidate_id not in row_by_id:
            raise ValueError(f"{candidate_id}: candidate is absent from JSONL")
        if row_by_id[candidate_id].get("building_key") != building_key:
            raise ValueError(f"{candidate_id}: building_key differs between GeoJSON and JSONL")
        if row_by_id[candidate_id].get("roof_surface_key") != surface_key:
            raise ValueError(f"{candidate_id}: roof_surface_key differs between GeoJSON and JSONL")

        seen_candidate_ids.add(candidate_id)
        seen_surface_keys.add(surface_key)

        geometry = feature.get("geometry")
        parsed_geometry = None
        if geometry is not None:
            try:
                parsed_geometry = shape(geometry)
            except Exception as error:
                raise ValueError(
                    f"{candidate_id}: cannot parse roof geometry ({type(error).__name__})"
                ) from error
            if (
                parsed_geometry.is_empty
                or not parsed_geometry.is_valid
                or parsed_geometry.geom_type not in {"Polygon", "MultiPolygon"}
            ):
                raise ValueError(f"{candidate_id}: roof geometry is empty, invalid or non-polygonal")
            if props.get("geometry_state") == "geometry_unavailable":
                raise ValueError(f"{candidate_id}: geometry exists but state says unavailable")
        elif props.get("geometry_state") != "geometry_unavailable":
            raise ValueError(f"{candidate_id}: null geometry has inconsistent geometry_state")

        groups[building_key].append((feature, props, parsed_geometry))

    output_features = []
    output_rows = []
    global_missing_measurements = Counter()
    building_geometry_counts = Counter()
    total_roof_surfaces = 0
    total_source_polygons = 0
    total_valid_polygons = 0
    total_joined_polygons = 0
    errors = []
    warnings = []

    for building_key in sorted(groups):
        items = groups[building_key]
        props_rows = [item[1] for item in items]
        candidate_ids = [str(props["candidate_id"]) for props in props_rows]
        geometries = [item[2] for item in items if item[2] is not None]

        roof_surface_count = len(items)
        surfaces_with_geometry = len(geometries)
        surfaces_without_geometry = roof_surface_count - surfaces_with_geometry
        partial_surface_count = sum(
            props.get("geometry_state") == "partial_2d_geometry"
            for props in props_rows
        )

        polygon_count = sum(int(props.get("polygon_count") or 0) for props in props_rows)
        valid_polygon_count = sum(
            int(props.get("valid_polygon_count") or 0) for props in props_rows
        )
        joined_polygon_count = sum(
            int(props.get("joined_polygon_count") or 0) for props in props_rows
        )
        if min(polygon_count, valid_polygon_count, joined_polygon_count) < 0:
            errors.append(f"{building_key}: polygon counts cannot be negative")
        if valid_polygon_count > polygon_count or joined_polygon_count > valid_polygon_count:
            errors.append(f"{building_key}: inconsistent source/valid/joined polygon counts")

        merged = None
        geometry_issue = None
        if geometries:
            try:
                merged = unary_union(geometries)
            except Exception as error:
                geometry_issue = "union_error:" + type(error).__name__
                errors.append(f"{building_key}: roof geometry union failed ({type(error).__name__})")
            if merged is not None and (
                merged.is_empty
                or not merged.is_valid
                or merged.geom_type not in {"Polygon", "MultiPolygon"}
            ):
                geometry_issue = "union_not_valid_polygonal_geometry"
                errors.append(f"{building_key}: roof geometry union is not valid polygonal geometry")
                merged = None

        if merged is None:
            geometry_state = "geometry_unavailable"
            building_geometry_counts["without_geometry"] += 1
        elif surfaces_without_geometry or partial_surface_count or joined_polygon_count < polygon_count:
            geometry_state = "partial_roof_geometry"
            building_geometry_counts["partial_geometry"] += 1
        else:
            geometry_state = "complete_roof_geometry"
            building_geometry_counts["complete_geometry"] += 1

        plan_areas = []
        surface_areas = []
        slopes = []
        area_weighted_slopes = []
        for feature, props, geometry in items:
            candidate_id = str(props["candidate_id"])
            plan_area = _positive_area(
                props.get("roof_plan_area_m2"), "roof_plan_area_m2", candidate_id
            )
            surface_area = _positive_area(
                props.get("roof_surface_area_3d_m2"),
                "roof_surface_area_3d_m2",
                candidate_id,
            )
            slope = _valid_slope(props.get("median_roof_slope_deg"), candidate_id)

            if plan_area is None:
                global_missing_measurements["roof_plan_area_m2"] += 1
            else:
                plan_areas.append(plan_area)
            if surface_area is None:
                global_missing_measurements["roof_surface_area_3d_m2"] += 1
            else:
                surface_areas.append(surface_area)
            if slope is None:
                global_missing_measurements["median_roof_slope_deg"] += 1
            else:
                slopes.append(slope)
                if plan_area is not None:
                    area_weighted_slopes.append((slope, plan_area))

        for field in ("roof_plan_area_m2", "roof_surface_area_3d_m2", "median_roof_slope_deg"):
            missing_count = sum(
                1
                for _, props, _ in items
                if (
                    _positive_area(props.get(field), field, str(props["candidate_id"])) is None
                    if field != "median_roof_slope_deg"
                    else _valid_slope(props.get(field), str(props["candidate_id"])) is None
                )
            )
            global_missing_measurements[field] += 0
            if missing_count:
                # The per-building counts are included below; this branch is intentionally
                # only used to retain a clear, explicit missing-evidence state.
                pass

        plan_area_sum = sum(plan_areas) if plan_areas else None
        surface_area_sum = sum(surface_areas) if surface_areas else None
        slope_weight = sum(weight for _, weight in area_weighted_slopes)
        weighted_slope = (
            sum(value * weight for value, weight in area_weighted_slopes) / slope_weight
            if slope_weight > 0
            else None
        )

        geometry_completeness = (
            joined_polygon_count / polygon_count if polygon_count > 0 else None
        )
        surface_geometry_coverage = (
            surfaces_with_geometry / roof_surface_count if roof_surface_count else None
        )
        if merged is not None:
            centroid = merged.centroid
            geometry_mapping = mapping(merged)
            centroid_lon = round(centroid.x, 8)
            centroid_lat = round(centroid.y, 8)
        else:
            geometry_mapping = None
            centroid_lon = None
            centroid_lat = None

        missing_measurements = {
            "roof_plan_area_m2": roof_surface_count - len(plan_areas),
            "roof_surface_area_3d_m2": roof_surface_count - len(surface_areas),
            "median_roof_slope_deg": roof_surface_count - len(slopes),
        }
        source_vintages = _unique_values(props_rows, "source_vintage")
        source_licenses = _unique_values(props_rows, "source_license")
        source_crs_values = _unique_values(props_rows, "source_crs")
        vertical_crs_values = _unique_values(props_rows, "vertical_crs")
        if len(source_vintages) > 1:
            errors.append(f"{building_key}: roof surfaces have mixed source vintages")
        if len(source_licenses) > 1:
            errors.append(f"{building_key}: roof surfaces have mixed source licences")
        if len(source_crs_values) > 1 or len(vertical_crs_values) > 1:
            errors.append(f"{building_key}: roof surfaces have mixed CRS metadata")

        building_props = {
            "candidate_id": "building_roof:" + building_key,
            "candidate_type": "building_roof_screening_unit",
            "building_key": building_key,
            "source_building_gml_ids": _unique_values(props_rows, "source_building_gml_id"),
            "building_unit_keys": _unique_values(props_rows, "building_unit_key"),
            "unit_types": _unique_values(props_rows, "unit_type"),
            "roof_surface_keys": sorted(str(props["roof_surface_key"]) for props in props_rows),
            "source_roof_gml_ids": _unique_values(props_rows, "source_roof_gml_id"),
            "roof_surface_count": roof_surface_count,
            "roof_surface_count_with_geometry": surfaces_with_geometry,
            "roof_surface_count_without_geometry": surfaces_without_geometry,
            "roof_surface_count_with_partial_geometry": partial_surface_count,
            "source_roof_polygon_count": polygon_count,
            "valid_source_roof_polygon_count": valid_polygon_count,
            "joined_roof_polygon_count": joined_polygon_count,
            "geometry_completeness": (
                round(geometry_completeness, 6)
                if geometry_completeness is not None
                else None
            ),
            "roof_surface_geometry_coverage": (
                round(surface_geometry_coverage, 6)
                if surface_geometry_coverage is not None
                else None
            ),
            "geometry_state": geometry_state,
            "geometry_issue": geometry_issue,
            "roof_plan_area_m2_known_sum": (
                round(plan_area_sum, 3) if plan_area_sum is not None else None
            ),
            "roof_plan_area_known_surface_count": len(plan_areas),
            "roof_surface_area_3d_m2_known_sum": (
                round(surface_area_sum, 3) if surface_area_sum is not None else None
            ),
            "roof_surface_area_3d_known_surface_count": len(surface_areas),
            "median_of_surface_median_roof_slopes_deg": (
                round(median(slopes), 3) if slopes else None
            ),
            "minimum_surface_median_roof_slope_deg": min(slopes) if slopes else None,
            "maximum_surface_median_roof_slope_deg": max(slopes) if slopes else None,
            "area_weighted_mean_of_surface_median_slopes_deg": (
                round(weighted_slope, 3) if weighted_slope is not None else None
            ),
            "area_weighted_slope_method": (
                "surface median slopes weighted by known positive roof plan area"
            ),
            "measurement_coverage": {
                field: {
                    "known_surface_count": roof_surface_count - missing_count,
                    "missing_surface_count": missing_count,
                    "coverage_ratio": round(
                        (roof_surface_count - missing_count) / roof_surface_count, 6
                    ),
                }
                for field, missing_count in missing_measurements.items()
            },
            "geometry_origin": "union_of_semantic_CityGML_RoofSurface_polygons",
            "geometry_semantics": (
                "2D union of available roof-surface polygons; not a building footprint"
            ),
            "source_vintage": source_vintages[0] if source_vintages else None,
            "source_license": source_licenses[0] if source_licenses else None,
            "attribution": _unique_values(props_rows, "attribution")[0]
            if _unique_values(props_rows, "attribution")
            else None,
            "source_crs": source_crs_values[0] if source_crs_values else None,
            "vertical_crs": vertical_crs_values[0] if vertical_crs_values else None,
            "source_candidate_ids": sorted(candidate_ids),
            "site_assessment_status": "not_assessed",
            "operational_approval": False,
        }
        output_feature = {
            "type": "Feature",
            "id": building_props["candidate_id"],
            "geometry": geometry_mapping,
            "properties": building_props,
        }
        output_features.append(output_feature)
        output_rows.append({"candidate_id": building_props["candidate_id"], **building_props})

        total_roof_surfaces += roof_surface_count
        total_source_polygons += polygon_count
        total_valid_polygons += valid_polygon_count
        total_joined_polygons += joined_polygon_count

        if surfaces_without_geometry:
            warnings.append(
                f"{building_key}: {surfaces_without_geometry} roof surface(s) have no usable geometry"
            )
        if any(missing_measurements.values()):
            warnings.append(
                f"{building_key}: incomplete roof measurement coverage {missing_measurements}"
            )

    if total_roof_surfaces != len(features):
        errors.append("Building aggregation did not conserve the roof-surface count")
    if total_joined_polygons != source_qa.get("joined_polygon_count"):
        errors.append("Building aggregation joined-polygon total differs from source QA")
    if total_valid_polygons != source_qa.get("valid_source_polygon_count"):
        errors.append("Building aggregation valid-polygon total differs from source QA")
    if len(output_features) != len(groups):
        errors.append("Building candidate count differs from grouped building count")

    output.mkdir(parents=True, exist_ok=True)
    metadata = collection.get("metadata") or {}
    output_collection = {
        "type": "FeatureCollection",
        "name": "OpenSkyFI building-level roof screening units",
        "metadata": {
            "schema_version": "0.1.0",
            "source_dataset": metadata.get("source_dataset"),
            "source_vintage": source_summary.get("source_vintage"),
            "source_license": source_summary.get("source_license"),
            "attribution": metadata.get("attribution"),
            "geometry_crs": "OGC:CRS84",
            "source_crs": "EPSG:3879",
            "vertical_crs": "N2000",
            "geometry_semantics": (
                "union of available roof-surface polygons grouped by root building_key"
            ),
            "not_a_building_footprint": True,
            "not_a_suitability_assessment": True,
            "operational_approval": False,
        },
        "features": output_features,
    }

    geojson_path = output / "building_roof_candidates.geojson"
    jsonl_path = output / "building_roof_candidates.jsonl"
    summary_path = output / "summary.json"
    qa_path = output / "qa_report.json"

    geojson_path.write_text(
        json.dumps(output_collection, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    with jsonl_path.open("w", encoding="utf-8") as stream:
        for row in output_rows:
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")

    qa_report = {
        "schema_version": "0.1.0",
        "qa_status": "passed" if not errors else "failed",
        "source_roof_candidate_qa_status": source_qa.get("qa_status"),
        "building_candidate_count": len(output_features),
        "roof_surface_count": total_roof_surfaces,
        "unique_building_count": len(groups),
        "buildings_with_complete_roof_geometry": building_geometry_counts["complete_geometry"],
        "buildings_with_partial_roof_geometry": building_geometry_counts["partial_geometry"],
        "buildings_without_roof_geometry": building_geometry_counts["without_geometry"],
        "source_roof_polygon_count": total_source_polygons,
        "valid_source_roof_polygon_count": total_valid_polygons,
        "joined_roof_polygon_count": total_joined_polygons,
        "missing_measurement_counts": dict(global_missing_measurements),
        "errors": errors,
        "warnings": warnings,
        "limitations": LIMITATIONS,
        "operational_approval": False,
    }
    summary = {
        "schema_version": "0.1.0",
        "candidate_type": "building_roof_screening_unit",
        "source_vintage": source_summary.get("source_vintage"),
        "source_license": source_summary.get("source_license"),
        "source_candidate_qa_status": source_qa.get("qa_status"),
        "source_candidate_qa_sha256": sha256_file(required["qa"]),
        "building_candidate_count": len(output_features),
        "roof_surface_count": total_roof_surfaces,
        "source_roof_polygon_count": total_source_polygons,
        "valid_source_roof_polygon_count": total_valid_polygons,
        "joined_roof_polygon_count": total_joined_polygons,
        "outputs": [
            geojson_path.name,
            jsonl_path.name,
            summary_path.name,
            qa_path.name,
        ],
        "limitations": LIMITATIONS,
        "operational_approval": False,
    }
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
        encoding="utf-8",
    )
    qa_path.write_text(
        json.dumps(qa_report, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return {"summary": summary, "qa_report": qa_report}


def main():
    parser = argparse.ArgumentParser(
        description="Aggregate semantic roof screening units to building-level candidates"
    )
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    result = build_building_roof_candidates(args.input_dir, args.output_dir)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["qa_report"]["qa_status"] != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
