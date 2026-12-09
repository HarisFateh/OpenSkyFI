"""Standard layer contract between ingestion and the model.

Ingestion modules download raw files; normalisation turns them into the *standard layers* below, stored as
GeoParquet in ``<data_dir>/<city>/std/<layer>.parquet`` (EPSG:3067) with a lineage sidecar. The model only
reads standard layers, so new data sources can be added without touching the model.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import geopandas as gpd
import pandas as pd

from .catalog import read_lineage, write_lineage
from .config import METRIC_CRS


@dataclass(frozen=True)
class LayerSpec:
    name: str
    geom: str  # Polygon | Point | Any
    required: tuple[str, ...]
    optional: tuple[str, ...] = ()
    description: str = ""


LAYERS: dict[str, LayerSpec] = {
    s.name: s
    for s in [
        LayerSpec("city_boundary", "Polygon", (), (), "Analysis area"),
        LayerSpec(
            "buildings",
            "Polygon",
            ("building_id", "height_m"),
            ("ground_z", "floors", "use_class", "year", "material", "public_owner", "roof_flatness"),
            "Building footprints with roof height above ground (m)",
        ),
        LayerSpec(
            "ground_sites",
            "Polygon",
            ("site_id", "kind"),
            ("public_owner",),
            "Ground-level candidate areas: parking, brownfield, industrial yard, waterfront, heliport",
        ),
        LayerSpec(
            "population",
            "Polygon",
            ("cell_id", "pop"),
            ("jobs", "income_median"),
            "Statistical grid with residents (and jobs, income where licensed/available)",
        ),
        LayerSpec("obstacles", "Point", ("obstacle_id", "height_m"), (), "Air navigation obstacles (AGL)"),
        LayerSpec(
            "airspace",
            "Polygon",
            ("zone_id", "kind"),
            ("lower_m", "upper_m", "name"),
            "CTR, P, R, D areas and UAS zones (kind: CTR|P|R|D|UAS_PROHIBITED|UAS_RESTRICTED)",
        ),
        LayerSpec("protected_nature", "Polygon", (), ("kind", "name"), "Natura 2000 and nature reserves"),
        LayerSpec("heritage", "Any", (), ("kind", "name"), "RKY areas, protected buildings"),
        LayerSpec(
            "ambient_noise", "Polygon", ("lden_db",), ("source",), "Existing noise zones (lower band edge)"
        ),
        LayerSpec("transit_stops", "Point", ("stop_id", "mode"), ("name",), "rail|metro|tram|bus|ferry"),
        LayerSpec(
            "sensitive_receptors",
            "Point",
            ("kind",),
            ("name",),
            "school|kindergarten|hospital|care_home|church",
        ),
        LayerSpec("substations", "Point", (), ("voltage_kv",), "Electricity substations"),
        LayerSpec(
            "weather",
            "Point",
            ("station_id", "p_wind", "p_gust", "p_icing", "p_lowvis"),
            ("wind_rose", "mean_wind_10m"),
            "Climatology per station (probabilities of exceeding limits)",
        ),
        LayerSpec(
            "traffic",
            "Point",
            ("station_id", "congestion_index"),
            (),
            "Peak congestion = free-flow speed / observed peak speed",
        ),
        LayerSpec("destinations", "Point", ("name", "kind"), ("weight",), "Airports, CBD, hospitals"),
        LayerSpec("public_land", "Polygon", (), ("owner",), "Publicly owned land parcels"),
    ]
}


class LayerStore:
    """Reads and writes standard layers for one city."""

    def __init__(self, data_dir: str | Path, city: str):
        self.root = Path(data_dir) / city / "std"
        self.city = city

    def path(self, name: str) -> Path:
        return self.root / f"{name}.parquet"

    def exists(self, name: str) -> bool:
        return self.path(name).exists()

    def read(self, name: str) -> gpd.GeoDataFrame | None:
        p = self.path(name)
        if not p.exists():
            return None
        gdf = gpd.read_parquet(p)
        if gdf.crs is None:
            gdf = gdf.set_crs(METRIC_CRS)
        elif gdf.crs.to_string() != METRIC_CRS:
            gdf = gdf.to_crs(METRIC_CRS)
        gdf.attrs["sources"] = read_lineage(p)
        return gdf

    def write(self, name: str, gdf: gpd.GeoDataFrame, sources: Iterable[str]) -> Path:
        validate_layer(name, gdf)
        self.root.mkdir(parents=True, exist_ok=True)
        p = self.path(name)
        if gdf.crs is None or gdf.crs.to_string() != METRIC_CRS:
            gdf = gdf.to_crs(METRIC_CRS) if gdf.crs is not None else gdf.set_crs(METRIC_CRS)
        gdf.to_parquet(p, index=False)
        write_lineage(p, sources, city=self.city, rows=len(gdf))
        return p

    def load_all(self) -> dict[str, gpd.GeoDataFrame | None]:
        return {name: self.read(name) for name in LAYERS}


def validate_layer(name: str, gdf: gpd.GeoDataFrame) -> None:
    if name not in LAYERS:
        raise KeyError(f"'{name}' is not a standard layer: {sorted(LAYERS)}")
    spec = LAYERS[name]
    missing = [c for c in spec.required if c not in gdf.columns]
    if missing:
        raise ValueError(f"Layer '{name}' is missing required columns {missing}")
    if len(gdf) and spec.geom != "Any":
        types = set(gdf.geometry.geom_type.dropna().unique())
        ok = {"Polygon", "MultiPolygon"} if spec.geom == "Polygon" else {"Point"}
        bad = types - ok
        if bad:
            raise ValueError(f"Layer '{name}' expects {spec.geom} geometries, found {sorted(bad)}")


def layer_sources(*frames: gpd.GeoDataFrame | pd.DataFrame | None) -> set[str]:
    out: set[str] = set()
    for f in frames:
        if f is not None:
            out |= set(f.attrs.get("sources", set()))
    return out
