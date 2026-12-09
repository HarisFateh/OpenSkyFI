"""Fetchers for the Finnish open-data sources in ``configs/sources.yaml``.

Every fetcher writes raw files to ``<data>/<city>/raw/<source_id>/`` and records a provenance line in
``manifest.jsonl``. Layer/collection names that change between data releases are parameters with
defaults; check them once with ``openskyfi inspect`` and override with ``--param key=value``.

The fetchers are thin on purpose: turning raw files into standard layers is done by
:mod:`openskyfi.ingest.normalise` with the declarative ``layer_mappings.yaml``.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from .base import download, paged_geojson, raw_dir, record, save_features, session

FETCHERS: dict[str, Callable] = {}


def fetcher(source_id: str):
    def deco(fn):
        FETCHERS[source_id] = fn
        return fn

    return deco


def _bbox(city_cfg: dict) -> list[float]:
    return list(city_cfg["bbox"])


def _wfs_bbox(bbox: list[float]) -> str:
    lon0, lat0, lon1, lat1 = bbox
    return f"{lat0},{lon0},{lat1},{lon1},urn:ogc:def:crs:EPSG::4326"


def _wfs_layer(
    source_id: str,
    url: str,
    typename: str,
    data_dir,
    city,
    city_cfg,
    out_name: str,
    extra: dict | None = None,
    page_size: int = 2000,
) -> Path:
    out = raw_dir(data_dir, city, source_id)
    params = {
        "typeNames": typename,
        "bbox": _wfs_bbox(_bbox(city_cfg)),
        "srsName": "EPSG:3067",
        **(extra or {}),
    }
    feats = list(paged_geojson(url, params, session(), page_size=page_size, mode="wfs"))
    dest = save_features(feats, out / out_name, crs="urn:ogc:def:crs:EPSG::3067")
    record(out, source_id, [dest], {"url": url, **params})
    return dest


# ------------------------------------------------------------------------------- MML
@fetcher("mml_topo_ogc")
def fetch_mml_topo(data_dir, city, city_cfg, collections: str = "rakennus", **_) -> list[Path]:
    """MML Topographic Database via OGC API Features. Needs MML_API_KEY.

    ``collections``: comma-separated collection ids, e.g. ``rakennus`` (buildings), ``pysakointialue``...
    List them at <url>/collections?api-key=...
    """
    key = os.environ.get("MML_API_KEY")
    if not key:
        raise RuntimeError("Set MML_API_KEY (free key from the MML 'My Account' service)")
    base = "https://avoin-paikkatieto.maanmittauslaitos.fi/maastotiedot/features/v1"
    out = raw_dir(data_dir, city, "mml_topo_ogc")
    lon0, lat0, lon1, lat1 = _bbox(city_cfg)
    paths = []
    for coll in [c.strip() for c in collections.split(",") if c.strip()]:
        url = f"{base}/collections/{coll}/items"
        params = {
            "api-key": key,
            "bbox": f"{lon0},{lat0},{lon1},{lat1}",
            "crs": "http://www.opengis.net/def/crs/EPSG/0/3067",
        }
        feats = list(paged_geojson(url, params, session(), page_size=5000, mode="ogcapi"))
        dest = save_features(feats, out / f"{coll}.geojson", crs="urn:ogc:def:crs:EPSG::3067")
        record(
            out, "mml_topo_ogc", [dest], {"url": url, **{k: v for k, v in params.items() if k != "api-key"}}
        )
        paths.append(dest)
    return paths


# ------------------------------------------------------------------------------- Statistics Finland
@fetcher("statfi_pop_1km")
def fetch_pop_1km(data_dir, city, city_cfg, typename: str = "vaestoruutu:vaki2024_1km", **_):
    return [
        _wfs_layer(
            "statfi_pop_1km",
            "https://geo.stat.fi/geoserver/vaestoruutu/wfs",
            typename,
            data_dir,
            city,
            city_cfg,
            "population_1km.geojson",
        )
    ]


@fetcher("statfi_paavo")
def fetch_paavo(data_dir, city, city_cfg, typename: str = "postialue:pno_tilasto_2025", **_):
    return [
        _wfs_layer(
            "statfi_paavo",
            "https://geo.stat.fi/geoserver/postialue/wfs",
            typename,
            data_dir,
            city,
            city_cfg,
            "paavo.geojson",
        )
    ]


@fetcher("statfi_municipalities")
def fetch_municipality(data_dir, city, city_cfg, typename: str = "tilastointialueet:kunta1000k_2025", **_):
    # GeoServer does not combine bbox and CQL_FILTER; the municipality code is filtered in normalisation.
    return [
        _wfs_layer(
            "statfi_municipalities",
            "https://geo.stat.fi/geoserver/tilastointialueet/wfs",
            typename,
            data_dir,
            city,
            city_cfg,
            "municipality.geojson",
        )
    ]


# ------------------------------------------------------------------------------- Syke, heritage
@fetcher("syke_protected_areas")
def fetch_protected(data_dir, city, city_cfg, typename: str = "inspire_ps:PS.ProtectedSitesNatura2000", **_):
    return [
        _wfs_layer(
            "syke_protected_areas",
            "https://paikkatiedot.ymparisto.fi/geoserver/inspire_ps/wfs",
            typename,
            data_dir,
            city,
            city_cfg,
            "protected.geojson",
        )
    ]


@fetcher("museovirasto_protected")
def fetch_heritage(data_dir, city, city_cfg, typename: str = "rajapinta_suojellut:rky_alue", **_):
    return [
        _wfs_layer(
            "museovirasto_protected",
            "https://geoserver.museovirasto.fi/geoserver/rajapinta_suojellut/wfs",
            typename,
            data_dir,
            city,
            city_cfg,
            "heritage_rky.geojson",
        )
    ]


@fetcher("syke_noise_2022")
def fetch_syke_noise(data_dir, city, city_cfg, url: str | None = None, **_):
    """The national END noise package is a zip on Syke's download page; pass its URL with --param url=..."""
    if not url:
        raise RuntimeError(
            "Pass the zip URL from https://www.syke.fi/en/environmental-data/"
            "downloadable-spatial-datasets (Environmental noise maps 2022) as --param url=..."
        )
    out = raw_dir(data_dir, city, "syke_noise_2022")
    dest = download(url, out / "noise_2022.zip")
    record(out, "syke_noise_2022", [dest], {"url": url})
    return [dest]


# ------------------------------------------------------------------------------- Helsinki
@fetcher("hel_noise")
def fetch_hel_noise(
    data_dir, city, city_cfg, typename: str = "avoindata:Meluselvitys_2022_Helsinki_tieliikenne_Lden", **_
):
    return [
        _wfs_layer(
            "hel_noise",
            "https://kartta.hel.fi/ws/geoserver/avoindata/wfs",
            typename,
            data_dir,
            city,
            city_cfg,
            "noise_road_lden.geojson",
        )
    ]


@fetcher("hel_3d_citygml")
def fetch_hel_3d(data_dir, city, city_cfg, typename: str = "bldg:Building", **_):
    """Helsinki 3D CityGML WFS (2.0.0). Returns CityGML; convert with ogr2ogr or citygml-tools, or use the
    pre-tiled CityGML download. Heights (measuredHeight) map to ``height_m`` in layer_mappings.yaml."""
    out = raw_dir(data_dir, city, "hel_3d_citygml")
    lon0, lat0, lon1, lat1 = _bbox(city_cfg)
    url = "https://kartta.hel.fi/3d/citydb-wfs/wfs"
    params = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": typename,
        "bbox": f"{lat0},{lon0},{lat1},{lon1},urn:ogc:def:crs:EPSG::4326",
    }
    dest = download(url, out / "buildings_citygml.gml", params=params)
    record(out, "hel_3d_citygml", [dest], {"url": url, **params})
    return [dest]


# ------------------------------------------------------------------------------- traffic, energy
@fetcher("digitraffic_tms")
def fetch_tms(data_dir, city, city_cfg, **_):
    """TMS station metadata + one real-time snapshot. Schedule repeated runs at peak hours (e.g. a CSC
    cron or a scheduled task) to build the congestion history used for ``congestion_index``."""
    out = raw_dir(data_dir, city, "digitraffic_tms")
    s = session()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M")
    st = download("https://tie.digitraffic.fi/api/tms/v1/stations", out / "stations.geojson", sess=s)
    data = download(
        "https://tie.digitraffic.fi/api/tms/v1/stations/data",
        out / f"data_{stamp}.json",
        sess=s,
        overwrite=True,
    )
    record(out, "digitraffic_tms", [st, data], {"url": "https://tie.digitraffic.fi/api/tms/v1"})
    return [st, data]


@fetcher("fingrid_open_data")
def fetch_fingrid(data_dir, city, city_cfg, dataset_id: int = 266, days: int = 365, **_):
    key = os.environ.get("FINGRID_API_KEY")
    if not key:
        raise RuntimeError("Set FINGRID_API_KEY (free registration at data.fingrid.fi)")
    out = raw_dir(data_dir, city, "fingrid_open_data")
    end = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    start = end - timedelta(days=int(days))
    url = f"https://data.fingrid.fi/api/datasets/{dataset_id}/data"
    params = {
        "startTime": start.isoformat().replace("+00:00", "Z"),
        "endTime": end.isoformat().replace("+00:00", "Z"),
        "format": "json",
        "pageSize": 20000,
        "oneRowPerTimePeriod": "false",
    }
    s = session()
    rows, page = [], 1
    while True:
        r = s.get(url, params={**params, "page": page}, headers={"x-api-key": key}, timeout=120)
        r.raise_for_status()
        js = r.json()
        rows.extend(js.get("data", []))
        pg = js.get("pagination", {})
        if not pg or page >= pg.get("lastPage", 1):
            break
        page += 1
    import json as _json

    dest = out / f"dataset_{dataset_id}.json"
    dest.write_text(_json.dumps(rows), encoding="utf-8")
    record(out, "fingrid_open_data", [dest], {"url": url, **params})
    return [dest]


@fetcher("hsl_gtfs")
def fetch_hsl_gtfs(
    data_dir, city, city_cfg, url: str = "https://infopalvelut.storage.hsldev.com/gtfs/hsl.zip", **_
):
    out = raw_dir(data_dir, city, "hsl_gtfs")
    dest = download(url, out / "gtfs.zip")
    record(out, "hsl_gtfs", [dest], {"url": url})
    return [dest]


@fetcher("finap_gtfs")
def fetch_finap_gtfs(data_dir, city, city_cfg, url: str | None = None, **_):
    if not url:
        raise RuntimeError("Find the city's GTFS feed URL on https://finap.fi and pass --param url=...")
    out = raw_dir(data_dir, city, "finap_gtfs")
    dest = download(url, out / "gtfs.zip")
    record(out, "finap_gtfs", [dest], {"url": url})
    return [dest]


@fetcher("ais_obstacles")
def fetch_obstacles(data_dir, city, city_cfg, url: str | None = None, **_):
    """Download the current Area 1 / aerodrome obstacle CSV listed on https://www.ais.fi/obstacles-suomi-finland
    (file names carry the effective date, so the URL is passed explicitly)."""
    if not url:
        raise RuntimeError(
            "Pass the current obstacle CSV URL from https://www.ais.fi/obstacles-suomi-finland"
        )
    out = raw_dir(data_dir, city, "ais_obstacles")
    dest = download(url, out / Path(url).name)
    record(out, "ais_obstacles", [dest], {"url": url})
    return [dest]


@fetcher("osm")
def fetch_osm(
    data_dir, city, city_cfg, url: str = "https://download.geofabrik.de/europe/finland-latest.osm.pbf", **_
):
    """Download the Finland extract once (shared by all cities) into <data>/_shared/raw/osm/."""
    out = raw_dir(data_dir, "_shared", "osm")
    dest = download(url, out / "finland-latest.osm.pbf")
    record(out, "osm", [dest], {"url": url})
    return [dest]


def run_fetch(source_id: str, data_dir, city: str, city_cfg: dict, **params) -> list[Path]:
    if source_id == "fmi_open_data":
        from .fmi import fetch_fmi_climatology

        return fetch_fmi_climatology(data_dir, city, city_cfg, **params)
    if source_id not in FETCHERS:
        raise KeyError(
            f"No automatic fetcher for '{source_id}'. Available: {sorted(FETCHERS) + ['fmi_open_data']}"
        )
    return FETCHERS[source_id](data_dir, city, city_cfg, **params)
