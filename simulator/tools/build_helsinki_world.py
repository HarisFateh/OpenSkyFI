"""Build the Helsinki world file from open data.

Inputs
  --osm    any OpenStreetMap .osm.pbf extract (ODbL). The committed world uses the
           small central Helsinki extract shipped inside the `pyrosm` package.
  --roofs  the OpenSkyFI Kalasatama CityGML roof preview (City of Helsinki, CC BY 4.0).

Needs: pip install osmium shapely
"""
from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict

import osmium
from shapely import make_valid
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box, shape
from shapely.ops import linemerge, polygonize, unary_union

LAT0, LON0 = 60.1719, 24.9444
KY = 111_412.0  # metres per degree of latitude near 60 N
KX = 111_412.0 * math.cos(math.radians(LAT0)) * 1.0017  # ellipsoidal correction at 60 N
FLOOR_M, ROOF_M, DEFAULT_M = 3.3, 2.0, 18.0
ROADS = {"motorway": 14, "trunk": 13, "primary": 12, "secondary": 10, "tertiary": 8,
         "residential": 6, "unclassified": 6, "pedestrian": 6}


def xy(lon, lat):
    return ((lon - LON0) * KX, (lat - LAT0) * KY)


def polygons(geom):
    geom = make_valid(geom)
    for part in getattr(geom, "geoms", [geom]):
        if isinstance(part, Polygon) and part.area > 12:
            yield part
        elif isinstance(part, MultiPolygon):
            yield from (p for p in part.geoms if p.area > 12)


def rings(poly, tol=0.4):
    poly = poly.simplify(tol)
    return [[[round(x, 1), round(y, 1)] for x, y in ring.coords[:-1]]
            for ring in [poly.exterior, *poly.interiors]]


def number(text):
    try:
        return float(str(text).lower().replace("m", "").replace(",", ".").strip())
    except ValueError:
        return None


def height_of(tags):
    value = number(tags.get("height")) if "height" in tags else None
    if value and value > 1:
        return value, "tagged height"
    levels = number(tags.get("building:levels")) if "building:levels" in tags else None
    if levels and levels > 0:
        return levels * FLOOR_M + ROOF_M, "from floor count"
    return DEFAULT_M, "assumed"


class Extract(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.buildings, self.greens, self.waters = [], [], []
        self.roads, self.rails, self.coast = [], [], []

    def way(self, w):
        t = w.tags
        kind = t.get("highway")
        wanted = kind in ROADS or t.get("railway") in ("rail", "tram") or t.get("natural") == "coastline"
        if not wanted:
            return
        pts = [xy(n.lon, n.lat) for n in w.nodes if n.location.valid()]
        if len(pts) < 2:
            return
        if t.get("natural") == "coastline":
            run = []
            for n in w.nodes:  # an extract drops nodes outside its box: split the line there
                if n.location.valid():
                    run.append(xy(n.lon, n.lat))
                    continue
                if len(run) > 1:
                    self.coast.append(LineString(run))
                run = []
            if len(run) > 1:
                self.coast.append(LineString(run))
        elif t.get("tunnel") in ("yes", "building_passage"):
            return
        elif kind in ROADS:
            self.roads.append((ROADS[kind], LineString(pts)))
        elif t.get("railway") == "rail":
            self.rails.append(LineString(pts))

    def area(self, a):
        t = a.tags
        building = "building" in t and t["building"] != "no"
        green = t.get("leisure") in ("park", "garden", "pitch") or t.get("landuse") in ("grass", "forest")
        water = t.get("natural") == "water"
        if not (building or green or water) or t.get("location") == "underground":
            return
        parts = []
        for outer in a.outer_rings():
            shell = [xy(n.lon, n.lat) for n in outer if n.location.valid()]
            holes = [[xy(n.lon, n.lat) for n in inner if n.location.valid()] for inner in a.inner_rings(outer)]
            if len(shell) >= 4:
                parts.append(Polygon(shell, [h for h in holes if len(h) >= 4]))
        for part in parts:
            for poly in polygons(part):
                if building:
                    h, source = height_of(t)
                    self.buildings.append({"name": t.get("name"), "h": round(h, 1), "src": source, "poly": poly})
                else:
                    (self.greens if green else self.waters).append(poly)


def reach_edge(tile, line):
    """Extend an open coastline to the tile edge, where the extract cut it off."""
    pts = list(line.coords)
    if pts[0] == pts[-1]:
        return line
    ends = []
    for x, y in (pts[0], pts[-1]):
        edge = tile.exterior.interpolate(tile.exterior.project(Point(x, y)))
        away = math.hypot(edge.x - x, edge.y - y) or 1.0
        ends.append((edge.x + (edge.x - x) / away, edge.y + (edge.y - y) / away))
    return LineString([ends[0], *pts, ends[1]])


def sea_polygons(tile, coast):
    """Cut the tile along the coastline. OSM coastlines keep water on their right."""
    if not coast:
        return []
    coast = [joined for joined in getattr(linemerge(coast), "geoms", [linemerge(coast)])]
    coast = [reach_edge(tile, c) for c in coast]
    lines = unary_union([tile.exterior, *[c.intersection(tile) for c in coast]])
    sea = []
    for cell in polygonize(lines):
        votes = 0.0
        for line in coast:
            for a, b in zip(line.coords[:-1], line.coords[1:]):
                dx, dy = b[0] - a[0], b[1] - a[1]
                size = math.hypot(dx, dy)
                if size < 1:
                    continue
                mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
                right = Point(mx + dy / size * 0.3, my - dx / size * 0.3)
                left = Point(mx - dy / size * 0.3, my + dx / size * 0.3)
                votes += size * (cell.contains(right) - cell.contains(left))
        if votes > 0:
            sea.append(cell)
    return sea


def roofs(path):
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    groups = defaultdict(list)
    for feature in data["features"]:
        geom = shape(feature["geometry"])
        ring = [xy(c[0], c[1]) for c in geom.exterior.coords]
        z = [c[2] for c in geom.exterior.coords]
        p = feature["properties"]
        groups[p["building_key"]].append((Polygon(ring), sum(z) / len(z), p["plan_area_m2"]))
    for parts in groups.values():
        area = sum(a for _, _, a in parts) or 1
        h = sum(z * a for _, z, a in parts) / area
        merged = unary_union([make_valid(p).buffer(0.05) for p, _, _ in parts])
        for poly in polygons(merged):
            if h > 2:
                yield {"name": None, "h": round(h, 1), "src": "measured roof", "poly": poly}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--osm", required=True)
    ap.add_argument("--roofs", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    header = osmium.io.Reader(args.osm).header().box()
    x0, y0 = xy(header.bottom_left.lon, header.bottom_left.lat)
    x1, y1 = xy(header.top_right.lon, header.top_right.lat)
    tile = box(x0, y0, x1, y1)
    ex = Extract()
    ex.apply_file(args.osm, locations=True)

    buildings = [b for b in ex.buildings if b["poly"].intersects(tile)]
    measured = [b for b in roofs(args.roofs) if not tile.contains(b["poly"].centroid)]
    buildings += measured
    sea = sea_polygons(tile, ex.coast)
    water = [p for g in sea + [w.intersection(tile) for w in ex.waters] for p in polygons(g)]
    green = [p for g in ex.greens for p in polygons(g.intersection(tile))]

    def lines(items):
        for width, line in items:
            clipped = line.intersection(tile).simplify(0.8)
            for part in getattr(clipped, "geoms", [clipped]):
                if isinstance(part, LineString) and part.length > 4:
                    yield {"w": width, "p": [[round(x, 1), round(y, 1)] for x, y in part.coords]}

    world = {
        "name": "Central Helsinki",
        "origin": {"lat": LAT0, "lon": LON0, "kx": round(KX, 3), "ky": KY},
        "tiles": [[round(v, 1) for v in (x0, y0, x1, y1)]],
        "attribution": [
            "Buildings, streets and water © OpenStreetMap contributors, ODbL 1.0",
            "Kalasatama roofs: City of Helsinki 2019 CityGML, CC BY 4.0",
        ],
        "buildings": [{"name": b["name"], "h": b["h"], "src": b["src"], "rings": rings(b["poly"])} for b in buildings],
        "water": [rings(p, 1.0) for p in water],
        "green": [rings(p, 1.0) for p in green],
        "roads": list(lines(ex.roads)),
        "rails": list(lines([(3, r) for r in ex.rails])),
    }
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(world, handle, ensure_ascii=False, separators=(",", ":"))
    print(len(world["buildings"]), "buildings", dict(Counter(b["src"] for b in world["buildings"])))
    print("tallest", max(b["h"] for b in world["buildings"]), "m; water", round(sum(p.area for p in water)), "m2")


if __name__ == "__main__":
    main()
