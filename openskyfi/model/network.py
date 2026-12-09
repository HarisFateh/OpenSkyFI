"""Network design: choose k vertiports that together serve the most valuable trips.

Objective (maximised)::

    sum_i  a_i x_i  +  lambda * sum_{i<j} v_ij y_ij
    s.t.   sum_i x_i = k,   y_ij <= x_i,  y_ij <= x_j,   x_i + x_j <= 1 if dist_ij < min_spacing

a_i  = score-weighted trips to fixed destinations (airport, CBD, hospitals)
v_ij = sqrt(catchment_i * catchment_j) * time saving of the i-j air link (0 outside the useful distance band)

Solved as a MILP with PuLP/CBC when available, otherwise with a greedy heuristic.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def pair_values(xy: np.ndarray, catch: np.ndarray, ac: dict, scen: dict) -> np.ndarray:
    from ..features.demand import air_time_minutes, ground_time_minutes

    d = np.hypot(xy[:, None, 0] - xy[None, :, 0], xy[:, None, 1] - xy[None, :, 1]) / 1000.0
    dem = scen["demand"]
    ok = (d >= dem["min_od_distance_km"]) & (d <= dem["max_od_distance_km"])
    saving = np.maximum(ground_time_minutes(d, scen, 1.2) - air_time_minutes(d, ac, scen), 0)
    v = np.sqrt(np.outer(catch, catch)) * saving * ok
    np.fill_diagonal(v, 0)
    return v


def diversified_candidates(
    sites: pd.DataFrame, n_candidates: int, bin_m: float = 2000.0, per_bin: int = 3
) -> pd.DataFrame:
    """Best ``per_bin`` eligible sites per ``bin_m`` square, then the best ``n_candidates`` overall, so the
    optimiser sees options across the whole city and not only the densest cluster."""
    elig = sites[sites["gate_status"] != "EXCLUDED"].copy()
    if elig.empty:
        return elig
    bx = (elig["pad_point"].apply(lambda p: p.x) // bin_m).astype(int)
    by = (elig["pad_point"].apply(lambda p: p.y) // bin_m).astype(int)
    elig["_bin"] = bx.astype(str) + "_" + by.astype(str)
    elig = elig.sort_values("score_total", ascending=False)
    top = elig.groupby("_bin", group_keys=False).head(per_bin)
    return top.head(n_candidates).drop(columns="_bin")


def optimise_network(
    sites: pd.DataFrame,
    k: int,
    ac: dict,
    scen: dict,
    n_candidates: int = 120,
    min_spacing_m: float = 1500.0,
    lam: float = 1e-4,
    use_milp: bool = True,
) -> dict:
    elig = diversified_candidates(sites, n_candidates)
    if len(elig) == 0:
        return {"selected": [], "method": "none", "objective": 0.0}
    k = min(k, len(elig))
    xy = np.column_stack([elig["pad_point"].apply(lambda p: p.x), elig["pad_point"].apply(lambda p: p.y)])
    catch = np.nan_to_num(elig["catchment_pop_1km"].to_numpy(dtype=float)) + 0.5 * np.nan_to_num(
        elig["catchment_jobs_1km"].to_numpy(dtype=float)
    )
    a = np.nan_to_num(elig["daily_trips"].to_numpy(dtype=float)) * elig["score_total"].to_numpy() / 100.0
    v = pair_values(xy, catch, ac, scen) * lam
    dist = np.hypot(xy[:, None, 0] - xy[None, :, 0], xy[:, None, 1] - xy[None, :, 1])
    ids = elig["site_id"].tolist()
    n = len(ids)

    if use_milp:
        try:
            import pulp

            prob = pulp.LpProblem("vertiport_network", pulp.LpMaximize)

            def var(name, lb=None, ub=None, cat="Continuous"):
                # PuLP >= 4 creates variables through the problem; older versions use LpVariable directly
                if hasattr(prob, "add_variable"):
                    return prob.add_variable(name, lowBound=lb, upBound=ub, cat=cat)
                return pulp.LpVariable(name, lowBound=lb, upBound=ub, cat=cat)

            x = [var(f"x{i}", cat="Binary") for i in range(n)]
            pairs = [(i, j) for i in range(n) for j in range(i + 1, n) if v[i, j] > 0]
            y = {(i, j): var(f"y{i}_{j}", 0, 1) for i, j in pairs}
            prob += pulp.lpSum(a[i] * x[i] for i in range(n)) + pulp.lpSum(
                v[i, j] * y[i, j] for i, j in pairs
            )
            prob += pulp.lpSum(x) <= k
            for (i, j), var in y.items():
                prob += var <= x[i]
                prob += var <= x[j]
            for i in range(n):
                for j in range(i + 1, n):
                    if dist[i, j] < min_spacing_m:
                        prob += x[i] + x[j] <= 1
            solver = None
            for name in ("HiGHS", "PULP_CBC_CMD", "COIN_CMD", "GLPK_CMD"):
                cls = getattr(pulp, name, None)
                if cls is None:
                    continue
                cand = cls(msg=False, timeLimit=120) if name != "GLPK_CMD" else cls(msg=False)
                if cand.available():
                    solver = cand
                    break
            if solver is None:
                raise RuntimeError("no MILP solver available (pip install highspy)")
            res = prob.solve(solver)
            if hasattr(res, "status"):  # PuLP >= 4 returns a result object
                status = getattr(res.status, "name", str(res.status))
            else:  # PuLP 2.x returns an int code
                status = pulp.LpStatus.get(prob.status, str(prob.status))
            sel = [ids[i] for i in range(n) if (x[i].value() or 0) > 0.5]
            if not sel:
                print(f"MILP returned no selection (status {status}); using greedy")
            if sel:
                si = [ids.index(z) for z in sel]
                obj = float(sum(a[i] for i in si) + sum(v[i, j] for i in si for j in si if i < j))
                return {
                    "selected": sel,
                    "method": f"milp_{type(solver).__name__}",
                    "objective": obj,
                    "status": status,
                }
        except Exception as exc:  # pragma: no cover - solver unavailable
            print(f"MILP unavailable ({exc}); using greedy heuristic")

    chosen: list[int] = []
    for _ in range(k):
        best, best_gain = None, -1.0
        for i in range(n):
            if i in chosen or any(dist[i, j] < min_spacing_m for j in chosen):
                continue
            gain = a[i] + sum(v[i, j] for j in chosen)
            if gain > best_gain:
                best, best_gain = i, gain
        if best is None:
            break
        chosen.append(best)
    obj = float(sum(a[i] for i in chosen) + sum(v[i, j] for i in chosen for j in chosen if i < j))
    return {"selected": [ids[i] for i in chosen], "method": "greedy", "objective": obj}
