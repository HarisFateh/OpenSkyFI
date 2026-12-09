"""Licence-aware export of model runs: GeoParquet / GeoPackage / CSV packages, Hugging Face dataset
folders and a DuckDB analysis database."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import geopandas as gpd
import pandas as pd

from . import __version__
from .catalog import Catalog, read_lineage

PUBLIC_SITE_COLUMNS = [
    "site_id",
    "city",
    "profile",
    "site_type",
    "facility_type",
    "pad_elev_m",
    "area_m2",
    "inscribed_d_m",
    "required_d_m",
    "pad_capacity",
    "ofv_pass",
    "ofv_pass_standard",
    "ofv_clear_bearings",
    "corridors",
    "gate_status",
    "gate_flags",
    "feasibility_class",
    "readiness_level",
    "implementation_horizon",
    "score_total",
    "score_p10",
    "score_p50",
    "score_p90",
    "p_top10",
    "topsis",
    "data_completeness",
    "score_T",
    "score_R",
    "score_E",
    "score_D",
    "score_O",
    "score_S",
    "score_C",
    "feasibility_technical",
    "feasibility_regulatory",
    "feasibility_societal",
    "feasibility_operational",
    "feasibility_commercial",
    "pop_lden45",
    "pop_lden55",
    "highly_annoyed",
    "pop_n60_ge10",
    "ambient_lden_db",
    "catchment_pop_1km",
    "catchment_jobs_1km",
    "transit_access",
    "time_saving_min",
    "daily_trips",
    "co2_delta_g_paxkm",
    "weather_availability",
    "wind_alignment",
    "ground_risk_density",
    "density_band",
    "residential_overflight",
    "equity_ratio",
    "sensitive_receptors",
    "public_service_value",
    "capex_meur",
    "power_demand_mw",
    "customer_time_saved_h_day",
    "co2_delta_kg_day",
    "rank",
    "in_network",
    "pad_x",
    "pad_y",
]


def _run_dirs(root: Path) -> list[Path]:
    return sorted(p.parent for p in root.rglob("run_manifest.json"))


def export_package(
    run_root: str | Path,
    out_dir: str | Path,
    channel: str = "public",
    catalog: Catalog | None = None,
    formats: tuple[str, ...] = ("parquet", "gpkg", "csv"),
) -> Path:
    """Merge all runs under ``run_root`` into one distributable package after the licence check."""
    catalog = catalog or Catalog()
    run_root, out = Path(run_root), Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    sites, h3s, fps, sources, manifests, warnings = [], [], [], set(), [], []
    for rd in _run_dirs(run_root):
        man = json.loads((rd / "run_manifest.json").read_text(encoding="utf-8"))
        for name, bucket in (("sites", sites), ("h3_summary", h3s), ("noise_footprints", fps)):
            p = rd / f"{name}.parquet"
            if not p.exists():
                continue
            src = read_lineage(p)
            warnings += catalog.check_export(src, channel)
            sources |= src
            g = gpd.read_parquet(p)
            g["city"], g["profile"] = man["city"], man["profile"]
            bucket.append(g)
        manifests.append(man)
    if not sites:
        raise FileNotFoundError(f"No runs found under {run_root}")

    def cat(frames):
        g = pd.concat(frames, ignore_index=True)
        return gpd.GeoDataFrame(g, geometry="geometry", crs=frames[0].crs).to_crs("EPSG:4326")

    s = cat(sites)
    if channel != "internal":
        s = s[[c for c in PUBLIC_SITE_COLUMNS if c in s.columns] + ["geometry"]]
    layers = {"sites": s, "h3_summary": cat(h3s)}
    if fps:
        layers["noise_footprints"] = cat(fps)
    data = out / "data"
    data.mkdir(exist_ok=True)
    for name, g in layers.items():
        if "parquet" in formats:
            g.to_parquet(data / f"{name}.parquet", index=False)
        if "gpkg" in formats:
            g.to_file(out / "openskyfi_vertiport_atlas.gpkg", layer=name, driver="GPKG")
        if "csv" in formats and name == "sites":
            g.drop(columns="geometry").to_csv(data / "sites.csv", index=False)

    licence = catalog.effective_licence(sources)
    (out / "ATTRIBUTION.md").write_text(
        "# Attribution\n\nThis package was produced by the OpenSkyFI Vertiport Atlas "
        f"(openskyfi {__version__}) and contains information derived from:\n\n"
        + catalog.attribution_block(sources)
        + "\n",
        encoding="utf-8",
    )
    meta = {
        "channel": channel,
        "licence": licence,
        "sources": sorted(sources),
        "runs": manifests,
        "warnings": sorted(set(warnings)),
        "openskyfi_version": __version__,
    }
    (out / "package_manifest.json").write_text(json.dumps(meta, indent=2, default=str), encoding="utf-8")
    return out


def hf_dataset_folder(package_dir: str | Path, out_dir: str | Path, repo_id: str) -> Path:
    """Prepare a Hugging Face dataset repo folder (data/ + README dataset card) from an exported package."""
    pkg, out = Path(package_dir), Path(out_dir)
    meta = json.loads((pkg / "package_manifest.json").read_text(encoding="utf-8"))
    if meta["channel"] == "internal":
        raise PermissionError("Internal packages cannot be published; export with channel='public'.")
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(pkg / "data", out / "data")
    shutil.copy(pkg / "ATTRIBUTION.md", out / "ATTRIBUTION.md")
    tpl = Path(__file__).parent / "templates" / "hf_dataset_card.md"
    card = tpl.read_text(encoding="utf-8") if tpl.exists() else "---\n{yaml}\n---\n# {title}\n"
    hf_licence = {"CC-BY-4.0": "cc-by-4.0", "ODbL-1.0": "odbl"}.get(meta["licence"], "other")
    cities = sorted({r["city"] for r in meta["runs"]})
    profiles = sorted({r["profile"] for r in meta["runs"]})
    card = (
        card.replace("{{licence}}", hf_licence)
        .replace("{{repo_id}}", repo_id)
        .replace("{{cities}}", ", ".join(cities))
        .replace("{{profiles}}", ", ".join(profiles))
        .replace("{{version}}", meta["openskyfi_version"])
        .replace("{{attribution}}", (pkg / "ATTRIBUTION.md").read_text(encoding="utf-8"))
    )
    (out / "README.md").write_text(card, encoding="utf-8")
    return out


def build_duckdb(run_root: str | Path, db_path: str | Path) -> Path:
    """Load every run into a DuckDB file (geometry kept as WKB; the spatial extension is optional)."""
    import duckdb

    con = duckdb.connect(str(db_path))
    try:
        con.execute("INSTALL spatial; LOAD spatial;")
        spatial = True
    except Exception:
        spatial = False
    con.execute("DROP TABLE IF EXISTS sites; DROP TABLE IF EXISTS h3_summary; DROP TABLE IF EXISTS runs;")
    first = True
    for rd in _run_dirs(Path(run_root)):
        man = json.loads((rd / "run_manifest.json").read_text(encoding="utf-8"))
        for name in ("sites", "h3_summary"):
            p = (rd / f"{name}.parquet").as_posix()
            sel = (
                f"SELECT *, '{man['city']}' AS city_key, '{man['profile']}' AS profile_key "
                f"FROM read_parquet('{p}')"
            )
            if first or not _table_exists(con, name):
                con.execute(f"CREATE TABLE {name} AS {sel}")
            else:
                con.execute(f"INSERT INTO {name} BY NAME {sel}")
        con.execute("CREATE TABLE IF NOT EXISTS runs (city VARCHAR, profile VARCHAR, manifest JSON)")
        con.execute(
            "INSERT INTO runs VALUES (?, ?, ?)", [man["city"], man["profile"], json.dumps(man, default=str)]
        )
        first = False
    if spatial:
        # With the spatial extension, GeoParquet geometry may already load as GEOMETRY; otherwise it is WKB.
        try:
            con.execute(
                "CREATE OR REPLACE VIEW sites_geo AS SELECT * EXCLUDE (geometry), "
                "ST_GeomFromWKB(geometry) AS geom FROM sites"
            )
            con.execute("SELECT count(*) FROM sites_geo").fetchone()
        except Exception:
            con.execute(
                "CREATE OR REPLACE VIEW sites_geo AS SELECT * EXCLUDE (geometry), geometry AS geom FROM sites"
            )
    con.close()
    return Path(db_path)


def _table_exists(con, name: str) -> bool:
    return bool(
        con.execute("SELECT count(*) FROM information_schema.tables WHERE table_name = ?", [name]).fetchone()[
            0
        ]
    )
