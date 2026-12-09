"""H3 hexagon summaries (resolution 9 ~ 0.1 km2) for maps, dashboards and the published dataset."""

from __future__ import annotations

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
import shapely

from ..config import METRIC_CRS, WGS84


def h3_index(points: gpd.GeoSeries, res: int = 9) -> list[str]:
    ll = points.to_crs(WGS84)
    return [h3.latlng_to_cell(p.y, p.x, res) for p in ll.values]


def h3_polygons(cells: list[str]) -> gpd.GeoSeries:
    polys = []
    for c in cells:
        b = h3.cell_to_boundary(c)  # ((lat, lng), ...)
        polys.append(shapely.Polygon([(lng, lat) for lat, lng in b]))
    return gpd.GeoSeries(polys, crs=WGS84)


def summarise_h3(sites: gpd.GeoDataFrame, res: int = 9) -> gpd.GeoDataFrame:
    pts = gpd.GeoSeries(sites["pad_point"], crs=sites.crs)
    df = pd.DataFrame(
        {
            "h3": h3_index(pts, res),
            "score_total": sites["score_total"].to_numpy(),
            "eligible": (sites["gate_status"] != "EXCLUDED").to_numpy(),
            "class": sites["feasibility_class"].to_numpy(),
            "pop_lden45": sites.get("pop_lden45", pd.Series(np.nan, index=sites.index)).to_numpy(),
        }
    )
    g = df.groupby("h3")
    out = pd.DataFrame(
        {
            "n_candidates": g.size(),
            "n_eligible": g["eligible"].sum(),
            "n_class_A": g["class"].apply(lambda s: int((s == "A").sum())),
            "n_class_B": g["class"].apply(lambda s: int((s == "B").sum())),
            "best_score": g.apply(
                lambda x: x.loc[x["eligible"], "score_total"].max() if x["eligible"].any() else np.nan,
                include_groups=False,
            ),
            "median_score": g["score_total"].median(),
        }
    ).reset_index()
    geo = gpd.GeoDataFrame(out, geometry=h3_polygons(out["h3"].tolist()).values, crs=WGS84)
    geo["h3_res"] = res
    return geo.to_crs(METRIC_CRS)
