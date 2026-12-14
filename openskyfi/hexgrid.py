"""Reproducible, hierarchical H3 study grids. Not automatically viable sites."""
from __future__ import annotations
import json
from math import isfinite, log
from pathlib import Path
from typing import Mapping

try:
    import h3
except ImportError:
    h3=None

# Context centres only; official municipality boundaries must be supplied to
# claim full municipal coverage. H3 disk uses a user-defined study radius.
CITY_CENTRES={
    "Helsinki":(60.1699,24.9384),"Espoo":(60.2055,24.6559),
    "Vantaa":(60.2934,25.0378),"Tampere":(61.4978,23.761),
    "Turku":(60.4518,22.2666),"Oulu":(65.0121,25.4651),
    "Jyväskylä":(62.2426,25.7473),"Kuopio":(62.8924,27.677),
    "Lahti":(60.9827,25.661),"Vaasa":(63.0951,21.6165),
    "Rovaniemi":(66.5039,25.7294),
    "Lappeenranta":(61.0583,28.1887),"Seinäjoki":(62.7903,22.8403),
    "Joensuu":(62.6010,29.7636)
}

def _require_h3():
    if h3 is None:
        raise RuntimeError("H3 not installed; pip install h3>=4,<5")

def study_cells(city, *, resolution=9, ring=8, max_cells=15000):
    """H3 k-ring around a city context centre; not an administrative polygon."""
    _require_h3()
    if city not in CITY_CENTRES:
        raise ValueError("unsupported city")
    if not isinstance(resolution,int) or isinstance(resolution,bool) or not 0<=resolution<=15:
        raise ValueError("H3 resolution out of range")
    if not isinstance(ring,int) or isinstance(ring,bool) or not 0<=ring<=100:
        raise ValueError("invalid grid ring")
    if not isinstance(max_cells,int) or max_cells<1:
        raise ValueError("invalid cell budget")
    centre=CITY_CENTRES[city]
    origin=h3.latlng_to_cell(*centre,resolution)
    # Spherical area varies: rings are index-distance windows, NOT metric radii.
    cell_ids=sorted(h3.grid_disk(origin,ring))
    if len(cell_ids)>max_cells:
        raise ValueError("cell budget exceeded; reduce ring")
    return cell_ids

def normalized_shannon_contribution_entropy(features: Mapping,weights: Mapping):
    """0..1 entropy of *observed positive weighted contributions*.

    High diversity is NOT high certainty, safety or suitability. If no
    observed positive contribution, returns None.
    """
    if not weights or any(not isinstance(w,(int,float)) or not isfinite(w) or w<0 for w in weights.values()):
        raise ValueError("invalid weights")
    observed=[]
    for name,w in weights.items():
        val=features.get(name)
        if val is None:continue
        if not isinstance(val,(float,int)) or isinstance(val,bool) or not isfinite(val) or not 0<=val<=1:
            raise ValueError("feature outside [0,1]")
        if w>0: observed.append(w*val)
    total=sum(observed)
    if total<=0:return None
    if len(observed)==1:return 0.
    prob=[v/total for v in observed if v>0]
    return -sum(p*log(p) for p in prob)/log(len(observed))

def cells_geojson(city, cells, *, scores=None, weights=None):
    """GeoJSON feature collection; scores must carry provenance and coverage."""
    _require_h3()
    collection=[]
    for cell in sorted(cells):
        if not h3.is_valid_cell(cell):
            raise ValueError("invalid H3 ID")
        boundary=h3.cell_to_boundary(cell)
        polygon=[[lon,lat] for lat,lon in boundary]
        polygon.append(polygon[0])
        lat,lon=h3.cell_to_latlng(cell)
        props={"cell_id":cell,"city_context":city,"h3_resolution":h3.get_resolution(cell),
               "data_origin":"study_grid_no_site_assessment","feasibility_status":"not_assessed",
               "coverage":0,"contribution_entropy":None,"operational_approval":False}
        if scores and cell in scores:
            row=scores[cell]
            if not isinstance(row,Mapping) or row.get("data_origin") not in ("real_observation","synthetic_demonstration") or row.get("operational_approval") is not False:
                raise ValueError("scores require explicit provenance and non-approval")
            props.update(row)
            if weights is not None and "features" in row:
                props["contribution_entropy"]=normalized_shannon_contribution_entropy(row["features"],weights)
        collection.append({"type":"Feature","id":cell,"properties":props,
            "geometry":{"type":"Polygon","coordinates":[polygon]}})
    return {"type":"FeatureCollection","features":collection,
            "metadata":{"city_context":city,"boundary_type":"H3 disk around city centre, NOT municipality boundary",
                        "spatial_model":"H3","operational_approval":False}}

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser(description="Generate H3 study grid (not site approval)")
    p.add_argument("--city",choices=sorted(CITY_CENTRES),required=True)
    p.add_argument("--resolution",type=int,default=9)
    p.add_argument("--ring",type=int,default=8)
    p.add_argument("--out",required=True)
    a=p.parse_args()
    data=cells_geojson(a.city,study_cells(a.city,resolution=a.resolution,ring=a.ring))
    path=Path(a.out);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False)+"\n",encoding="utf-8")
    print(f"{len(data['features'])} H3 cells -> {path}")
