"""Normalisation engine, GTFS processor, DMS parser and travel-time-matrix adapter (offline)."""

import zipfile

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
import yaml

from openskyfi.ingest.gtfs import gtfs_stops, route_type_to_mode
from openskyfi.ingest.normalise import _dms, normalise_city
from openskyfi.ingest.ttm import make_ttm_ground_time_fn
from openskyfi.layers import LayerStore


def test_dms_parser():
    assert abs(_dms("601030N") - (60 + 10 / 60 + 30 / 3600)) < 1e-9
    assert abs(_dms("0245630.5E") - (24 + 56 / 60 + 30.5 / 3600)) < 1e-9
    assert _dms("60.5") == 60.5


def test_route_types():
    assert route_type_to_mode(109) == "rail" and route_type_to_mode(1) == "metro"
    assert route_type_to_mode(900) == "tram" and route_type_to_mode(1000) == "ferry"
    assert route_type_to_mode(3) == "bus"


def test_gtfs_stops(tmp_path):
    files = {
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\nA,Rail st,60.17,24.94\nB,Bus st,60.18,24.95\n",
        "routes.txt": "route_id,route_type\nR1,109\nR2,3\n",
        "trips.txt": "route_id,trip_id\nR1,T1\nR2,T2\n",
        "stop_times.txt": "trip_id,stop_id\nT1,A\nT2,A\nT2,B\n",
    }
    p = tmp_path / "gtfs.zip"
    with zipfile.ZipFile(p, "w") as z:
        for n, c in files.items():
            z.writestr(n, c)
    g = gtfs_stops(p).set_index("stop_id")
    assert g.loc["A", "mode"] == "rail" and g.loc["B", "mode"] == "bus"


def test_normalise_priority_merge(tmp_path):
    city = tmp_path / "c"
    (city / "raw" / "mml").mkdir(parents=True)
    (city / "raw" / "hel").mkdir(parents=True)
    mml = gpd.GeoDataFrame(
        {"mtk_id": ["m1", "m2"], "kerrosluku": [5, 2], "kayttotarkoitus": [2, 1]},
        geometry=[shapely.box(0, 0, 50, 50), shapely.box(200, 0, 260, 60)],
        crs=3067,
    )
    mml.to_file(city / "raw" / "mml" / "b.geojson")
    hel = gpd.GeoDataFrame(
        {"gml_id": ["h1"], "measuredHeight": [23.4]}, geometry=[shapely.box(1, 1, 49, 49)], crs=3067
    )
    hel.to_file(city / "raw" / "hel" / "b.gpkg")
    mapping = {
        "layers": {
            "buildings": [
                {
                    "source": "hel_3d_citygml",
                    "path": "raw/hel/b.gpkg",
                    "priority": 1,
                    "columns": {
                        "building_id": "gml_id",
                        "height_m": "measuredHeight",
                        "use_class": {"const": "other"},
                    },
                },
                {
                    "source": "mml_topo_ogc",
                    "path": "raw/mml/b.geojson",
                    "priority": 2,
                    "columns": {
                        "building_id": "mtk_id",
                        "height_m": "kerrosluku * 3.2 + 1.0",
                        "use_class": {
                            "map_from": "kayttotarkoitus",
                            "values": {"1": "residential", "2": "commercial"},
                            "default": "other",
                        },
                    },
                },
            ]
        }
    }
    mp = tmp_path / "map.yaml"
    mp.write_text(yaml.safe_dump(mapping))
    rep = normalise_city(tmp_path, "c", mp)
    assert rep["buildings"] == 2  # m1 replaced by h1, m2 kept
    b = LayerStore(tmp_path, "c").read("buildings").set_index("building_id")
    assert b.loc["h1", "height_m"] == 23.4
    assert abs(b.loc["m2", "height_m"] - 7.4) < 1e-9 and b.loc["m2", "use_class"] == "residential"
    assert b.attrs["sources"] == {"hel_3d_citygml", "mml_topo_ogc"}


def test_ttm_adapter(tmp_path):
    grid = gpd.GeoDataFrame(
        {"id": [1, 2]}, geometry=[shapely.box(0, 0, 250, 250), shapely.box(5000, 0, 5250, 250)], crs=3067
    )
    grid.to_file(tmp_path / "g.gpkg")
    pd.DataFrame({"from_id": [1, 2], "to_id": [2, 1], "car_r": [17.0, 18.0]}).to_parquet(
        tmp_path / "t.parquet"
    )
    fn = make_ttm_ground_time_fn(tmp_path / "t.parquet", tmp_path / "g.gpkg")
    m = fn(np.array([100.0, 9999.0]), np.array([100.0, 9999.0]), np.array([5100.0]), np.array([100.0]))
    assert m[0, 0] == 17.0 and np.isnan(m[1, 0])
