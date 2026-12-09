"""HTTP helpers shared by all fetchers: retries, polite headers, caching, provenance manifest."""

from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .. import __version__

USER_AGENT = f"openskyfi/{__version__} (+https://github.com/HarisFateh/OpenSkyFI)"


def session() -> requests.Session:
    s = requests.Session()
    retry = Retry(
        total=5,
        backoff_factor=1.5,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET", "POST"),
    )
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.mount("http://", HTTPAdapter(max_retries=retry))
    s.headers.update(
        {
            "User-Agent": USER_AGENT,
            # Digitraffic asks clients to identify themselves
            "Digitraffic-User": os.environ.get("DIGITRAFFIC_USER", "openskyfi"),
        }
    )
    return s


def raw_dir(data_dir: str | Path, city: str, source_id: str) -> Path:
    p = Path(data_dir) / city / "raw" / source_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def record(out_dir: Path, source_id: str, files: list[Path], request: dict) -> None:
    """Append a provenance entry (what, when, from where, checksum) to ``manifest.jsonl``."""
    entry = {
        "source_id": source_id,
        "retrieved_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "request": request,
        "files": [
            {"name": f.name, "bytes": f.stat().st_size, "sha256": sha256(f)} for f in files if f.exists()
        ],
        "client": USER_AGENT,
    }
    with open(out_dir / "manifest.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


def download(
    url: str,
    dest: Path,
    params: dict | None = None,
    headers: dict | None = None,
    overwrite: bool = False,
    sess: requests.Session | None = None,
) -> Path:
    if dest.exists() and not overwrite:
        return dest
    sess = sess or session()
    with sess.get(url, params=params, headers=headers, stream=True, timeout=300) as r:
        r.raise_for_status()
        tmp = dest.with_suffix(dest.suffix + ".part")
        with open(tmp, "wb") as fh:
            for chunk in r.iter_content(1 << 20):
                fh.write(chunk)
        tmp.replace(dest)
    return dest


def paged_geojson(
    url: str,
    params: dict,
    sess: requests.Session,
    page_size: int = 1000,
    mode: str = "ogcapi",
    max_pages: int = 10000,
    sleep_s: float = 0.2,
) -> Iterator[dict]:
    """Yield GeoJSON features from an OGC API Features (``next`` links) or WFS 2.0 (startIndex) service."""
    if mode == "ogcapi":
        next_url, next_params = url, {**params, "limit": page_size}
        for _ in range(max_pages):
            r = sess.get(next_url, params=next_params, timeout=300)
            r.raise_for_status()
            js = r.json()
            yield from js.get("features", [])
            nxt = [ln["href"] for ln in js.get("links", []) if ln.get("rel") == "next"]
            if not nxt or not js.get("features"):
                return
            next_url, next_params = nxt[0], None
            time.sleep(sleep_s)
    elif mode == "wfs":
        start = 0
        for _ in range(max_pages):
            p = {
                "service": "WFS",
                "version": "2.0.0",
                "request": "GetFeature",
                "outputFormat": "application/json",
                "count": page_size,
                "startIndex": start,
                **params,
            }
            r = sess.get(url, params=p, timeout=300)
            r.raise_for_status()
            feats = r.json().get("features", [])
            yield from feats
            if len(feats) < page_size:
                return
            start += page_size
            time.sleep(sleep_s)
    else:
        raise ValueError(mode)


def save_features(features: list[dict], dest: Path, crs: str | None = None) -> Path:
    fc = {"type": "FeatureCollection", "features": features}
    if crs:
        fc["crs"] = {"type": "name", "properties": {"name": crs}}
    dest.write_text(json.dumps(fc), encoding="utf-8")
    return dest
