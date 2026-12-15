"""Quality checks for geometry-only rooftop screening units.

The validator checks geometry, identifiers, provenance consistency and
measurement ranges. It does not assess suitability or safety.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from pathlib import Path

from shapely.geometry import shape


FINLAND_BOUNDS = (19.0, 59.0, 32.0, 71.0)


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


def _quantile(values: list[float], q: float):
    if not values:
        return None
    ordered = sorted(values)
    index = round(q * (len(ordered) - 1))
    return round(ordered[index], 3)


def validate_roof_candidates(input_dir: str | Path, output_dir: str | Path) -> dict:
    source = Path(input_dir)
    output = Path(output_dir)
    summary_path = source / "summary.json"
    geojson_path = source / "roof_surface_candidates.geojson"
    jsonl_path = source / "roof_surface_candidates.jsonl"
    required = (summary_path, geojson_path, jsonl_path)
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise FileNotFoundError("Missing candidate outputs: " + ", ".join(missing))

    source_summary = json.loads(summary_path.read_text(encoding="utf-8"))
    collection = json.loads(geojson_path.read_text(encoding="utf-8"))
    rows = read_jsonl(jsonl_path)
    errors: list[str] = []
    warnings: list[str] = []

    if collection.get("type") != "FeatureCollection":
        errors.append("GeoJSON root is not a FeatureCollection")
    metadata = collection.get("metadata") or {}
    if metadata.get("source_crs") != "OGC:CRS84":
        errors.append("Output geometry CRS metadata is not OGC:CRS84")
    features = collection.get("features") or []
    if len(features) != source_summary.get("candidate_count"):
        errors.append("GeoJSON feature count differs from source summary")
    if len(rows) != len(features):
        errors.append("JSONL row count differs from GeoJSON feature count")

    feature_ids = []
    surface_ids = []
    building_ids = set()
    geometry_types = Counter()
    missing_geometry_ids = []
    valid_geometry_count = 0
    invalid_geometry_count = 0
    coordinate_bounds = None
    areas: list[float] = []
    slopes: list[float] = []
    surface_areas: list[float] = []
    missing_feature_counts = Counter()
    joined_polygon_total = 0
    polygon_total = 0
    valid_polygon_total = 0
    geometry_completeness_values: list[float] = []

    for index, feature in enumerate(features):
        props = feature.get("properties") or {}
        candidate_id = str(props.get("candidate_id") or feature.get("id") or "")
        surface_id = str(props.get("roof_surface_key") or "")
        feature_ids.append(candidate_id)
        surface_ids.append(surface_id)
        if props.get("building_key"):
            building_ids.add(str(props["building_key"]))
        else:
            errors.append(f"Feature {index} has no building_key")
        if not candidate_id or feature.get("id") != candidate_id:
            errors.append(f"Feature {index} has missing or inconsistent candidate ID")
        if props.get("candidate_type") != "rooftop_surface_screening_unit":
            errors.append(f"{candidate_id}: unexpected candidate_type")
        if props.get("site_assessment_status") != "not_assessed":
            errors.append(f"{candidate_id}: site assessment must remain not_assessed")
        if props.get("operational_approval") is not False:
            errors.append(f"{candidate_id}: operational_approval must be false")

        polygon_count = int(props.get("polygon_count") or 0)
        if "valid_polygon_count" not in props:
            errors.append(f"{candidate_id}: missing valid_polygon_count")
        valid_count = int(props.get("valid_polygon_count") or 0)
        joined_count = int(props.get("joined_polygon_count") or 0)

        polygon_total += polygon_count
        valid_polygon_total += valid_count
        joined_polygon_total += joined_count

        if min(polygon_count, valid_count, joined_count) < 0:
            errors.append(f"{candidate_id}: polygon counts cannot be negative")
        if valid_count > polygon_count:
            errors.append(f"{candidate_id}: valid polygons exceed source polygon count")
        if joined_count > valid_count:
            errors.append(f"{candidate_id}: joined polygons exceed valid source polygon count")
        completeness = props.get("geometry_completeness")
        if completeness is not None:
            try:
                value = float(completeness)
                if not math.isfinite(value) or not 0 <= value <= 1:
                    errors.append(f"{candidate_id}: geometry_completeness outside [0,1]")
                else:
                    geometry_completeness_values.append(value)
            except (TypeError, ValueError):
                errors.append(f"{candidate_id}: geometry_completeness is not numeric")

        for field in ("roof_plan_area_m2", "roof_surface_area_3d_m2"):
            value = props.get(field)
            if value is not None:
                try:
                    number = float(value)
                    if not math.isfinite(number) or number < 0:
                        errors.append(f"{candidate_id}: invalid {field}")
                    elif field == "roof_plan_area_m2":
                        areas.append(number)
                    else:
                        surface_areas.append(number)
                except (TypeError, ValueError):
                    errors.append(f"{candidate_id}: non-numeric {field}")

        slope = props.get("median_roof_slope_deg")
        if slope is not None:
            try:
                value = float(slope)
                if not math.isfinite(value) or not 0 <= value <= 90:
                    errors.append(f"{candidate_id}: slope outside [0,90] degrees")
                else:
                    slopes.append(value)
            except (TypeError, ValueError):
                errors.append(f"{candidate_id}: non-numeric slope")

        for field in props.get("missing_features") or []:
            missing_feature_counts[str(field)] += 1

        geometry = feature.get("geometry")
        if geometry is None:
            missing_geometry_ids.append(candidate_id)
            if props.get("geometry_state") != "geometry_unavailable":
                errors.append(f"{candidate_id}: null geometry has inconsistent geometry_state")
            continue

        try:
            geom = shape(geometry)
        except Exception as error:
            invalid_geometry_count += 1
            errors.append(f"{candidate_id}: geometry cannot be parsed ({type(error).__name__})")
            continue
        if geom.is_empty or not geom.is_valid:
            invalid_geometry_count += 1
            errors.append(f"{candidate_id}: geometry is empty or invalid")
            continue
        if geom.geom_type not in {"Polygon", "MultiPolygon"}:
            errors.append(f"{candidate_id}: unexpected geometry type {geom.geom_type}")
            continue

        valid_geometry_count += 1
        geometry_types[geom.geom_type] += 1
        bounds = geom.bounds
        if coordinate_bounds is None:
            coordinate_bounds = list(bounds)
        else:
            coordinate_bounds = [
                min(coordinate_bounds[0], bounds[0]),
                min(coordinate_bounds[1], bounds[1]),
                max(coordinate_bounds[2], bounds[2]),
                max(coordinate_bounds[3], bounds[3]),
            ]
        if not (
            FINLAND_BOUNDS[0] <= bounds[0] <= bounds[2] <= FINLAND_BOUNDS[2]
            and FINLAND_BOUNDS[1] <= bounds[1] <= bounds[3] <= FINLAND_BOUNDS[3]
        ):
            errors.append(f"{candidate_id}: geometry bounds are outside the Finland pilot envelope")

        lon = props.get("centroid_lon")
        lat = props.get("centroid_lat")
        if lon is None or lat is None:
            errors.append(f"{candidate_id}: valid geometry has no WGS84 centroid")
        else:
            try:
                if abs(float(lon) - geom.centroid.x) > 1e-5 or abs(float(lat) - geom.centroid.y) > 1e-5:
                    errors.append(f"{candidate_id}: stored centroid differs from geometry centroid")
            except (TypeError, ValueError):
                errors.append(f"{candidate_id}: centroid is not numeric")

    if len(feature_ids) != len(set(feature_ids)):
        errors.append("Duplicate candidate_id values in GeoJSON")
    if len(surface_ids) != len(set(surface_ids)):
        errors.append("Duplicate roof_surface_key values in GeoJSON")
    if joined_polygon_total != source_summary.get("joined_polygon_count"):
        errors.append("Joined polygon total differs from source summary")
    if valid_polygon_total != joined_polygon_total:
        errors.append(
            "Valid source polygon total differs from joined polygon total "
            f"({valid_polygon_total} valid, {joined_polygon_total} joined)"
        )
    if valid_geometry_count != source_summary.get("candidates_with_geometry"):
        errors.append("Valid geometry count differs from source summary")
    if len(missing_geometry_ids) != source_summary.get("candidates_without_geometry"):
        errors.append("Missing geometry count differs from source summary")

    jsonl_ids = [str(row.get("candidate_id") or "") for row in rows]
    if len(jsonl_ids) != len(set(jsonl_ids)):
        errors.append("Duplicate candidate_id values in JSONL")
    if set(jsonl_ids) != set(feature_ids):
        errors.append("JSONL candidate IDs do not match GeoJSON candidate IDs")

    if missing_geometry_ids:
        warnings.append(
            f"{len(missing_geometry_ids)} roof surfaces have no usable 2D geometry; "
            "retain them as unresolved records rather than dropping them."
        )
    if missing_feature_counts:
        warnings.append("Some roof measurement fields are missing; inspect the per-field counts.")
    if source_summary.get("source_vintage") != metadata.get("source_vintage"):
        errors.append("Source vintage differs between summary and GeoJSON metadata")
    if source_summary.get("source_license") != metadata.get("source_license"):
        errors.append("Source licence differs between summary and GeoJSON metadata")

    report = {
        "schema_version": "0.1.0",
        "qa_status": "passed" if not errors else "failed",
        "source_dataset": metadata.get("source_dataset"),
        "source_vintage": source_summary.get("source_vintage"),
        "source_license": source_summary.get("source_license"),
        "candidate_count": len(features),
        "unique_building_count": len(building_ids),
        "unique_roof_surface_count": len(set(surface_ids)),
        "valid_geometry_count": valid_geometry_count,
        "missing_geometry_count": len(missing_geometry_ids),
        "invalid_geometry_count": invalid_geometry_count,
        "geometry_types": dict(geometry_types),
        "wgs84_bounds_lonlat": coordinate_bounds,
        "source_polygon_count": polygon_total,
        "valid_source_polygon_count": valid_polygon_total,
        "unparsed_or_invalid_source_polygon_count": max(
            polygon_total - valid_polygon_total, 0
        ),
        "valid_but_unjoined_polygon_count": max(
            valid_polygon_total - joined_polygon_total, 0
        ),
        "joined_polygon_count": joined_polygon_total,
        "roof_plan_area_m2_quantiles": {
            "p05": _quantile(areas, 0.05),
            "p50": _quantile(areas, 0.50),
            "p95": _quantile(areas, 0.95),
        },
        "roof_surface_area_3d_m2_quantiles": {
            "p05": _quantile(surface_areas, 0.05),
            "p50": _quantile(surface_areas, 0.50),
            "p95": _quantile(surface_areas, 0.95),
        },
        "median_roof_slope_deg_quantiles": {
            "p05": _quantile(slopes, 0.05),
            "p50": _quantile(slopes, 0.50),
            "p95": _quantile(slopes, 0.95),
        },
        "missing_feature_counts": dict(missing_feature_counts),
        "missing_geometry_candidate_ids": missing_geometry_ids,
        "errors": errors,
        "warnings": warnings,
        "limitations": [
            "Geometry QA is not a site suitability, structural, airspace or operational safety assessment.",
            "Area and slope summaries are derived from source measurements, not inferred from longitude/latitude geometry.",
            "Source geometry is WGS84 (OGC:CRS84); original source CRS and N2000 vertical reference remain provenance fields.",
        ],
        "operational_approval": False,
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "qa_report.json").write_text(
        json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


def main():
    parser = argparse.ArgumentParser(description="Validate OpenSkyFI rooftop screening units")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    report = validate_roof_candidates(args.input_dir, args.output_dir)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["qa_status"] != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
