"""Command-line interface: ``openskyfi --help``."""

from __future__ import annotations

import json
from pathlib import Path
from typing import List, Optional

import typer

LEGACY_COMMANDS = ("fetch-helsinki", "pilot-helsinki", "footprints", "score")

app = typer.Typer(
    add_completion=False,
    help="OpenSkyFI - urban aviation / vertiport feasibility research platform. "
    "Pilot commands (argparse): fetch-helsinki, pilot-helsinki, footprints, score.",
)


def _params(items: list[str] | None) -> dict:
    out = {}
    for it in items or []:
        k, _, v = it.partition("=")
        out[k] = v
    return out


@app.command()
def catalog(markdown: bool = typer.Option(False, help="Print a Markdown table")):
    """List data sources with licence and redistribution class."""
    from .catalog import Catalog

    cat = Catalog()
    if markdown:
        typer.echo(cat.to_markdown())
        return
    for s in cat:
        typer.echo(f"{s.id:26s} {s.redistribution.value:12s} {s.licence}")


@app.command()
def fetch(
    source: str,
    city: str,
    data: Path = typer.Option(Path("data")),
    param: Optional[List[str]] = typer.Option(None, help="key=value passed to the fetcher"),
):
    """Download raw data for SOURCE (see `catalog`) and CITY into DATA/<city>/raw/."""
    from .config import load_config
    from .ingest.fetchers import run_fetch

    cfg = load_config()
    paths = run_fetch(source, data, city, cfg.city(city), **_params(param))
    for p in paths:
        typer.echo(f"wrote {p}")


@app.command()
def inspect(path: Path, n: int = 3):
    """Show columns and a few rows of a raw geospatial file (to fill in layer_mappings.yaml)."""
    import geopandas as gpd

    g = gpd.read_file(path, rows=n)
    typer.echo(f"CRS: {g.crs}\nColumns: {list(g.columns)}")
    typer.echo(g.drop(columns="geometry", errors="ignore").head(n).to_string())


@app.command()
def normalise(
    city: str,
    data: Path = typer.Option(Path("data")),
    mappings: Optional[Path] = None,
    only: Optional[List[str]] = typer.Option(None),
):
    """Turn raw files into standard layers (DATA/<city>/std/*.parquet)."""
    from .ingest.normalise import normalise_city

    rep = normalise_city(data, city, mappings, only)
    typer.echo(json.dumps(rep, indent=2))


@app.command()
def roofs(
    city: str,
    dsm: Path,
    data: Path = typer.Option(Path("data")),
    source: str = typer.Option("mml_laser_05p", help="Source id of the DSM (for lineage/licence)"),
):
    """Add roof slope / roughness / clutter / flatness from a DSM GeoTIFF to the buildings layer."""
    from .features.roofs import add_roof_flatness_from_geotiff
    from .layers import LayerStore

    store = LayerStore(data, city)
    b = store.read("buildings")
    srcs = set(b.attrs.get("sources", set())) | {source}
    b = add_roof_flatness_from_geotiff(b, str(dsm))
    store.write("buildings", b, srcs)
    typer.echo(f"roof_flatness added to {b['roof_flatness'].notna().sum()} of {len(b)} buildings")


@app.command()
def run(
    city: str,
    data: Path = typer.Option(Path("data")),
    out: Path = typer.Option(Path("runs")),
    profile: str = "passenger_air_taxi",
    mc: bool = typer.Option(True, help="Monte Carlo robustness"),
    k: int = typer.Option(6, help="Network size"),
    config_dir: Optional[Path] = None,
    ttm: Optional[Path] = typer.Option(None, help="Travel-time matrix (csv.zst/parquet) for ground times"),
    ttm_grid: Optional[Path] = typer.Option(None, help="Grid GeoPackage of the travel-time matrix"),
    ttm_column: str = "car_r",
    report: bool = True,
):
    """Run the feasibility model for CITY with use-case PROFILE."""
    from .config import load_config
    from .pipeline import run_city, write_run

    gfn = None
    if ttm and ttm_grid:
        from .ingest.ttm import make_ttm_ground_time_fn

        gfn = make_ttm_ground_time_fn(ttm, ttm_grid, ttm_column)
    res = run_city(
        city, data, profile, load_config(config_dir), monte_carlo=mc, network_k=k, ground_time_fn=gfn
    )
    rd = write_run(res, out)
    typer.echo(f"results in {rd}")
    if report:
        from .report import build_report

        typer.echo(f"report: {build_report(rd)}")


@app.command()
def demo(
    data: Path = typer.Option(Path("demo_data")),
    out: Path = typer.Option(Path("demo_runs")),
    profiles: str = "passenger_air_taxi,medical_logistics",
    mc: bool = True,
):
    """Build the synthetic city and run the whole pipeline (no downloads needed)."""
    from .pipeline import run_city, write_run
    from .report import build_report
    from .synthetic import build_synthetic_city

    build_synthetic_city(data)
    for p in profiles.split(","):
        res = run_city("synthetica", data, p.strip(), monte_carlo=mc)
        rd = write_run(res, out)
        typer.echo(f"{p}: {rd} | report {build_report(rd)}")


@app.command()
def report(run_dir: Path):
    """(Re)build the HTML report of a run directory."""
    from .report import build_report

    typer.echo(build_report(run_dir))


@app.command()
def export(runs: Path, out: Path, channel: str = typer.Option("public", help="public|commercial|internal")):
    """Licence-checked export of all runs under RUNS into a distributable package."""
    from .export import export_package

    p = export_package(runs, out, channel)
    typer.echo(f"package: {p}")


@app.command("hf-prepare")
def hf_prepare(package: Path, out: Path, repo_id: str = "HarisFateh/openskyfi-vertiport-atlas"):
    """Prepare a Hugging Face dataset folder (README card + data) from an exported package."""
    from .export import hf_dataset_folder

    typer.echo(hf_dataset_folder(package, out, repo_id))


@app.command("build-db")
def build_db(runs: Path, db: Path = typer.Option(Path("openskyfi.duckdb"))):
    """Load all runs into a DuckDB database for SQL analysis."""
    from .export import build_duckdb

    typer.echo(build_duckdb(runs, db))


def main() -> None:
    """Console entry point: route pilot commands to the original argparse CLI, everything else to Typer."""
    import sys

    if len(sys.argv) > 1 and sys.argv[1] in LEGACY_COMMANDS:
        from .pilot_cli import main as pilot_main

        pilot_main()
        return
    app()


if __name__ == "__main__":  # pragma: no cover
    main()
