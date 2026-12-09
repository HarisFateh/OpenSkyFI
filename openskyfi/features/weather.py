"""Nordic weather indicators: operational availability and wind alignment.

Station climatology (from FMI open data, see :mod:`openskyfi.ingest.fmi`) gives the probability that the
hourly mean wind, gust, icing conditions or low visibility exceed the operational limits in
``scenario.yaml``. Rooftop sites are exposed to stronger wind: the mean wind is scaled with a power law
``U(z) = U10 (z/10)^alpha`` and the exceedance probability recomputed from a Rayleigh (Weibull k=2)
distribution. Icing (supercooled precipitation / fog, roughly -12...+2 C at high humidity) matters a lot in
Finland and is kept as its own probability so that de-icing/hangar requirements can be costed later.
"""

from __future__ import annotations

import math

import geopandas as gpd
import numpy as np
import pandas as pd

SECTORS = 16


def compute_station_climatology(obs: pd.DataFrame, limits: dict) -> dict:
    """Summarise hourly observations of one station.

    ``obs`` columns: ws (mean wind m/s, 10 m), wg (gust m/s), wd (deg), t (C), rh (%), vis (m).
    Missing columns are skipped (probability NaN).
    """
    out: dict = {}
    n = len(obs)
    if n == 0:
        return {k: np.nan for k in ("p_wind", "p_gust", "p_icing", "p_lowvis", "mean_wind_10m")}
    if "ws" in obs:
        out["p_wind"] = float((obs["ws"] > limits["max_mean_wind_ms"]).mean())
        out["mean_wind_10m"] = float(obs["ws"].mean())
    if "wg" in obs:
        out["p_gust"] = float((obs["wg"] > limits["max_gust_ms"]).mean())
    if {"t", "rh"} <= set(obs.columns):
        lo, hi = limits["icing_temp_range_c"]
        out["p_icing"] = float(
            ((obs["t"] >= lo) & (obs["t"] <= hi) & (obs["rh"] >= limits["icing_humidity_pct"])).mean()
        )
    if "vis" in obs:
        out["p_lowvis"] = float((obs["vis"] < limits["min_visibility_m"]).mean())
    if "wd" in obs and "ws" in obs:
        valid = obs[(obs["ws"] > 0.5) & obs["wd"].notna()]
        sec = ((valid["wd"] % 360) / (360 / SECTORS) + 0.5).astype(int) % SECTORS
        rose = np.bincount(sec, minlength=SECTORS) / max(len(valid), 1)
        out["wind_rose"] = rose.round(4).tolist()
    return out


def rayleigh_exceedance(mean_speed: np.ndarray, limit: float) -> np.ndarray:
    c = mean_speed / math.gamma(1.5)
    return np.exp(-((limit / np.maximum(c, 1e-6)) ** 2))


def wind_alignment(clear_bearings: str, rose: list | None, tolerance_deg: float = 30.0) -> float:
    """Share of (non-calm) wind directions for which an operating bearing lies within +/- tolerance
    (take-off and landing into wind)."""
    if rose is None or (isinstance(rose, float) and np.isnan(rose)):
        return np.nan
    rose = np.asarray(rose, dtype=float)
    if not clear_bearings:
        return 0.0
    cb = np.array([float(b) for b in clear_bearings.split(",") if b != ""])
    centres = np.arange(SECTORS) * 360.0 / SECTORS
    diff = np.abs((centres[:, None] - cb[None, :] + 180) % 360 - 180)
    ok = (diff <= tolerance_deg).any(axis=1)
    return float(rose[ok].sum() / max(rose.sum(), 1e-9))


def add_weather(sites: gpd.GeoDataFrame, stations: gpd.GeoDataFrame | None, limits: dict) -> gpd.GeoDataFrame:
    s = sites.copy()
    if stations is None or len(stations) == 0:
        s["weather_availability"] = np.nan
        s["wind_alignment"] = np.nan
        s["weather_station"] = None
        return s
    pts = gpd.GeoSeries(s["pad_point"], crs=s.crs)
    (ip, ist) = stations.sindex.nearest(pts.values, return_all=False)
    st = stations.iloc[ist].reset_index(drop=True)
    order = np.argsort(ip)
    st = st.iloc[order].reset_index(drop=True)
    z = np.maximum(s["pad_elev_m"].to_numpy(dtype=float) + 10.0, 10.0)
    alpha = limits.get("roof_wind_exponent", 0.2)
    p_wind = st["p_wind"].to_numpy(dtype=float)
    p_gust = st["p_gust"].to_numpy(dtype=float)
    if "mean_wind_10m" in st:
        m10 = st["mean_wind_10m"].to_numpy(dtype=float)
        scale = (z / 10.0) ** alpha
        has = ~np.isnan(m10)
        p_wind = np.where(has, rayleigh_exceedance(m10 * scale, limits["max_mean_wind_ms"]), p_wind)
        # gusts scale with the mean wind (constant gust factor assumption)
        p_gust = np.where(has, np.minimum(1.0, p_gust * scale**2), p_gust)
    p_ice = st["p_icing"].to_numpy(dtype=float)
    p_vis = st["p_lowvis"].to_numpy(dtype=float)
    probs = np.vstack([np.nan_to_num(p, nan=0.0) for p in (p_wind, p_gust, p_ice, p_vis)])
    s["p_wind_site"] = p_wind
    s["p_icing"] = p_ice
    s["weather_availability"] = np.prod(1 - probs, axis=0)
    s["weather_station"] = st["station_id"].astype(str).to_numpy()
    s["wind_alignment"] = np.nan  # filled after corridor selection (pipeline)
    return s
