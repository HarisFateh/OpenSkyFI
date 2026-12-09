"""End-to-end feasibility run for one city and one use-case profile."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from dataclasses import dataclass, field
from pathlib import Path

import geopandas as gpd
import numpy as np

from . import __version__
from .catalog import write_lineage
from .config import METRIC_CRS, Config, load_config
from .features import candidates as cand
from .features import context, demand, impacts, noise, ofv, weather
from .features.grid import summarise_h3
from .layers import LayerStore, layer_sources
from .model import constraints, feasibility, mcda, network


@dataclass
class RunResult:
    city: str
    profile: str
    sites: gpd.GeoDataFrame
    h3: gpd.GeoDataFrame
    footprints: gpd.GeoDataFrame
    network: dict
    manifest: dict
    sources: set[str] = field(default_factory=set)


def _log(msg: str, t0: float) -> None:
    print(f"[{time.time() - t0:7.1f}s] {msg}", flush=True)


def run_city(
    city: str,
    data_dir: str | Path,
    profile: str = "passenger_air_taxi",
    cfg: Config | None = None,
    out_dir: str | Path | None = None,
    monte_carlo: bool = True,
    network_k: int = 6,
    n_footprints: int = 15,
    max_sites: int | None = None,
    ground_time_fn=None,
) -> RunResult:
    t0 = time.time()
    cfg = cfg or load_config()
    scen = cfg.scenario
    prof = cfg.profile(profile)
    ac = cfg.aircraft_class(prof["aircraft"])
    geom_cfg = cfg.aircraft["geometry"]
    ofv_cfg = cfg.aircraft["ofv"]
    unmanned = ac.get("seats_pax", 1) == 0

    store = LayerStore(data_dir, city)
    L = store.load_all()
    if L.get("buildings") is None and L.get("ground_sites") is None:
        raise FileNotFoundError(f"No buildings/ground_sites layer under {store.root}")
    if L.get("destinations") is None:
        L["destinations"] = (
            context.destinations_from_city(cfg.city(city), METRIC_CRS)
            if city in cfg.cities.get("cities", {})
            else None
        )
    _log(f"loaded layers: {[k for k, v in L.items() if v is not None]}", t0)

    # 1. candidates and geometric fit
    geom_cfg = {**geom_cfg, "max_design_pads": ac.get("max_design_pads", 4)}
    sites = cand.build_candidates(L.get("buildings"), L.get("ground_sites"), ac["d_value_m"], geom_cfg)
    if L.get("city_boundary") is not None:
        inside = sites.set_geometry("pad_point").within(L["city_boundary"].union_all())
        sites = sites[inside.to_numpy()].copy()
    if max_sites:
        sites = sites.sort_values("inscribed_d_m", ascending=False).head(max_sites).copy()
    sites = sites.reset_index(drop=True)
    dims = cand.required_dimensions(ac["d_value_m"], geom_cfg)
    _log(f"{len(sites)} candidates, {int(sites['fits'].sum())} fit the {prof['aircraft']} pad", t0)

    # 2. obstacle environment
    obs = ofv.obstacle_points(L.get("buildings"), L.get("obstacles"))
    sites = ofv.screen_fitting_sites(
        sites, obs, dims["pad_diameter_m"], ofv_cfg, ac.get("vertical_segment_m", 30)
    )
    _log(
        f"OFV screening done: {int(sites['ofv_pass'].sum())} with two clear paths "
        f"({ofv_cfg.get('mode', 'vertical')} mode), {int(sites['ofv_pass_standard'].sum())} in standard mode",
        t0,
    )

    # 3. context, weather, demand
    sites = context.add_context(sites, L, scen, unmanned=unmanned)
    sites = weather.add_weather(sites, L.get("weather"), scen["weather_limits"])
    sites = demand.add_demand(
        sites,
        L.get("population"),
        L.get("destinations"),
        L.get("traffic"),
        ac,
        scen,
        ground_time_fn=ground_time_fn,
    )
    _log("context, weather and demand indicators done", t0)

    # 4. corridors + noise for sites that are geometrically possible
    roses = {}
    if L.get("weather") is not None and "wind_rose" in L["weather"]:
        roses = dict(zip(L["weather"]["station_id"].astype(str), L["weather"]["wind_rose"]))
    sites["corridors"] = [
        impacts.pick_corridors(cb, roses.get(str(st)) if st is not None else None)
        for cb, st in zip(sites["ofv_clear_bearings"], sites.get("weather_station", [None] * len(sites)))
    ]
    tol = scen["weather_limits"].get("crosswind_tolerance_deg", 30)
    sites["wind_alignment"] = [
        weather.wind_alignment(",".join(str(int(b)) for b in c), roses.get(str(st)), tol) if c else np.nan
        for c, st in zip(sites["corridors"], sites.get("weather_station", [None] * len(sites)))
    ]
    ops = scen["operations"]
    noise_cols = [
        "pop_lden45",
        "pop_lden55",
        "highly_annoyed",
        "pop_n60_ge10",
        "ambient_lden_db",
        "area_lden45_km2",
    ]
    for c in noise_cols:
        sites[c] = np.nan
    possible = sites["fits"] & ~sites["ofv_inner_blocked"] & (sites["ofv_clear_fraction"].fillna(0) > 0)
    for i in np.flatnonzero(possible.to_numpy()):
        r = sites.iloc[i]
        mv = ops["ops_per_day_per_pad"] * max(int(r["design_pads"]), 1)
        res = noise.site_noise(
            r["pad_point"].x,
            r["pad_point"].y,
            float(r["pad_elev_m"]),
            r["corridors"],
            mv,
            ac,
            ops,
            L.get("population"),
            L.get("ambient_noise"),
        )
        for c in noise_cols:
            sites.iat[i, sites.columns.get_loc(c)] = res[c]
    _log(f"noise computed for {int(possible.sum())} sites", t0)

    # 5. societal impacts, cost
    sites = impacts.add_impacts(sites, L.get("population"), scen, capex_scale=ac.get("capex_scale", 1.0))

    # 6. gates, scores, robustness, feasibility
    gates = constraints.evaluate_gates(sites, scen, unmanned=unmanned)
    sites = sites.join(gates)
    scorer = mcda.Scorer(cfg.criteria, profile)
    sites = sites.join(scorer.score(sites))
    if monte_carlo:
        mc = cfg.criteria.get("monte_carlo", {})
        rob = mcda.monte_carlo(
            sites,
            scorer,
            (sites["gate_status"] != "EXCLUDED").to_numpy(),
            n_draws=mc.get("n_draws", 500),
            concentration=mc.get("weight_concentration", 60),
            top_k=mc.get("top_k", 10),
            seed=mc.get("seed", 42),
        )
        sites = sites.join(rob)
    sites = feasibility.add_feasibility(sites, cfg.criteria, scen, ac)
    sites["rank"] = (
        sites["score_total"].where(sites["gate_status"] != "EXCLUDED").rank(ascending=False, method="min")
    )
    _log("scoring and feasibility done", t0)

    # 7. network and noise footprints for the best sites
    net = network.optimise_network(sites, network_k, ac, scen)
    sites["in_network"] = sites["site_id"].isin(net["selected"])
    fp_rows = []
    top = sites[sites["gate_status"] != "EXCLUDED"].nsmallest(n_footprints, "rank")
    for _, r in top.iterrows():
        mv = ops["ops_per_day_per_pad"] * max(int(r["design_pads"]), 1)
        res = noise.site_noise(
            r["pad_point"].x,
            r["pad_point"].y,
            float(r["pad_elev_m"]),
            r["corridors"],
            mv,
            ac,
            ops,
            L.get("population"),
            L.get("ambient_noise"),
            return_grid=True,
        )
        for lvl in (45, 55):
            poly = noise.footprint_polygon(res["grid"], lvl, ops["noise_receiver_spacing_m"])
            if poly is not None:
                fp_rows.append({"site_id": r["site_id"], "metric": "Lden", "level_db": lvl, "geometry": poly})
    footprints = (
        gpd.GeoDataFrame(fp_rows, geometry="geometry", crs=METRIC_CRS)
        if fp_rows
        else gpd.GeoDataFrame({"site_id": [], "metric": [], "level_db": []}, geometry=[], crs=METRIC_CRS)
    )
    h3g = summarise_h3(sites)

    used = layer_sources(*[v for v in L.values() if v is not None]) | {"openskyfi_model"}
    manifest = {
        "city": city,
        "profile": profile,
        "aircraft": prof["aircraft"],
        "openskyfi_version": __version__,
        "config_fingerprint": cfg.fingerprint(),
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_candidates": int(len(sites)),
        "status_counts": sites["gate_status"].value_counts().to_dict(),
        "class_counts": sites["feasibility_class"].value_counts().to_dict(),
        "network": net,
        "sources": sorted(used),
        "runtime_s": round(time.time() - t0, 1),
    }
    result = RunResult(city, profile, sites, h3g, footprints, net, manifest, used)
    if out_dir:
        write_run(result, out_dir)
    _log("done", t0)
    return result


SITE_EXPORT_DROP = ["pad_point"]


def sites_for_export(sites: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    s = sites.copy()
    s["pad_x"] = s["pad_point"].apply(lambda p: p.x)
    s["pad_y"] = s["pad_point"].apply(lambda p: p.y)
    s["corridors"] = s["corridors"].apply(lambda c: ",".join(str(int(b)) for b in c) if c else "")
    s = s.drop(columns=[c for c in SITE_EXPORT_DROP if c in s.columns])
    return gpd.GeoDataFrame(s, geometry="geometry", crs=sites.crs)


def write_run(res: RunResult, out_dir: str | Path) -> Path:
    out = Path(out_dir) / res.city / res.profile
    out.mkdir(parents=True, exist_ok=True)
    sites = sites_for_export(res.sites)
    sites.to_parquet(out / "sites.parquet", index=False)
    write_lineage(out / "sites.parquet", res.sources)
    res.h3.to_parquet(out / "h3_summary.parquet", index=False)
    write_lineage(out / "h3_summary.parquet", res.sources)
    res.footprints.to_parquet(out / "noise_footprints.parquet", index=False)
    write_lineage(out / "noise_footprints.parquet", res.sources)
    cols = [c for c in sites.columns if c != "geometry"]
    sites[cols].to_csv(out / "sites.csv", index=False)
    (out / "run_manifest.json").write_text(json.dumps(res.manifest, indent=2, default=str), encoding="utf-8")
    return out
