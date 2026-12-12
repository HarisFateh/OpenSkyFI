"""Export real, non-locational metric records from a completed Helsinki pilot."""
import argparse, hashlib, json, math
from pathlib import Path
from openskyfi import __version__

CATALOGUE = "https://avoindata.suomi.fi/data/fi/dataset/helsingin-rakennukset"
ATTRIBUTION = "Data and maps © City of Helsinki, City Survey Services"
LICENSE = "https://creativecommons.org/licenses/by/4.0/"
LAYER = "avoindata:Rakennukset_alue"

def build(pilot_dir, out):
    pilot, out = Path(pilot_dir), Path(out)
    report=json.loads((pilot/"acquisition_report.json").read_text())
    rows=json.loads((pilot/"footprint_metrics.json").read_text())
    if not report.get("complete_within_requested_scope") or report["feature_count"] != len(rows):
        raise ValueError("Incomplete pilot")
    snapshots=report["snapshots"]
    if not snapshots or any(s.get("layer")!=LAYER or s.get("crs_requested")!="EPSG:4326" or not s.get("sha256") or not s.get("retrieved_at_utc") for s in snapshots):
        raise ValueError("Unexpected source or missing provenance")
    bbox=report["scope_bbox_epsg3067"]
    if bbox != [385000,6670000,386000,6671000]:
        raise ValueError("This release card describes a fixed study window")
    metrics=[]
    for r in rows:
        if r["geometry_status"]!="computed": continue
        a,p=r["footprint_area_m2"],r["footprint_perimeter_m"]
        e,n=r["centroid_e3067"],r["centroid_n3067"]
        if not all(math.isfinite(x) for x in (a,p,e,n)) or min(a,p)<=0:
            raise ValueError("Invalid metric feature")
        if not (bbox[0]-2000<=e<=bbox[2]+2000 and bbox[1]-2000<=n<=bbox[3]+2000):
            raise ValueError("Unexpected centroid: verify source CRS and study scope")
        c=4*math.pi*a/p**2
        if not 0<c<=1.02: raise ValueError("Unexpected compactness")
        metrics.append((a,p,min(1,round(c,6))))
    if not metrics: raise ValueError("No valid footprints")
    records=[{"record_id":f"hel-foot-{i:06d}","data_origin":"real_derived_footprint",
              "municipality":"Helsinki","footprint_area_m2":a,"footprint_perimeter_m":p,
              "compactness":c,"roof_usable_area_m2":None,"roof_slope_deg":None,
              "structural_capacity_kn_m2":None,"operational_approval":False}
             for i,(a,p,c) in enumerate(sorted(metrics))]
    out.mkdir(parents=True,exist_ok=True)
    data=out/"footprints.jsonl"
    data.write_bytes("".join(json.dumps(r,sort_keys=True,allow_nan=False)+"\n" for r in records).encode())
    manifest={"schema_version":"1.0","data_origin":"real_derived_footprint","model_version":__version__,
              "source_catalogue":CATALOGUE,"source_layer":LAYER,"attribution":ATTRIBUTION,"license":"CC-BY-4.0","license_url":LICENSE,
              "source_bbox_epsg3067":bbox,"source_snapshots":snapshots,"metric_crs":"EPSG:3067",
              "input_count":len(rows),"record_count":len(records),"invalid_geometry_count":len(rows)-len(records),
              "sha256":hashlib.sha256(data.read_bytes()).hexdigest(),"operational_approval":False,
              "method":"rounded metric footprint area/perimeter, derived compactness; no geometry, addresses or source IDs; invalid geometries excluded"}
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    card=Path(__file__).resolve().parents[1]/"datasets"/"helsinki_footprints"/"README.md"
    (out/"README.md").write_bytes(card.read_bytes())
    return manifest

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--pilot-dir",required=True);p.add_argument("--out",required=True)
    a=p.parse_args();m=build(a.pilot_dir,a.out)
    print(json.dumps({k:m[k] for k in ("input_count","record_count","invalid_geometry_count","sha256","license")},indent=2))
