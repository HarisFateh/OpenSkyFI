"""The static world: buildings, vertiports, quiet zones and routing.

Frame: local metres, x east, y north, z up from flat ground.
"""
from __future__ import annotations

import heapq
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

DATA = Path(__file__).parent / "data"
CELL = 4.0  # obstacle raster resolution, m


@dataclass
class Vertiport:
    id: str
    name: str
    x: float
    y: float
    pads: int = 2
    stands: int = 4
    heading: float = 0.0  # rotates the pad row, degrees anticlockwise from east

    def _place(self, dx, dy):
        a = math.radians(self.heading)
        return np.array([self.x + dx * math.cos(a) - dy * math.sin(a),
                         self.y + dx * math.sin(a) + dy * math.cos(a)])

    def pad(self, i):
        return self._place((i - (self.pads - 1) / 2) * 34.0, 12.0)

    def stand(self, i):
        return self._place((i - (self.stands - 1) / 2) * 17.0, -20.0)


@dataclass
class Zone:
    """A circular area that routes go around, for example for noise."""
    name: str
    x: float
    y: float
    radius: float


@dataclass
class World:
    name: str
    buildings: list
    vertiports: dict
    zones: list = field(default_factory=list)
    raw: dict = field(default_factory=dict)

    def __post_init__(self):
        self._rasterise()

    @classmethod
    def load(cls, name, vertiports, zones=()):
        path = Path(name) if str(name).endswith(".json") else DATA / f"{name}_world.json"
        raw = json.loads(path.read_text(encoding="utf-8"))
        ports = {v["id"]: Vertiport(**v) for v in vertiports}
        return cls(raw["name"], raw["buildings"], ports, [Zone(**z) for z in zones], raw)

    def _rasterise(self):
        pts = np.array([p for b in self.buildings for p in b["rings"][0]] or [[0.0, 0.0]], float)
        self._lo = pts.min(0) - CELL
        nx, ny = np.ceil((pts.max(0) + CELL - self._lo) / CELL).astype(int) + 1
        self._grid = np.zeros((nx, ny), np.float32)
        for b in self.buildings:
            ring = np.array(b["rings"][0], float)
            i0, j0 = ((ring.min(0) - self._lo) / CELL).astype(int)
            i1, j1 = ((ring.max(0) - self._lo) / CELL).astype(int) + 1
            gx, gy = np.meshgrid(np.arange(i0, i1), np.arange(j0, j1), indexing="ij")
            cx = self._lo[0] + (gx + 0.5) * CELL
            cy = self._lo[1] + (gy + 0.5) * CELL
            inside = np.zeros(cx.shape, bool)
            for r in b["rings"]:  # even-odd rule, so courtyards stay open
                r = np.array(r, float)
                for (ax, ay), (bx, by) in zip(r, np.roll(r, -1, 0)):
                    if ay == by:
                        continue
                    crosses = (ay > cy) != (by > cy)
                    inside ^= crosses & (cx < (bx - ax) * (cy - ay) / (by - ay) + ax)
            # walls thinner than a cell still count
            edge = np.vstack([a + (c - a) * np.linspace(0, 1, max(2, int(np.hypot(*(c - a)) / 2)))[:, None]
                              for a, c in zip(ring, np.roll(ring, -1, 0))])
            ei, ej = ((edge - self._lo) / CELL).astype(int).T
            self._grid[ei, ej] = np.maximum(self._grid[ei, ej], b["h"])
            block = self._grid[i0:i1, j0:j1]
            block[inside] = np.maximum(block[inside], b["h"])

    def height_at(self, x, y):
        """Building height under a point, 0 on open ground."""
        i, j = int((x - self._lo[0]) // CELL), int((y - self._lo[1]) // CELL)
        if 0 <= i < self._grid.shape[0] and 0 <= j < self._grid.shape[1]:
            return float(self._grid[i, j])
        return 0.0

    def max_height_near(self, x, y, radius):
        i, j = int((x - self._lo[0]) // CELL), int((y - self._lo[1]) // CELL)
        r = int(math.ceil(radius / CELL))
        if i + r < 0 or j + r < 0:
            return 0.0
        block = self._grid[max(i - r, 0):i + r + 1, max(j - r, 0):j + r + 1]
        return float(block.max()) if block.size else 0.0

    def route(self, start, end, margin=60.0):
        """Shortest horizontal path from start to end that stays outside every zone."""
        start, end = np.asarray(start, float), np.asarray(end, float)
        nodes = [start, end]
        for z in self.zones:
            r = (z.radius + margin) / math.cos(math.pi / 12)
            nodes += [np.array([z.x + r * math.cos(k * math.pi / 6), z.y + r * math.sin(k * math.pi / 6)])
                      for k in range(12)]

        def clear(a, b):
            for z in self.zones:
                c, d = np.array([z.x, z.y]), b - a
                t = np.clip(np.dot(c - a, d) / max(np.dot(d, d), 1e-9), 0, 1)
                if np.linalg.norm(a + t * d - c) < z.radius + margin - 1:
                    return False
            return True

        best, done, queue = {0: 0.0}, {}, [(0.0, 0, None)]
        while queue:
            cost, i, parent = heapq.heappop(queue)
            if i in done:
                continue
            done[i] = parent
            if i == 1:
                break
            for j in range(1, len(nodes)):
                if j in done:
                    continue
                c = cost + float(np.linalg.norm(nodes[j] - nodes[i]))
                if c < best.get(j, math.inf) and clear(nodes[i], nodes[j]):
                    best[j] = c
                    heapq.heappush(queue, (c, j, i))
        if 1 not in done:
            raise ValueError("no route clear of the quiet zones; is a vertiport inside one?")
        path, i = [], 1
        while i is not None:
            path.append(nodes[i])
            i = done[i]
        return path[::-1]
