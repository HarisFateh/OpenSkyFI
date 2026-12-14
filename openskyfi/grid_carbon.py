"""Fingrid grid emissions ingestion and transparent carbon-accounting charge planning.

Fingrid dataset 396 measures the average CO2 intensity of electricity consumed
in Finland, NOT marginal emissions or grid lifecycle CO2e. Time stamps are UTC.
Charging schedule optimisation minimises *accounted average CO2*, not proven
systemwide emissions reduction. No keys are ever logged or written to disk.
"""
from __future__ import annotations
import json
from datetime import datetime, timezone, timedelta
from math import isfinite
from pathlib import Path
import requests

API = "https://data.fingrid.fi/api/datasets/396/data"
SOURCE="https://data.fingrid.fi/en/datasets/396"
ATTRIBUTION="Fingrid Oyj, dataset 396, CC BY 4.0"

def utc(timestamp):
    if not isinstance(timestamp,str):
        raise ValueError("UTC timestamp string required")
    try:
        date=datetime.fromisoformat(timestamp.replace("Z","+00:00"))
    except ValueError as exc:
        raise ValueError("invalid ISO 8601 timestamp") from exc
    if date.tzinfo is None or date.utcoffset()!=timedelta():
        raise ValueError("explicit UTC timestamps required")
    return date.astimezone(timezone.utc)

def normalize_intervals(raw,start=None,end=None):
    """Reject overlaps, gaps, negative factors and incorrect dataset IDs."""
    if not isinstance(raw,list) or not raw:
        raise ValueError("nonempty interval list required")
    rows=[]
    for item in raw:
        if not isinstance(item,dict) or item.get("datasetId")!=396:
            raise ValueError("unexpected source data")
        s=utc(item.get("startTime")); e=utc(item.get("endTime"))
        value=item.get("value")
        if s>=e or not isinstance(value,(int,float)) or isinstance(value,bool) or not isfinite(value) or value<0:
            raise ValueError("bad interval or emission factor")
        if (e-s).total_seconds()>3600:
            raise ValueError("unexpected dataset interval length")
        rows.append({"start_utc":s.isoformat().replace("+00:00","Z"),
                     "end_utc":e.isoformat().replace("+00:00","Z"),
                     "g_co2_per_kwh":float(value),"source_dataset_id":396})
    rows.sort(key=lambda x:x["start_utc"])
    for a,b in zip(rows,rows[1:]):
        if utc(a["end_utc"])!=utc(b["start_utc"]):
            raise ValueError("missing/overlapping intervals: fail closed")
    if start is not None and utc(rows[0]["start_utc"])>utc(start):
        raise ValueError("source does not cover start")
    if end is not None and utc(rows[-1]["end_utc"])<utc(end):
        raise ValueError("source does not cover end")
    return rows

def fetch_fingrid(start,end,*,api_key,session=None,page_size=500):
    """Download a bounded <=24h quarter-hour segment with explicit key header."""
    beginning=utc(start);ending=utc(end)
    if not beginning<ending or ending-beginning>timedelta(hours=24):
        raise ValueError("choose a positive window up to 24 h")
    if not api_key or not isinstance(api_key,str):
        raise ValueError("FINGRID_API_KEY is required")
    if not isinstance(page_size,int) or not 1<=page_size<=5000:
        raise ValueError("invalid page size")
    headers={"x-api-key":api_key,"Accept":"application/json"}
    params={"startTime":beginning.isoformat().replace("+00:00","Z"),
            "endTime":ending.isoformat().replace("+00:00","Z"),
            "pageSize":page_size,"sortBy":"startTime","sortOrder":"asc"}
    response=(session or requests.Session()).get(API,headers=headers,params=params,timeout=(15,75))
    response.raise_for_status()
    payload=response.json()
    items=payload if isinstance(payload,list) else payload.get("data") if isinstance(payload,dict) else None
    if not isinstance(items,list):
        raise ValueError("unexpected API response structure")
    if len(items)>=page_size:
        raise ValueError("page may be truncated: subdivide query and retry")
    rows=normalize_intervals(items,start,end)
    return {"source":SOURCE,"attribution":ATTRIBUTION,"unit":"gCO2/kWh",
            "factor_basis":"national electricity consumption average CO2; not marginal or lifecycle CO2e",
            "requested_start_utc":start,"requested_end_utc":end,"rows":rows}

def optimize_charge(rows,*,required_kwh,max_power_kw,objective="co2",price_eur_per_kwh=None):
    """Minimise summed accounting CO2 or electricity costs with independent slot caps.

    Assumptions: perfect dispatch within a given charging window, no variable
    charge efficiency, no battery degradation, no demand peak penalty.
    Accepts only actual intervals; baseline is earliest-available charging.
    """
    if not isinstance(required_kwh,(int,float)) or not isfinite(required_kwh) or required_kwh<=0:
        raise ValueError("positive requested energy required")
    if not isinstance(max_power_kw,(int,float)) or not isfinite(max_power_kw) or max_power_kw<=0:
        raise ValueError("positive charger power required")
    if objective not in ("co2","cost"):
        raise ValueError("unsupported objective")
    if objective=="cost" and price_eur_per_kwh is None:
        raise ValueError("price series required for cost objective")
    if price_eur_per_kwh is not None and (len(price_eur_per_kwh)!=len(rows) or any(
        not isinstance(x,(int,float)) or isinstance(x,bool) or not isfinite(x) for x in price_eur_per_kwh)):
        raise ValueError("invalid price series")
    if not rows:
        raise ValueError("empty charging window")
    slots=[]
    for i,r in enumerate(rows):
        if r.get("source_dataset_id")!=396:
            raise ValueError("unexpected emission source")
        start=utc(r["start_utc"]);end=utc(r["end_utc"])
        rate=r["g_co2_per_kwh"]
        if start>=end or not isinstance(rate,(int,float)) or not isfinite(rate) or rate<0:
            raise ValueError("invalid charging interval")
        capacity=max_power_kw*(end-start).total_seconds()/3600
        slots.append({"index":i,"start_utc":r["start_utc"],"end_utc":r["end_utc"],
                      "capacity_kwh":capacity,"g_co2_per_kwh":rate,
                      "price_eur_per_kwh":price_eur_per_kwh[i] if price_eur_per_kwh is not None else None})
    sorted_chrono=sorted(slots,key=lambda x:x["start_utc"])
    for a,b in zip(sorted_chrono,sorted_chrono[1:]):
        if utc(a["end_utc"])>utc(b["start_utc"]):
            raise ValueError("overlapping charging slots")
    total_capacity=sum(s["capacity_kwh"] for s in slots)
    if total_capacity+1e-10<required_kwh:
        raise ValueError("insufficient charging window / power")

    def alloc(order):
        remain=required_kwh;allocated={}
        for slot in order:
            amount=min(slot["capacity_kwh"],max(0,remain))
            allocated[slot["index"]]=amount
            remain-=amount
        if remain>1e-8:raise ValueError("insufficient charging capacity")
        return allocated
    base=alloc(sorted_chrono)
    optimal=alloc(sorted(slots,key=lambda x:(x["g_co2_per_kwh"] if objective=="co2" else x["price_eur_per_kwh"],x["start_utc"])))
    def emission(m):return sum(m[s["index"]]*s["g_co2_per_kwh"]/1000 for s in slots)
    def cost(m):
        return None if price_eur_per_kwh is None else sum(m[s["index"]]*s["price_eur_per_kwh"] for s in slots)
    result={"objective":objective,"total_charging_kwh":round(required_kwh,6),
            "average_grid_accounting_co2_kg":round(emission(optimal),6),
            "earliest_charge_co2_kg":round(emission(base),6),
            "accounting_co2_difference_vs_earliest_kg":round(emission(optimal)-emission(base),6),
            "cost_eur":round(cost(optimal),6) if cost(optimal) is not None else None,
            "source":SOURCE,
            "caveat":"Accounting with historic/assumed average consumption CO2; NOT marginal grid reduction or guaranteed feasible dispatch",
            "schedule":[{**s,"selected_kwh":round(optimal[s["index"]],6)} for s in sorted_chrono]}
    return result

def grid_profile_from_schedule(plan, *, lifecycle_co2e_g_per_kwh=None):
    """Connect selected charging slots to openskyfi.emissions.assess_emissions.

    National observed *consumption CO2* values flow through intact. Lifecycle
    factors remain missing unless independently supplied. Zero-kWh slots are
    excluded; fractions are renormalised to avoid roundoff in plan exports.
    """
    if not isinstance(plan,dict) or not isinstance(plan.get("schedule"),list):
        raise ValueError("charging plan required")
    selected=[r for r in plan["schedule"] if r.get("selected_kwh",0)>0]
    total=sum(r["selected_kwh"] for r in selected)
    if total<=0:raise ValueError("no allocated charging energy")
    if lifecycle_co2e_g_per_kwh is not None and (
        not isinstance(lifecycle_co2e_g_per_kwh,(int,float))
        or isinstance(lifecycle_co2e_g_per_kwh,bool)
        or not isfinite(lifecycle_co2e_g_per_kwh) or lifecycle_co2e_g_per_kwh<0):
        raise ValueError("invalid lifecycle factor")
    profile=[]
    for row in selected:
        item={"energy_fraction":row["selected_kwh"]/total,
              "consumption_co2_g_per_kwh":row["g_co2_per_kwh"]}
        if lifecycle_co2e_g_per_kwh is not None:
            item["lifecycle_co2e_g_per_kwh"]=lifecycle_co2e_g_per_kwh
        profile.append(item)
    return {"charging_profile":profile,
            "source":SOURCE,
            "factor_basis":"observed/assumed consumption-average CO2, not marginal",
            "lifecycle_factor_source":"separate analyst assumption" if lifecycle_co2e_g_per_kwh is not None else None}

if __name__=="__main__":
    import argparse,os
    p=argparse.ArgumentParser(description="Fetch bounded Finnish consumption CO2 or optimise an offline charging schedule")
    p.add_argument("--start",help="UTC ISO timestamp")
    p.add_argument("--end",help="UTC ISO timestamp")
    p.add_argument("--input",help="existing JSON intervals (avoids live API)")
    p.add_argument("--required-kwh",type=float,default=50)
    p.add_argument("--max-kw",type=float,default=100)
    p.add_argument("--out",required=True)
    a=p.parse_args()
    if a.input:
        payload=json.loads(Path(a.input).read_text())
    else:
        if not a.start or not a.end:p.error("provide both --start and --end")
        payload=fetch_fingrid(a.start,a.end,api_key=os.environ.get("FINGRID_API_KEY"))
    result={"source_snapshot":payload,"charging_plan":optimize_charge(payload["rows"],required_kwh=a.required_kwh,max_power_kw=a.max_kw)}
    dest=Path(a.out);dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print("Charge accounting written to "+str(dest))
