"""Build the Helsinki world file from the city's open data (CC BY 4.0).

Downloads buildings, streets, railways, parks and water from the city's map server
(kartta.hel.fi) and keeps the pages in --cache, so a second run is quick.

  --roofs  the OpenSkyFI Kalasatama CityGML roof preview, for measured heights
  --osm    optional OpenStreetMap .osm.pbf extract, only for tagged building heights (ODbL)

Needs: pip install shapely osmium
"""
from __future__ import annotations

import argparse
import json
import math
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from shapely import STRtree, make_valid
from shapely.geometry import LineString, MultiPolygon, Polygon, box, shape
from shapely.ops import unary_union

LAT0, LON0 = 60.1719, 24.9444
KY = 111_412.0  # metres per degree of latitude near 60 N
KX = 111_412.0 * math.cos(math.radians(LAT0)) * 1.0017  # ellipsoidal correction at 60 N
AREA = (-2900.0, -3300.0, 3300.0, 3900.0)  # metres around the origin
SERVER = "https://kartta.hel.fi/ws/geoserver/avoindata/wfs"
PAGE = 3000
FLOOR_M, ROOF_M, DEFAULT_M, SHED_M = 3.3, 2.0, 12.0, 4.0

ROAD_WIDTH = {"Päätie": 14, "Alueellinen kokoojakatu": 11, "Paikallinen kokoojakatu": 9, "Asuntokatu": 7}


def xy(lon, lat):
    return ((lon - LON0) * KX, (lat - LAT0) * KY)


def polygons(geom, smallest=12):
    geom = make_valid(geom)
    for part in getattr(geom, "geoms", [geom]):
        if isinstance(part, Polygon) and part.area > smallest:
            yield part
        elif isinstance(part, MultiPolygon):
            yield from (p for p in part.geoms if p.area > smallest)


def rings(poly, tol=0.4, smallest_hole=0.0):
    poly = poly.simplify(tol)
    holes = [r for r in poly.interiors if Polygon(r).area > smallest_hole]
    return [[[round(x, 1), round(y, 1)] for x, y in ring.coords[:-1]] for ring in [poly.exterior, *holes]]


def local(geometry):
    """GeoJSON geometry in longitude and latitude to a shape in local metres."""
    def walk(c):
        return list(xy(c[0], c[1])) if isinstance(c[0], (int, float)) else [walk(v) for v in c]
    return shape({"type": geometry["type"], "coordinates": walk(geometry["coordinates"])})


def layer(name, cache):
    """All features of one city map layer that touch the area, as (shape, properties)."""
    west, south = LON0 + AREA[0] / KX, LAT0 + AREA[1] / KY
    east, north = LON0 + AREA[2] / KX, LAT0 + AREA[3] / KY

    def page(start):
        path = cache / f"{name}-{start}.json"
        if not path.exists():
            query = {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": f"avoindata:{name}",
                     "outputFormat": "application/json", "srsName": "EPSG:4326", "count": PAGE, "startIndex": start,
                     "bbox": f"{west},{south},{east},{north},EPSG:4326"}
            with urllib.request.urlopen(f"{SERVER}?{urllib.parse.urlencode(query)}", timeout=90) as reply:
                path.write_bytes(reply.read())
        return json.loads(path.read_text(encoding="utf-8"))
    first = page(0)
    with ThreadPoolExecutor(3) as pool:
        rest = list(pool.map(page, range(PAGE, first["numberMatched"], PAGE)))
    features = {f["id"]: f for p in [first, *rest] for f in p["features"]}  # drops repeats between pages
    if len(features) != first["numberMatched"]:
        raise SystemExit(f"{name}: got {len(features)} of {first['numberMatched']} features; delete the cache and retry")
    return [(local(f["geometry"]), f["properties"]) for f in features.values() if f["geometry"]]


def height_of(props):
    floors = props.get("i_kerrlkm")
    if floors and 0 < floors < 60:
        return floors * FLOOR_M + ROOF_M, "from floor count"
    return (SHED_M if props.get("tyyppi") == "Talousrakennus" else DEFAULT_M), "assumed"


def tagged_heights(path):
    """Buildings with a height tag in an OpenStreetMap extract."""
    import osmium

    found = []

    class Heights(osmium.SimpleHandler):
        def area(self, a):
            if "building" not in a.tags or "height" not in a.tags:
                return
            try:
                h = float(a.tags["height"].lower().replace("m", "").replace(",", "."))
            except ValueError:
                return
            for ring in a.outer_rings():
                pts = [xy(n.lon, n.lat) for n in ring if n.location.valid()]
                if len(pts) >= 4:
                    found.extend((p, h, "tagged height") for p in polygons(Polygon(pts)))
    Heights().apply_file(str(path), locations=True)
    return found


def measured_heights(path):
    """Area-weighted roof height of each building in the CityGML roof preview."""
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    groups = defaultdict(list)
    for feature in data["features"]:
        ring = feature["geometry"]["coordinates"][0]
        p = feature["properties"]
        groups[p["building_key"]].append((local(feature["geometry"]), sum(c[2] for c in ring) / len(ring), p["plan_area_m2"]))
    for parts in groups.values():
        area = sum(a for _, _, a in parts) or 1
        yield unary_union([make_valid(p).buffer(0.05) for p, _, _ in parts]), sum(z * a for _, z, a in parts) / area, "measured roof"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--roofs", required=True)
    ap.add_argument("--osm")
    ap.add_argument("--cache", type=Path, default=Path("helsinki-cache"))
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    tile = box(*AREA)

    buildings = []
    for geom, props in layer("Rakennukset_alue_rekisteritiedot", args.cache):
        h, source = height_of(props)
        for poly in polygons(geom, 25):
            if tile.contains(poly.centroid):
                buildings.append({"h": h, "src": source, "poly": poly})
    # Better heights replace the estimate where outlines agree.
    tree = STRtree([b["poly"] for b in buildings])
    better = list(measured_heights(args.roofs)) + (tagged_heights(args.osm) if args.osm else [])
    for poly, h, source in better:
        for i in tree.query(poly):
            b = buildings[i]
            if h > 2 and b["poly"].intersection(poly).area > 0.5 * b["poly"].area:
                b["h"], b["src"] = h, source

    sea = [g for name in ("Maavesi_merialue", "Maavesi_muut_vesialueet") for g, _ in layer(name, args.cache)]
    water = [p for g in sea for p in polygons(make_valid(g).intersection(tile), 150)]
    green = [p for g, _ in layer("YLRE_Viheralue_alue", args.cache) for p in polygons(make_valid(g).intersection(tile), 300)]
    roads, rails = [], []
    for geom, props in layer("Liikennevaylat", args.cache):
        if props.get("paatyyppi") == "Katu" and "tunneli" not in (props.get("silta_alikulku") or ""):
            roads.append((ROAD_WIDTH.get(props.get("alatyyppi"), 6), geom))
    for geom, _ in layer("Seutukartta_liikenne_juna_rata", args.cache):
        rails.append((14, geom))

    def lines(items):
        for width, line in items:
            clipped = line.intersection(tile).simplify(1.5)
            for part in getattr(clipped, "geoms", [clipped]):
                if isinstance(part, LineString) and part.length > 8:
                    yield {"w": width, "p": [[round(x), round(y)] for x, y in part.coords]}

    credit = ["Map: City of Helsinki, CC BY 4.0"]
    if args.osm:
        credit.append("Some building heights © OpenStreetMap contributors, ODbL 1.0")
    world = {
        "name": "Helsinki",
        "origin": {"lat": LAT0, "lon": LON0, "kx": round(KX, 3), "ky": KY},
        "tiles": [list(AREA)],
        "attribution": credit,
        "buildings": [{"h": round(b["h"], 1), "src": b["src"], "rings": rings(b["poly"], 0.7, 40)} for b in buildings],
        "water": [rings(p, 2.0, 200) for p in water],
        "green": [rings(p, 2.0, 200) for p in green],
        "roads": list(lines(roads)),
        "rails": list(lines(rails)),
    }
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(world, handle, ensure_ascii=False, separators=(",", ":"))
    print(len(world["buildings"]), "buildings", dict(Counter(b["src"] for b in world["buildings"])))
    print("tallest", max(b["h"] for b in world["buildings"]), "m;", {k: len(world[k]) for k in ("water", "green", "roads", "rails")})


if __name__ == "__main__":
    main()
