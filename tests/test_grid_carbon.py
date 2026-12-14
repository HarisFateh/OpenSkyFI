import json
from pathlib import Path
import pytest
from openskyfi.grid_carbon import normalize_intervals,fetch_fingrid,optimize_charge

def slots():
    return json.loads((Path(__file__).parents[1]/"examples/fingrid_synthetic_15min.json").read_text())["rows"]

def test_optimal_accounting_carbon():
    plan=optimize_charge(slots(),required_kwh=20,max_power_kw=40)
    assert sum(x["selected_kwh"] for x in plan["schedule"])==pytest.approx(20)
    assert plan["average_grid_accounting_co2_kg"]==pytest.approx((10*35+10*45)/1000)
    assert plan["earliest_charge_co2_kg"]==pytest.approx((10*130+10*35)/1000)
    assert plan["accounting_co2_difference_vs_earliest_kg"]<0
    assert "NOT marginal" in plan["caveat"]

def test_cost_priority_and_feasibility():
    prices=[0.02,0.2,0.1,0.05]
    p=optimize_charge(slots(),required_kwh=20,max_power_kw=40,objective="cost",price_eur_per_kwh=prices)
    assert p["cost_eur"]==pytest.approx(.7)
    with pytest.raises(ValueError): optimize_charge(slots(),required_kwh=50,max_power_kw=40)
    with pytest.raises(ValueError): optimize_charge(slots(),required_kwh=10,max_power_kw=40,objective="cost")

def test_fingrid_parse_and_missing_interval():
    rows=[{"datasetId":396,"startTime":s["start_utc"],"endTime":s["end_utc"],"value":s["g_co2_per_kwh"]} for s in slots()]
    parsed=normalize_intervals(list(reversed(rows)),"2026-12-14T08:00:00Z","2026-12-14T09:00:00Z")
    assert len(parsed)==4
    with pytest.raises(ValueError):normalize_intervals(rows[1:],"2026-12-14T08:00:00Z","2026-12-14T09:00:00Z")
    rows[2]["startTime"]="2026-12-14T08:34:00Z"
    with pytest.raises(ValueError):normalize_intervals(rows)
    with pytest.raises(ValueError):normalize_intervals([{**rows[0],"datasetId":266}])

def test_fingrid_key_only_in_header():
    raw=[{"datasetId":396,"startTime":s["start_utc"],"endTime":s["end_utc"],"value":s["g_co2_per_kwh"]} for s in slots()]
    class R:
        def raise_for_status(self):pass
        def json(self):return raw
    class S:
        def get(self,url,**kw):
            assert url.endswith("/396/data")
            assert kw["headers"]["x-api-key"]=="secret-is-not-in-url"
            assert "secret-is-not-in-url" not in repr(kw["params"])
            assert kw["params"]["pageSize"]==500
            return R()
    result=fetch_fingrid("2026-12-14T08:00:00Z","2026-12-14T09:00:00Z",
                         api_key="secret-is-not-in-url",session=S())
    assert len(result["rows"])==4
    assert "secret-is-not-in-url" not in repr(result)
    with pytest.raises(ValueError):fetch_fingrid("2026-12-14T08:00:00Z","2026-12-14T09:00:00Z",api_key="")

def test_reject_ambiguous_time():
    with pytest.raises(ValueError):normalize_intervals([{"datasetId":396,"startTime":"2026-12-14T08:00:00","endTime":"2026-12-14T08:15:00","value":33}])

def test_grid_schedule_feeds_lifecycle_engine():
    from openskyfi.grid_carbon import grid_profile_from_schedule
    from openskyfi.emissions import assess_emissions
    scenario=json.loads((Path(__file__).parents[1]/"examples/emissions_scenario.json").read_text())
    plan=optimize_charge(slots(),required_kwh=20,max_power_kw=40)
    grid=grid_profile_from_schedule(plan)
    assert sum(x["energy_fraction"] for x in grid["charging_profile"])==pytest.approx(1)
    scenario["grid"]=grid
    missing=assess_emissions(scenario)
    assert missing["total_lifecycle_kg_co2e"] is None
    grid=grid_profile_from_schedule(plan,lifecycle_co2e_g_per_kwh=130)
    scenario["grid"]=grid
    complete=assess_emissions(scenario)
    assert complete["total_lifecycle_kg_co2e"]>0
    assert complete["electricity_consumption_co2_kg"]>0
