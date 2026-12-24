"""Fly several controllers through the same scenarios and seeds, and compare the results."""
from __future__ import annotations

import importlib.util
from concurrent.futures import ProcessPoolExecutor

from .controllers import GuidanceController
from .sim import Simulation

BUILT_IN = {"baseline": GuidanceController, "no-avoidance": lambda: GuidanceController(avoid=False)}


def load_controller(spec):
    """Create a controller from a built-in name or `path/to/file.py:ClassName`."""
    if not spec:
        return None
    if spec in BUILT_IN:
        return BUILT_IN[spec]()
    path, _, name = spec.rpartition(":")
    if not path:
        raise SystemExit(f"--controller must be {', '.join(BUILT_IN)} or look like my_controller.py:MyController")
    module = importlib.util.spec_from_file_location("openskysim_user_controller", path)
    code = importlib.util.module_from_spec(module)
    module.loader.exec_module(code)
    return getattr(code, name)()


def _fly(job):
    spec, scenario, seed = job
    sim = Simulation(scenario, load_controller(spec), seed).run()
    done = [f for f in sim.flights if f.landed is not None]
    return {
        "lost": sim.crashes, "separation_losses": sim.conflicts, "landed": len(done),
        "minutes": sum(f.landed - f.departed for f in done) / 60, "kwh": sum(f.energy for f in done),
        "touchdown": sum(f.touchdown_error for f in done),
    }


def compare(controllers, scenarios, seeds, workers=None):
    """One result per scenario and controller. Lost aircraft and separation losses are totals over all seeds."""
    jobs = [(c, s, seed) for s in scenarios for c in controllers for seed in seeds]
    with ProcessPoolExecutor(workers) as pool:
        flown = list(pool.map(_fly, jobs))
    rows = []
    for i in range(0, len(jobs), len(seeds)):
        total = {k: sum(r[k] for r in flown[i:i + len(seeds)]) for k in flown[0]}
        n = max(total["landed"], 1)
        rows.append({
            "scenario": jobs[i][1], "controller": jobs[i][0].rpartition(":")[2], "runs": len(seeds),
            "flights": total["landed"], "lost": total["lost"], "separation_losses": total["separation_losses"],
            "minutes_per_flight": round(total["minutes"] / n, 2), "kwh_per_flight": round(float(total["kwh"]) / n, 2),
            "touchdown_error_m": round(total["touchdown"] / n, 2),
        })
    return rows


def table(rows):
    """The rows as a Markdown table."""
    head = ["Scenario", "Controller", "Runs", "Flights landed", "Aircraft lost", "Separation losses", "Minutes per flight",
            "kWh per flight", "Touchdown error (m)"]
    lines = [head, ["---"] * 2 + ["---:"] * 7, *[list(map(str, r.values())) for r in rows]]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)
