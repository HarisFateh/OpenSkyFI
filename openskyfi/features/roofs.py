"""Roof flatness from a digital surface model (DSM).

For every roof polygon the DSM pixels inside it are fitted with a plane ``z = a x + b y + c``.

* slope   = atan(sqrt(a^2 + b^2))           (pitched roofs are unusable for a TLOF)
* rms     = residual RMS around the plane   (roughness: parapets, skylights, HVAC)
* clutter = share of pixels > 1 m above the plane (roof-top equipment)

``roof_flatness = clip(1 - slope/15deg) * clip(1 - rms/1.0 m) * (1 - clutter)`` in [0, 1].

Input DSMs: MML laser scanning 0.5 p (open, CC BY 4.0) rasterised at 0.5-1 m, or city DSMs. Products
derived from the licensed 5 p data must stay internal (see the catalogue), but the coarse 0-1 index per roof
is the kind of aggregate that is normally allowed - check the MML terms before publishing.
Large cities: run per map sheet as a Slurm array on Roihu (hpc/csc/roihu_roofs.sbatch).
"""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import shapely


def roof_metrics(poly, dsm: np.ndarray, x0: float, y0: float, res: float, min_pixels: int = 20) -> dict:
    """``dsm`` is a north-up array; (x0, y0) is the upper-left corner, ``res`` the pixel size (m)."""
    minx, miny, maxx, maxy = poly.bounds
    c0 = max(int((minx - x0) / res), 0)
    c1 = min(int(np.ceil((maxx - x0) / res)), dsm.shape[1])
    r0 = max(int((y0 - maxy) / res), 0)
    r1 = min(int(np.ceil((y0 - miny) / res)), dsm.shape[0])
    if c1 <= c0 or r1 <= r0:
        return {
            "roof_slope_deg": np.nan,
            "roof_rms_m": np.nan,
            "roof_clutter": np.nan,
            "roof_flatness": np.nan,
        }
    cols = np.arange(c0, c1)
    rows = np.arange(r0, r1)
    xx, yy = np.meshgrid(x0 + (cols + 0.5) * res, y0 - (rows + 0.5) * res)
    inside = shapely.contains_xy(poly.buffer(-res), xx, yy)  # drop edge pixels (walls)
    z = dsm[r0:r1, c0:c1][inside]
    ok = np.isfinite(z)
    if ok.sum() < min_pixels:
        return {
            "roof_slope_deg": np.nan,
            "roof_rms_m": np.nan,
            "roof_clutter": np.nan,
            "roof_flatness": np.nan,
        }
    X = np.column_stack([xx[inside][ok], yy[inside][ok], np.ones(ok.sum())])
    zz = z[ok]
    # robust fit: one pass of least squares, then refit without points > 1 m above the plane
    coef, *_ = np.linalg.lstsq(X, zz, rcond=None)
    resid = zz - X @ coef
    keep = resid < 1.0
    if keep.sum() >= min_pixels:
        coef, *_ = np.linalg.lstsq(X[keep], zz[keep], rcond=None)
        resid = zz - X @ coef
    slope = float(np.degrees(np.arctan(np.hypot(coef[0], coef[1]))))
    rms = float(np.sqrt(np.mean(resid[resid < 1.0] ** 2))) if (resid < 1.0).any() else np.nan
    clutter = float(np.mean(resid > 1.0))
    flat = (
        np.clip(1 - slope / 15.0, 0, 1)
        * np.clip(1 - (rms if np.isfinite(rms) else 1.0) / 1.0, 0, 1)
        * (1 - clutter)
    )
    return {"roof_slope_deg": slope, "roof_rms_m": rms, "roof_clutter": clutter, "roof_flatness": float(flat)}


def add_roof_flatness(
    buildings: gpd.GeoDataFrame, dsm: np.ndarray, x0: float, y0: float, res: float
) -> gpd.GeoDataFrame:
    out = buildings.copy()
    rows = [roof_metrics(g, dsm, x0, y0, res) for g in out.geometry.values]
    for k in ("roof_slope_deg", "roof_rms_m", "roof_clutter", "roof_flatness"):
        out[k] = [r[k] for r in rows]
    return out


def add_roof_flatness_from_geotiff(buildings: gpd.GeoDataFrame, path: str) -> gpd.GeoDataFrame:
    """Convenience wrapper (needs ``rasterio``; DSM must be north-up in EPSG:3067)."""
    import rasterio

    with rasterio.open(path) as src:
        dsm = src.read(1, masked=True).filled(np.nan).astype(float)
        t = src.transform
        if abs(t.a + t.e) > 1e-9 or t.b or t.d:
            raise ValueError("DSM must be north-up with square pixels")
        return add_roof_flatness(buildings.to_crs(src.crs), dsm, t.c, t.f, t.a).to_crs(buildings.crs)
