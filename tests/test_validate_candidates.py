import json

from openskyfi.validate_candidates import validate_roof_candidates


def write_jsonl(path, rows):
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )


def polygon_geometry():
    return {
        "type": "Polygon",
        "coordinates": [[
            [24.9, 60.1],
            [24.91, 60.1],
            [24.91, 60.11],
            [24.9, 60.11],
            [24.9, 60.1],
        ]],
    }


def feature(candidate_id, geometry, *, building, roof, lon=None, lat=None):
    has_geometry = geometry is not None
    properties = {
        "candidate_id": candidate_id,
        "candidate_type": "rooftop_surface_screening_unit",
        "building_key": building,
        "roof_surface_key": roof,
        "polygon_count": 1,
        "valid_polygon_count": 1 if has_geometry else 0,
        "joined_polygon_count": 1 if has_geometry else 0,
        "geometry_completeness": 1.0 if has_geometry else 0.0,
        "geometry_state": (
            "complete_2d_geometry" if has_geometry else "geometry_unavailable"
        ),
        "roof_plan_area_m2": 100.0,
        "roof_surface_area_3d_m2": 105.0 if has_geometry else None,
        "median_roof_slope_deg": 10.0 if has_geometry else None,
        "missing_features": [],
        "site_assessment_status": "not_assessed",
        "operational_approval": False,
    }
    if has_geometry:
        properties["centroid_lon"] = lon
        properties["centroid_lat"] = lat
    return {
        "type": "Feature",
        "id": candidate_id,
        "geometry": geometry,
        "properties": properties,
    }


def write_report_inputs(source, features, joined_polygon_count):
    source.mkdir(parents=True, exist_ok=True)
    metadata = {
        "source_dataset": "Kalasatama test",
        "source_vintage": "2019-03-26",
        "source_license": "CC-BY-4.0",
        "source_crs": "OGC:CRS84",
    }
    geometry_count = sum(item["geometry"] is not None for item in features)
    summary = {
        "candidate_count": len(features),
        "candidates_with_geometry": geometry_count,
        "candidates_without_geometry": len(features) - geometry_count,
        "joined_polygon_count": joined_polygon_count,
        "source_vintage": "2019-03-26",
        "source_license": "CC-BY-4.0",
    }
    (source / "summary.json").write_text(
        json.dumps(summary),
        encoding="utf-8",
    )
    (source / "roof_surface_candidates.geojson").write_text(
        json.dumps({
            "type": "FeatureCollection",
            "metadata": metadata,
            "features": features,
        }),
        encoding="utf-8",
    )
    write_jsonl(
        source / "roof_surface_candidates.jsonl",
        [
            {
                "candidate_id": item["properties"]["candidate_id"],
                **item["properties"],
            }
            for item in features
        ],
    )


def test_validates_candidate_geometry_and_preserves_missing_geometry(tmp_path):
    source = tmp_path / "source"
    features = [
        feature(
            "roof-a",
            polygon_geometry(),
            building="building-a",
            roof="roof-a",
            lon=24.905,
            lat=60.105,
        ),
        feature("roof-b", None, building="building-b", roof="roof-b"),
    ]
    write_report_inputs(source, features, joined_polygon_count=1)

    report = validate_roof_candidates(source, tmp_path / "qa")

    assert report["qa_status"] == "passed"
    assert report["candidate_count"] == 2
    assert report["unique_building_count"] == 2
    assert report["valid_geometry_count"] == 1
    assert report["missing_geometry_count"] == 1
    assert report["missing_geometry_candidate_ids"] == ["roof-b"]
    assert report["source_polygon_count"] == 2
    assert report["valid_source_polygon_count"] == 1
    assert report["unparsed_or_invalid_source_polygon_count"] == 1
    assert report["valid_but_unjoined_polygon_count"] == 0
    assert (tmp_path / "qa" / "qa_report.json").is_file()


def test_two_unparsed_source_polygons_do_not_fail_polygon_accounting(tmp_path):
    source = tmp_path / "source"
    features = [
        feature(
            "roof-valid",
            polygon_geometry(),
            building="building-valid",
            roof="roof-valid",
            lon=24.905,
            lat=60.105,
        ),
        feature(
            "roof-unparsed-a",
            None,
            building="building-unparsed-a",
            roof="roof-unparsed-a",
        ),
        feature(
            "roof-unparsed-b",
            None,
            building="building-unparsed-b",
            roof="roof-unparsed-b",
        ),
    ]
    write_report_inputs(source, features, joined_polygon_count=1)

    report = validate_roof_candidates(source, tmp_path / "qa")

    assert report["qa_status"] == "passed"
    assert report["source_polygon_count"] == 3
    assert report["valid_source_polygon_count"] == 1
    assert report["unparsed_or_invalid_source_polygon_count"] == 2
    assert report["joined_polygon_count"] == 1
    assert report["valid_but_unjoined_polygon_count"] == 0
    assert report["missing_geometry_count"] == 2
    assert set(report["missing_geometry_candidate_ids"]) == {
        "roof-unparsed-a",
        "roof-unparsed-b",
    }


def test_flags_valid_source_polygon_that_was_not_joined(tmp_path):
    source = tmp_path / "source"
    item = feature(
        "roof-not-joined",
        None,
        building="building-a",
        roof="roof-a",
    )
    item["properties"]["valid_polygon_count"] = 1
    item["properties"]["joined_polygon_count"] = 0
    write_report_inputs(source, [item], joined_polygon_count=0)

    report = validate_roof_candidates(source, tmp_path / "qa")

    assert report["qa_status"] == "failed"
    assert report["valid_source_polygon_count"] == 1
    assert report["valid_but_unjoined_polygon_count"] == 1
    assert any(
        "Valid source polygon total differs from joined polygon total" in error
        for error in report["errors"]
    )


def test_flags_invalid_candidate_geometry(tmp_path):
    source = tmp_path / "source"
    bowtie = {
        "type": "Polygon",
        "coordinates": [[
            [24.9, 60.1],
            [24.91, 60.11],
            [24.9, 60.11],
            [24.91, 60.1],
            [24.9, 60.1],
        ]],
    }
    item = feature(
        "roof-x",
        bowtie,
        building="building-x",
        roof="roof-x",
        lon=24.905,
        lat=60.105,
    )
    write_report_inputs(source, [item], joined_polygon_count=1)

    report = validate_roof_candidates(source, tmp_path / "qa")

    assert report["qa_status"] == "failed"
    assert report["invalid_geometry_count"] == 1
    assert any("empty or invalid" in message for message in report["errors"])
