"""Societal impacts: ground risk, residential overflight, equity, and a rough cost model."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import shapely

# Population-density bands used by SORA 2.5 style ground-risk classification (persons / km2)
DENSITY_BANDS = [5, 50, 500, 5000, 50000]


def corridor_polygon(
    x0: float, y0: float, bearings: list[float], length: float = 2000.0, width: float = 200.0
):
    polys = []
    for b in bearings:
        th = np.deg2rad(90 - b)
        x1, y1 = x0 + length * np.cos(th), y0 + length * np.sin(th)
        polys.append(shapely.LineString([(x0, y0), (x1, y1)]).buffer(width / 2, cap_style="flat"))
    return shapely.union_all(polys) if polys else None


def pick_corridors(clear_bearings: str, rose: list | None = None, n: int = 2) -> list[float]:
    """Choose the operating corridors: the best-separated pair of clear bearings, wind-weighted if known."""
    if not clear_bearings:
        return []
    cb = np.array([float(b) for b in clear_bearings.split(",") if b != ""])
    if len(cb) == 1 or n == 1:
        return [float(cb[0])]
    best, best_score = (cb[0], cb[-1]), -1.0
    for i in range(len(cb)):
        for j in range(i + 1, len(cb)):
            sep = abs((cb[i] - cb[j] + 180) % 360 - 180)
            score = sep
            if rose is not None:
                r = np.asarray(rose, dtype=float)
                centres = np.arange(len(r)) * 360 / len(r)
                for b in (cb[i], cb[j]):
                    score += 100 * r[np.abs((centres - b + 180) % 360 - 180) <= 45].sum()
            if score > best_score:
                best, best_score = (cb[i], cb[j]), score
    return [float(best[0]), float(best[1])]


def area_weighted(poly, population: gpd.GeoDataFrame, col: str) -> tuple[float, float]:
    """Return (sum of col, intersected area) of population cells inside ``poly``."""
    if poly is None or population is None or len(population) == 0:
        return np.nan, 0.0
    idx = population.sindex.query(poly, predicate="intersects")
    if len(idx) == 0:
        return 0.0, 0.0
    cells = population.geometry.values[idx]
    inter = shapely.area(shapely.intersection(cells, poly))
    frac = inter / np.maximum(shapely.area(cells), 1.0)
    vals = population[col].to_numpy(dtype=float)[idx]
    return float(np.nansum(vals * frac)), float(inter.sum())


def add_impacts(
    sites: gpd.GeoDataFrame,
    population: gpd.GeoDataFrame | None,
    scen: dict,
    corridor_length: float = 2000.0,
    capex_scale: float = 1.0,
) -> gpd.GeoDataFrame:
    s = sites.copy()
    risk, overfly, equity, sora = [], [], [], []
    has_income = population is not None and "income_median" in population.columns
    for _, row in s.iterrows():
        corr = row.get("corridors") or []
        poly = (
            corridor_polygon(row["pad_point"].x, row["pad_point"].y, corr, corridor_length) if corr else None
        )
        if poly is None or population is None:
            risk.append(np.nan)
            overfly.append(np.nan)
            equity.append(np.nan)
            sora.append(None)
            continue
        p_sum, a = area_weighted(poly, population, "pop")
        dens = p_sum / max(poly.area / 1e6, 1e-9)
        risk.append(dens)
        sora.append(int(np.searchsorted(DENSITY_BANDS, dens)))
        # residential overflight: share of corridor area over cells denser than 500 persons/km2
        idx = population.sindex.query(poly, predicate="intersects")
        if len(idx):
            cells = population.iloc[idx]
            cd = cells["pop"].to_numpy(dtype=float) / np.maximum(cells.geometry.area.to_numpy() / 1e6, 1e-9)
            inter = shapely.area(shapely.intersection(cells.geometry.values, poly))
            overfly.append(float(inter[cd > 500].sum() / max(poly.area, 1e-9)))
        else:
            overfly.append(0.0)
        if has_income:
            inc_b, _ = area_weighted(
                poly, population.assign(_w=population["pop"] * population["income_median"]), "_w"
            )
            pop_b, _ = area_weighted(poly, population, "pop")
            catch = row["pad_point"].buffer(1000)
            inc_c, _ = area_weighted(
                catch, population.assign(_w=population["pop"] * population["income_median"]), "_w"
            )
            pop_c, _ = area_weighted(catch, population, "pop")
            if pop_b > 0 and pop_c > 0 and inc_c > 0:
                equity.append(float((inc_b / pop_b) / (inc_c / pop_c)))
            else:
                equity.append(np.nan)
        else:
            equity.append(np.nan)
    s["ground_risk_density"] = risk
    s["density_band"] = sora
    s["residential_overflight"] = overfly
    s["equity_ratio"] = equity

    eco = scen["economics"]
    rooftop = s["site_type"].eq("rooftop").to_numpy()
    base = np.where(rooftop, eco["rooftop_base_capex_meur"], eco["ground_base_capex_meur"])
    factor = s["structural_class"].map(eco["structural_factor_by_class"]).fillna(1.6).to_numpy()
    pads = np.maximum(s["design_pads" if "design_pads" in s else "pad_capacity"].to_numpy(dtype=float), 1)
    grid_km = np.nan_to_num(s.get("grid_distance_m", np.nan), nan=1500.0) / 1000.0
    s["capex_meur"] = (
        capex_scale * (base * np.where(rooftop, factor, 1.0) + eco["per_pad_capex_meur"] * pads)
        + eco["grid_connection_meur_per_km"] * grid_km
    )
    s["power_demand_mw"] = pads * eco["charger_mw_per_pad"]
    return s
