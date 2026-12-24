"""Snapshots of the simulation, for the live viewer and for recorded runs."""
from __future__ import annotations

import json
import math
import shutil
from pathlib import Path

from . import scenario
from .sim import Phase, Simulation

WEB = Path(__file__).parent / "web"
ROW = ["x", "y", "z", "heading", "phase", "soc", "speed", "kw", "port"]


def describe(sim):
    """Everything about a run that does not change with time."""
    ports = list(sim.world.vertiports.values())
    return {
        "title": sim.scenario["title"], "summary": sim.scenario["summary"], "duration": sim.duration,
        "row": ROW, "phases": [p.name for p in Phase], "aircraft": list(sim.aircraft),
        "limits": sim.limits, "separation": sim.separation,
        "vertiports": [{"id": v.id, "name": v.name, "x": v.x, "y": v.y, "heading": v.heading,
                        "transition": round(sim.transition[v.id]),
                        "pads": [v.pad(i).round(1).tolist() for i in range(v.pads)],
                        "stands": [v.stand(i).round(1).tolist() for i in range(v.stands)]} for v in ports],
        "zones": [vars(z) for z in sim.world.zones],
        "routes": [[[round(float(c)) for c in p] for p in path] for (a, b), path in sim.routes.items() if a < b],
    }


def snapshot(sim):
    order = {k: i for i, k in enumerate(sim.world.vertiports)}
    w = sim.weather.now
    rows = [[round(float(a.pos[0]), 1), round(float(a.pos[1]), 1), round(float(a.pos[2]), 1),
             round(math.degrees(a.heading)) % 360, int(a.phase), round(float(a.soc) * 100, 1),
             round(math.hypot(*a.vel)), round(float(a.power)), order[a.port]] for a in sim.aircraft.values()]
    waiting = [sum(f.origin == p and not f.empty for f in sim.queue) for p in order]
    landed = sum(f.landed is not None and not f.empty for f in sim.flights)
    return {"t": round(sim.t, 2), "w": [round(w["wind"], 1), round(w["from_deg"]), round(w["gust"], 1),
                                        round(w["temp"], 1), round(w["visibility"])],
            "stop": sim.ground_stop, "q": waiting, "n": [landed, sim.conflicts, sim.crashes], "a": rows}


def record(name, seed=None, every=1.0, controller=None):
    """Run a scenario to the end and return a replay. Rows that did not change are null."""
    sim = Simulation(name, controller=controller, seed=seed)
    stride = max(1, round(every / sim.dt))
    frames, last = [], [None] * len(sim.aircraft)
    while True:
        snap = snapshot(sim)
        rows = snap["a"]
        snap["a"] = [None if row == old else row for row, old in zip(rows, last)]
        last = rows
        frames.append(snap)
        if sim.t >= sim.duration - 1e-9:
            break
        for _ in range(stride):
            sim.step()
    return {"run": describe(sim), "metrics": sim.metrics(), "events": sim.events, "frames": frames}


def _dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def write_replay(replay, path):
    head = ",\n".join(f'"{k}":{_dump(replay[k])}' for k in ("run", "metrics", "events"))
    frames = ",\n".join(_dump(f) for f in replay["frames"])
    Path(path).write_text("{" + head + ',\n"frames":[\n' + frames + "\n]}\n", encoding="utf-8")


def export_site(out, names=None, seed=None):
    """Write a static website that replays recorded runs in the 3D viewer."""
    out = Path(out)
    (out / "data").mkdir(parents=True, exist_ok=True)
    shutil.copytree(WEB, out, dirs_exist_ok=True)
    runs, world = [], None
    for name in names or ["helsinki_calm", "helsinki_windy", "helsinki_storm", "helsinki_dense"]:
        replay = record(name, seed)
        write_replay(replay, out / "data" / f"{name}.json")
        run = replay["run"]
        runs.append({"id": name, "title": run["title"], "summary": run["summary"], "file": f"data/{name}.json"})
        used = scenario.load_scenario(name)["world"]
        if world not in (None, used):
            raise ValueError("one site shows one world; export these scenarios separately")
        world = used
    (out / "data" / "world.json").write_bytes((scenario.FOLDER.parent / f"{world}_world.json").read_bytes())
    (out / "data" / "config.json").write_text(_dump({"mode": "replay", "runs": runs}), encoding="utf-8")
    return out
