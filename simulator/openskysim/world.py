"""The static world: buildings, vertiports, quiet zones and routing.

Frame: local metres, x east, y north, z up from flat ground.
"""
from __future__ import annotations

import functools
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


def rasterise(buildings):
    """Building heights on a grid: (lowest corner, heights)."""
    pts = np.array([p for b in buildings for p in b["rings"][0]] or [[0.0, 0.0]], float)
    lo = pts.min(0) - CELL
    nx, ny = np.ceil((pts.max(0) + CELL - lo) / CELL).astype(int) + 1
    grid = np.zeros((nx, ny), np.float32)
    for b in buildings:
        ring = np.array(b["rings"][0], float)
        i0, j0 = ((ring.min(0) - lo) / CELL).astype(int)
        i1, j1 = ((ring.max(0) - lo) / CELL).astype(int) + 1
        cx = (lo[0] + (np.arange(i0, i1) + 0.5) * CELL)[:, None, None]
        cy = (lo[1] + (np.arange(j0, j1) + 0.5) * CELL)[None, :, None]
        starts = np.vstack([np.array(r, float) for r in b["rings"]])
        ends = np.vstack([np.roll(np.array(r, float), -1, 0) for r in b["rings"]])
        ax, ay, bx, by = *starts.T, *ends.T
        # Even-odd rule over all rings at once, so courtyards stay open.
        rise = np.where(by == ay, 1.0, by - ay)
        crosses = ((ay > cy) != (by > cy)) & (cx < (bx - ax) * (cy - ay) / rise + ax)
        inside = crosses.sum(2) % 2 == 1
        block = grid[i0:i1, j0:j1]
        block[inside] = np.maximum(block[inside], b["h"])
        # Walls thinner than a cell still count.
        side = np.roll(ring, -1, 0) - ring
        n = np.maximum((np.hypot(*side.T) / 2).astype(int), 1) + 1
        which = np.repeat(np.arange(len(ring)), n)
        along = (np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)) / np.repeat(n - 1, n)
        ei, ej = ((ring[which] + side[which] * along[:, None] - lo) / CELL).astype(int).T
        grid[ei, ej] = np.maximum(grid[ei, ej], b["h"])
    return lo, grid


@functools.lru_cache(maxsize=4)
def _read(path):
    raw = json.loads(path.read_text(encoding="utf-8"))
    return raw, rasterise(raw["buildings"])


@dataclass
class World:
    name: str
    buildings: list
    vertiports: dict
    zones: list = field(default_factory=list)
    raw: dict = field(default_factory=dict)
    obstacles: tuple = None

    def __post_init__(self):
        self._lo, self._grid = self.obstacles or rasterise(self.buildings)

    @classmethod
    def load(cls, name, vertiports, zones=()):
        path = Path(name) if str(name).endswith(".json") else DATA / f"{name}_world.json"
        raw, obstacles = _read(path.resolve())
        ports = {v["id"]: Vertiport(**v) for v in vertiports}
        return cls(raw["name"], raw["buildings"], ports, [Zone(**z) for z in zones], raw, obstacles)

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
