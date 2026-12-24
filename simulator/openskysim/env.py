"""A Gymnasium-style environment: one learning pilot in live traffic.

    env = FlightEnv("helsinki_windy")
    obs, info = env.reset(seed=1)
    obs, reward, terminated, truncated, info = env.step(action)

Works without Gymnasium. When it is installed, this is a real `gymnasium.Env`.
"""
from __future__ import annotations

import numpy as np

from .sim import Phase, Simulation

try:
    import gymnasium
    Base, Box = gymnasium.Env, gymnasium.spaces.Box
except ImportError:
    Base, Box = object, None

NEIGHBOURS = 4
SIZE = 19 + 7 * NEIGHBOURS


class FlightEnv(Base):
    """The agent flies one trip from lift-off to touchdown. Other aircraft use the shared controller.

    Action: three numbers in [-1, 1], scaled to the aircraft's acceleration limits.
    Reward: progress to the target, minus energy, minus separation losses, plus a safe landing.
    """
    metadata = {"render_modes": []}

    def __init__(self, scenario="helsinki_calm", origin=None, dest=None, repeat=2, max_seconds=600.0):
        self.sim = Simulation(scenario)
        self.origin, self.dest, self.repeat, self.max_seconds = origin, dest, repeat, max_seconds
        if Box:
            self.action_space = Box(-1.0, 1.0, (3,), np.float32)
            self.observation_space = Box(-np.inf, np.inf, (SIZE,), np.float32)

    def reset(self, *, seed=None, options=None):
        if Box:
            super().reset(seed=seed)
        if seed is None:
            seed = int(np.random.default_rng().integers(2 ** 31))
        sim = self.sim.reset(seed)
        pick = np.random.default_rng(seed)
        origin = self.origin or str(pick.choice([p for p, n in sim.scenario["fleet"].items() if n]))
        dest = self.dest or str(pick.choice([p for p in sim.world.vertiports if p != origin]))
        self.flight = sim.request_flight(origin, dest)
        while self.flight.departed is None:
            sim.step()
            if sim.t > 3600:
                raise RuntimeError("the flight never departed; check the scenario's weather and fleet")
        self.ego = sim.aircraft[self.flight.aircraft]
        self.started = sim.t
        self._remaining = self._distance()
        return self._observe(), {"aircraft": self.ego.id, "origin": origin, "dest": dest}

    def _distance(self):
        """Distance left to fly, counted along the route and down to the pad."""
        ac, sim = self.ego, self.sim
        if not ac.airborne:
            return 0.0
        target, _, _ = sim._target(ac)
        left = float(np.linalg.norm(target - ac.pos))
        port = sim.transition[ac.port]
        if ac.phase in (Phase.TAKEOFF, Phase.ENROUTE):
            nodes = ([target] if ac.phase == Phase.TAKEOFF else []) + ac.path[ac.leg:]
            left += sum(float(np.linalg.norm(b - a)) for a, b in zip(nodes[:-1], nodes[1:]))
            left += float(ac.path[-1][2])
        elif ac.phase == Phase.HOLD:
            left += 260.0 + float(target[2])
        elif ac.phase == Phase.APPROACH:
            left += port
        return left

    def _observe(self):
        out = np.zeros(SIZE, np.float32)
        if not self.ego.airborne:
            return out
        o = self.sim.observe(self.ego.id)
        out[0:3] = (o.target - o.position) / 1000.0
        out[3:6] = o.velocity / 50.0
        out[6:9] = (o.next_target - o.position) / 1000.0
        out[9:12] = o.wind / 20.0
        out[12] = o.soc
        out[13] = min(o.clearance, 300.0) / 300.0
        phases = ("TAKEOFF", "ENROUTE", "HOLD", "APPROACH", "LANDING")
        out[14 + phases.index(o.phase)] = 1.0
        for k, (_, pos, vel) in enumerate(o.neighbours[:NEIGHBOURS]):
            i = 19 + 7 * k
            out[i] = 1.0
            out[i + 1:i + 4] = (pos - o.position) / 1000.0
            out[i + 4:i + 7] = (vel - o.velocity) / 50.0
        return out

    def step(self, action):
        ac, sim = self.ego, self.sim
        limits = np.array([ac.type.accel_xy, ac.type.accel_xy, ac.type.accel_z])
        command = np.clip(np.asarray(action, float), -1.0, 1.0) * limits
        energy, losses = self.flight.energy, 0
        for _ in range(self.repeat):
            if not ac.airborne:
                break
            for e in sim.step({ac.id: command}):
                losses += e["kind"] == "conflict" and ac.id in (e["id"], e["other"])
        left = self._distance()
        # A change of phase redraws the remaining path, so progress is limited to what can be flown.
        progress = float(np.clip(self._remaining - left, -60.0, 60.0)) / 100.0
        self._remaining = left
        reward = progress - 0.1 * float(self.flight.energy - energy) - 1.0 * losses
        landed, crashed = self.flight.landed is not None, ac.phase == Phase.CRASHED
        if landed:
            reward += 10.0 - self.flight.touchdown_error
        if crashed:
            reward -= 20.0
        info = {"landed": landed, "crashed": crashed, "separation_losses": losses, "phase": ac.phase.name}
        return self._observe(), float(reward), landed or crashed, sim.t - self.started > self.max_seconds, info
