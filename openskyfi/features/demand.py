"""Demand, accessibility, customer impact and CO2 indicators.

The demand side is deliberately transparent and conservative:

* **Catchment** – residents (and jobs) within 1 km of the pad, area-weighted from the statistical grid.
* **Time saving** – door-to-door ground time vs. air time to the city's key destinations (airport, CBD,
  hospitals). Ground time comes from a travel-time matrix when one is supplied (e.g. the Helsinki Region
  Travel Time Matrix 2023), otherwise from detour-factor distance / congested speed (Digitraffic TMS).
* **Mode choice** – binary logit between air taxi and car using generalised cost (fare + time x VoT) and an
  alternative-specific constant for novelty / perceived risk. Output is an *indicative* number of daily
  trips, useful for ranking, not a forecast.
* **CO2** – grams per passenger-km (straight-line OD distance) for the eVTOL vs. a car trip, using the
  Finnish grid emission factor (Fingrid) and a battery life-cycle adder.
"""

from __future__ import annotations

from typing import Callable

import geopandas as gpd
import numpy as np
import shapely


def catchment_sum(
    points: gpd.GeoSeries, population: gpd.GeoDataFrame | None, col: str, radius: float = 1000.0
) -> np.ndarray:
    if population is None or col not in getattr(population, "columns", []):
        return np.full(len(points), np.nan)
    buf = points.buffer(radius, quad_segs=16)
    ib, ic = population.sindex.query(buf.values, predicate="intersects")
    inter = shapely.intersection(buf.values[ib], population.geometry.values[ic])
    frac = shapely.area(inter) / np.maximum(population.geometry.area.to_numpy()[ic], 1.0)
    vals = population[col].to_numpy(dtype=float)[ic] * frac
    out = np.zeros(len(points))
    np.add.at(out, ib, np.nan_to_num(vals))
    return out


def ground_time_minutes(dist_km: np.ndarray, scen: dict, congestion: np.ndarray | float = 1.0) -> np.ndarray:
    """Door-to-door car time: a congested urban leg followed by a faster regional/motorway leg."""
    d = scen["demand"]
    road_km = np.asarray(dist_km, dtype=float) * scen["energy"]["ground_detour_factor"]
    urban_km = np.minimum(road_km, d.get("urban_leg_km", 8.0))
    rest_km = np.maximum(road_km - urban_km, 0.0)
    v_urban = d["ground_speed_peak_kmh"] / np.maximum(np.asarray(congestion, dtype=float), 1.0)
    v_fast = d.get("regional_speed_kmh", 75.0)
    return (urban_km / v_urban + rest_km / v_fast) * 60.0 + d.get("parking_and_walk_min", 5.0)


def air_time_minutes(dist_km: np.ndarray, ac: dict, scen: dict) -> np.ndarray:
    d = scen["demand"]
    access = 2 * (0.7 / d["access_speed_kmh"]) * 60.0
    vertical = 2 * (ac.get("vertical_segment_m", 30) / ac.get("climb_rate_ms", 3.0) + 60.0) / 60.0
    flight = dist_km / ac["cruise_speed_kmh"] * 60.0
    return access + d["processing_time_min"] + vertical + flight


def logit_air_share(dist_km: np.ndarray, t_air: np.ndarray, t_ground: np.ndarray, scen: dict) -> np.ndarray:
    d = scen["demand"]
    vot = d["value_of_time_eur_h"] / 60.0
    gc_air = d["fare_base_eur"] + d["fare_per_km_eur"] * dist_km + vot * t_air
    gc_car = d["car_cost_per_km_eur"] * dist_km * scen["energy"]["ground_detour_factor"] + vot * t_ground
    u = d["air_mode_constant"] - d["logit_scale"] * (gc_air - gc_car)
    return 1.0 / (1.0 + np.exp(-u))


def co2_delta_g_per_paxkm(dist_km: float, ac: dict, scen: dict) -> float:
    e = scen["energy"]
    seats = max(ac.get("seats_pax", 1), 1)
    vertical_s = 2 * (ac.get("vertical_segment_m", 30) / ac.get("climb_rate_ms", 3.0) + 30.0)
    energy_kwh = (
        ac["hover_power_kw"] * vertical_s / 3600 + ac["cruise_power_kw"] * dist_km / ac["cruise_speed_kmh"]
    )
    g_air = (
        energy_kwh / e["charging_efficiency"] * e["grid_gco2_per_kwh"]
        + energy_kwh * e["battery_lifecycle_gco2_per_kwh_delivered"]
    )
    g_air_pkm = g_air / (seats * e["load_factor"] * dist_km)
    g_car_pkm = e["car_gco2_per_km"] * e["ground_detour_factor"] / e["car_occupancy"]
    return float(g_air_pkm - g_car_pkm)


def add_demand(
    sites: gpd.GeoDataFrame,
    population: gpd.GeoDataFrame | None,
    destinations: gpd.GeoDataFrame | None,
    traffic: gpd.GeoDataFrame | None,
    ac: dict,
    scen: dict,
    ground_time_fn: Callable[[np.ndarray, np.ndarray, np.ndarray, np.ndarray], np.ndarray] | None = None,
) -> gpd.GeoDataFrame:
    s = sites.copy()
    pts = gpd.GeoSeries(s["pad_point"], crs=s.crs)
    s["catchment_pop_1km"] = catchment_sum(pts, population, "pop")
    s["catchment_jobs_1km"] = catchment_sum(pts, population, "jobs")
    if traffic is not None and len(traffic):
        (ip, it) = traffic.sindex.nearest(pts.values, return_all=False)
        cong = np.ones(len(s))
        cong[ip] = traffic["congestion_index"].to_numpy(dtype=float)[it]
    else:
        cong = np.full(len(s), np.nan)
    s["congestion_index"] = cong
    cong_eff = np.nan_to_num(cong, nan=1.2)

    d = scen["demand"]
    if destinations is None or len(destinations) == 0:
        for c in ("time_saving_min", "daily_trips", "revenue_potential_meur", "co2_delta_g_paxkm"):
            s[c] = np.nan
        return s
    dx = destinations.geometry.x.to_numpy()[None, :] - pts.x.to_numpy()[:, None]
    dy = destinations.geometry.y.to_numpy()[None, :] - pts.y.to_numpy()[:, None]
    dist_km = np.hypot(dx, dy) / 1000.0
    valid = (dist_km >= d["min_od_distance_km"]) & (dist_km <= d["max_od_distance_km"])
    t_ground = ground_time_minutes(dist_km, scen, cong_eff[:, None])
    if ground_time_fn is not None:  # e.g. travel-time matrix; formula fills cells outside its grid
        tg = np.asarray(
            ground_time_fn(
                pts.x.to_numpy(),
                pts.y.to_numpy(),
                destinations.geometry.x.to_numpy(),
                destinations.geometry.y.to_numpy(),
            )
        )
        t_ground = np.where(np.isnan(tg), t_ground, tg)
    t_air = air_time_minutes(dist_km, ac, scen)
    saving = np.where(valid, np.maximum(t_ground - t_air, 0.0), np.nan)
    w = destinations.get("weight", 1.0)
    w = np.broadcast_to(np.asarray(w, dtype=float), dist_km.shape[1:])
    wmat = np.where(valid, w[None, :], 0.0)
    wsum = wmat.sum(axis=1)
    s["time_saving_min"] = np.where(
        wsum > 0, np.nansum(np.nan_to_num(saving) * wmat, axis=1) / np.maximum(wsum, 1e-9), 0.0
    )

    share = logit_air_share(dist_km, t_air, t_ground, scen)
    gen = (
        np.nan_to_num(s["catchment_pop_1km"].to_numpy())
        + 0.5 * np.nan_to_num(s["catchment_jobs_1km"].to_numpy())
    ) * d["trip_generation_per_person_day"]
    wnorm = np.where(wsum[:, None] > 0, wmat / np.maximum(wsum[:, None], 1e-9), 0.0)
    s["air_share_mean"] = np.where(wsum > 0, (share * wnorm).sum(axis=1), 0.0)
    eco = scen["economics"]
    if ac.get("seats_pax", 1) == 0:
        # unmanned cargo: drone-eligible parcel deliveries generated in the catchment
        parcels = d.get("parcel_drone_deliveries_per_person_day", 0.004)
        s["daily_trips"] = (
            np.nan_to_num(s["catchment_pop_1km"].to_numpy())
            + 0.5 * np.nan_to_num(s["catchment_jobs_1km"].to_numpy())
        ) * parcels
        per_trip = eco.get("revenue_per_delivery_eur", 8)
    else:
        # passenger trips, both directions (out and back)
        s["daily_trips"] = 2.0 * gen * s["air_share_mean"].to_numpy()
        per_trip = eco["revenue_per_trip_eur"]
    s["revenue_potential_meur"] = s["daily_trips"] * per_trip * eco["operating_days"] / 1e6
    ref_d = np.where(valid, dist_km, np.nan)
    with np.errstate(all="ignore"):
        med = np.nanmedian(ref_d, axis=1)
    med = np.where(np.isnan(med), 15.0, med)
    s["ref_trip_km"] = med
    s["co2_delta_g_paxkm"] = [co2_delta_g_per_paxkm(float(m), ac, scen) for m in med]
    return s
