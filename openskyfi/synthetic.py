"""Synthetic demonstration city ("Synthetica").

Builds every standard layer for a fictional ~6 x 6 km city so that the full pipeline, the tests and the
CSC job scripts can be exercised without downloading anything. Nothing here describes a real place:
coordinates are placed in EPSG:3067 far from any Finnish city centre and the lineage is tagged
``synthetic``.
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import shapely

from .config import METRIC_CRS
from .layers import LayerStore

ORIGIN = (520000.0, 7050000.0)  # arbitrary point in EPSG:3067 (synthetic)


def _blocks(rng, half: float, block: float, street: float):
    cx, cy = ORIGIN
    rows = []
    bid = 0
    coords = np.arange(-half, half, block + street)
    for bx in coords:
        for by in coords:
            r = np.hypot(bx + block / 2, by + block / 2)
            if r > half:
                continue
            n_split = rng.integers(1, 4)
            widths = np.diff(np.sort(np.r_[0, rng.uniform(0.2, 0.8, n_split - 1), 1])) * block
            x = bx
            for w in widths:
                if w < 18:
                    x += w
                    continue
                inset = rng.uniform(2, 8)
                depth = rng.uniform(0.45, 0.95) * block
                poly = shapely.box(
                    cx + x + inset / 2, cy + by + inset, cx + x + w - inset / 2, cy + by + depth
                )
                central = np.exp(-r / 1200)
                height = float(np.clip(rng.lognormal(np.log(10 + 45 * central), 0.35), 4, 120))
                if r < 900:
                    use = rng.choice(
                        ["commercial", "office", "residential", "public", "parking"],
                        p=[0.35, 0.25, 0.25, 0.1, 0.05],
                    )
                elif bx > half * 0.45:
                    use = rng.choice(["industrial", "commercial", "parking"], p=[0.7, 0.2, 0.1])
                else:
                    use = rng.choice(
                        ["residential", "commercial", "public", "parking"], p=[0.75, 0.12, 0.08, 0.05]
                    )
                if use == "industrial":
                    height = float(rng.uniform(8, 18))
                rows.append(
                    {
                        "building_id": f"S{bid:05d}",
                        "height_m": round(height, 1),
                        "floors": max(1, int(height // 3.2)),
                        "use_class": use,
                        "year": int(rng.integers(1890, 2024)),
                        "public_owner": bool(use == "public" or rng.random() < 0.08),
                        "geometry": poly,
                    }
                )
                bid += 1
                x += w
    return rows


def build_synthetic_city(
    data_dir: str | Path, city: str = "synthetica", seed: int = 7, half_size_m: float = 3000.0
) -> LayerStore:
    rng = np.random.default_rng(seed)
    cx, cy = ORIGIN
    store = LayerStore(data_dir, city)
    src = ["synthetic"]
    P = shapely.Point

    # buildings (+ a hospital complex)
    rows = _blocks(rng, half_size_m, 110.0, 24.0)
    rows.append(
        {
            "building_id": "HOSP1",
            "height_m": 32.0,
            "floors": 9,
            "use_class": "hospital",
            "year": 2005,
            "public_owner": True,
            "geometry": shapely.box(cx - 1600, cy + 900, cx - 1480, cy + 1010),
        }
    )
    b = gpd.GeoDataFrame(rows, crs=METRIC_CRS)
    hosp = b.loc[b.building_id == "HOSP1", "geometry"].iloc[0]
    b = b[(b.building_id == "HOSP1") | ~b.intersects(hosp.buffer(5))]

    # ground sites
    gs = gpd.GeoDataFrame(
        [
            {
                "site_id": "PARK1",
                "kind": "parking",
                "public_owner": True,
                "geometry": shapely.box(cx + 1900, cy - 400, cx + 2010, cy - 310),
            },
            {
                "site_id": "YARD1",
                "kind": "industrial_yard",
                "public_owner": False,
                "geometry": shapely.box(cx + 2300, cy + 300, cx + 2420, cy + 420),
            },
            {
                "site_id": "HELI1",
                "kind": "heliport",
                "public_owner": True,
                "geometry": P(cx - 1540, cy + 1060).buffer(28),
            },
            {
                "site_id": "WATER1",
                "kind": "waterfront",
                "public_owner": True,
                "geometry": shapely.box(cx - 400, cy - 2950, cx - 300, cy - 2870),
            },
        ],
        crs=METRIC_CRS,
    )
    clear = shapely.union_all(gs.geometry.buffer(25).values)
    b = b[(b.building_id == "HOSP1") | ~b.intersects(clear)]
    store.write("buildings", b.reset_index(drop=True), src)
    store.write("ground_sites", gs, src)

    # population grid 250 m
    cells = []
    g = np.arange(-half_size_m - 500, half_size_m + 500, 250)
    for x in g:
        for y in g:
            r = np.hypot(x + 125, y + 125)
            dens_res = 9000 * np.exp(-(((r - 1600) / 900) ** 2)) + 1500 * np.exp(-r / 2500)  # persons / km2
            jobs = 40000 * np.exp(-r / 700) + (6000 if x > half_size_m * 0.45 else 0)
            income = 32000 + 9000 * np.tanh(-x / 1500) + rng.normal(0, 1500)
            cells.append(
                {
                    "cell_id": f"C{int(x)}_{int(y)}",
                    "pop": round(dens_res * 0.0625),
                    "jobs": round(jobs * 0.0625),
                    "income_median": round(income),
                    "geometry": shapely.box(cx + x, cy + y, cx + x + 250, cy + y + 250),
                }
            )
    store.write("population", gpd.GeoDataFrame(cells, crs=METRIC_CRS), src)

    store.write(
        "obstacles",
        gpd.GeoDataFrame(
            [
                {"obstacle_id": "MAST1", "height_m": 120.0, "geometry": P(cx + 800, cy + 1900)},
                {"obstacle_id": "MAST2", "height_m": 85.0, "geometry": P(cx - 2100, cy - 600)},
                {"obstacle_id": "CHIMNEY1", "height_m": 70.0, "geometry": P(cx + 2600, cy + 100)},
            ],
            crs=METRIC_CRS,
        ),
        src,
    )

    store.write(
        "airspace",
        gpd.GeoDataFrame(
            [
                {
                    "zone_id": "CTR1",
                    "kind": "CTR",
                    "name": "Synthetica CTR",
                    "lower_m": 0,
                    "upper_m": 1000,
                    "geometry": P(cx + 9000, cy - 9000).buffer(9500),
                },
                {
                    "zone_id": "P1",
                    "kind": "P",
                    "name": "Government quarter",
                    "lower_m": 0,
                    "upper_m": 600,
                    "geometry": P(cx - 300, cy + 200).buffer(250),
                },
                {
                    "zone_id": "UASR1",
                    "kind": "UAS_RESTRICTED",
                    "name": "Hospital UAS zone",
                    "geometry": P(cx - 1540, cy + 960).buffer(500),
                },
            ],
            crs=METRIC_CRS,
        ),
        src,
    )

    store.write(
        "protected_nature",
        gpd.GeoDataFrame(
            [
                {
                    "kind": "natura2000",
                    "name": "Synthetic wetland",
                    "geometry": shapely.box(cx - 2900, cy + 2000, cx - 1900, cy + 2900),
                },
            ],
            crs=METRIC_CRS,
        ),
        src,
    )
    store.write(
        "heritage",
        gpd.GeoDataFrame(
            [
                {
                    "kind": "RKY",
                    "name": "Old town",
                    "geometry": shapely.box(cx + 150, cy - 600, cx + 750, cy - 150),
                },
            ],
            crs=METRIC_CRS,
        ),
        src,
    )

    # ambient noise bands along two arterial roads
    roads = [
        shapely.LineString([(cx - half_size_m, cy - 150), (cx + half_size_m, cy + 250)]),
        shapely.LineString([(cx + 300, cy - half_size_m), (cx - 200, cy + half_size_m)]),
    ]
    bands = []
    for road in roads:
        for lden, w in ((65, 60), (60, 150), (55, 320), (50, 600)):
            bands.append({"lden_db": lden, "source": "road", "geometry": road.buffer(w)})
    store.write("ambient_noise", gpd.GeoDataFrame(bands, crs=METRIC_CRS), src)

    stops = [
        {"stop_id": f"R{i}", "mode": "rail", "geometry": P(cx + x, cy + 0.1 * x)}
        for i, x in enumerate([-2500, -1200, 0, 1300, 2600])
    ]
    stops += [
        {"stop_id": f"M{i}", "mode": "metro", "geometry": P(cx + 0.15 * y, cy + y)}
        for i, y in enumerate([-2000, -800, 700, 1900])
    ]
    for i in range(60):
        stops.append(
            {
                "stop_id": f"B{i}",
                "mode": "bus",
                "geometry": P(
                    cx + rng.uniform(-half_size_m, half_size_m), cy + rng.uniform(-half_size_m, half_size_m)
                ),
            }
        )
    store.write("transit_stops", gpd.GeoDataFrame(stops, crs=METRIC_CRS), src)

    rec = [{"kind": "hospital", "name": "Synthetica Hospital", "geometry": P(cx - 1540, cy + 955)}]
    for i in range(14):
        rec.append(
            {
                "kind": rng.choice(["school", "kindergarten", "care_home"]),
                "name": f"R{i}",
                "geometry": P(cx + rng.uniform(-2800, 2800), cy + rng.uniform(-2800, 2800)),
            }
        )
    store.write("sensitive_receptors", gpd.GeoDataFrame(rec, crs=METRIC_CRS), src)

    store.write(
        "substations",
        gpd.GeoDataFrame(
            [
                {"voltage_kv": v, "geometry": P(cx + x, cy + y)}
                for v, x, y in ((110, 2200, 600), (110, -1800, -1700), (20, 400, 900), (20, -900, 2400))
            ],
            crs=METRIC_CRS,
        ),
        src,
    )

    rose_sw = np.array([3, 3, 3, 4, 5, 6, 7, 8, 10, 12, 11, 8, 6, 5, 5, 4], dtype=float)
    rose_sw = (rose_sw / rose_sw.sum()).round(4).tolist()
    store.write(
        "weather",
        gpd.GeoDataFrame(
            [
                {
                    "station_id": "WX_CITY",
                    "p_wind": 0.015,
                    "p_gust": 0.03,
                    "p_icing": 0.07,
                    "p_lowvis": 0.03,
                    "mean_wind_10m": 3.6,
                    "wind_rose": rose_sw,
                    "geometry": P(cx, cy),
                },
                {
                    "station_id": "WX_COAST",
                    "p_wind": 0.04,
                    "p_gust": 0.06,
                    "p_icing": 0.08,
                    "p_lowvis": 0.05,
                    "mean_wind_10m": 5.2,
                    "wind_rose": rose_sw,
                    "geometry": P(cx - 200, cy - 3200),
                },
            ],
            crs=METRIC_CRS,
        ),
        src,
    )

    store.write(
        "traffic",
        gpd.GeoDataFrame(
            [
                {"station_id": f"TMS{i}", "congestion_index": c, "geometry": P(cx + x, cy + y)}
                for i, (c, x, y) in enumerate(
                    ((1.7, 0, 0), (1.4, 2000, 300), (1.3, -2000, -400), (1.5, 200, 2200))
                )
            ],
            crs=METRIC_CRS,
        ),
        src,
    )

    store.write(
        "destinations",
        gpd.GeoDataFrame(
            [
                {
                    "name": "Synthetica Airport",
                    "kind": "airport",
                    "weight": 3.0,
                    "geometry": P(cx + 11000, cy - 12000),
                },
                {"name": "Central station", "kind": "cbd", "weight": 1.0, "geometry": P(cx, cy)},
                {
                    "name": "Neighbour city",
                    "kind": "cbd",
                    "weight": 1.5,
                    "geometry": P(cx - 38000, cy + 9000),
                },
                {
                    "name": "Synthetica Hospital",
                    "kind": "hospital",
                    "weight": 1.0,
                    "geometry": P(cx - 1540, cy + 955),
                },
            ],
            crs=METRIC_CRS,
        ),
        src,
    )

    store.write(
        "public_land",
        gpd.GeoDataFrame(
            [
                {"owner": "city", "geometry": shapely.box(cx + 1700, cy - 700, cx + 2500, cy - 100)},
            ],
            crs=METRIC_CRS,
        ),
        src,
    )
    store.write(
        "city_boundary",
        gpd.GeoDataFrame({"geometry": [P(cx, cy).buffer(half_size_m + 400)]}, crs=METRIC_CRS),
        src,
    )
    return store
