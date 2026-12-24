"""The controller interface, and the built-in reference controller.

A controller turns one Observation into one acceleration command. Everything else
(dispatch, pads, weather, energy, safety checks) belongs to the simulator, so an
MPC, a learned policy and the reference controller all fly the same problem.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass
class Observation:
    t: float
    dt: float
    id: str
    phase: str
    position: np.ndarray        # m, east north up
    velocity: np.ndarray        # m/s over ground
    target: np.ndarray          # m, the point to fly to now
    next_target: np.ndarray     # m, the point after it (same as target at the end)
    stop_at_target: bool        # arrive slowly, rather than fly through
    climb_limit: float          # m/s
    descent_limit: float        # m/s
    cruise_speed: float         # m/s airspeed
    max_accel: np.ndarray       # m/s2, horizontal and vertical
    wind: np.ndarray            # m/s mean wind here, gusts not included
    soc: float                  # battery state of charge, 0 to 1
    clearance: float            # m above the building or ground below
    separation: tuple           # m, required horizontal and vertical
    neighbours: list            # [(id, position, velocity)], nearest first


class Controller(Protocol):
    def act(self, obs: Observation) -> np.ndarray:
        """Return the wanted acceleration (east, north, up) in m/s2."""


class GuidanceController:
    """Flies to the target through the wind and steers away from predicted conflicts.

    Conflict avoidance follows the modified voltage potential idea: find the closest
    point of approach to each neighbour and push away from it early.
    """

    def __init__(self, avoid=True, lookahead=30.0, gain=1.2, braking=1.2):
        self.avoid, self.lookahead, self.gain, self.braking = avoid, lookahead, gain, braking

    def act(self, obs):
        to = obs.target - obs.position
        dist = float(np.hypot(to[0], to[1]))
        want = np.zeros(3)
        if dist > 0.01:
            along = to[:2] / dist
            # Wind triangle: ground speed along the track at cruise airspeed.
            tail = float(obs.wind[:2] @ along)
            cross2 = float(obs.wind[:2] @ obs.wind[:2]) - tail ** 2
            speed = max(np.sqrt(max(obs.cruise_speed ** 2 - cross2, 0.0)) + tail, 3.0)
            if obs.phase == "LANDING":
                speed = min(speed, 0.8 * dist)
            elif obs.stop_at_target:
                speed = min(speed, 0.45 * dist, np.sqrt(2 * self.braking * dist))
            want[:2] = along * speed
        want[2] = np.clip(0.5 * to[2], -obs.descent_limit, obs.climb_limit)
        gain = self.gain
        if obs.phase == "LANDING":
            # Hold position firmly in gusts, and only sink while over the pad.
            gain = 2.0
            want[2] *= np.clip((4.0 - dist) / 2.0, 0.0, 1.0)
        if self.avoid and (obs.phase in ("ENROUTE", "HOLD") or (obs.phase == "APPROACH" and dist > 60.0)):
            want += self._avoid(obs)
        return gain * (want - obs.velocity)

    def _avoid(self, obs):
        need_h, need_v = obs.separation[0] * 1.15, obs.separation[1] * 1.15
        push = np.zeros(3)
        for other, pos, vel in obs.neighbours:
            dp, dv = pos - obs.position, vel - obs.velocity
            closing = float(dv[:2] @ dv[:2])
            t = np.clip(-(dp[:2] @ dv[:2]) / closing, 0.0, self.lookahead) if closing > 0.01 else 0.0
            miss = dp + dv * t
            h, v = float(np.hypot(miss[0], miss[1])), abs(float(miss[2]))
            if h >= need_h or v >= need_v:
                continue
            soon = max(t, 3.0)
            if h > 1.0:
                away = -miss[:2] / h
            else:  # head on: both turn right
                away = np.array([obs.velocity[1], -obs.velocity[0]]) / max(np.hypot(*obs.velocity[:2]), 1.0)
            push[:2] += away * (need_h - h) / soon
            up = 1.0 if miss[2] < 0 or (miss[2] == 0 and obs.id > other) else -1.0
            push[2] += up * (need_v - v) / soon
        size = np.hypot(push[0], push[1])
        if size > 18.0:
            push[:2] *= 18.0 / size
        push[2] = np.clip(push[2], -3.0, 3.0)
        if obs.clearance < 60.0:
            push[2] = max(push[2], 0.0)
        return push
