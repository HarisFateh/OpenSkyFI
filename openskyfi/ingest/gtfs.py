"""GTFS feed -> transit_stops standard layer (stop location + best mode serving it)."""

from __future__ import annotations

import zipfile
from pathlib import Path

import geopandas as gpd
import pandas as pd

from ..config import METRIC_CRS

MODE_RANK = {"rail": 0, "metro": 1, "tram": 2, "ferry": 3, "bus": 4}


def route_type_to_mode(rt: int) -> str:
    """Basic GTFS route types and the extended (Google/HVT) types used by HSL."""
    rt = int(rt)
    if rt in (2,) or 100 <= rt < 200:
        return "rail"
    if rt in (1,) or 400 <= rt < 500:
        return "metro"
    if rt in (0,) or 900 <= rt < 1000:
        return "tram"
    if rt in (4,) or 1000 <= rt < 1300:
        return "ferry"
    return "bus"


def gtfs_stops(zip_path: str | Path) -> gpd.GeoDataFrame:
    with zipfile.ZipFile(zip_path) as z:
        read = lambda n, **kw: pd.read_csv(z.open(n), dtype=str, **kw)  # noqa: E731
        stops = read("stops.txt")
        routes = read("routes.txt", usecols=["route_id", "route_type"])
        trips = read("trips.txt", usecols=["route_id", "trip_id"])
        st = read("stop_times.txt", usecols=["trip_id", "stop_id"])
    routes["mode"] = routes["route_type"].astype(int).map(route_type_to_mode)
    tm = trips.merge(routes[["route_id", "mode"]], on="route_id")[["trip_id", "mode"]].drop_duplicates()
    sm = st.drop_duplicates().merge(tm, on="trip_id")[["stop_id", "mode"]].drop_duplicates()
    sm["rank"] = sm["mode"].map(MODE_RANK)
    best = sm.sort_values("rank").drop_duplicates("stop_id")[["stop_id", "mode"]]
    s = stops.merge(best, on="stop_id", how="inner")
    gdf = gpd.GeoDataFrame(
        {"stop_id": s["stop_id"], "name": s.get("stop_name"), "mode": s["mode"]},
        geometry=gpd.points_from_xy(s["stop_lon"].astype(float), s["stop_lat"].astype(float)),
        crs="EPSG:4326",
    )
    return gdf.to_crs(METRIC_CRS)
