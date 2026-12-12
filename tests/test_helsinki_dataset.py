import importlib.util,json
from pathlib import Path
import pytest
spec=importlib.util.spec_from_file_location("hel_builder",Path(__file__).resolve().parents[1]/"scripts"/"build_helsinki_dataset.py")
builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)

def test_export(tmp_path):
    p=tmp_path/"pilot";p.mkdir()
    report={"complete_within_requested_scope":True,"feature_count":2,"scope_bbox_epsg3067":[385000,6670000,386000,6671000],
      "snapshots":[{"layer":builder.LAYER,"crs_requested":"EPSG:4326","sha256":"abc","retrieved_at_utc":"2026-12-12T00:00:00Z"}]}
    rows=[{"geometry_status":"computed","candidate_id":"provider-id","centroid_e3067":385500,"centroid_n3067":6670500,"footprint_area_m2":100,"footprint_perimeter_m":40},
          {"geometry_status":"invalid","candidate_id":"bad"}]
    (p/"acquisition_report.json").write_text(json.dumps(report));(p/"footprint_metrics.json").write_text(json.dumps(rows))
    m=builder.build(p,tmp_path/"out");assert m["record_count"]==1 and m["invalid_geometry_count"]==1
    r=json.loads((tmp_path/"out"/"footprints.jsonl").read_text())
    assert r["roof_usable_area_m2"] is None and r["compactness"]==pytest.approx(.785398)
    assert "candidate_id" not in r and "centroid_e3067" not in r and not r["operational_approval"]
    report["complete_within_requested_scope"]=False;(p/"acquisition_report.json").write_text(json.dumps(report))
    with pytest.raises(ValueError):builder.build(p,tmp_path/"bad")
