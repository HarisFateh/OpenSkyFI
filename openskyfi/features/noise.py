"""eVTOL noise exposure model (screening level).

Source: omnidirectional point source with A-weighted sound power ``LwA`` per flight phase
(hover/vertical, transition, cruise). Propagation: spherical spreading, linear atmospheric absorption and an
optional ground term::

    Lp(t) = LwA(t) - 20 log10(r) - 11 - a * r/1000 + G

Per event and receiver we integrate the sound exposure level LAE (SEL) and the maximum level LAmax along a
1-s sampled trajectory. Daily exposure uses the Finnish END periods (day 07-19, evening 19-22 +5 dB,
night 22-07 +10 dB)::

    Lden = 10 log10( sum_events 10^((LAE + penalty_period)/10) / 86400 )

Annoyance uses the WHO Environmental Noise Guidelines (2018) aircraft exposure-response curve
(Guski et al. 2017):  %HA = -50.9693 + 1.0168 Lden + 0.0072 Lden^2, with an optional UAM penalty in dB to
reflect the higher annoyance reported for novel rotor noise. Results are indicators for comparing sites,
not certified noise contours (use ECAC Doc 29 / AEDT-type tools with certified NPD data for that).
"""

from __future__ import annotations

from dataclasses import dataclass

import geopandas as gpd
import numpy as np
import shapely

REF_RECEIVER_HEIGHT_M = 4.0  # END reference height


@dataclass
class Track:
    x: np.ndarray
    y: np.ndarray
    z: np.ndarray  # height above ground (m)
    lwa: np.ndarray  # sound power per sample (dB)
    dt: float = 1.0


def departure_track(
    x0: float,
    y0: float,
    z0: float,
    bearing_deg: float,
    ac: dict,
    max_dist_m: float,
    dt: float = 1.0,
    transition_s: float = 45.0,
) -> Track:
    """Vertical climb, accelerating transition, then level cruise along ``bearing_deg``."""
    hv = ac.get("vertical_segment_m", 30.0)
    w = ac.get("climb_rate_ms", 3.0)
    v_c = ac["cruise_speed_kmh"] / 3.6
    z_c = max(ac.get("cruise_altitude_m", 300.0), z0 + hv)
    xs, ys, zs, ls = [], [], [], []
    # 1) vertical segment
    n_v = max(int(np.ceil(hv / (w * dt))), 1)
    for k in range(n_v):
        xs.append(0.0)
        ys.append(0.0)
        zs.append(z0 + min((k + 1) * w * dt, hv))
        ls.append(ac["lwa_hover_db"])
    # 2) transition + climb + cruise
    s, z, t = 0.0, z0 + hv, 0.0
    while s < max_dist_m:
        t += dt
        frac = min(1.0, t / transition_s)
        v = max(v_c * frac, 2.0)
        s += v * dt
        z = min(z + w * dt, z_c)
        xs.append(s)
        ys.append(0.0)
        zs.append(z)
        ls.append(ac["lwa_transition_db"] + (ac["lwa_cruise_db"] - ac["lwa_transition_db"]) * frac)
    xs, ys = np.array(xs), np.array(ys)
    th = np.deg2rad(90.0 - bearing_deg)
    rx = x0 + xs * np.cos(th) - ys * np.sin(th)
    ry = y0 + xs * np.sin(th) + ys * np.cos(th)
    return Track(rx, ry, np.array(zs), np.array(ls), dt)


def event_metrics(
    rx: np.ndarray, ry: np.ndarray, track: Track, absorption_db_km: float = 3.0, ground_db: float = 0.0
) -> tuple[np.ndarray, np.ndarray]:
    """Return (LAE, LAmax) for receivers at (rx, ry) for one flight event."""
    dx = rx[:, None] - track.x[None, :]
    dy = ry[:, None] - track.y[None, :]
    dz = track.z[None, :] - REF_RECEIVER_HEIGHT_M
    r = np.maximum(np.sqrt(dx * dx + dy * dy + dz * dz), 1.0)
    lp = track.lwa[None, :] - 20.0 * np.log10(r) - 11.0 - absorption_db_km * r / 1000.0 + ground_db
    lae = 10.0 * np.log10(np.sum(10.0 ** (lp / 10.0), axis=1) * track.dt)
    return lae, lp.max(axis=1)


def lden_from_events(lae: np.ndarray, n_day: float, n_evening: float, n_night: float) -> np.ndarray:
    e = 10.0 ** (lae / 10.0)
    tot = n_day * e + n_evening * e * 10**0.5 + n_night * e * 10**1.0
    with np.errstate(divide="ignore"):
        return 10.0 * np.log10(np.maximum(tot, 1e-12) / 86400.0)


def percent_highly_annoyed(lden: np.ndarray, penalty_db: float = 0.0, min_lden: float = 40.0) -> np.ndarray:
    """WHO/Guski aircraft curve. Applied only where the *unpenalised* Lden >= ``min_lden`` (the lower end
    of the curve's evidence base), so the penalty raises annoyance but does not widen the affected area."""
    lp = lden + penalty_db
    ha = -50.9693 + 1.0168 * lp + 0.0072 * lp**2
    return np.where(lden >= min_lden, np.clip(ha, 0, 100), 0.0)


def receiver_grid(x0: float, y0: float, radius: float, spacing: float) -> tuple[np.ndarray, np.ndarray]:
    g = np.arange(-radius, radius + spacing, spacing)
    gx, gy = np.meshgrid(g, g)
    m = gx**2 + gy**2 <= radius**2
    return x0 + gx[m], y0 + gy[m]


def population_at_receivers(
    rx: np.ndarray,
    ry: np.ndarray,
    spacing: float,
    population: gpd.GeoDataFrame | None,
    sindex_cache: dict | None = None,
) -> np.ndarray:
    """Persons represented by each receiver square (pop density of the containing grid cell x area)."""
    if population is None or len(population) == 0:
        return np.zeros(len(rx))
    pts = shapely.points(rx, ry)
    idx_pt, idx_poly = population.sindex.query(pts, predicate="within")
    dens = np.zeros(len(rx))
    area = population.geometry.area.to_numpy()
    pop = population["pop"].to_numpy(dtype=float)
    dens[idx_pt] = pop[idx_poly] / np.maximum(area[idx_poly], 1.0)
    return dens * spacing * spacing


def sample_polygon_attr(
    rx: np.ndarray, ry: np.ndarray, layer: gpd.GeoDataFrame | None, col: str, default: float, how: str = "max"
) -> np.ndarray:
    out = np.full(len(rx), np.nan)
    if layer is not None and len(layer):
        pts = shapely.points(rx, ry)
        ip, ipoly = layer.sindex.query(pts, predicate="within")
        vals = layer[col].to_numpy(dtype=float)
        if len(ip):
            if how == "max":
                tmp = np.full(len(rx), -np.inf)
                np.maximum.at(tmp, ip, vals[ipoly])
                out = np.where(np.isfinite(tmp), tmp, np.nan)
    return np.where(np.isnan(out), default, out)


def site_noise(
    x0: float,
    y0: float,
    z0: float,
    corridors: list[float],
    movements_per_day: float,
    ac: dict,
    ops: dict,
    population: gpd.GeoDataFrame | None,
    ambient: gpd.GeoDataFrame | None = None,
    return_grid: bool = False,
) -> dict:
    """Noise indicators for one site. ``corridors`` are compass bearings carrying the traffic."""
    radius = ops.get("noise_receiver_radius_m", 2500)
    spacing = ops.get("noise_receiver_spacing_m", 100)
    rx, ry = receiver_grid(x0, y0, radius, spacing)
    pop = population_at_receivers(rx, ry, spacing, population)
    corridors = corridors or [0.0]
    per_corr = movements_per_day / len(corridors)
    nd, ne, nn = (per_corr * ops["share_day"], per_corr * ops["share_evening"], per_corr * ops["share_night"])
    energy = np.zeros(len(rx))
    n_above = np.zeros(len(rx))
    thr = ops.get("n_above_threshold_db", 60)
    for b in corridors:
        tr = departure_track(x0, y0, z0, b, ac, max_dist_m=radius + 500)
        lae, lmax = event_metrics(
            rx, ry, tr, ops.get("atmospheric_absorption_db_per_km", 3.0), ops.get("ground_effect_db", 0.0)
        )
        energy += 10 ** (lden_from_events(lae, nd, ne, nn) / 10.0)
        n_above += per_corr * (lmax >= thr)
    lden = 10 * np.log10(np.maximum(energy, 1e-12))
    ha = percent_highly_annoyed(lden, ops.get("uam_annoyance_penalty_db", 0.0)) / 100.0
    amb = (
        sample_polygon_attr(rx, ry, ambient, "lden_db", default=45.0)
        if ambient is not None
        else np.full(len(rx), np.nan)
    )
    audible = lden >= 40
    res = {
        "pop_lden45": float(pop[lden >= 45].sum()),
        "pop_lden55": float(pop[lden >= 55].sum()),
        "highly_annoyed": float((pop * ha).sum()),
        "pop_n60_ge10": float(pop[n_above >= ops.get("n_above_min_events", 10)].sum()),
        "ambient_lden_db": float(np.nanmedian(amb[audible]))
        if (audible.any() and ambient is not None)
        else np.nan,
        "area_lden45_km2": float((lden >= 45).sum() * spacing * spacing / 1e6),
    }
    if return_grid:
        res["grid"] = {"x": rx, "y": ry, "lden": lden, "n_above": n_above, "pop": pop}
    return res


def footprint_polygon(grid: dict, level_db: float, spacing: float):
    m = grid["lden"] >= level_db
    if not m.any():
        return None
    h = spacing / 2
    boxes = shapely.box(grid["x"][m] - h, grid["y"][m] - h, grid["x"][m] + h, grid["y"][m] + h)
    return shapely.union_all(boxes).simplify(spacing / 4)
