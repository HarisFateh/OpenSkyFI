"""From gates + scores to feasibility classes, implementation readiness and impact summaries."""

from __future__ import annotations

import numpy as np
import pandas as pd


def feasibility_class(score: pd.Series, status: pd.Series, thresholds: dict) -> pd.Series:
    cls = pd.Series("D", index=score.index, dtype=object)
    for label in sorted(thresholds, key=lambda k: thresholds[k]):
        cls[score >= thresholds[label]] = label
    cls[status == "EXCLUDED"] = "X"
    return cls


def readiness_level(df: pd.DataFrame) -> pd.Series:
    """Vertiport Readiness Level (desk-study scale 1-4; 5+ requires field verification).

    1 screened; 2 geometry and two clear paths; 3 + no hard gate, <=1 condition, data >= 70 %;
    4 + public land or existing aviation use and grid connection <= 1 km.
    """
    lvl = pd.Series(1, index=df.index)
    l2 = df["fits"].astype(bool) & df["ofv_pass"].astype(bool)
    l3 = l2 & (df["gate_status"] != "EXCLUDED") & (df["n_conditions"] <= 1) & (df["data_completeness"] >= 0.7)
    aviation = df["site_type"].astype(str).str.contains("heliport")
    l4 = l3 & ((df["public_land"].fillna(0) >= 1) | aviation) & (df["grid_distance_m"].fillna(1e9) <= 1000)
    lvl[l2] = 2
    lvl[l3] = 3
    lvl[l4] = 4
    return lvl


def implementation_horizon(df: pd.DataFrame) -> pd.Series:
    h = pd.Series("long_term (>2035)", index=df.index, dtype=object)
    mid = (
        (df["gate_status"] != "EXCLUDED")
        & (df["n_conditions"] <= 2)
        & df["feasibility_class"].isin(["A", "B", "C"])
    )
    near = (
        (df["gate_status"] == "FEASIBLE")
        & df["feasibility_class"].isin(["A", "B"])
        & (df["readiness_level"] >= 3)
    )
    h[mid] = "mid_term (2031-2035)"
    h[near] = "near_term (2027-2030)"
    h[df["gate_status"] == "EXCLUDED"] = "not_feasible"
    return h


def add_feasibility(df: pd.DataFrame, criteria: dict, scen: dict, ac: dict) -> pd.DataFrame:
    out = df.copy()
    out["feasibility_class"] = feasibility_class(out["score_total"], out["gate_status"], criteria["classes"])
    out["readiness_level"] = readiness_level(out)
    out["implementation_horizon"] = implementation_horizon(out)
    cond_pen = np.clip(1 - 0.15 * out["n_conditions"], 0.3, 1.0)
    out["feasibility_technical"] = 100 * out["score_T"]
    out["feasibility_regulatory"] = 100 * out["score_R"] * cond_pen
    out["feasibility_societal"] = 100 * (out["score_E"] + out["score_S"]) / 2
    out["feasibility_operational"] = 100 * out["score_O"]
    out["feasibility_commercial"] = 100 * (0.6 * out["score_D"] + 0.4 * out["score_C"])

    # customer and societal impact summaries (indicative)
    d = scen["demand"]
    trips = out["daily_trips"].fillna(0)
    out["fare_ref_trip_eur"] = d["fare_base_eur"] + d["fare_per_km_eur"] * out["ref_trip_km"].fillna(0)
    out["customer_time_saved_h_day"] = trips * out["time_saving_min"].fillna(0) / 60
    out["co2_delta_kg_day"] = trips * out["ref_trip_km"].fillna(0) * out["co2_delta_g_paxkm"].fillna(0) / 1000
    out["noise_burden_per_trip"] = out["highly_annoyed"] / np.maximum(trips, 1)
    # screening output only: never an aviation, structural or environmental approval
    out["operational_approval"] = False
    return out
