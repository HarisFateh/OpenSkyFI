import json

import pytest

from openskyfi.building_candidates import build_building_roof_candidates


def polygon_geometry(x0=24.9, y0=60.1, x1=24.91, y1=60.11):
    return {
        "type": "Polygon",
        "coordinates": [[
            [x0, y0],
            [x1, y0],
            [x1, y1],
            [x0, y1],
            [x0, y0],
        ]],
    }


def roof_feature(
    candidate_id,
    building_key,
    roof_key,
    geometry,
    *,
    unit_key,
    polygon_count=1,
    valid_polygon_count=1,
    joined_polygon_count=1,
    plan_area=100.0,
    surface_area=105.0,
    slope=10.0,
):
    has_geometry = geometry is not None
    props = {
        "candidate_id": candidate_id,
        "candidate_type": "rooftop_surface_screening_unit",
        "building_key": building_key,
        "building_unit_key": unit_key,
        "source_building_gml_id": building_key,
        "roof_surface_key": roof_key,
        "source_roof_gml_id": roof_key,
        "unit_type": "BuildingPart" if unit_key != building_key else "Building",
        "polygon_count": polygon_count,
        "valid_polygon_count": valid_polygon_count,
        "joined_polygon_count": joined_polygon_count,
        "geometry_completeness": (
            joined_polygon_count / polygon_count if polygon_count else None
        ),
        "geometry_state": (
            "complete_2d_geometry" if has_geometry else "geometry_unavailable"
        ),
        "roof_plan_area_m2": plan_area,
        "roof_surface_area_3d_m2": surface_area,
        "median_roof_slope_deg": slope,
        "missing_features": [],
        "source_vintage": "2019-03-26",
        "source_license": "CC-BY-4.0",
        "attribution": "City of Helsinki",
        "source_crs": "EPSG:3879",
        "vertical_crs": "N2000",
        "site_assessment_status": "not_assessed",
        "operational_approval": False,
    }
    return {
        "type": "Feature",
        "id": candidate_id,
        "geometry": geometry,
        "properties": props,
    }


def write_inputs(directory, features, *, qa_status="passed"):
    directory.mkdir(parents=True, exist_ok=True)
    polygon_count = sum(
        feature["properties"]["polygon_count"] for feature in features
    )
    valid_count = sum(
        feature["properties"]["valid_polygon_count"] for feature in features
    )
    joined_count = sum(
        feature["properties"]["joined_polygon_count"] for feature in features
    )
    metadata = {
        "source_dataset": "Kalasatama test",
        "source_vintage": "2019-03-26",
        "source_license": "CC-BY-4.0",
        "attribution": "City of Helsinki",
        "source_crs": "OGC:CRS84",
        "vertical_crs": "N2000",
    }
    (directory / "summary.json").write_text(json.dumps({
        "candidate_count": len(features),
        "source_vintage": "2019-03-26",
        "source_license": "CC-BY-4.0",
    }), encoding="utf-8")
    (directory / "qa_report.json").write_text(json.dumps({
        "qa_status": qa_status,
        "joined_polygon_count": joined_count,
        "valid_source_polygon_count": valid_count,
        "source_polygon_count": polygon_count,
    }), encoding="utf-8")
    (directory / "roof_surface_candidates.geojson").write_text(json.dumps({
        "type": "FeatureCollection",
        "metadata": metadata,
        "features": features,
    }), encoding="utf-8")
    rows = [
        {"candidate_id": feature["properties"]["candidate_id"], **feature["properties"]}
        for feature in features
    ]
    (directory / "roof_surface_candidates.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )


def test_aggregates_roof_surfaces_to_root_building_and_preserves_unknowns(tmp_path):
    source = tmp_path / "source"
    features = [
        roof_feature(
            "roof-a1",
            "building-a",
            "roof-a1",
            polygon_geometry(),
            unit_key="building-a-part-1",
            plan_area=100.0,
            surface_area=110.0,
            slope=10.0,
        ),
        roof_feature(
            "roof-a2",
            "building-a",
            "roof-a2",
            None,
            unit_key="building-a-part-2",
            valid_polygon_count=0,
            joined_polygon_count=0,
            plan_area=0.0,
            surface_area=None,
            slope=None,
        ),
        roof_feature(
            "roof-b1",
            "building-b",
            "roof-b1",
            polygon_geometry(24.92, 60.12, 24.93, 60.13),
            unit_key="building-b",
            plan_area=50.0,
            surface_area=55.0,
            slope=0.0,
        ),
    ]
    write_inputs(source, features)

    result = build_building_roof_candidates(source, tmp_path / "out")
    output = json.loads(
        (tmp_path / "out" / "building_roof_candidates.geojson").read_text()
    )
    candidates = {
        feature["properties"]["building_key"]: feature
        for feature in output["features"]
    }

    assert result["qa_report"]["qa_status"] == "passed"
    assert result["summary"]["building_candidate_count"] == 2
    assert result["summary"]["roof_surface_count"] == 3

    building_a = candidates["building-a"]["properties"]
    assert building_a["candidate_type"] == "building_roof_screening_unit"
    assert building_a["roof_surface_count"] == 2
    assert building_a["roof_surface_count_with_geometry"] == 1
    assert building_a["roof_surface_count_without_geometry"] == 1
    assert building_a["geometry_state"] == "partial_roof_geometry"
    assert building_a["geometry_completeness"] == 0.5
    assert building_a["roof_plan_area_m2_known_sum"] == 100.0
    assert building_a["roof_plan_area_known_surface_count"] == 1
    assert building_a["measurement_coverage"]["roof_plan_area_m2"]["missing_surface_count"] == 1
    assert building_a["roof_surface_area_3d_m2_known_sum"] == 110.0
    assert building_a["median_of_surface_median_roof_slopes_deg"] == 10.0
    assert len(building_a["building_unit_keys"]) == 2
    assert candidates["building-a"]["geometry"] is not None
    assert building_a["site_assessment_status"] == "not_assessed"
    assert building_a["operational_approval"] is False
    assert "suitability_score" not in building_a

    building_b = candidates["building-b"]["properties"]
    assert building_b["geometry_state"] == "complete_roof_geometry"
    assert building_b["median_of_surface_median_roof_slopes_deg"] == 0.0
    assert building_b["roof_plan_area_m2_known_sum"] == 50.0


def test_building_with_only_unresolved_roofs_keeps_null_geometry(tmp_path):
    source = tmp_path / "source"
    feature = roof_feature(
        "roof-unresolved",
        "building-unresolved",
        "roof-unresolved",
        None,
        unit_key="building-unresolved",
        valid_polygon_count=0,
        joined_polygon_count=0,
        plan_area=0.0,
        surface_area=None,
        slope=None,
    )
    write_inputs(source, [feature])

    build_building_roof_candidates(source, tmp_path / "out")
    output = json.loads(
        (tmp_path / "out" / "building_roof_candidates.geojson").read_text()
    )
    item = output["features"][0]

    assert item["geometry"] is None
    assert item["properties"]["geometry_state"] == "geometry_unavailable"
    assert item["properties"]["roof_plan_area_m2_known_sum"] is None
    assert item["properties"]["measurement_coverage"]["roof_plan_area_m2"]["coverage_ratio"] == 0.0
    assert item["properties"]["operational_approval"] is False


def test_refuses_to_aggregate_when_source_qa_failed(tmp_path):
    source = tmp_path / "source"
    feature = roof_feature(
        "roof-a",
        "building-a",
        "roof-a",
        polygon_geometry(),
        unit_key="building-a",
    )
    write_inputs(source, [feature], qa_status="failed")

    with pytest.raises(ValueError, match="QA must pass"):
        build_building_roof_candidates(source, tmp_path / "out")
