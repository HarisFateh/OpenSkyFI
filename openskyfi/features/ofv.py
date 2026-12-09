"""Obstacle-environment screening (approach / take-off climb surfaces).

A vector, fully vectorised approximation of the obstacle-free volume concept of EASA PTS-VPT-DSN:

* **Inner check** – nothing may stand higher than the pad within the FATO + safety area radius.
* **Climb surfaces** – for every candidate bearing (default every 15 deg) a trapezoid starts at the edge of
  the FATO/safety area, widens with ``divergence`` per side and rises with ``surface_slope``. In
  ``vertical`` mode the surface starts ``vertical_segment_m`` above the pad (vertical climb before
  transition, the eVTOL-specific OFV idea); in ``standard`` mode it starts at pad level (heliport-like).
* A bearing is **clear** when no obstacle sample point inside the trapezoid is taller than the surface.
* A site **passes** when two clear bearings are at least ``min_separation_deg`` apart (two independent
  approach/departure paths).

Obstacles are building outlines (sampled every few metres along the boundary, heights as roof height
above ground) and point obstacles from the air-navigation obstacle register. Terrain is assumed flat inside
each site's surface; add a DEM-based correction for hilly cities (see docs/methodology.md).

This is a *screening* tool. It does not replace an aeronautical study by Traficom / an ANSP.
"""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import shapely
from scipy.spatial import cKDTree


def obstacle_points(
    buildings: gpd.GeoDataFrame | None,
    point_obstacles: gpd.GeoDataFrame | None,
    spacing_m: float = 4.0,
) -> dict[str, np.ndarray]:
    xs, ys, hs, owners = [], [], [], []
    if buildings is not None and len(buildings):
        bnd = shapely.segmentize(buildings.geometry.boundary.values, spacing_m)
        coords, idx = shapely.get_coordinates(bnd, return_index=True)
        xs.append(coords[:, 0])
        ys.append(coords[:, 1])
        hs.append(buildings["height_m"].to_numpy(dtype=float)[idx])
        owners.append(buildings["building_id"].astype(str).to_numpy()[idx])
    if point_obstacles is not None and len(point_obstacles):
        xs.append(point_obstacles.geometry.x.to_numpy())
        ys.append(point_obstacles.geometry.y.to_numpy())
        hs.append(point_obstacles["height_m"].to_numpy(dtype=float))
        owners.append(np.array(["__obstacle__"] * len(point_obstacles), dtype=object))
    if not xs:
        return {"x": np.zeros(0), "y": np.zeros(0), "h": np.zeros(0), "owner": np.zeros(0, dtype=object)}
    return {
        "x": np.concatenate(xs),
        "y": np.concatenate(ys),
        "h": np.nan_to_num(np.concatenate(hs), nan=0.0),
        "owner": np.concatenate(owners).astype(object),
    }


def _max_separation(clear_deg: np.ndarray) -> float:
    if len(clear_deg) < 2:
        return 0.0
    a = np.deg2rad(clear_deg)
    diff = np.abs(np.angle(np.exp(1j * (a[:, None] - a[None, :]))))
    return float(np.rad2deg(diff.max()))


def screen_sites(
    sites: gpd.GeoDataFrame,
    obstacles: dict[str, np.ndarray],
    pad_diameter_m: float,
    ofv_cfg: dict,
    vertical_segment_m: float,
) -> gpd.GeoDataFrame:
    """Add OFV screening columns to ``sites`` (needs ``pad_point``, ``pad_elev_m``, ``source_ref``).

    Both modes are evaluated in one pass: the configured mode fills ``ofv_*`` and the conservative
    standard mode fills ``ofv_pass_standard`` / ``ofv_clear_fraction_standard``.
    """
    step = ofv_cfg.get("bearing_step_deg", 15)
    bearings = np.arange(0, 360, step, dtype=float)
    slope = ofv_cfg.get("surface_slope", 0.125)
    div = ofv_cfg.get("divergence", 0.15)
    length = ofv_cfg.get("surface_length_m", 1200)
    min_sep = ofv_cfg.get("min_separation_deg", 150)
    mode = ofv_cfg.get("mode", "vertical")
    offsets = np.array([vertical_segment_m if mode == "vertical" else 0.0, 0.0])  # [configured, standard]
    r_in = pad_diameter_m / 2.0
    w0 = pad_diameter_m
    tol = 1.0

    tree = cKDTree(np.column_stack([obstacles["x"], obstacles["y"]])) if len(obstacles["x"]) else None
    theta = np.deg2rad(90.0 - bearings)  # compass bearing -> math angle
    cos_t, sin_t = np.cos(theta), np.sin(theta)

    n = len(sites)
    inner_blocked = np.zeros(n, dtype=bool)
    clear_frac = np.zeros((2, n))
    max_sep = np.zeros((2, n))
    clear_lists: list[str] = []
    n_tall_1km = np.zeros(n, dtype=int)

    pts = sites["pad_point"].values
    elev = sites["pad_elev_m"].to_numpy(dtype=float)
    own = sites["source_ref"].astype(str).to_numpy()
    is_roof = sites["site_type"].eq("rooftop").to_numpy()

    for i in range(n):
        px, py = pts[i].x, pts[i].y
        z0 = elev[i]
        blocked = np.zeros((2, len(bearings)), dtype=bool)
        if tree is not None:
            idx = np.asarray(tree.query_ball_point([px, py], r=length + r_in), dtype=int)
            if idx.size:
                idx = idx[~(is_roof[i] & (obstacles["owner"][idx] == own[i]))]
            if idx.size:
                dx = obstacles["x"][idx] - px
                dy = obstacles["y"][idx] - py
                h = obstacles["h"][idx]
                r = np.hypot(dx, dy)
                n_tall_1km[i] = int(len(np.unique(obstacles["owner"][idx][(h >= 30) & (r <= 1000)])))
                inner_blocked[i] = bool(np.any((r <= r_in) & (h > z0 + tol)))
                # only points higher than the lowest possible surface can block anything
                rel = h - z0
                cand = rel > 0
                if cand.any():
                    dxc, dyc, relc = dx[cand], dy[cand], rel[cand]
                    along = (dxc[None, :] * cos_t[:, None] + dyc[None, :] * sin_t[:, None]) - r_in
                    lat = np.abs(dxc[None, :] * sin_t[:, None] - dyc[None, :] * cos_t[:, None])
                    inside = (along >= 0) & (along <= length) & (lat <= w0 / 2 + div * along)
                    for m, off in enumerate(offsets):
                        blocked[m] = np.any(inside & (relc[None, :] > off + slope * along), axis=1)
        for m in range(2):
            clear = bearings[~blocked[m]] if not inner_blocked[i] else np.array([])
            clear_frac[m, i] = len(clear) / len(bearings)
            max_sep[m, i] = _max_separation(clear)
            if m == 0:
                clear_lists.append(",".join(str(int(b)) for b in clear))

    out = sites.copy()
    out["ofv_inner_blocked"] = inner_blocked
    out["ofv_clear_fraction"] = clear_frac[0]
    out["ofv_max_separation_deg"] = max_sep[0]
    out["ofv_pass"] = (~inner_blocked) & (max_sep[0] >= min_sep)
    out["ofv_clear_bearings"] = clear_lists
    out["tall_obstacles_1km"] = n_tall_1km
    out["ofv_pass_standard"] = (~inner_blocked) & (max_sep[1] >= min_sep)
    out["ofv_clear_fraction_standard"] = clear_frac[1]
    return out


def screen_fitting_sites(
    sites: gpd.GeoDataFrame,
    obstacles: dict[str, np.ndarray],
    pad_diameter_m: float,
    ofv_cfg: dict,
    vertical_segment_m: float,
) -> gpd.GeoDataFrame:
    """Screen only sites whose area fits the pad (others get neutral/empty OFV columns)."""
    out = sites.copy()
    defaults = {
        "ofv_inner_blocked": False,
        "ofv_clear_fraction": np.nan,
        "ofv_max_separation_deg": 0.0,
        "ofv_pass": False,
        "ofv_clear_bearings": "",
        "tall_obstacles_1km": np.nan,
        "ofv_pass_standard": False,
        "ofv_clear_fraction_standard": np.nan,
    }
    for c, v in defaults.items():
        out[c] = v
    m = out["fits"].to_numpy(dtype=bool)
    if m.any():
        sub = screen_sites(out[m], obstacles, pad_diameter_m, ofv_cfg, vertical_segment_m)
        for c in defaults:
            out.loc[m, c] = sub[c].to_numpy()
    for c in ("ofv_inner_blocked", "ofv_pass", "ofv_pass_standard"):
        out[c] = out[c].astype(bool)
    out["ofv_score"] = 0.5 * (out["ofv_clear_fraction"] + out["ofv_clear_fraction_standard"])
    return out
