import json

from openskyfi.candidates import build_roof_surface_candidates


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def polygon_feature(feature_id, surface_id, x0, y0, x1, y1):
    return {
        "type": "Feature",
        "id": feature_id,
        "geometry": {
            "type": "Polygon",
            "coordinates": [[
                [x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]
            ]],
        },
        "properties": {
            "roof_surface_key": surface_id,
            "geometry_status": "valid_planar_3d",
        },
    }


def test_builds_roof_surface_units_and_preserves_unknowns(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "manifest.json").write_text(json.dumps({
        "dataset": "Kalasatama test",
        "source_vintage": "2019-03-26",
        "license": "CC-BY-4.0",
        "attribution": "City of Helsinki",
        "source_crs": "EPSG:3879",
        "vertical_crs": "N2000",
    }), encoding="utf-8")
    write_jsonl(source / "roof_surfaces.jsonl", [
        {
            "roof_surface_key": "roof-a",
            "building_key": "building-a",
            "building_unit_key": "building-a",
            "polygon_count": 2,
            "valid_polygon_count": 2,
            "roof_plan_area_m2": 200.0,
            "roof_surface_area_3d_m2": 205.0,
            "median_roof_slope_deg": 10.0,
        },
        {
            "roof_surface_key": "roof-b",
            "building_key": "building-b",
            "building_unit_key": "building-b",
            "polygon_count": 1,
            "valid_polygon_count": 0,
            "roof_plan_area_m2": 0.0,
            "roof_surface_area_3d_m2": None,
            "median_roof_slope_deg": None,
        },
    ])
    (source / "roof_polygons.geojson").write_text(json.dumps({
        "type": "FeatureCollection",
        "features": [
            polygon_feature("poly-a1", "roof-a", 24.9, 60.1, 25.0, 60.2),
            polygon_feature("poly-a2", "roof-a", 25.0, 60.1, 25.1, 60.2),
        ],
    }), encoding="utf-8")

    out = tmp_path / "out"
    summary = build_roof_surface_candidates(source, out)
    result = json.loads((out / "roof_surface_candidates.geojson").read_text())
    candidates = {f["properties"]["roof_surface_key"]: f for f in result["features"]}

    assert summary["candidate_count"] == 2
    assert summary["candidates_with_geometry"] == 1
    assert summary["candidates_without_geometry"] == 1
    assert candidates["roof-a"]["geometry"] is not None
    assert candidates["roof-a"]["properties"]["geometry_state"] == "complete_2d_geometry"
    assert candidates["roof-a"]["properties"]["operational_approval"] is False
    assert candidates["roof-b"]["geometry"] is None
    assert candidates["roof-b"]["properties"]["roof_plan_area_m2"] is None
    assert "roof_plan_area_m2" in candidates["roof-b"]["properties"]["missing_features"]
    assert "roof_surface_area_3d_m2" in candidates["roof-b"]["properties"]["missing_features"]
    assert "zero_roof_plan_area_treated_as_unknown" in candidates["roof-b"]["properties"]["measurement_quality_flags"]
    assert candidates["roof-b"]["properties"]["site_assessment_status"] == "not_assessed"
    assert "score" not in candidates["roof-a"]["properties"]
