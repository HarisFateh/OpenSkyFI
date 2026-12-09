"""Spatial-context indicators: airspace, protection, intermodality, receivers, power, land ownership."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

AIRSPACE_SEVERITY = {
    "P": 1.0,  # prohibited area  -> hard gate
    "R": 0.8,  # restricted area  -> conditional
    "D": 0.6,  # danger area
    "CTR": 0.5,  # controlled airspace (ATC coordination, approach paths)
    "TIZ": 0.3,
    "UAS_PROHIBITED": 0.9,  # relevant for unmanned profiles
    "UAS_RESTRICTED": 0.4,
}

TRANSIT_MODE_WEIGHT = {"rail": 1.0, "metro": 1.0, "tram": 0.75, "ferry": 0.6, "bus": 0.5}


def nearest_distance(points: gpd.GeoSeries, layer: gpd.GeoDataFrame | None, cap: float = 1e5) -> np.ndarray:
    if layer is None or len(layer) == 0:
        return np.full(len(points), np.nan)
    tree = layer.sindex
    (ip, il), dist = tree.nearest(points.values, return_distance=True, return_all=False)
    out = np.full(len(points), cap)
    out[ip] = dist
    return np.minimum(out, cap)


def airspace_complexity(
    points: gpd.GeoSeries, airspace: gpd.GeoDataFrame | None, unmanned: bool = False
) -> tuple[np.ndarray, list[str]]:
    sev = np.zeros(len(points))
    kinds: list[list[str]] = [[] for _ in range(len(points))]
    if airspace is None or len(airspace) == 0:
        return np.full(len(points), np.nan), [""] * len(points)
    ip, iz = airspace.sindex.query(points.values, predicate="within")
    zk = airspace["kind"].astype(str).str.upper().to_numpy()
    for p, z in zip(ip, iz):
        k = zk[z]
        if k.startswith("UAS") and not unmanned:
            continue
        sev[p] = max(sev[p], AIRSPACE_SEVERITY.get(k, 0.3))
        kinds[p].append(k)
    return sev, [",".join(sorted(set(k))) for k in kinds]


def transit_access(
    points: gpd.GeoSeries, stops: gpd.GeoDataFrame | None, full_m: float = 300.0, zero_m: float = 1500.0
) -> np.ndarray:
    if stops is None or len(stops) == 0:
        return np.full(len(points), np.nan)
    best = np.zeros(len(points))
    for mode, w in TRANSIT_MODE_WEIGHT.items():
        sub = stops[stops["mode"].astype(str).str.lower() == mode]
        if len(sub) == 0:
            continue
        d = nearest_distance(points, sub)
        s = w * np.clip((zero_m - d) / (zero_m - full_m), 0, 1)
        best = np.maximum(best, s)
    return best


def count_within(points: gpd.GeoSeries, layer: gpd.GeoDataFrame | None, radius: float) -> np.ndarray:
    if layer is None or len(layer) == 0:
        return np.full(len(points), np.nan)
    buf = points.buffer(radius)
    ip, _ = layer.sindex.query(buf.values, predicate="intersects")
    return np.bincount(ip, minlength=len(points)).astype(float)


def public_service_value(
    points: gpd.GeoSeries, receptors: gpd.GeoDataFrame | None, use_class: pd.Series, radius: float
) -> np.ndarray:
    base = np.where(use_class.astype(str).str.lower().eq("hospital"), 1.0, 0.0)
    if receptors is None or len(receptors) == 0:
        return np.where(base > 0, base, np.nan)
    hosp = receptors[receptors["kind"].astype(str).str.lower() == "hospital"]
    if len(hosp) == 0:
        return base
    d = nearest_distance(points, hosp)
    return np.maximum(base, np.clip((3000 - d) / (3000 - radius), 0, 1))


def within_any(points: gpd.GeoSeries, layer: gpd.GeoDataFrame | None) -> np.ndarray:
    if layer is None or len(layer) == 0:
        return np.zeros(len(points), dtype=bool)
    ip, _ = layer.sindex.query(points.values, predicate="within")
    out = np.zeros(len(points), dtype=bool)
    out[ip] = True
    return out


def add_context(
    sites: gpd.GeoDataFrame, layers: dict, scen: dict, unmanned: bool = False
) -> gpd.GeoDataFrame:
    s = sites.copy()
    pts = gpd.GeoSeries(s["pad_point"], crs=s.crs)
    sev, kinds = airspace_complexity(pts, layers.get("airspace"), unmanned=unmanned)
    s["airspace_complexity"] = sev
    s["airspace_zones"] = kinds
    s["heritage_distance_m"] = nearest_distance(pts, layers.get("heritage"), cap=5000)
    s["nature_distance_m"] = nearest_distance(pts, layers.get("protected_nature"), cap=5000)
    s["in_protected_nature"] = within_any(pts, layers.get("protected_nature"))
    s["grid_distance_m"] = nearest_distance(pts, layers.get("substations"), cap=10000)
    s["transit_access"] = transit_access(pts, layers.get("transit_stops"))
    soc = scen.get("social", {})
    s["sensitive_receptors"] = count_within(
        pts, layers.get("sensitive_receptors"), soc.get("sensitive_radius_m", 600)
    )
    s["public_service_value"] = public_service_value(
        pts, layers.get("sensitive_receptors"), s["use_class"], soc.get("hospital_service_radius_m", 800)
    )
    pub = pd.to_numeric(s.get("public_owner"), errors="coerce").astype(float)
    if layers.get("public_land") is not None:
        pub = np.where(within_any(pts, layers["public_land"]), 1.0, pub)
    s["public_land"] = pub
    return s


def destinations_from_city(city_cfg: dict, crs: str) -> gpd.GeoDataFrame:
    rows = []
    for code, (lat, lon) in (city_cfg.get("airports") or {}).items():
        rows.append({"name": code, "kind": "airport", "weight": 3.0, "geometry": shapely.Point(lon, lat)})
    for name, (lat, lon) in (city_cfg.get("anchors") or {}).items():
        kind = "hospital" if "hospital" in name else "cbd"
        rows.append({"name": name, "kind": kind, "weight": 1.0, "geometry": shapely.Point(lon, lat)})
    if not rows:
        return gpd.GeoDataFrame({"name": [], "kind": [], "weight": []}, geometry=[], crs=crs)
    return gpd.GeoDataFrame(rows, crs="EPSG:4326").to_crs(crs)
