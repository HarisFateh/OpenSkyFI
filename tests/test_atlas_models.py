"""Unit tests for the physical and decision sub-models (fast, no I/O)."""

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import shapely

from openskyfi.catalog import Catalog, LicenceError
from openskyfi.config import METRIC_CRS, load_config
from openskyfi.features import candidates as cand
from openskyfi.features import demand, noise, ofv, weather
from openskyfi.model import constraints, mcda

CFG = load_config()
AC = CFG.aircraft_class("vectored_thrust_4pax")
GEOM = CFG.aircraft["geometry"]


# ------------------------------------------------------------------ geometry
def test_required_dimensions_follow_pts_rules():
    d = cand.required_dimensions(15.0, GEOM)
    assert d["fato_m"] == pytest.approx(22.5)  # 1.5 D
    assert d["safety_m"] == pytest.approx(3.75)  # max(0.25 D, 3 m)
    assert d["pad_diameter_m"] == pytest.approx(30.0)
    small = cand.required_dimensions(4.0, GEOM)
    assert small["safety_m"] == pytest.approx(3.0)  # minimum 3 m applies


def test_inscribed_diameter_square():
    g = gpd.GeoSeries([shapely.box(0, 0, 40, 40), shapely.box(0, 0, 100, 10)], crs=METRIC_CRS)
    d = cand.inscribed_diameter(g, tolerance=0.1)
    assert d[0] == pytest.approx(40, abs=0.5)
    assert d[1] == pytest.approx(10, abs=0.5)


def test_candidates_fit_and_capacity():
    b = gpd.GeoDataFrame(
        {"building_id": ["a", "b"], "height_m": [20.0, 20.0], "use_class": ["parking", "residential"]},
        geometry=[shapely.box(0, 0, 80, 80), shapely.box(200, 0, 225, 30)],
        crs=METRIC_CRS,
    )
    c = cand.build_candidates(b, None, 15.0, GEOM, min_roof_area_m2=100)
    assert list(c["fits"]) == [True, False]
    assert c.loc[0, "pad_capacity"] >= 1
    assert c.loc[0, "structural_class"] == "strong" and c.loc[1, "structural_class"] == "weak"


# ------------------------------------------------------------------ obstacle screening
def _one_site(z=20.0):
    s = gpd.GeoDataFrame(
        {
            "site_id": ["s"],
            "site_type": ["rooftop"],
            "source_ref": ["own"],
            "pad_elev_m": [z],
            "fits": [True],
        },
        geometry=[shapely.box(-30, -30, 30, 30)],
        crs=METRIC_CRS,
    )
    s["pad_point"] = gpd.GeoSeries([shapely.Point(0, 0)], crs=METRIC_CRS)
    return s


def test_ofv_open_field_passes():
    obs = ofv.obstacle_points(None, None)
    out = ofv.screen_sites(_one_site(), obs, 30.0, CFG.aircraft["ofv"], 30.0)
    assert out["ofv_pass"].iloc[0] and out["ofv_clear_fraction"].iloc[0] == 1.0


def test_ofv_tall_walls_leave_one_quadrant():
    walls = gpd.GeoDataFrame(
        {"building_id": ["n", "e"], "height_m": [200.0, 200.0]},
        geometry=[shapely.box(-2000, 60, 2000, 80), shapely.box(60, -2000, 80, 2000)],
        crs=METRIC_CRS,
    )  # tall walls north and east of the pad
    obs = ofv.obstacle_points(walls, None)
    out = ofv.screen_sites(_one_site(), obs, 30.0, CFG.aircraft["ofv"], 30.0)
    clear = [int(b) for b in out["ofv_clear_bearings"].iloc[0].split(",")]
    assert 0 not in clear and 90 not in clear and 225 in clear
    assert out["ofv_max_separation_deg"].iloc[0] < 150
    assert not out["ofv_pass"].iloc[0]  # no two paths >= 150 deg apart


def test_ofv_inner_obstacle_excludes():
    pole = gpd.GeoDataFrame(
        {"obstacle_id": ["p"], "height_m": [40.0]}, geometry=[shapely.Point(5, 5)], crs=METRIC_CRS
    )
    obs = ofv.obstacle_points(None, pole)
    out = ofv.screen_sites(_one_site(z=20), obs, 30.0, CFG.aircraft["ofv"], 30.0)
    assert out["ofv_inner_blocked"].iloc[0]
    assert out["ofv_clear_fraction"].iloc[0] == 0


# ------------------------------------------------------------------ noise
def test_noise_calibration_matches_reference_point():
    """LwA 116 dB at 100 m should give ~65 dBA (spherical spreading, no absorption)."""
    tr = noise.Track(
        np.array([0.0]), np.array([0.0]), np.array([100.0 + noise.REF_RECEIVER_HEIGHT_M]), np.array([116.0])
    )
    _, lmax = noise.event_metrics(np.array([0.0]), np.array([0.0]), tr, absorption_db_km=0.0)
    assert lmax[0] == pytest.approx(65.0, abs=0.1)


def test_lden_doubling_events_adds_3db():
    lae = np.array([80.0])
    l1 = noise.lden_from_events(lae, 100, 0, 0)
    l2 = noise.lden_from_events(lae, 200, 0, 0)
    assert (l2 - l1)[0] == pytest.approx(3.01, abs=0.01)
    ln = noise.lden_from_events(lae, 0, 0, 100)
    assert (ln - l1)[0] == pytest.approx(10.0, abs=0.01)  # night penalty


def test_who_annoyance_curve():
    ha = noise.percent_highly_annoyed(np.array([30.0, 45.0, 55.0]))
    assert ha[0] == 0
    assert ha[1] == pytest.approx(-50.9693 + 1.0168 * 45 + 0.0072 * 45**2, rel=1e-6)
    assert ha[2] > ha[1]


def test_site_noise_monotonic_in_movements():
    pop = gpd.GeoDataFrame(
        {"cell_id": ["c"], "pop": [10000]}, geometry=[shapely.box(-3000, -3000, 3000, 3000)], crs=METRIC_CRS
    )
    ops = CFG.scenario["operations"]
    a = noise.site_noise(0, 0, 20, [0, 180], 20, AC, ops, pop)
    b = noise.site_noise(0, 0, 20, [0, 180], 200, AC, ops, pop)
    assert b["pop_lden45"] >= a["pop_lden45"] and b["highly_annoyed"] > a["highly_annoyed"]


# ------------------------------------------------------------------ weather, demand
def test_station_climatology_and_alignment():
    obs = pd.DataFrame(
        {
            "ws": [3, 15, 4, 5],
            "wg": [5, 20, 6, 7],
            "wd": [225, 225, 230, 45],
            "t": [-5, 0, 10, 20],
            "rh": [95, 95, 50, 50],
        }
    )
    c = weather.compute_station_climatology(obs, CFG.scenario["weather_limits"])
    assert c["p_wind"] == 0.25 and c["p_gust"] == 0.25 and c["p_icing"] == 0.5
    assert weather.wind_alignment("225,45", c["wind_rose"]) == pytest.approx(1.0)
    assert weather.wind_alignment("135,315", c["wind_rose"]) == pytest.approx(0.0)


def test_air_beats_congested_car_on_long_trip():
    d = np.array([20.0])
    tg = demand.ground_time_minutes(d, CFG.scenario, congestion=1.8)
    ta = demand.air_time_minutes(d, AC, CFG.scenario)
    assert tg[0] > ta[0]
    share = demand.logit_air_share(d, ta, tg, CFG.scenario)
    assert 0 < share[0] < 0.5


def test_co2_delta_sign_depends_on_grid():
    clean = demand.co2_delta_g_per_paxkm(30, AC, CFG.scenario)
    dirty_s = {**CFG.scenario, "energy": {**CFG.scenario["energy"], "grid_gco2_per_kwh": 900}}
    dirty = demand.co2_delta_g_per_paxkm(30, AC, dirty_s)
    assert clean < 0 < dirty


# ------------------------------------------------------------------ MCDA and gates
def test_normalise_and_ahp():
    assert mcda.normalise(np.array([0, 5, 10]), (0, 10), "benefit").tolist() == [0, 0.5, 1]
    assert mcda.normalise(np.array([0, 5, 10]), (0, 10), "cost").tolist() == [1, 0.5, 0]
    m = np.array([[1, 3, 5], [1 / 3, 1, 3], [1 / 5, 1 / 3, 1]])
    w, cr = mcda.ahp_weights(m)
    assert w[0] > w[1] > w[2] and cr < 0.1


def test_scorer_prefers_better_site_and_monte_carlo():
    df = pd.DataFrame(
        {
            "fit_margin_m": [30, 0],
            "catchment_pop_1km": [25000, 1000],
            "pop_lden45": [100, 4000],
            "highly_annoyed": [10, 300],
            "transit_access": [1.0, 0.0],
        }
    )
    sc = mcda.Scorer(CFG.criteria, "passenger_air_taxi")
    res = sc.score(df)
    assert res["score_total"].iloc[0] > res["score_total"].iloc[1]
    assert 0 < res["data_completeness"].iloc[0] < 1
    assert (res["score_lower_bound"] <= res["score_total"] + 1e-9).all()
    assert (res["score_total"] <= res["score_upper_bound"] + 1e-9).all()
    assert (res["score_upper_bound"] - res["score_lower_bound"]).iloc[
        0
    ] > 0  # missing data widens the interval
    mc = mcda.monte_carlo(df, sc, np.array([True, True]), n_draws=50, top_k=1)
    assert mc["p_top1"].iloc[0] > 0.9
    assert (mc["score_p10"] <= mc["score_p90"]).all()


def test_gates():
    df = pd.DataFrame(
        {
            "fits": [True, False, True, True],
            "ofv_inner_blocked": [False] * 4,
            "ofv_clear_fraction": [1.0, np.nan, 1.0, 1.0],
            "ofv_pass": [True, False, True, True],
            "airspace_zones": ["", "", "P", "CTR"],
            "in_protected_nature": [False] * 4,
            "heritage_distance_m": [1000] * 4,
            "site_type": ["rooftop"] * 4,
            "structural_class": ["strong"] * 4,
        }
    )
    g = constraints.evaluate_gates(df, CFG.scenario)
    assert list(g["gate_status"]) == ["FEASIBLE", "EXCLUDED", "EXCLUDED", "CONDITIONAL"]


# ------------------------------------------------------------------ licences
def test_licence_rules():
    cat = Catalog(CFG)
    assert cat.check_export(["mml_topo_ogc", "fmi_open_data"], "commercial") == []
    with pytest.raises(LicenceError):
        cat.check_export(["mml_laser_5p"], "public")
    with pytest.raises(LicenceError):
        cat.check_export(["google_maps_3d"], "internal")
    assert cat.check_export(["osm"], "public")  # share-alike warning
    assert cat.effective_licence(["mml_topo_ogc", "osm"]) == "ODbL-1.0"
    assert cat.effective_licence(["mml_topo_ogc"]) == "CC-BY-4.0"


# ------------------------------------------------------------------ roofs from DSM
def test_roof_flatness_flat_vs_pitched_vs_cluttered():
    from openskyfi.features.roofs import roof_metrics

    res, n = 0.5, 200
    x0, y0 = 0.0, 100.0
    xs = x0 + (np.arange(n) + 0.5) * res
    ys = y0 - (np.arange(n) + 0.5) * res
    xx, yy = np.meshgrid(xs, ys)
    poly = shapely.box(10, 10, 90, 90)
    flat = np.full((n, n), 30.0)
    pitched = 30.0 + np.tan(np.radians(30)) * (xx - 10)
    clutter = flat.copy()
    clutter[(xx > 40) & (xx < 60) & (yy > 40) & (yy < 60)] += 2.5  # HVAC block
    f = roof_metrics(poly, flat, x0, y0, res)
    p = roof_metrics(poly, pitched, x0, y0, res)
    c = roof_metrics(poly, clutter, x0, y0, res)
    assert f["roof_flatness"] == pytest.approx(1.0, abs=1e-6)
    assert p["roof_slope_deg"] == pytest.approx(30, abs=0.5) and p["roof_flatness"] == 0
    assert 0.8 < c["roof_flatness"] < 1.0 and c["roof_clutter"] > 0.05
