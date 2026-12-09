"""Helsinki Region Travel Time Matrix (Digital Geography Lab, CC BY 4.0) as the ground-time model.

Download ``Helsinki_Travel_Time_Matrix_2023.csv.zst`` (or a Parquet conversion) and the grid GeoPackage
from Zenodo. Keep them in Allas and stage them to scratch. DuckDB reads the zstd-compressed CSV directly,
filtering only the origin/destination cells needed.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import geopandas as gpd
import numpy as np
import shapely

from ..config import METRIC_CRS


def make_ttm_ground_time_fn(
    ttm_file: str | Path, grid_file: str | Path, column: str = "car_r", id_column: str = "id"
):
    """Return ``fn(ox, oy, dx, dy) -> minutes[n_origins, n_destinations]`` (NaN outside the grid).

    ``column``: e.g. ``car_r`` (car, rush hour) or ``pt_r_avg`` (public transport, rush hour).
    """
    grid = gpd.read_file(grid_file).to_crs(METRIC_CRS)
    ids = grid[id_column].to_numpy()
    src = Path(ttm_file).as_posix()
    reader = f"read_parquet('{src}')" if src.endswith(".parquet") else f"read_csv_auto('{src}')"

    def lookup(x, y):
        pts = shapely.points(np.asarray(x), np.asarray(y))
        ip, ig = grid.sindex.query(pts, predicate="within")
        out = np.full(len(pts), -1, dtype=np.int64)
        out[ip] = ids[ig]
        return out

    def fn(ox, oy, dx, dy):
        o, d = lookup(ox, oy), lookup(dx, dy)
        res = np.full((len(o), len(d)), np.nan)
        oo, dd = sorted(set(o[o >= 0])), sorted(set(d[d >= 0]))
        if not oo or not dd:
            return res
        con = duckdb.connect()
        df = con.execute(
            f"SELECT from_id, to_id, {column} AS t FROM {reader} "
            f"WHERE from_id IN ({','.join(map(str, oo))}) AND to_id IN ({','.join(map(str, dd))})"
        ).df()
        con.close()
        lut = {
            (int(a), int(b)): float(t) for a, b, t in df.itertuples(index=False) if t is not None and t >= 0
        }
        for i, a in enumerate(o):
            for j, b in enumerate(d):
                res[i, j] = lut.get((int(a), int(b)), np.nan)
        return res

    return fn
