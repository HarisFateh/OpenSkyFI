"""Uncalibrated research screening. No operational approval."""
from math import isfinite, log10
from .. import __version__

WEIGHTS = {"geometry": .20, "noise": .18, "weather": .13, "mobility": .18,
           "environment": .12, "energy": .09, "economics": .10}
GATES = ("airspace", "planning", "structure_or_ground", "obstacle_assessment", "emergency_access")

def assess(features, gates, weights=None):
    weights = WEIGHTS if weights is None else weights
    if set(weights) != set(WEIGHTS) or any(not isfinite(w) or w < 0 for w in weights.values()) or abs(sum(weights.values())-1)>1e-8:
        raise ValueError("weights must be nonnegative and sum to one")
    if set(features)-set(weights) or set(gates)-set(GATES):
        raise ValueError("unknown feature or gate")
    for key, value in features.items():
        if value is not None and (isinstance(value,bool) or not isinstance(value,(int,float)) or not isfinite(value) or not 0 <= value <= 1):
            raise ValueError(f"{key}: expected null or number in [0,1]")
    if any(v not in ("pass","fail","unknown") for v in gates.values()):
        raise ValueError("invalid gate state")
    unresolved = [k for k in GATES if gates.get(k,"unknown")=="unknown"]
    failed = [k for k in GATES if gates.get(k)=="fail"]
    observed = sum(w for k,w in weights.items() if features.get(k) is not None)
    lower = sum(w*features[k] for k,w in weights.items() if features.get(k) is not None)
    upper = min(1, lower+1-observed)
    complete = observed >= 1-1e-8 and not failed and not unresolved
    status = "excluded_under_scenario" if failed else "screening_complete_not_approved" if complete else "requires_review"
    return {"status":status,"score":round(lower*100,3) if complete else None,
            "score_lower_bound":round(lower*100,3),"score_upper_bound":round(upper*100,3),
            "weighted_feature_coverage":round(observed,6),"unresolved_gates":unresolved,
            "failed_gates":failed,"missing_features":[k for k in weights if features.get(k) is None],
            "model_version":__version__,"operational_approval":False}

def combine_sound_levels(levels_db):
    if not levels_db or any(not isfinite(x) for x in levels_db):
        raise ValueError("finite levels required")
    peak=max(levels_db)
    return peak+10*log10(sum(10**((x-peak)/10) for x in levels_db))

def electricity_co2_kg(energy_kwh, grid_g_per_kwh, charging_efficiency):
    if not all(isfinite(x) for x in (energy_kwh,grid_g_per_kwh,charging_efficiency)) or min(energy_kwh,grid_g_per_kwh)<0 or not 0<charging_efficiency<=1:
        raise ValueError("invalid energy scenario")
    return energy_kwh / charging_efficiency * grid_g_per_kwh / 1000
