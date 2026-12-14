"""Spatially aggregate actual WFS footprints to H3 cells.

This produces *observed building statistics*, not site suitability or aviation
evidence. Distinguishes cells with no surveyed coverage from observed zero.
"""
from __future__ import annotations
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
import h3
from shapely.geometry import shape
from pyproj import Transformer
from openskyfi.hexgrid import CITY_CENTRES

SOURCE="https://avoindata.suomi.fi/data/fi/dataset/helsingin-rakennukset"
ATTRIBUTION="City of Helsinki, City Survey Services"
LICENSE="CC-BY-4.0"

def aggregate_pilot(pilot_dir, output_dir, *, resolutions=(8,9,10)):
    root,out=Path(pilot_dir),Path(output_dir)
    report=json.loads((root/"acquisition_report.json").read_text())
    if not report.get("complete_within_requested_scope") or report.get("feature_count",0)<1:
        raise ValueError("pilot is incomplete; refusing observed grid export")
    if len(report.get("scope_bbox_epsg3067",[]))!=4:
        raise ValueError("missing source scope")
    metrics=json.loads((root/"footprint_metrics.json").read_text())
    geom=json.loads((root/"buildings.geojson").read_text())
    if geom.get("type")!="FeatureCollection" or len(geom["features"])!=report["feature_count"]:
        raise ValueError("source geometry/provenance mismatch")
    by_id={}
    for row in metrics:
        id_=str(row["candidate_id"])
        if id_ in by_id:
            raise ValueError("duplicate footprint id")
        by_id[id_]=row
    raw={}
    for ft in geom["features"]:
        id_=str(ft.get("id",""))
        if not id_ or id_ in raw:
            raise ValueError("duplicate or missing source id")
        raw[id_]=ft
    if set(by_id)!=set(raw):
        raise ValueError("metric/source id mismatch")
    x0,y0,x1,y1=report["scope_bbox_epsg3067"]
    to_wgs=Transformer.from_crs("EPSG:3067","EPSG:4326",always_xy=True)
    corners=[list(to_wgs.transform(x,y)) for x,y in [(x0,y0),(x1,y0),(x1,y1),(x0,y1),(x0,y0)]]
    extent={"type":"Polygon","coordinates":[corners]}
    observed=[]
    for id_,row in by_id.items():
        if row.get("geometry_status")!="computed":
            continue
        ft=raw[id_]
        poly=shape(ft.get("geometry"))
        if poly.is_empty or not poly.is_valid or poly.geom_type not in ("Polygon","MultiPolygon"):
            raise ValueError("upstream geometry marked valid but is invalid")
        area=float(row["footprint_area_m2"])
        if area<=0:
            raise ValueError("invalid footprint area")
        centroid=poly.centroid
        if not -90<=centroid.y<=90 or not -180<=centroid.x<=180:
            raise ValueError("unexpected WGS84 geometry coordinates; verify CRS")
        observed.append((centroid.y,centroid.x,area))
    if not observed:
        raise ValueError("no valid observations to aggregate")
    out.mkdir(parents=True,exist_ok=True)
    results={}
    for res in resolutions:
        if res not in (8,9,10):
            raise ValueError("unsupported resolution for the website")
        bins=defaultdict(list)
        for lat,lon,area in observed:
            bins[h3.latlng_to_cell(lat,lon,res)].append(area)
        rows=[{"cell_id":cell,"building_count":len(areas),
               "sum_footprint_area_m2":round(sum(areas),2),
               "mean_footprint_area_m2":round(sum(areas)/len(areas),2),
               "median_footprint_area_m2":round(median(areas),2),
               "data_origin":"real_derived_footprint",
               "provenance":"City of Helsinki WFS, bounded pilot",
               "operational_approval":False} for cell,areas in sorted(bins.items())]
        assert sum(r["building_count"] for r in rows)==len(observed)
        payload={"schema_version":"1.0","dataset":"Helsinki bounded building-footprint hex aggregate",
            "source":SOURCE,"attribution":ATTRIBUTION,"license":LICENSE,
            "data_origin":"real_derived_footprint","source_scope_epsg3067":report["scope_bbox_epsg3067"],
            "coverage_polygon_wgs84":extent,"source_snapshots":report.get("snapshots",[]),
            "building_count":len(metrics),"valid_footprint_count":len(observed),
            "invalid_footprint_count":len(metrics)-len(observed),
            "h3_resolution":res,"observed_cells_count":len(rows),
            "not_a_citywide_inventory":True,
            "does_not_establish_site_feasibility":True,
            "cells":rows}
        path=out/("helsinki-hex-obs-r"+str(res)+".json")
        path.write_text(json.dumps(payload,ensure_ascii=False,allow_nan=False,separators=(",",":"))+"\n",encoding="utf-8")
        results[res]={"cells":len(rows),"buildings":len(observed),"file":str(path)}
    return results

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser(description="Publish attributed Helsinki pilot hex aggregation only")
    p.add_argument("--pilot-dir",required=True)
    p.add_argument("--out",required=True)
    a=p.parse_args()
    print(json.dumps(aggregate_pilot(a.pilot_dir,a.out),indent=2))
