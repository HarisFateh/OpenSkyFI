"""A small sampling MPC, to show how a new controller plugs in.

    openskysim run helsinki_windy --controller examples/sampling_mpc.py:SamplingMPC
    openskysim gui helsinki_windy --controller examples/sampling_mpc.py:SamplingMPC

At each step it tries many short acceleration plans, predicts where each one leads
and flies the first move of the cheapest. It is a starting point, not a tuned controller.
"""
import numpy as np

from openskysim import GuidanceController


class SamplingMPC:
    def __init__(self, plans=48, horizon=12, step=1.0, seed=0):
        self.plans, self.horizon, self.step = plans, horizon, step
        self.rng = np.random.default_rng(seed)
        self.reference = GuidanceController(avoid=False)
        self.safe = GuidanceController()

    def act(self, obs):
        # Precision flying near the pad stays with the reference controller.
        if obs.phase != "ENROUTE" or not obs.neighbours:
            return self.safe.act(obs)
        base, avoid = self.reference.act(obs), self.safe.act(obs)
        limit = np.array([obs.max_accel[0], obs.max_accel[0], obs.max_accel[1]])
        noise = self.rng.normal(scale=0.6, size=(self.plans, 3)) * limit
        first = np.clip(np.vstack([base, avoid, base + noise]), -limit, limit)

        # Each plan holds its acceleration for two seconds and then coasts.
        n = len(first)
        pos, vel = np.tile(obs.position, (n, 1)), np.tile(obs.velocity, (n, 1))
        cost = 0.05 * ((first - np.clip(base, -limit, limit)) ** 2).sum(1)
        others = np.array([p for _, p, _ in obs.neighbours[:6]])
        speeds = np.array([v for _, _, v in obs.neighbours[:6]])
        need_h, need_v = obs.separation[0] * 1.2, obs.separation[1] * 1.2
        for k in range(1, self.horizon + 1):
            if k <= 2:
                vel = vel + first * self.step
            pos = pos + vel * self.step
            gap = pos[:, None, :] - (others + speeds * k * self.step)[None]
            h = np.hypot(gap[..., 0], gap[..., 1]) / need_h
            v = np.abs(gap[..., 2]) / need_v
            cost += 40.0 * (np.clip(1 - h, 0, None) * np.clip(1 - v, 0, None)).sum(1)
        cost += np.linalg.norm(pos - obs.target, axis=1) / 100.0
        return first[int(np.argmin(cost))]
