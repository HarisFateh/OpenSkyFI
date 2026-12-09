"""Hard and conditional gates applied before scoring.

* ``EXCLUDED``    – a hard constraint fails (site cannot host the aircraft class as screened)
* ``CONDITIONAL`` – feasible only after a specific approval/study (ATC, heritage, structure ...)
* ``FEASIBLE``    – no gate triggered at screening level
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

HARD, COND = "hard", "conditional"


def evaluate_gates(sites: pd.DataFrame, scen: dict, unmanned: bool = False) -> pd.DataFrame:
    s = sites
    zones = s.get("airspace_zones", pd.Series("", index=s.index)).fillna("").astype(str)
    her_m = scen.get("social", {}).get("heritage_conditional_m", 100)
    checks = {
        "geometry_fit": (HARD, ~s["fits"].astype(bool), "Usable area too small for FATO + safety area"),
        "inner_obstacles": (
            HARD,
            s.get("ofv_inner_blocked", pd.Series(False, index=s.index)).astype(bool),
            "Obstacle higher than the pad inside the FATO/safety area",
        ),
        "no_clear_path": (
            HARD,
            s.get("ofv_clear_fraction", pd.Series(1.0, index=s.index)).fillna(1.0) <= 0,
            "No obstacle-free approach/departure bearing",
        ),
        "single_path_only": (
            COND,
            ~s.get("ofv_pass", pd.Series(True, index=s.index)).astype(bool),
            "Fewer than two sufficiently separated approach/departure paths",
        ),
        "prohibited_airspace": (
            HARD,
            zones.str.contains(r"\bP\b") | (unmanned & zones.str.contains("UAS_PROHIBITED")),
            "Inside a prohibited area",
        ),
        "protected_nature": (
            HARD,
            s.get("in_protected_nature", pd.Series(False, index=s.index)).astype(bool),
            "Inside Natura 2000 / nature reserve",
        ),
        "restricted_or_controlled": (
            COND,
            zones.str.contains(r"\bR\b|\bD\b|CTR"),
            "Restricted/danger area or CTR: ATC/airspace authority coordination",
        ),
        "heritage": (
            COND,
            s.get("heritage_distance_m", pd.Series(np.inf, index=s.index)).fillna(np.inf) < her_m,
            "Within/next to a nationally significant built heritage area (RKY)",
        ),
        "structural_survey": (
            COND,
            s["site_type"].eq("rooftop") & s["structural_class"].isin(["weak", "unknown"]),
            "Roof structure likely needs reinforcement / survey",
        ),
    }
    status = pd.Series("FEASIBLE", index=s.index, dtype=object)
    details: list[list[str]] = [[] for _ in range(len(s))]
    for name, (kind, mask, msg) in checks.items():
        mask = mask.fillna(False).astype(bool).to_numpy()
        for i in np.flatnonzero(mask):
            details[i].append(f"{kind}:{name}")
        if kind == HARD:
            status[mask] = "EXCLUDED"
        else:
            status[mask & (status != "EXCLUDED").to_numpy()] = "CONDITIONAL"
    out = pd.DataFrame(index=s.index)
    out["gate_status"] = status
    out["gate_flags"] = [json.dumps(d) for d in details]
    out["n_conditions"] = [sum(x.startswith(COND) for x in d) for d in details]
    return out


GATE_DESCRIPTIONS = {
    "geometry_fit": "Usable area too small for FATO + safety area",
    "inner_obstacles": "Obstacle higher than the pad inside the FATO/safety area",
    "no_clear_path": "No obstacle-free approach/departure bearing",
    "single_path_only": "Fewer than two sufficiently separated approach/departure paths",
    "prohibited_airspace": "Inside a prohibited area",
    "protected_nature": "Inside Natura 2000 / nature reserve",
    "restricted_or_controlled": "Restricted/danger area or CTR",
    "heritage": "Next to nationally significant built heritage",
    "structural_survey": "Roof structure needs survey/reinforcement",
}
