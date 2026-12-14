import json
from pathlib import Path
import pytest
from openskyfi.emissions import assess_emissions, sensitivity

def example():
    return json.loads((Path(__file__).parents[1]/"examples"/"emissions_scenario.json").read_text())

def test_segment_energy_and_reference():
    r=assess_emissions(example())
    assert r["revenue_aircraft_kwh"]==pytest.approx(
      25/150*180+2/60*400+1.5/60*260+1.5/60*110+3/60*18+
      (25/150+(2+1.5+1.5+3+12)/60)*5)
    assert r["total_grid_kwh"] > r["revenue_aircraft_kwh"]
    assert r["electricity_lifecycle_co2e_kg"] > r["electricity_consumption_co2_kg"]
    assert r["total_lifecycle_kg_co2e"] > r["electricity_lifecycle_co2e_kg"]
    assert r["displaced_ground_baseline_kg_co2e"]==pytest.approx(32*2*.08)
    assert r["net_vs_displaced_ground_kg_co2e"]==pytest.approx(r["total_lifecycle_kg_co2e"]-5.12,abs=1e-5)
    assert r["can_claim_full_lifecycle_comparison"] and not r["reserve_energy_counted_in_emissions"]

def test_missing_lifecycle_never_fabricates_full_lca():
    e=example();del e["grid"]["lifecycle_co2e_g_per_kwh"]
    r=assess_emissions(e)
    assert r["electricity_consumption_co2_kg"] > 0
    assert r["total_lifecycle_kg_co2e"] is None
    assert not r["can_claim_full_lifecycle_comparison"]

def test_lifecycle_missing_components_prevents_complete():
    e=example();del e["lifecycle"]["battery_embodied_kg_co2e"];del e["lifecycle"]["battery_lifetime_departures"]
    assert assess_emissions(e)["total_lifecycle_kg_co2e"] is None

def test_missing_reference_is_not_zero():
    e=example();e["ground_reference"]={}
    r=assess_emissions(e)
    assert r["net_vs_displaced_ground_kg_co2e"] is None

def test_repositioning_and_site_energy_increase_emissions():
    e=example();base=assess_emissions(e)
    e["mission"]["reposition_flights_per_revenue"]=0
    new=assess_emissions(e)
    assert new["total_grid_kwh"] < base["total_grid_kwh"]

def test_profiles_weighted_exact():
    e=example()
    e["grid"]={"charging_profile":[{"energy_fraction":.25,"consumption_co2_g_per_kwh":40,"lifecycle_co2e_g_per_kwh":70},
      {"energy_fraction":.75,"consumption_co2_g_per_kwh":120,"lifecycle_co2e_g_per_kwh":140}]}
    r=assess_emissions(e)
    assert r["electricity_consumption_co2_kg"]==pytest.approx(r["total_grid_kwh"]*.100,abs=1e-4)
    e["grid"]["charging_profile"][1]["energy_fraction"]=.50
    with pytest.raises(ValueError,match="sum to 1"):assess_emissions(e)

def test_battery_dispatch_constraint_distinct_from_consumption():
    e=example();e["mission"]["usable_battery_kwh"]=10
    assert assess_emissions(e)["battery_energy_feasible_under_assumptions"] is False
    e["mission"]["usable_battery_kwh"]=1000
    assert assess_emissions(e)["battery_energy_feasible_under_assumptions"] is True

@pytest.mark.parametrize("section,key,val",[
 ("mission","distance_km",0),("mission","cruise_speed_kmh",0),
 ("mission","passengers",2.5),("mission","charging_efficiency",0),
 ("mission","reserve_fraction",1),("mission","hover_power_kw",-1),
 ("grid","consumption_co2_g_per_kwh",float("nan")),
 ("lifecycle","aircraft_lifetime_departures",0),
 ("ground_reference","displaced_ground_trip_fraction",1.01),
])
def test_bad_inputs(section,key,val):
    e=example();e[section][key]=val
    with pytest.raises(ValueError):assess_emissions(e)

def test_sensitivity_deterministic_and_bounded():
    e=example();b={"grid_intensity_multiplier":[.7,1.2],"energy_power_multiplier":[.8,1.1]}
    a=sensitivity(e,b,draws=40,seed=12)
    assert a==sensitivity(e,b,draws=40,seed=12)
    s=a["results"]["total_lifecycle_kg_co2e"]
    assert s["p05"]<=s["p50"]<=s["p95"]
    with pytest.raises(ValueError):sensitivity(e,{"unknown":[0,1]})
