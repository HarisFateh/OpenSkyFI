import json
from pathlib import Path
from pyproj import Transformer
from shapely.geometry import mapping,Polygon
from openskyfi.grid_evidence import aggregate_pilot

def test_observed_aggregation_is_not_feasibility(tmp_path):
    p=tmp_path/"pilot";p.mkdir()
    lon,lat=Transformer.from_crs(3067,4326,always_xy=True).transform(385500,6670500)
    poly=Polygon([(lon-.0001,lat-.0001),(lon+.0001,lat-.0001),(lon+.0001,lat+.0001),(lon-.0001,lat+.0001)])
    (p/"acquisition_report.json").write_text(json.dumps({"complete_within_requested_scope":True,"feature_count":2,
       "scope_bbox_epsg3067":[385000,6670000,386000,6671000],
       "snapshots":[{"sha256":"abc","retrieved_at_utc":"2026-12-14T00:00:00Z"}]}))
    (p/"buildings.geojson").write_text(json.dumps({"type":"FeatureCollection","features":[
      {"type":"Feature","id":"a","geometry":mapping(poly),"properties":{}},
      {"type":"Feature","id":"b","geometry":mapping(poly),"properties":{}}]}))
    (p/"footprint_metrics.json").write_text(json.dumps([
       {"candidate_id":"a","geometry_status":"computed","footprint_area_m2":100.0},
       {"candidate_id":"b","geometry_status":"invalid"}]))
    out=tmp_path/"out"
    result=aggregate_pilot(p,out)
    assert all(v["buildings"]==1 for v in result.values())
    data=json.loads((out/"helsinki-hex-obs-r9.json").read_text())
    assert data["license"]=="CC-BY-4.0"
    assert data["valid_footprint_count"]==1 and data["invalid_footprint_count"]==1
    assert data["not_a_citywide_inventory"]
    assert all(r["building_count"]==1 and not r["operational_approval"] for r in data["cells"])
    assert "feasibility_score" not in data["cells"][0]
