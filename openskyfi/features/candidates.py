"""Candidate-site generation and geometric fit.

Candidates come from three places:

* rooftops of existing buildings (``buildings`` layer),
* ground-level areas (``ground_sites``: parking, brownfield, industrial yards, waterfront, heliports),
* optionally user-supplied proposals.

For each candidate we compute the largest inscribed circle (a robust proxy for the largest square/circle
FATO + safety area that fits) and the number of pads + stands that the usable area could hold. The rules are
a screening simplification of EASA PTS-VPT-DSN (2022): FATO >= 1.5 D, safety area >= max(0.25 D, 3 m).
"""

from __future__ import annotations

import math

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

USE_CLASS_STRUCTURE = {
    # rough structural suitability prior by building use (to be replaced by engineering surveys)
    "parking": ("strong", 0.90),
    "industrial": ("strong", 0.80),
    "commercial": ("medium", 0.70),
    "office": ("medium", 0.70),
    "public": ("medium", 0.60),
    "hospital": ("medium", 0.70),
    "transport": ("strong", 0.80),
    "residential": ("weak", 0.35),
    "other": ("unknown", 0.50),
}


def required_dimensions(d_value: float, geom_cfg: dict) -> dict:
    fato = geom_cfg["fato_factor_d"] * d_value
    sa = max(geom_cfg["safety_area_factor_d"] * d_value, geom_cfg["safety_area_min_m"])
    pad_diameter = fato + 2 * sa
    stand_d = geom_cfg["stand_factor_d"] * d_value
    stand_area = math.pi * (stand_d / 2) ** 2 * (1 + geom_cfg["taxi_margin_factor"])
    return {
        "fato_m": fato,
        "safety_m": sa,
        "pad_diameter_m": pad_diameter,
        "pad_area_m2": math.pi * (pad_diameter / 2) ** 2,
        "stand_area_m2": stand_area,
    }


def inscribed_diameter(geoms: gpd.GeoSeries, tolerance: float = 0.5) -> np.ndarray:
    """Diameter (m) of the maximum inscribed circle of each polygon."""
    out = np.zeros(len(geoms))
    for i, g in enumerate(geoms.values):
        if g is None or g.is_empty:
            continue
        if g.geom_type == "MultiPolygon":
            g = max(g.geoms, key=lambda p: p.area)
        try:
            line = shapely.maximum_inscribed_circle(g, tolerance=tolerance)
            out[i] = 2.0 * line.length
        except Exception:  # pragma: no cover - degenerate geometry
            out[i] = 0.0
    return out


def pad_capacity(area_m2: np.ndarray, fits: np.ndarray, dims: dict, usable_share: float = 0.7) -> np.ndarray:
    """Number of TLOF/FATO pads the site could hold (each pad brings two stands)."""
    usable = area_m2 * usable_share
    per_pad = dims["pad_area_m2"] + 2 * dims["stand_area_m2"]
    cap = np.floor(usable / per_pad)
    cap = np.where(fits, np.maximum(cap, 1), 0)
    return cap.astype(int)


def height_suitability(height_m: np.ndarray, is_ground: np.ndarray) -> np.ndarray:
    """Preference curve for pad elevation.

    Ground sites score 0.75 (easy access, more obstacles/people near the surface). Rooftops between 12 and
    60 m score 1.0; lower roofs give poor obstacle clearance, taller ones add wind exposure, evacuation and
    lift requirements.
    """
    h = np.nan_to_num(height_m, nan=0.0)
    score = np.interp(h, [0, 6, 12, 60, 100, 150], [0.4, 0.6, 1.0, 1.0, 0.6, 0.3])
    return np.where(is_ground, 0.75, score)


def structural_prior(use_class: pd.Series, year: pd.Series | None) -> tuple[pd.Series, pd.Series]:
    uc = use_class.fillna("other").str.lower().map(lambda u: u if u in USE_CLASS_STRUCTURE else "other")
    cls = uc.map(lambda u: USE_CLASS_STRUCTURE[u][0])
    score = uc.map(lambda u: USE_CLASS_STRUCTURE[u][1]).astype(float)
    if year is not None:
        y = pd.to_numeric(year, errors="coerce")
        score = score - np.where(y < 1960, 0.15, 0.0) + np.where(y >= 2000, 0.05, 0.0)
    return cls, score.clip(0, 1)


def build_candidates(
    buildings: gpd.GeoDataFrame | None,
    ground_sites: gpd.GeoDataFrame | None,
    d_value: float,
    geom_cfg: dict,
    min_roof_area_m2: float = 400.0,
) -> gpd.GeoDataFrame:
    """Return the candidate table (one row per site) with geometric-fit attributes."""
    dims = required_dimensions(d_value, geom_cfg)
    frames = []
    if buildings is not None and len(buildings):
        b = buildings[buildings.geometry.area >= min_roof_area_m2].copy()
        cls, sprior = structural_prior(
            b.get("use_class", pd.Series(index=b.index, dtype=object)), b.get("year")
        )
        frames.append(
            gpd.GeoDataFrame(
                {
                    "site_id": "B_" + b["building_id"].astype(str),
                    "site_type": "rooftop",
                    "source_ref": b["building_id"].astype(str),
                    "pad_elev_m": b["height_m"].astype(float),
                    "use_class": b.get("use_class", pd.Series("other", index=b.index)).fillna("other"),
                    "structural_class": cls,
                    "structural_suitability": sprior,
                    "roof_flatness": b.get("roof_flatness", pd.Series(np.nan, index=b.index)),
                    "public_owner": b.get("public_owner", pd.Series(np.nan, index=b.index)),
                    "geometry": b.geometry,
                },
                crs=b.crs,
            )
        )
    if ground_sites is not None and len(ground_sites):
        g = ground_sites.copy()
        frames.append(
            gpd.GeoDataFrame(
                {
                    "site_id": "G_" + g["site_id"].astype(str),
                    "site_type": "ground_" + g["kind"].astype(str),
                    "source_ref": g["site_id"].astype(str),
                    "pad_elev_m": 0.0,
                    "use_class": g["kind"].astype(str),
                    "structural_class": "strong",
                    "structural_suitability": 0.95,
                    "roof_flatness": 1.0,
                    "public_owner": g.get("public_owner", pd.Series(np.nan, index=g.index)),
                    "geometry": g.geometry,
                },
                crs=g.crs,
            )
        )
    if not frames:
        raise ValueError("No buildings or ground sites: cannot build candidates")
    c = pd.concat(frames, ignore_index=True)
    c = gpd.GeoDataFrame(c, geometry="geometry", crs=frames[0].crs)
    c["area_m2"] = c.geometry.area
    c["inscribed_d_m"] = inscribed_diameter(c.geometry)
    c["required_d_m"] = dims["pad_diameter_m"]
    c["fit_margin_m"] = c["inscribed_d_m"] - c["required_d_m"]
    c["fits"] = c["fit_margin_m"] >= 0
    c["pad_capacity"] = pad_capacity(c["area_m2"].values, c["fits"].values, dims)
    c["design_pads"] = np.minimum(c["pad_capacity"], geom_cfg.get("max_design_pads", 4)).astype(int)
    is_ground = c["site_type"].str.startswith("ground").values
    c["height_suitability"] = height_suitability(c["pad_elev_m"].values, is_ground)
    c["facility_type"] = np.select(
        [c["pad_capacity"] >= geom_cfg["min_pads_vertiport"], c["pad_capacity"] >= 1],
        ["vertiport", "vertistop"],
        "none",
    )
    # TLOF centre: the inscribed-circle centre (best place for the pad)
    centres = []
    for g in c.geometry.values:
        gg = max(g.geoms, key=lambda p: p.area) if g.geom_type == "MultiPolygon" else g
        centres.append(shapely.get_point(shapely.maximum_inscribed_circle(gg, tolerance=0.5), 0))
    c["pad_point"] = gpd.GeoSeries(centres, crs=c.crs)
    return c
