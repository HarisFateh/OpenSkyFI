"""End-to-end test on a small synthetic city: pipeline -> export -> DuckDB -> report."""

import json

import duckdb
import geopandas as gpd
import pytest

from openskyfi.catalog import LicenceError
from openskyfi.export import build_duckdb, export_package, hf_dataset_folder
from openskyfi.layers import LayerStore
from openskyfi.pipeline import run_city, write_run
from openskyfi.report import build_report
from openskyfi.synthetic import build_synthetic_city


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    root = tmp_path_factory.mktemp("va")
    build_synthetic_city(root / "data", half_size_m=1200.0)
    res = run_city("synthetica", root / "data", "passenger_air_taxi", monte_carlo=True, network_k=3)
    rd = write_run(res, root / "runs")
    return root, res, rd


def test_pipeline_outputs(run):
    root, res, rd = run
    s = res.sites
    assert len(s) > 50
    assert set(s["gate_status"]) <= {"FEASIBLE", "CONDITIONAL", "EXCLUDED"}
    elig = s[s["gate_status"] != "EXCLUDED"]
    assert len(elig) > 0
    assert elig["score_total"].between(0, 100).all()
    assert (elig["score_p10"] <= elig["score_p90"] + 1e-9).all()
    assert (s.loc[s["gate_status"] == "EXCLUDED", "feasibility_class"] == "X").all()
    assert not s["operational_approval"].any()
    assert len(res.network["selected"]) >= 1
    for f in ("sites.parquet", "h3_summary.parquet", "noise_footprints.parquet", "run_manifest.json"):
        assert (rd / f).exists()
    man = json.loads((rd / "run_manifest.json").read_text())
    assert "synthetic" in man["sources"]


def test_export_and_db(run):
    root, res, rd = run
    pkg = export_package(root / "runs", root / "pkg", channel="public")
    sites = gpd.read_parquet(pkg / "data" / "sites.parquet")
    assert sites.crs.to_epsg() == 4326 and "score_total" in sites
    meta = json.loads((pkg / "package_manifest.json").read_text())
    assert meta["licence"] == "CC-BY-4.0"
    hf = hf_dataset_folder(pkg, root / "hf", "user/test")
    assert "license: cc-by-4.0" in (hf / "README.md").read_text()
    db = build_duckdb(root / "runs", root / "va.duckdb")
    con = duckdb.connect(str(db))
    n = con.execute("SELECT count(*) FROM sites WHERE gate_status <> 'EXCLUDED'").fetchone()[0]
    assert n > 0


def test_internal_source_blocks_public_export(run, tmp_path):
    root, res, rd = run
    lin = rd / "sites.lineage.json"
    data = json.loads(lin.read_text())
    data["sources"].append("statfi_grid_db_250m")
    lin.write_text(json.dumps(data))
    try:
        with pytest.raises(LicenceError):
            export_package(root / "runs", tmp_path / "pkg", channel="public")
        export_package(root / "runs", tmp_path / "pkg_int", channel="internal")
    finally:
        data["sources"].remove("statfi_grid_db_250m")
        lin.write_text(json.dumps(data))


def test_report(run):
    _, _, rd = run
    html = build_report(rd).read_text()
    assert "leaflet" in html and "Top sites" in html


def test_layer_validation(tmp_path):
    store = LayerStore(tmp_path, "x")
    bad = gpd.GeoDataFrame({"height_m": [1.0]}, geometry=gpd.points_from_xy([0], [0]), crs="EPSG:3067")
    with pytest.raises(ValueError):
        store.write("buildings", bad, ["synthetic"])


def test_report_without_monte_carlo(tmp_path):
    build_synthetic_city(tmp_path / "data", half_size_m=800.0)
    res = run_city("synthetica", tmp_path / "data", "medical_logistics", monte_carlo=False, network_k=2)
    rd = write_run(res, tmp_path / "runs")
    assert "Top sites" in build_report(rd).read_text()
