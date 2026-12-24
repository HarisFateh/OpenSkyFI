"""The live 3D viewer: a small local web server around a running simulation."""
from __future__ import annotations

import json
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from . import scenario
from .replay import WEB, describe, snapshot
from .sim import Simulation

WEATHER_RANGE = {"wind": (0, 30), "gust": (0, 45), "from_deg": (0, 360), "temp": (-30, 35), "visibility": (100, 50000)}


class LiveRun:
    """Steps a simulation in real time, multiplied by `speed`."""

    def __init__(self, name, seed=None, controller=None):
        self.lock = threading.Lock()
        self.controller = controller
        self.speed, self.epoch = 4.0, 0
        self.load(name, seed)

    def load(self, name, seed=None):
        sim = Simulation(name, controller=self.controller, seed=seed)
        with self.lock:
            self.name, self.sim, self.epoch = name, sim, self.epoch + 1

    def loop(self):
        last, owed = time.perf_counter(), 0.0
        while True:
            now = time.perf_counter()
            owed = min(owed + (now - last) * self.speed, 2.0)  # a slow machine falls behind instead of freezing
            last = now
            while owed >= self.sim.dt:
                with self.lock:
                    self.sim.step()
                    owed -= self.sim.dt
            time.sleep(0.01)

    def state(self, seen):
        with self.lock:
            return {"epoch": self.epoch, "speed": self.speed, "snap": snapshot(self.sim),
                    "events": self.sim.events[seen:], "manual": sorted(self.sim.weather.override)}

    def command(self, body):
        if "scenario" in body:
            if body["scenario"] not in scenario.names():
                raise ValueError("unknown scenario")
            self.load(body["scenario"])
        with self.lock:
            if "speed" in body:
                self.speed = min(max(float(body["speed"]), 0.0), 20.0)
            for key, value in (body.get("weather") or {}).items():
                lo, hi = WEATHER_RANGE[key]
                self.sim.weather.override[key] = min(max(float(value), lo), hi)
            if body.get("weather_auto"):
                self.sim.weather.override.clear()
            if "flight" in body:
                self.sim.request_flight(*map(str, body["flight"]))


def make_server(run, port=8000):
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kw):
            super().__init__(*args, directory=str(WEB), **kw)

        def log_message(self, *args):
            pass

        def reply(self, value, status=200):
            data = json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path, _, query = self.path.partition("?")
            if path == "/data/config.json":
                runs = [{"id": n, **{k: scenario.load_scenario(n)[k] for k in ("title", "summary")}}
                        for n in scenario.names()]
                self.reply({"mode": "live", "runs": runs, "current": run.name})
            elif path == "/data/world.json":
                self.reply(run.sim.world.raw)
            elif path == "/api/run":
                with run.lock:
                    self.reply({"epoch": run.epoch, "id": run.name, "run": describe(run.sim)})
            elif path == "/api/state":
                self.reply(run.state(int(query) if query.isdigit() else 0))
            else:
                super().do_GET()

        def do_POST(self):
            # Requiring JSON stops other websites from posting here through the browser.
            if self.path != "/api/command" or self.headers.get("Content-Type") != "application/json":
                return self.reply({"error": "not found"}, 404)
            try:
                run.command(json.loads(self.rfile.read(min(int(self.headers["Content-Length"]), 10000))))
                self.reply({"ok": True})
            except (ValueError, KeyError, TypeError) as error:
                self.reply({"error": str(error)}, 400)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(name, port=8000, seed=None, controller=None):
    run = LiveRun(name, seed, controller)
    server = make_server(run, port)
    threading.Thread(target=run.loop, daemon=True).start()
    print(f"OpenSkySim is running at http://127.0.0.1:{server.server_port}  (Ctrl+C stops it)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
