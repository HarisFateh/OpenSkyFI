import pytest
from openskyfi.model import assess, WEIGHTS, GATES, combine_sound_levels, electricity_co2_kg
from openskyfi.geometry import footprint_metrics

def test_unknown():
    r=assess({},{});assert r["score"] is None and r["score_lower_bound"]==0 and r["score_upper_bound"]==100

def test_failure_overrides():
    r=assess(dict.fromkeys(WEIGHTS,1),{"planning":"fail"});assert r["score"] is None and r["status"]=="excluded_under_scenario"

def test_complete():
    r=assess(dict.fromkeys(WEIGHTS,.5),dict.fromkeys(GATES,"pass"));assert r["score"]==50 and not r["operational_approval"]

def test_missing():
    r=assess({"geometry":.8},{});assert r["score_lower_bound"]==16 and r["score_upper_bound"]==96

def test_invalid():
    with pytest.raises(ValueError):assess({"noise":1.2},{})
    with pytest.raises(ValueError):assess({},{"airspace":"yes"})

def test_units():
    assert combine_sound_levels([60,60])==pytest.approx(63.0103)
    assert electricity_co2_kg(90,100,.9)==pytest.approx(10)

def test_footprint():
    g={"type":"Polygon","coordinates":[[[385000,6670000],[385040,6670000],[385040,6670030],[385000,6670030],[385000,6670000]]]}
    r=footprint_metrics(g,"EPSG:3067");assert r["footprint_area_m2"]==1200 and r["roof_usable_area_m2"] is None
