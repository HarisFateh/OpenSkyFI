"""Self-contained HTML report (Leaflet map + ranking table) for one model run."""

from __future__ import annotations

import html
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

CLASS_COLOURS = {"A": "#1a9850", "B": "#91cf60", "C": "#fee08b", "D": "#fc8d59", "X": "#9e9e9e"}

TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css">
<script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js"></script>
<style>
 body{{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:0;color:#1d2433}}
 header{{padding:16px 24px;border-bottom:1px solid #e3e6ea}} h1{{font-size:20px;margin:0 0 4px}}
 .sub{{color:#5b6472;font-size:13px}} .wrap{{display:grid;grid-template-columns:3fr 2fr;gap:0;height:calc(100vh - 80px)}}
 #map{{height:100%}} .side{{overflow:auto;padding:12px 16px;font-size:13px}}
 table{{border-collapse:collapse;width:100%}} th,td{{padding:4px 6px;border-bottom:1px solid #eef0f2;text-align:right}}
 th:first-child,td:first-child{{text-align:left}} .k{{display:flex;gap:12px;flex-wrap:wrap;margin:8px 0 12px}}
 .kpi{{background:#f5f7f9;border-radius:8px;padding:8px 10px}} .kpi b{{display:block;font-size:18px}}
 .dot{{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:4px}}
 .note{{color:#6b7280;font-size:12px;margin-top:12px}}
</style></head><body>
<header><h1>{title}</h1><div class="sub">{subtitle}</div></header>
<div class="wrap"><div id="map"></div><div class="side">
<div class="k">{kpis}</div>
<div>{legend}</div>
<h3>Top sites</h3>{table}
<p class="note">Screening-level results from open data. Feasibility classes A-D apply to sites that pass the
hard gates; X = excluded. Scores 0-100 with Monte Carlo P10-P90 band. Not an aeronautical, structural or
environmental approval. Data: {attribution}</p>
</div></div>
<script>
const sites = {sites};
const fps = {fps};
const map = L.map('map');
L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png',
  {{maxZoom: 19, attribution: '&copy; OpenStreetMap contributors'}}).addTo(map);
const colours = {colours};
const fpLayer = L.geoJSON(fps, {{style: f => ({{color: f.properties.level_db >= 55 ? '#d7301f' : '#fc8d59',
  weight: 1, fillOpacity: 0.12}})}}).addTo(map);
const siteLayer = L.geoJSON(sites, {{
  pointToLayer: (f, ll) => L.circleMarker(ll, {{radius: f.properties.in_network ? 9 : 5,
     color: f.properties.in_network ? '#111' : '#444', weight: f.properties.in_network ? 2.5 : 0.5,
     fillColor: colours[f.properties.feasibility_class] || '#999', fillOpacity: 0.9}}),
  onEachFeature: (f, l) => {{ const p = f.properties; l.bindPopup(
     `<b>${{p.site_id}}</b> (${{p.site_type}})<br>Class <b>${{p.feasibility_class}}</b> · ${{p.gate_status}}` +
     `<br>Score ${{p.score_total.toFixed(1)}} ${{p.score_p10 != null ? `(P10 ${{p.score_p10.toFixed(1)}} – P90 ${{p.score_p90.toFixed(1)}})` : ''}}` +
     `<br>Pads ${{p.pad_capacity}} · elev ${{p.pad_elev_m.toFixed(0)}} m · corridors ${{p.corridors}}` +
     `<br>Lden≥45: ${{Math.round(p.pop_lden45||0)}} people · HA ${{Math.round(p.highly_annoyed||0)}}` +
     `<br>Time saving ${{(p.time_saving_min||0).toFixed(1)}} min · trips/day ${{(p.daily_trips||0).toFixed(1)}}` +
     `<br>Readiness VRL ${{p.readiness_level}} · ${{p.implementation_horizon}}` +
     `<br><small>${{p.gate_flags === '[]' ? 'no gate flags' : p.gate_flags}}</small>`); }}
}}).addTo(map);
map.fitBounds(siteLayer.getBounds(), {{padding: [20, 20]}});
</script></body></html>"""


def _band(r) -> str:
    """P10-P90 band if the Monte Carlo ran, otherwise the missing-data score interval."""
    lo, hi = getattr(r, "score_p10", None), getattr(r, "score_p90", None)
    if lo is None or hi is None or pd.isna(lo) or pd.isna(hi):
        lo, hi = getattr(r, "score_lower_bound", None), getattr(r, "score_upper_bound", None)
    if lo is None or hi is None or pd.isna(lo) or pd.isna(hi):
        return "–"
    return f"{lo:.0f}–{hi:.0f}"


def build_report(
    run_dir: str | Path, out_html: str | Path | None = None, top_n: int = 25, max_points: int = 4000
) -> Path:
    rd = Path(run_dir)
    man = json.loads((rd / "run_manifest.json").read_text(encoding="utf-8"))
    sites = gpd.read_parquet(rd / "sites.parquet")
    fps = (
        gpd.read_parquet(rd / "noise_footprints.parquet")
        if (rd / "noise_footprints.parquet").exists()
        else None
    )
    pts = gpd.GeoDataFrame(
        sites.drop(columns="geometry"),
        geometry=gpd.points_from_xy(sites["pad_x"], sites["pad_y"]),
        crs=sites.crs,
    )
    pts = pts.sort_values("score_total", ascending=False)
    # draw excluded first and the best sites last, so that good sites stay on top of the map
    show = pd.concat(
        [
            pts[pts["gate_status"] == "EXCLUDED"].head(max(0, max_points // 4)),
            pts[pts["gate_status"] != "EXCLUDED"].head(max_points).iloc[::-1],
        ]
    )
    keep = [
        "site_id",
        "site_type",
        "feasibility_class",
        "gate_status",
        "score_total",
        "score_p10",
        "score_p90",
        "pad_capacity",
        "pad_elev_m",
        "corridors",
        "pop_lden45",
        "highly_annoyed",
        "time_saving_min",
        "daily_trips",
        "readiness_level",
        "implementation_horizon",
        "gate_flags",
        "in_network",
    ]
    show = show[[c for c in keep if c in show.columns] + ["geometry"]].to_crs("EPSG:4326")
    for c in ("score_p10", "score_p90"):
        if c not in show:
            show[c] = np.nan
    show = show.fillna({"pop_lden45": 0, "highly_annoyed": 0})
    top = pts[pts["gate_status"] != "EXCLUDED"].head(top_n)
    rows = "".join(
        f"<tr><td><span class='dot' style='background:{CLASS_COLOURS.get(r.feasibility_class, '#999')}'></span>"
        f"{html.escape(str(r.site_id))}{' ★' if r.in_network else ''}</td><td>{r.score_total:.1f}</td>"
        f"<td>{_band(r)}</td><td>{r.gate_status[:4]}</td><td>{int(r.pad_capacity)}</td>"
        f"<td>{(r.pop_lden45 or 0):.0f}</td><td>{(r.time_saving_min or 0):.0f}</td></tr>"
        for r in top.itertuples()
    )
    table = (
        "<table><tr><th>Site</th><th>Score</th><th>Range</th><th>Gate</th><th>Pads fit</th>"
        "<th>Lden≥45</th><th>Δt min</th></tr>" + rows + "</table>"
    )
    sc = man.get("status_counts", {})
    cc = man.get("class_counts", {})
    kpis = "".join(
        f"<div class='kpi'>{k}<b>{v}</b></div>"
        for k, v in [
            ("Candidates", man["n_candidates"]),
            ("Feasible", sc.get("FEASIBLE", 0)),
            ("Conditional", sc.get("CONDITIONAL", 0)),
            ("Excluded", sc.get("EXCLUDED", 0)),
            ("Class A/B", cc.get("A", 0) + cc.get("B", 0)),
            ("Network", len(man["network"]["selected"])),
        ]
    )
    legend = " ".join(
        f"<span class='dot' style='background:{c}'></span>{k}" for k, c in CLASS_COLOURS.items()
    )
    legend += " &nbsp; ★/bold ring = selected network"
    from .catalog import Catalog

    attribution = html.escape(
        "; ".join(Catalog().get(s).attribution for s in man["sources"] if s in Catalog())
    )
    out = Path(out_html or rd / "report.html")
    out.write_text(
        TEMPLATE.format(
            title=f"OpenSkyFI Vertiport Atlas — {man['city'].title()} · {man['profile'].replace('_', ' ')}",
            subtitle=f"aircraft class {man['aircraft']} · run {man['created_utc']} · config {man['config_fingerprint']}",
            kpis=kpis,
            legend=legend,
            table=table,
            attribution=attribution,
            sites=show.to_json(),
            fps=(
                fps.to_crs("EPSG:4326").to_json()
                if fps is not None and len(fps)
                else '{"type":"FeatureCollection","features":[]}'
            ),
            colours=json.dumps(CLASS_COLOURS),
        ),
        encoding="utf-8",
    )
    return out
