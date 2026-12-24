"""Weather: wind with height, gusts, building wakes, temperature and visibility."""
from __future__ import annotations

import math

import numpy as np

FIELDS = ("wind", "from_deg", "gust", "temp", "visibility")
FT = 3.28084


class Weather:
    """Interpolates weather keyframes and adds turbulence for each aircraft.

    `wind` is the mean at 10 m in m/s, `from_deg` the direction it blows from,
    `gust` the peak at 10 m, `temp` in Celsius and `visibility` in metres.
    """

    ROUGHNESS = 0.5  # m, built-up area

    def __init__(self, keyframes, rng):
        self.frames = sorted(keyframes, key=lambda k: k["t"])
        self.rng = rng
        self.override = {}
        self._turb = {}
        self.update(0.0)

    def update(self, t):
        ks = self.frames
        ts = [k["t"] for k in ks]
        self.now = {f: float(np.interp(t, ts, [k[f] for k in ks])) for f in FIELDS if f != "from_deg"}
        angles = np.unwrap(np.radians([k["from_deg"] for k in ks]))
        self.now["from_deg"] = float(np.degrees(np.interp(t, ts, angles)) % 360)
        self.now.update(self.override)
        self.now["gust"] = max(self.now["gust"], self.now["wind"])
        a = math.radians(self.now["from_deg"])
        self._dir = np.array([-math.sin(a), -math.cos(a), 0.0])
        self._across = np.array([-self._dir[1], self._dir[0], 0.0])

    @property
    def air_density(self):
        return 101325.0 / (287.05 * (self.now["temp"] + 273.15))

    def mean_wind(self, z, roof=0.0):
        """Mean wind vector at height z. Below roof level the wind is sheltered."""
        z0 = self.ROUGHNESS
        speed = self.now["wind"] * math.log(max(z, 2.0) / z0) / math.log(10.0 / z0)
        if z < roof:
            speed *= 0.5 + 0.5 * z / roof
        return self._dir * speed

    def turbulence(self, key, z, airspeed, roof, dt):
        """Low-altitude Dryden-style gusts (first-order filters), rougher near rooftops."""
        h = np.clip(z * FT, 30.0, 1000.0)
        k = 0.177 + 0.000823 * h
        # The spread between gust and mean sets the vertical intensity; 3 sigma reaches the peak.
        sigma_w = max(self.now["gust"] - self.now["wind"], 0.1 * self.now["wind"]) / 3.0 * k ** 0.4
        if roof > 0 and z < 1.5 * roof:
            sigma_w *= 1.6
        sigma = np.array([sigma_w / k ** 0.4, sigma_w / k ** 0.4, sigma_w])
        length = np.array([h / k ** 1.2, h / k ** 1.2, h]) / FT
        decay = np.exp(-max(airspeed, 3.0) * dt / length)
        state = self._turb.get(key)
        if state is None:
            state = self.rng.normal(size=3)
        state = decay * state + np.sqrt(1 - decay ** 2) * self.rng.normal(size=3)
        self._turb[key] = state
        g = state * sigma
        return self._dir * g[0] + self._across * g[1] + np.array([0.0, 0.0, g[2]])
