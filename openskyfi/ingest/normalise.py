"""Raw files -> standard layers, driven by ``layer_mappings.yaml``.

A mapping lists, per standard layer, one or more raw inputs with column expressions. Several inputs for
the same layer are merged by ``priority`` (lower number wins): a feature from a lower-priority input is
dropped when its representative point falls inside a higher-priority feature. This is how, e.g., the
Helsinki LoD2 3D model (measured heights) overrides MML footprints (floor-count heights).

Column spec forms::

    target: raw_column                         # copy
    target: "kerrosluku * 3.2 + 1"             # pandas eval expression on raw columns
    target: {const: 1.0}                       # constant
    target: {map_from: col, values: {...}, default: other}
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
import yaml

from ..config import METRIC_CRS, load_config
from ..layers import LayerStore

DEFAULT_MAPPINGS = Path(__file__).with_name("layer_mappings.yaml")


def _apply_columns(raw: gpd.GeoDataFrame, spec: dict) -> gpd.GeoDataFrame:
    out = gpd.GeoDataFrame(index=raw.index, geometry=raw.geometry, crs=raw.crs)
    for target, rule in (spec or {}).items():
        if isinstance(rule, dict) and "const" in rule:
            out[target] = rule["const"]
        elif isinstance(rule, dict) and "map_from" in rule:
            src = raw[rule["map_from"]]
            vals = {str(k): v for k, v in rule["values"].items()}
            out[target] = src.astype(str).map(vals).fillna(rule.get("default"))
        elif isinstance(rule, str) and rule in raw.columns:
            out[target] = raw[rule]
        elif isinstance(rule, str):
            out[target] = raw.eval(rule)
        else:
            raise ValueError(f"Bad column rule for {target}: {rule}")
    return out


def _dms(v: str) -> float:
    """'602530.5N' / '0245630E' / '60.4251' -> decimal degrees."""
    s = str(v).strip().upper()
    m = re.match(r"^(\d+(?:\.\d+)?)([NSEW])$", s)
    if not m:
        return float(s)
    num, hemi = m.groups()
    deg_len = 2 if hemi in "NS" else 3
    whole = num.split(".")[0]
    d = int(whole[:deg_len])
    mm = int(whole[deg_len : deg_len + 2]) if len(whole) > deg_len else 0
    ss = float(num[deg_len + 2 :]) if len(num) > deg_len + 2 else 0.0
    val = d + mm / 60 + ss / 3600
    return -val if hemi in "SW" else val


# ------------------------------------------------------------------ special processors
def proc_gtfs(path: Path, spec: dict) -> gpd.GeoDataFrame:
    from .gtfs import gtfs_stops

    return gtfs_stops(path)


def proc_fmi(path: Path, spec: dict) -> gpd.GeoDataFrame:
    df = pd.read_csv(path)
    df["wind_rose"] = df["wind_rose"].apply(
        lambda s: json.loads(s) if isinstance(s, str) and s != "null" else None
    )
    for c in ("p_wind", "p_gust", "p_icing", "p_lowvis"):
        if c not in df:
            df[c] = np.nan
    g = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df["lon"], df["lat"]), crs="EPSG:4326")
    return g.to_crs(METRIC_CRS)


def proc_obstacles_csv(path: Path, spec: dict) -> gpd.GeoDataFrame:
    df = pd.read_csv(path, sep=spec.get("sep", ";"), dtype=str, encoding=spec.get("encoding", "utf-8"))
    lat = df[spec["lat_col"]].map(_dms)
    lon = df[spec["lon_col"]].map(_dms)
    h = pd.to_numeric(df[spec["height_col"]].str.replace(",", "."), errors="coerce")
    if spec.get("height_unit", "m") == "ft":
        h = h * 0.3048
    g = gpd.GeoDataFrame(
        {"obstacle_id": df[spec.get("id_col", spec["lat_col"])].astype(str), "height_m": h},
        geometry=gpd.points_from_xy(lon, lat),
        crs="EPSG:4326",
    )
    return g.dropna(subset=["height_m"]).to_crs(METRIC_CRS)


def proc_tms(path: Path, spec: dict) -> gpd.GeoDataFrame:
    """stations.geojson + data_*.json snapshots -> congestion_index per station.

    Uses sensors reporting speed as % of free-flow speed (names containing 'VVAPAAS'); the 20th
    percentile over all snapshots approximates the peak condition."""
    folder = path.parent
    st = gpd.read_file(folder / "stations.geojson").to_crs(METRIC_CRS)
    pct: dict[str, list[float]] = {}
    for f in sorted(folder.glob("data_*.json")):
        js = json.loads(f.read_text(encoding="utf-8"))
        for s in js.get("stations", []):
            vals = [v.get("value") for v in s.get("sensorValues", []) if "VVAPAAS" in v.get("name", "")]
            vals = [v for v in vals if v is not None and v > 0]
            if vals:
                pct.setdefault(str(s["id"]), []).append(min(vals))
    rows = {k: 100.0 / max(np.percentile(v, 20), 10.0) for k, v in pct.items()}
    st["station_id"] = st["id"].astype(str)
    st["congestion_index"] = st["station_id"].map(rows)
    return st.dropna(subset=["congestion_index"])[["station_id", "congestion_index", "geometry"]]


PROCESSORS = {
    "gtfs": proc_gtfs,
    "fmi_climatology": proc_fmi,
    "obstacles_csv": proc_obstacles_csv,
    "tms": proc_tms,
}


# ------------------------------------------------------------------ engine
def _read_input(city_dir: Path, spec: dict) -> gpd.GeoDataFrame | None:
    path = city_dir / spec["path"] if not spec["path"].startswith("/") else Path(spec["path"])
    if not path.exists():
        return None
    if spec.get("processor"):
        g = PROCESSORS[spec["processor"]](path, spec)
    else:
        g = gpd.read_file(path, layer=spec.get("layer"))
        if g.crs is None:
            g = g.set_crs(spec.get("crs", METRIC_CRS))
        g = g.to_crs(METRIC_CRS)
        if spec.get("query"):
            g = g.query(spec["query"])
        g = _apply_columns(g, spec.get("columns"))
    if spec.get("explode", True):
        g = g.explode(index_parts=False).reset_index(drop=True)
    return g


def _merge_by_priority(frames: list[tuple[int, gpd.GeoDataFrame]]) -> gpd.GeoDataFrame:
    frames = sorted(frames, key=lambda t: t[0])
    merged = frames[0][1]
    for _, g in frames[1:]:
        rp = g.geometry.representative_point()
        hit = (
            rp.sindex.query(merged.geometry.values, predicate="contains")[1]
            if len(merged)
            else np.array([], int)
        )
        keep = np.ones(len(g), dtype=bool)
        keep[np.unique(hit)] = False
        merged = pd.concat([merged, g[keep]], ignore_index=True)
    return gpd.GeoDataFrame(merged, geometry="geometry", crs=METRIC_CRS)


def normalise_city(
    data_dir: str | Path, city: str, mappings_path: str | Path | None = None, only: list[str] | None = None
) -> dict[str, int]:
    cfg = load_config()
    maps = yaml.safe_load(Path(mappings_path or DEFAULT_MAPPINGS).read_text(encoding="utf-8"))["layers"]
    city_dir = Path(data_dir) / city
    store = LayerStore(data_dir, city)
    clip = None
    if city in cfg.cities.get("cities", {}):
        lon0, lat0, lon1, lat1 = cfg.city(city)["bbox"]
        clip = (
            gpd.GeoSeries([shapely.box(lon0, lat0, lon1, lat1)], crs="EPSG:4326").to_crs(METRIC_CRS).iloc[0]
        )
    report = {}
    for layer, inputs in maps.items():
        if only and layer not in only:
            continue
        frames, sources = [], set()
        for spec in inputs:
            if spec.get("cities") and city not in spec["cities"]:
                continue
            g = _read_input(city_dir, spec)
            if g is None or len(g) == 0:
                continue
            if clip is not None and spec.get("clip", True):
                g = g[g.intersects(clip)]
            frames.append((spec.get("priority", 5), g))
            sources.add(spec["source"])
        if not frames:
            continue
        merged = _merge_by_priority(frames)
        if "building_id" in merged and merged["building_id"].duplicated().any():
            merged["building_id"] = (
                merged["building_id"].astype(str) + "_" + merged.groupby("building_id").cumcount().astype(str)
            )
        store.write(layer, merged, sources)
        report[layer] = len(merged)
    return report
