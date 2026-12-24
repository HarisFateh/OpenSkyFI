import json
import math
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pytest

from openskysim import GuidanceController, Phase, Simulation, load_scenario
from openskysim.aircraft import AircraftType
from openskysim.compare import compare, table
from openskysim.env import FlightEnv
from openskysim.replay import record
from openskysim.scenario import names
from openskysim.server import LiveRun, make_server
from openskysim.weather import Weather
from openskysim.world import World

ROOT = Path(__file__).parents[1]


def quiet(**changes):
    """The calm scenario without random demand."""
    return {**load_scenario("helsinki_calm"), "demand_per_hour": 0, **changes}


@pytest.fixture(scope="module")
def runs():
    return {n: Simulation(n).run() for n in names() if n != "helsinki_dense"}


# ---- world

def test_buildings_become_obstacles_and_courtyards_stay_open():
    block = {"rings": [[[0, 0], [60, 0], [60, 60], [0, 60]], [[20, 20], [40, 20], [40, 40], [20, 40]]], "h": 25}
    world = World("test", [block], {})
    assert world.height_at(10, 10) == 25
    assert world.height_at(30, 30) == 0
    assert world.height_at(-50, 10) == 0
    assert world.max_height_near(90, 30, 50) == 25
    assert world.max_height_near(500, 500, 50) == 0


def test_hotel_torni_is_in_the_right_place():
    sim = Simulation("helsinki_calm")
    o = sim.world.raw["origin"]
    x, y = (24.9387 - o["lon"]) * o["kx"], (60.1678 - o["lat"]) * o["ky"]
    assert sim.world.max_height_near(x, y, 40) == 70


def test_vertiports_are_clear_of_buildings():
    sim = Simulation("helsinki_calm")
    for v in sim.world.vertiports.values():
        for point in [v.pad(i) for i in range(v.pads)] + [v.stand(i) for i in range(v.stands)]:
            assert sim.world.max_height_near(*point, 8) == 0, v.name


def test_every_height_layer_clears_the_tallest_building():
    sim = Simulation("helsinki_calm")
    assert min(sim.scenario["layers"]) > max(b["h"] for b in sim.world.buildings) + 30


def test_routes_go_around_quiet_zones():
    sim = Simulation("helsinki_calm")
    zone = sim.world.zones[0]
    for path in sim.routes.values():
        for a, b in zip(path[:-1], path[1:]):
            for s in np.linspace(0, 1, 100):
                p = a + s * (b - a)
                assert math.hypot(p[0] - zone.x, p[1] - zone.y) > zone.radius


# ---- weather and energy

def test_wind_blows_from_the_given_direction_and_grows_with_height():
    frame = {"t": 0, "wind": 5, "from_deg": 270, "gust": 5, "temp": 10, "visibility": 9999}
    w = Weather([frame], np.random.default_rng(0))
    low, high = w.mean_wind(10), w.mean_wind(200)
    assert low == pytest.approx([5, 0, 0], abs=1e-9)
    assert high[0] > 1.5 * low[0]


def test_wind_direction_interpolates_through_north():
    base = {"wind": 5, "gust": 5, "temp": 10, "visibility": 9999}
    w = Weather([{"t": 0, "from_deg": 350, **base}, {"t": 10, "from_deg": 10, **base}], np.random.default_rng(0))
    w.update(5)
    assert min(w.now["from_deg"], 360 - w.now["from_deg"]) < 1e-6


def test_hover_costs_far_more_power_than_cruise():
    ty = AircraftType()
    hover, cruise = ty.power(0, 0, 1.225), ty.power(ty.cruise, 0, 1.225)
    ideal = (ty.mass * 9.81) ** 1.5 / math.sqrt(2 * 1.225 * ty.disk_area) / 1000
    assert hover == pytest.approx(ideal / ty.figure_of_merit / ty.efficiency + ty.hotel)
    assert hover > 3 * cruise
    assert ty.usable_battery(-10) < ty.usable_battery(20)


# ---- flights

def test_one_flight_from_pad_to_pad():
    sim = Simulation(quiet())
    f = sim.request_flight("RAU", "PAS")
    seen = []
    while f.landed is None and sim.t < 600:
        sim.step()
        phase = sim.aircraft[f.aircraft].phase if f.aircraft else Phase.PARKED
        if not seen or seen[-1] != phase:
            seen.append(phase)
    assert f.landed is not None
    assert [p for p in seen if p in (Phase.TAKEOFF, Phase.ENROUTE, Phase.APPROACH, Phase.LANDING)] == \
        [Phase.TAKEOFF, Phase.ENROUTE, Phase.APPROACH, Phase.LANDING]
    assert f.touchdown_error < 5
    assert 3 < f.energy < 40
    assert sim.aircraft[f.aircraft].port == "PAS"


def test_built_in_scenarios_are_safe(runs):
    for name, sim in runs.items():
        m = sim.metrics()
        assert m["completed"] >= 8, name
        assert m["crashes"] == 0, name
        assert m["separation_losses"] == 0, name
        assert m["lowest_soc"] > sim.limits["reserve_soc"], name


def test_same_seed_same_run():
    results = [Simulation("helsinki_calm", seed=3).run(300) for _ in range(2)]
    assert results[0].events == results[1].events
    assert Simulation("helsinki_calm", seed=4).run(300).events != results[0].events


def test_storm_stops_departures_but_not_landings(runs):
    sim = runs["helsinki_storm"]
    stop, resume = [e["t"] for e in sim.events if e["kind"] == "weather"]
    between = [e["kind"] for e in sim.events if stop < e["t"] < resume]
    assert "departure" not in between
    assert "landing" in between


def test_flight_waits_for_enough_battery():
    sim = Simulation(quiet(fleet={"RAU": 1}))
    ac = sim.aircraft["SKY01"]
    ac.soc = 0.21
    f = sim.request_flight("RAU", "LAN")
    sim.run(10)
    assert f.departed is None
    sim.run(600)
    assert f.departed is not None


def test_full_vertiports_can_still_swap_traffic():
    fleet = {"RAU": 5, "PAS": 5, "KAL": 1}
    sim = Simulation(quiet(fleet=fleet, duration=1500))
    flights = [sim.request_flight("RAU", "PAS"), sim.request_flight("PAS", "RAU"), sim.request_flight("RAU", "KAL")]
    sim.run()
    assert all(f.landed for f in flights)


def test_avoidance_prevents_collisions_in_dense_traffic():
    crashes = {avoid: sum(Simulation("helsinki_dense", GuidanceController(avoid=avoid), seed).run().crashes for seed in range(3))
               for avoid in (False, True)}
    assert crashes[True] < crashes[False]


# ---- controllers

class Fall:
    def act(self, obs):
        return np.array([0, 0, -9.0])


def test_a_bad_controller_crashes_only_its_own_aircraft():
    sim = Simulation(quiet())
    f = sim.request_flight("RAU", "KAL")
    while f.departed is None:
        sim.step()
    sim.run(sim.t + 15)
    sim.set_controller(f.aircraft, Fall())
    sim.run(sim.t + 60)
    assert sim.aircraft[f.aircraft].phase == Phase.CRASHED
    assert sim.crashes == 1


def test_controller_output_is_checked():
    class Broken:
        def act(self, obs):
            return [0, float("nan"), 0]
    sim = Simulation(quiet(), Broken())
    sim.request_flight("RAU", "KAL")
    with pytest.raises(ValueError, match="three finite numbers"):
        sim.run(60)


def test_environment_runs_a_whole_trip():
    env = FlightEnv("helsinki_calm")
    obs, info = env.reset(seed=1)
    assert obs.shape == (47,) and np.isfinite(obs).all()
    pilot, total, done = GuidanceController(), 0.0, False
    while not done:
        o = env.sim.observe(env.ego.id)
        limits = np.array([o.max_accel[0], o.max_accel[0], o.max_accel[1]])
        obs, reward, terminated, truncated, info = env.step(pilot.act(o) / limits)
        total += reward
        done = terminated or truncated
    assert info["landed"]
    assert total > 10
    first = env.reset(seed=1)[0]
    assert np.array_equal(first, env.reset(seed=1)[0])


def test_gymnasium_accepts_the_environment():
    pytest.importorskip("gymnasium")
    from gymnasium.utils.env_checker import check_env
    check_env(FlightEnv(), skip_render_check=True)


def test_example_controller_runs():
    out = subprocess.run([sys.executable, "-m", "openskysim.cli", "run", "helsinki_windy", "--controller",
                          str(ROOT / "examples/sampling_mpc.py") + ":SamplingMPC"], capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout)["crashes"] == 0


def test_landings_stay_on_the_pad_in_storm_gusts():
    gale = [{"t": 0, "wind": 15, "from_deg": 250, "gust": 23, "temp": 0, "visibility": 9999}]
    flights = []
    for seed in range(4):
        sim = Simulation(quiet(weather=gale, limits={"wind": 99, "gust": 99, "visibility": 0, "reserve_soc": 0.2}), seed=seed)
        flights += [sim.request_flight("RAU", "PAS"), sim.request_flight("ETE", "KAL"), sim.request_flight("LAN", "RAU")]
        sim.run(600)
        assert sim.crashes == 0
    assert max(f.touchdown_error for f in flights) < 3


def test_compare_flies_the_same_traffic_with_each_controller():
    rows = compare(["baseline", "no-avoidance"], ["helsinki_calm"], [1], workers=2)
    assert [r["controller"] for r in rows] == ["baseline", "no-avoidance"]
    assert all(r["flights"] > 5 for r in rows)
    assert len(table(rows).splitlines()) == 4


# ---- viewer data

def test_replay_covers_the_whole_run():
    replay = record("helsinki_calm")
    assert replay["frames"][0]["t"] == 0 and replay["frames"][-1]["t"] == replay["run"]["duration"]
    assert all(len(f["a"]) == len(replay["run"]["aircraft"]) for f in replay["frames"])
    assert None not in replay["frames"][0]["a"]
    json.dumps(replay)


def test_live_server():
    run = LiveRun("helsinki_calm")
    server = make_server(run, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"

    def get(path):
        return json.load(urllib.request.urlopen(base + path))

    def post(body, kind="application/json"):
        request = urllib.request.Request(base + "/api/command", json.dumps(body).encode(), {"Content-Type": kind})
        return json.load(urllib.request.urlopen(request))
    try:
        assert get("/data/config.json")["mode"] == "live"
        assert len(get("/data/world.json")["buildings"]) > 400
        assert b"viewer.js" in urllib.request.urlopen(base + "/").read()
        post({"weather": {"wind": 20}, "flight": ["RAU", "PAS"]})
        run.sim.step()
        state = get("/api/state?0")
        assert state["snap"]["stop"] and state["snap"]["w"][0] == 20 and state["snap"]["q"][0] == 1
        for bad in ({"scenario": "../secret"}, {"flight": ["RAU", "RAU"]}, {"weather": {"rain": 1}}):
            with pytest.raises(urllib.error.HTTPError):
                post(bad)
        with pytest.raises(urllib.error.HTTPError):
            post({"speed": 1}, "text/plain")
    finally:
        server.shutdown()
        server.server_close()
