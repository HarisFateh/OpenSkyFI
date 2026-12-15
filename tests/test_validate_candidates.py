import json

from openskyfi.validate_candidates import validate_roof_candidates


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def feature(candidate_id, geometry, *, building, roof, lon=None, lat=None):
    properties = {
        "candidate_id": candidate_id,
        "candidate_type": "rooftop_surface_screening_unit",
        "building_key": building,
        "roof_surface_key": roof,
        "polygon_count": 1 if geometry else 0,
        "joined_polygon_count": 1 if geometry else 0,
        "geometry_completeness": 1.0 if geometry else None,
        "geometry_state": "complete_2d_geometry" if geometry else "geometry_unavailable",
        "roof_plan_area_m2": 100.0,
        "roof_surface_area_3d_m2": 105.0 if geometry else None,
        "median_roof_slope_deg": 10.0 if geometry else None,
        "missing_features": [],
        "site_assessment_status": "not_assessed",
        "operational_approval": False,
    }
    if geometry:
        properties["centroid_lon"] = lon
        properties["centroid_lat"] = lat
    return {"type": "Feature", "id": candidate_id, "geometry": geometry, "properties": properties}


def test_validates_candidate_geometry_and_preserves_missing_geometry(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    polygon = {
        "type": "Polygon",
        "coordinates": [[
            [24.9, 60.1], [24.91, 60.1], [24.91, 60.11],
            [24.9, 60.11], [24.9, 60.1]
        ]],
    }
    features = [
        feature("roof-a", polygon, building="building-a", roof="roof-a",
                lon=24.905, lat=60.105),
        feature("roof-b", None, building="building-b", roof="roof-b"),
    ]
    metadata = {
        "source_dataset": "Kalasatama test",
        "source_vintage": "2019-03-26",
        "source_license": "CC-BY-4.0",
        "source_crs": "OGC:CRS84",
    }
    (source / "summary.json").write_text(json.dumps({
        "candidate_count": 2,
        "candidates_with_geometry": 1,
        "candidates_without_geometry": 1,
        "joined_polygon_count": 1,
        "source_vintage": "2019-03-26",
        "source_license": "CC-BY-4.0",
    }), encoding="utf-8")
    (source / "roof_surface_candidates.geojson").write_text(json.dumps({
        "type": "FeatureCollection", "metadata": metadata, "features": features,
    }), encoding="utf-8")
    write_jsonl(source / "roof_surface_candidates.jsonl", [
        {"candidate_id": item["properties"]["candidate_id"]} for item in features
    ])

    report = validate_roof_candidates(source, tmp_path / "qa")
    assert report["qa_status"] == "passed"
    assert report["candidate_count"] == 2
    assert report["unique_building_count"] == 2
    assert report["valid_geometry_count"] == 1
    assert report["missing_geometry_count"] == 1
    assert report["missing_geometry_candidate_ids"] == ["roof-b"]
    assert (tmp_path / "qa" / "qa_report.json").is_file()


def test_flags_invalid_candidate_geometry(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    bowtie = {
        "type": "Polygon",
        "coordinates": [[
            [24.9, 60.1], [24.91, 60.11], [24.9, 60.11],
            [24.91, 60.1], [24.9, 60.1]
        ]],
    }
    item = feature("roof-x", bowtie, building="building-x", roof="roof-x",
                   lon=24.905, lat=60.105)
    (source / "summary.json").write_text(json.dumps({
        "candidate_count": 1,
        "candidates_with_geometry": 1,
        "candidates_without_geometry": 0,
        "joined_polygon_count": 1,
        "source_vintage": "2019-03-26",
        "source_license": "CC-BY-4.0",
    }), encoding="utf-8")
    (source / "roof_surface_candidates.geojson").write_text(json.dumps({
        "type": "FeatureCollection",
        "metadata": {
            "source_dataset": "Kalasatama test",
            "source_vintage": "2019-03-26",
            "source_license": "CC-BY-4.0",
            "source_crs": "OGC:CRS84",
        },
        "features": [item],
    }), encoding="utf-8")
    write_jsonl(source / "roof_surface_candidates.jsonl", [
        {"candidate_id": "roof-x"}
    ])

    report = validate_roof_candidates(source, tmp_path / "qa")
    assert report["qa_status"] == "failed"
    assert any("empty or invalid" in message for message in report["errors"])
