"""FMI open data: hourly observations -> station climatology (weather standard layer)."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from ..config import load_config
from ..features.weather import compute_station_climatology
from .base import raw_dir, record, session

WFS = "https://opendata.fmi.fi/wfs"
NS = {
    "wfs": "http://www.opengis.net/wfs/2.0",
    "BsWfs": "http://xml.fmi.fi/schema/wfs/2.0",
    "gml": "http://www.opengis.net/gml/3.2",
}
# hourly parameters (FMI names) -> our names
PARAMS = {
    "WS_PT1H_AVG": "ws",
    "WG_PT1H_MAX": "wg",
    "WD_PT1H_AVG": "wd",
    "TA_PT1H_AVG": "t",
    "RH_PT1H_AVG": "rh",
}


def parse_simple(xml_text: str) -> pd.DataFrame:
    root = ET.fromstring(xml_text)
    rows = []
    for el in root.iter("{http://xml.fmi.fi/schema/wfs/2.0}BsWfsElement"):
        pos = el.find(".//gml:pos", NS)
        t = el.find("BsWfs:Time", NS)
        name = el.find("BsWfs:ParameterName", NS)
        val = el.find("BsWfs:ParameterValue", NS)
        if None in (pos, t, name, val):
            continue
        lat, lon = map(float, pos.text.split()[:2])
        try:
            v = float(val.text)
        except (TypeError, ValueError):
            v = float("nan")
        rows.append({"lat": lat, "lon": lon, "time": t.text, "param": name.text, "value": v})
    return pd.DataFrame(rows)


def fetch_fmi_climatology(
    data_dir,
    city,
    city_cfg,
    years: int = 3,
    chunk_days: int = 7,
    stored_query: str = "fmi::observations::weather::hourly::simple",
    **_,
) -> list[Path]:
    """Download ``years`` of hourly observations for stations inside the city bbox and summarise them.

    FMI limits the time span per request, hence the weekly chunks. Expect a long run for 3 years; run it
    as a CSC batch job (hpc/csc/roihu_fetch.sbatch) and keep the raw XML in Allas.
    """
    out = raw_dir(data_dir, city, "fmi_open_data")
    lon0, lat0, lon1, lat1 = city_cfg["bbox"]
    end = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    start = end - timedelta(days=365 * years)
    s = session()
    frames = []
    t = start
    while t < end:
        t2 = min(t + timedelta(days=chunk_days), end)
        params = {
            "service": "WFS",
            "version": "2.0.0",
            "request": "getFeature",
            "storedquery_id": stored_query,
            "bbox": f"{lon0},{lat0},{lon1},{lat1}",
            "parameters": ",".join(PARAMS),
            "starttime": t.isoformat().replace("+00:00", "Z"),
            "endtime": t2.isoformat().replace("+00:00", "Z"),
        }
        r = s.get(WFS, params=params, timeout=300)
        r.raise_for_status()
        frames.append(parse_simple(r.text))
        t = t2
    obs = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    obs_path = out / "hourly_obs.parquet"
    obs.to_parquet(obs_path, index=False)
    limits = load_config().scenario["weather_limits"]
    rows = []
    if len(obs):
        obs["station"] = obs["lat"].round(4).astype(str) + "_" + obs["lon"].round(4).astype(str)
        wide = obs.pivot_table(
            index=["station", "lat", "lon", "time"], columns="param", values="value"
        ).reset_index()
        wide = wide.rename(columns=PARAMS)
        for (st, lat, lon), g in wide.groupby(["station", "lat", "lon"]):
            clim = compute_station_climatology(g, limits)
            rows.append(
                {
                    "station_id": st,
                    "lat": lat,
                    "lon": lon,
                    "n_hours": len(g),
                    **clim,
                    "wind_rose": json.dumps(clim.get("wind_rose")),
                }
            )
    clim_path = out / "station_climatology.csv"
    pd.DataFrame(rows).to_csv(clim_path, index=False)
    record(
        out,
        "fmi_open_data",
        [obs_path, clim_path],
        {"url": WFS, "stored_query": stored_query, "years": years, "bbox": city_cfg["bbox"]},
    )
    return [obs_path, clim_path]
