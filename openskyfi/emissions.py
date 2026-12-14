"""Transparent screening-level eVTOL lifecycle emissions scenario model.

Units: kWh, km, minutes, g CO2 / kWh, kg CO2e. No certified aircraft data
or claims of full ISO-compliant LCA. Missing lifecycle factors stay missing.
"""
from __future__ import annotations
from math import isfinite
from random import Random
from statistics import median
from typing import Mapping

def _number(d, key, *, positive=False, default=None):
    v = d.get(key, default)
    if v is None or isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v):
        raise ValueError(f"{key} must be a finite number")
    if v <= 0 if positive else v < 0:
        raise ValueError(f"{key} must be {'positive' if positive else 'nonnegative'}")
    return float(v)

def _fraction(d, key, default=None, inclusive_one=True):
    v = _number(d, key, default=default)
    if v > 1 or (not inclusive_one and v >= 1):
        raise ValueError(f"{key} must be in [0,1]" + ("." if inclusive_one else ")."))
    return v

def _energy(m, distance_km):
    speed = _number(m, "cruise_speed_kmh", positive=True)
    cruise_h = distance_km / speed
    segments = (
        ("cruise", cruise_h, _number(m, "cruise_power_kw")),
        ("hover", _number(m, "hover_minutes") / 60, _number(m, "hover_power_kw")),
        ("climb", _number(m, "climb_minutes") / 60, _number(m, "climb_power_kw")),
        ("descent", _number(m, "descent_minutes") / 60, _number(m, "descent_power_kw")),
        ("taxi", _number(m, "taxi_minutes") / 60, _number(m, "taxi_power_kw")),
    )
    aux_h = cruise_h + sum(hours for name, hours, _ in segments if name != "cruise")
    aux_h += _number(m, "turnaround_minutes") / 60
    kwh = {name: round(hours * power, 8) for name, hours, power in segments}
    kwh["auxiliary"] = round(aux_h * _number(m, "auxiliary_power_kw"), 8)
    return sum(kwh.values()), kwh

def _grid_factors(grid):
    if "charging_profile" not in grid:
        op = _number(grid, "consumption_co2_g_per_kwh")
        life = grid.get("lifecycle_co2e_g_per_kwh")
        return op, _number(grid, "lifecycle_co2e_g_per_kwh") if life is not None else None
    profile = grid["charging_profile"]
    if not isinstance(profile, list) or not profile:
        raise ValueError("charging_profile must be a non-empty list")
    total=0.; op=0.; life=0.; complete=True
    for segment in profile:
        if not isinstance(segment,dict):
            raise ValueError("invalid charging_profile item")
        weight=_fraction(segment, "energy_fraction")
        total+=weight
        op+=weight*_number(segment, "consumption_co2_g_per_kwh")
        if segment.get("lifecycle_co2e_g_per_kwh") is None:
            complete=False
        else:
            life+=weight*_number(segment, "lifecycle_co2e_g_per_kwh")
    if abs(total-1) > 1e-6:
        raise ValueError("charging_profile energy fractions must sum to 1")
    return op, life if complete else None

def assess_emissions(scenario: Mapping) -> dict:
    """One revenue departure plus attributed empty repositioning and infrastructure.

    Electricity CO2 is separated from lifecycle CO2e. Fingrid consumption factors
    quantify CO2 and do NOT alone justify a full lifecycle CO2e calculation.
    No fuel/supply or non-CO2 aviation effects are inferred implicitly.
    """
    if not isinstance(scenario, Mapping):
        raise ValueError("scenario must be an object")
    m, grid, life, ref = (scenario.get(k, {}) for k in ("mission", "grid", "lifecycle", "ground_reference"))
    if not all(isinstance(x, Mapping) for x in (m,grid,life,ref)):
        raise ValueError("invalid scenario section")
    distance=_number(m, "distance_km", positive=True)
    passengers=_number(m, "passengers")
    if passengers != int(passengers):
        raise ValueError("passengers must be an integer")
    revenue_kwh, breakdown=_energy(m, distance)
    reposition_rate=_number(m, "reposition_flights_per_revenue", default=0)
    reposition_distance=_number(m,"reposition_distance_km",default=distance)
    reposition_kwh,_=_energy(m,reposition_distance)
    eta=_fraction(m, "charging_efficiency")
    if eta <= 0:
        raise ValueError("charging_efficiency must exceed zero")
    site_kwh=_number(m, "site_kwh_per_departure", default=0)
    reserve=_fraction(m, "reserve_fraction", default=0, inclusive_one=False)
    battery=m.get("usable_battery_kwh")
    battery_feasible=None
    if battery is not None:
        cap=_number(m, "usable_battery_kwh", positive=True)
        battery_feasible=(revenue_kwh <= cap*(1-reserve)+1e-9 and reposition_kwh <= cap*(1-reserve)+1e-9)
    departures=1+reposition_rate
    consumed_aircraft_kwh=revenue_kwh+reposition_rate*reposition_kwh
    charging_grid_kwh=consumed_aircraft_kwh/eta
    site_grid_kwh=site_kwh*departures
    grid_total_kwh=charging_grid_kwh+site_grid_kwh
    op_intensity,life_intensity=_grid_factors(grid)
    grid_op_co2=grid_total_kwh*op_intensity/1000
    grid_lifecycle=grid_total_kwh*life_intensity/1000 if life_intensity is not None else None

    embodied={}
    for component, embodied_key, lifespan_key in (
        ("aircraft","aircraft_embodied_kg_co2e","aircraft_lifetime_departures"),
        ("battery","battery_embodied_kg_co2e","battery_lifetime_departures"),
        ("vertiport","vertiport_embodied_kg_co2e","vertiport_lifetime_departures"),
    ):
        amount=life.get(embodied_key)
        duration=life.get(lifespan_key)
        if amount is None and duration is None:
            embodied[component]=None
        elif amount is None or duration is None:
            raise ValueError(component+" embodied amount and lifetime must be supplied together")
        else:
            embodied[component]=departures*_number(life,embodied_key)/_number(life,lifespan_key,positive=True)
    maintenance=life.get("maintenance_kg_co2e_per_departure")
    maintenance=departures*_number(life,"maintenance_kg_co2e_per_departure") if maintenance is not None else None
    access=life.get("ground_access_kg_co2e_per_revenue")
    access=_number(life,"ground_access_kg_co2e_per_revenue") if access is not None else None
    components={**{k+"_kg_co2e":v for k,v in embodied.items()},
                "maintenance_kg_co2e": maintenance, "ground_access_kg_co2e": access}
    all_known=grid_lifecycle is not None and all(x is not None for x in components.values())
    lifecycle_total=grid_lifecycle+sum(components.values()) if all_known else None
    passenger_km=passengers*distance
    per_pkm=lifecycle_total/passenger_km if lifecycle_total is not None and passenger_km>0 else None

    baseline=None
    if ref:
        if passengers<=0:
            raise ValueError("passenger ground baseline requires positive passengers")
        ground_distance=_number(ref, "ground_distance_km", positive=True)
        ground_intensity=_number(ref, "kg_co2e_per_passenger_km")
        displaced=_fraction(ref, "displaced_ground_trip_fraction", default=1)
        baseline=ground_distance*passengers*ground_intensity*displaced
    net=lifecycle_total-baseline if baseline is not None and lifecycle_total is not None else None
    return {
        "data_origin": scenario.get("data_origin","user_scenario_assumptions"),
        "system_boundary": "one revenue departure with attributed empty repositioning and shared infrastructure",
        "mission_distance_km": distance, "passengers":int(passengers),
        "revenue_aircraft_kwh":round(revenue_kwh,6), "energy_by_segment_kwh":breakdown,
        "empty_repositioning_aircraft_kwh":round(reposition_rate*reposition_kwh,6),
        "reserve_energy_counted_in_emissions":False,
        "battery_energy_feasible_under_assumptions":battery_feasible,
        "total_grid_kwh":round(grid_total_kwh,6),
        "electricity_consumption_co2_kg":round(grid_op_co2,6),
        "electricity_lifecycle_co2e_kg":round(grid_lifecycle,6) if grid_lifecycle is not None else None,
        "components":{k:round(v,6) if v is not None else None for k,v in components.items()},
        "total_lifecycle_kg_co2e":round(lifecycle_total,6) if lifecycle_total is not None else None,
        "kg_co2e_per_passenger_km":round(per_pkm,6) if per_pkm is not None else None,
        "displaced_ground_baseline_kg_co2e":round(baseline,6) if baseline is not None else None,
        "net_vs_displaced_ground_kg_co2e":round(net,6) if net is not None else None,
        "missing_inputs":[*([k for k,v in components.items() if v is None]),
                          *(["electricity_lifecycle_co2e_g_per_kwh"] if grid_lifecycle is None else []),
                          *(["ground_reference"] if baseline is None else [])],
        "can_claim_full_lifecycle_comparison":all_known and baseline is not None,
        "operational_approval":False,
    }

def sensitivity(scenario, bounds, *, draws=500, seed=2030):
    """Deterministic bounded what-if sampling, NOT a calibrated confidence interval.
    Keys: energy_power_multiplier, grid_intensity_multiplier, repositioning_multiplier.
    Values: [low, high]. Constant uniform sensitivity ranges represent assumptions.
    """
    if not 1<=draws<=20000 or isinstance(draws,bool):
        raise ValueError("draws must be between 1 and 20000")
    supported={"energy_power_multiplier","grid_intensity_multiplier","repositioning_multiplier"}
    if set(bounds)-supported:
        raise ValueError("unknown sensitivity parameter")
    for key, pair in bounds.items():
        if not isinstance(pair,(list,tuple)) or len(pair)!=2 or not all(isinstance(x,(int,float)) and not isinstance(x,bool) and isfinite(x) and x>=0 for x in pair) or pair[0]>pair[1]:
            raise ValueError("invalid sensitivity bounds")
    import copy
    rng=Random(seed);out=[]
    for _ in range(draws):
        inp=copy.deepcopy(scenario)
        multiplier={k:rng.uniform(*bounds[k]) if k in bounds else 1 for k in supported}
        for key in ("cruise_power_kw","hover_power_kw","climb_power_kw","descent_power_kw","taxi_power_kw","auxiliary_power_kw"):
            inp["mission"][key]*=multiplier["energy_power_multiplier"]
        inp["mission"]["reposition_flights_per_revenue"]=inp["mission"].get("reposition_flights_per_revenue",0)*multiplier["repositioning_multiplier"]
        if "charging_profile" in inp["grid"]:
            for item in inp["grid"]["charging_profile"]:
                item["consumption_co2_g_per_kwh"]*=multiplier["grid_intensity_multiplier"]
                if item.get("lifecycle_co2e_g_per_kwh") is not None:item["lifecycle_co2e_g_per_kwh"]*=multiplier["grid_intensity_multiplier"]
        else:
            inp["grid"]["consumption_co2_g_per_kwh"]*=multiplier["grid_intensity_multiplier"]
            if inp["grid"].get("lifecycle_co2e_g_per_kwh") is not None:
                inp["grid"]["lifecycle_co2e_g_per_kwh"]*=multiplier["grid_intensity_multiplier"]
        out.append(assess_emissions(inp))
    def quantile(seq,alpha):
        seq=sorted(seq);idx=(len(seq)-1)*alpha;lo=int(idx);frac=idx-lo
        return seq[lo]*(1-frac)+seq[min(lo+1,len(seq)-1)]*frac
    metrics=("electricity_consumption_co2_kg","total_lifecycle_kg_co2e","net_vs_displaced_ground_kg_co2e")
    return {"draws":draws,"seed":seed,"ranges":bounds,
            "sampling":"independent uniform what-if assumptions; not calibrated intervals",
            "results":{k:({f"p{int(p*100):02d}":round(quantile(values,p),6) for p in (.05,.5,.95)}
                            if (values:=[r[k] for r in out if r[k] is not None]) else None) for k in metrics}}

if __name__=="__main__":
    import argparse,json
    from pathlib import Path
    p=argparse.ArgumentParser()
    p.add_argument("scenario_json")
    p.add_argument("--out")
    p.add_argument("--draws",type=int,default=0)
    p.add_argument("--seed",type=int,default=2030)
    a=p.parse_args()
    payload=json.loads(Path(a.scenario_json).read_text())
    output=assess_emissions(payload)
    if a.draws:
        output["sensitivity"]=sensitivity(payload,{"energy_power_multiplier":[.8,1.2],"grid_intensity_multiplier":[.6,1.4],"repositioning_multiplier":[.5,1.5]},draws=a.draws,seed=a.seed)
    data=json.dumps(output,indent=2,allow_nan=False)
    if a.out:
        Path(a.out).parent.mkdir(parents=True,exist_ok=True)
        Path(a.out).write_text(data+"\n")
    else:
        print(data)
