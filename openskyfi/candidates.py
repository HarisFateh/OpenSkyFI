"""Create geometry-only rooftop screening units from semantic CityGML outputs.

This is candidate geometry preparation, not a feasibility or safety classifier.
No structural capacity, access, ownership or aviation approval is inferred.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

from shapely.geometry import mapping, shape
from shapely.ops import unary_union


VALID_2D_STATUSES = {
    "valid_planar_3d",
    "valid_2d_only",
    "non_planar_3d_polygon",
}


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


def positive_measurement(value, field: str, surface_key: str):
    """Return a positive finite area; zero means unavailable, not zero area."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{surface_key}: non-numeric {field}") from error
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"{surface_key}: invalid {field}")
    if number == 0:
        return None
    return round(number, 3)


def build_roof_surface_candidates(input_dir: str | Path, output_dir: str | Path) -> dict:
    source = Path(input_dir)
    output = Path(output_dir)
    required = [
        source / "manifest.json",
        source / "roof_surfaces.jsonl",
        source / "roof_polygons.geojson",
    ]
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise FileNotFoundError("Missing CityGML extraction outputs: " + ", ".join(missing))

    manifest_path, surfaces_path, polygons_path = required
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    surfaces = read_jsonl(surfaces_path)
    polygon_collection = json.loads(polygons_path.read_text(encoding="utf-8"))
    if polygon_collection.get("type") != "FeatureCollection":
        raise ValueError("roof_polygons.geojson must be a FeatureCollection")

    by_surface: dict[str, dict] = {}
    for row in surfaces:
        key = row.get("roof_surface_key")
        if not key or key in by_surface:
            raise ValueError("missing or duplicate roof_surface_key in roof_surfaces.jsonl")
        by_surface[str(key)] = row

    grouped: dict[str, list[dict]] = {key: [] for key in by_surface}
    orphan_polygon_count = 0
    duplicate_polygon_ids: set[str] = set()
    seen_polygon_ids: set[str] = set()
    for feature in polygon_collection.get("features", []):
        props = feature.get("properties") or {}
        surface_key = props.get("roof_surface_key")
        feature_id = str(feature.get("id") or props.get("roof_polygon_key") or "")
        if feature_id and feature_id in seen_polygon_ids:
            duplicate_polygon_ids.add(feature_id)
        seen_polygon_ids.add(feature_id)
        if surface_key not in grouped:
            orphan_polygon_count += 1
            continue
        if props.get("geometry_status") not in VALID_2D_STATUSES:
            continue
        if not feature.get("geometry"):
            continue
        try:
            geom = shape(feature["geometry"])
        except (TypeError, ValueError):
            continue
        if geom.is_empty or not geom.is_valid or geom.geom_type not in {"Polygon", "MultiPolygon"}:
            continue
        grouped[str(surface_key)].append((feature, geom))

    features = []
    jsonl_rows = []
    total_joined = 0
    with_geometry = 0
    partial_geometry = 0
    without_geometry = 0

    for surface_key, row in by_surface.items():
        matches = grouped[surface_key]
        total_joined += len(matches)
        polygon_count = int(row.get("polygon_count") or 0)
        valid_count = int(row.get("valid_polygon_count") or 0)
        geoms = [item[1] for item in matches]
        merged = None
        geometry_issue = None
        if geoms:
            try:
                candidate_geom = unary_union(geoms)
                if (
                    not candidate_geom.is_empty
                    and candidate_geom.is_valid
                    and candidate_geom.geom_type in {"Polygon", "MultiPolygon"}
                ):
                    merged = candidate_geom
                else:
                    geometry_issue = "union_not_valid_polygonal_geometry"
            except Exception as error:  # GEOS failures must be recorded, not repaired silently.
                geometry_issue = "union_error:" + type(error).__name__

        if merged is not None:
            with_geometry += 1
            if len(matches) < valid_count or len(matches) < polygon_count:
                partial_geometry += 1
        else:
            without_geometry += 1

        roof_plan_area = positive_measurement(
            row.get("roof_plan_area_m2"), "roof_plan_area_m2", surface_key
        )
        roof_surface_area_3d = positive_measurement(
            row.get("roof_surface_area_3d_m2"), "roof_surface_area_3d_m2", surface_key
        )
        roof_slope = row.get("median_roof_slope_deg")

        missing_features = []
        measurement_quality_flags = []
        for field, value in (
            ("roof_plan_area_m2", roof_plan_area),
            ("roof_surface_area_3d_m2", roof_surface_area_3d),
            ("median_roof_slope_deg", roof_slope),
        ):
            if value is None:
                missing_features.append(field)
        if row.get("roof_plan_area_m2") == 0:
            measurement_quality_flags.append(
                "zero_roof_plan_area_treated_as_unknown"
            )
        if row.get("roof_surface_area_3d_m2") == 0:
            measurement_quality_flags.append(
                "zero_roof_surface_area_3d_treated_as_unknown"
            )

        geometry_state = (
            "complete_2d_geometry"
            if merged is not None and len(matches) >= valid_count and valid_count == polygon_count
            else "partial_2d_geometry"
            if merged is not None
            else "geometry_unavailable"
        )
        props = {
            "candidate_id": "roof_surface:" + surface_key,
            "candidate_type": "rooftop_surface_screening_unit",
            "building_key": row.get("building_key"),
            "building_unit_key": row.get("building_unit_key"),
            "source_building_gml_id": row.get("source_building_gml_id"),
            "roof_surface_key": surface_key,
            "source_roof_gml_id": row.get("source_roof_gml_id"),
            "unit_type": row.get("unit_type"),
            "polygon_count": polygon_count,
            "valid_polygon_count": valid_count,
            "joined_polygon_count": len(matches),
            "geometry_completeness": round(len(matches) / polygon_count, 6) if polygon_count else None,
            "geometry_state": geometry_state,
            "geometry_issue": geometry_issue,
            "roof_plan_area_m2": roof_plan_area,
            "roof_surface_area_3d_m2": roof_surface_area_3d,
            "median_roof_slope_deg": roof_slope,
            "missing_features": missing_features,
            "measurement_quality_flags": measurement_quality_flags,
            "geometry_origin": "semantic_CityGML_RoofSurface",
            "data_origin": "real_derived_CityGML_roof_geometry",
            "source_vintage": manifest.get("source_vintage"),
            "source_license": manifest.get("license"),
            "attribution": manifest.get("attribution"),
            "source_crs": manifest.get("source_crs"),
            "vertical_crs": manifest.get("vertical_crs"),
            "site_assessment_status": "not_assessed",
            "operational_approval": False,
        }
        geometry = mapping(merged) if merged is not None else None
        if merged is not None:
            props["centroid_lon"] = round(merged.centroid.x, 8)
            props["centroid_lat"] = round(merged.centroid.y, 8)
        feature = {
            "type": "Feature",
            "id": props["candidate_id"],
            "geometry": geometry,
            "properties": props,
        }
        features.append(feature)
        jsonl_rows.append({"candidate_id": props["candidate_id"], **props})

    output.mkdir(parents=True, exist_ok=True)
    geojson_path = output / "roof_surface_candidates.geojson"
    jsonl_path = output / "roof_surface_candidates.jsonl"
    summary_path = output / "summary.json"
    collection = {
        "type": "FeatureCollection",
        "name": "OpenSkyFI rooftop surface screening units",
        "metadata": {
            "schema_version": "0.1.0",
            "source_dataset": manifest.get("dataset"),
            "source_vintage": manifest.get("source_vintage"),
            "source_license": manifest.get("license"),
            "attribution": manifest.get("attribution"),
            "source_crs": "OGC:CRS84",
            "vertical_crs": manifest.get("vertical_crs"),
            "candidate_geometry": "union of valid 2D polygons for one semantic RoofSurface",
            "not_citywide": True,
            "does_not_establish_site_feasibility": True,
            "operational_approval": False,
        },
        "features": features,
    }
    geojson_path.write_text(
        json.dumps(collection, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    with jsonl_path.open("w", encoding="utf-8") as stream:
        for row in jsonl_rows:
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")

    summary = {
        "schema_version": "0.1.0",
        "candidate_type": "rooftop_surface_screening_unit",
        "source_vintage": manifest.get("source_vintage"),
        "source_license": manifest.get("license"),
        "source_manifest_sha256": sha256_file(manifest_path),
        "roof_surface_count": len(surfaces),
        "candidate_count": len(features),
        "candidates_with_geometry": with_geometry,
        "candidates_with_partial_geometry": partial_geometry,
        "candidates_without_geometry": without_geometry,
        "joined_polygon_count": total_joined,
        "orphan_polygon_count": orphan_polygon_count,
        "duplicate_polygon_ids": len(duplicate_polygon_ids),
        "outputs": [geojson_path.name, jsonl_path.name],
        "limitations": [
            "2019 Kalasatama pilot only; not a current citywide inventory.",
            "One candidate represents one semantic roof surface, not a whole building or a verified landing pad.",
            "No structural capacity, usable area, access, ownership, airspace, obstacle clearance or noise approval is inferred.",
            "Incomplete and unknown geometry attributes are preserved; no automatic geometry repair or suitability score is produced.",
        ],
        "operational_approval": False,
    }
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary


def main():
    parser = argparse.ArgumentParser(description="Build geometry-only rooftop screening units")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    print(json.dumps(build_roof_surface_candidates(args.input_dir, args.output_dir), indent=2))


if __name__ == "__main__":
    main()
