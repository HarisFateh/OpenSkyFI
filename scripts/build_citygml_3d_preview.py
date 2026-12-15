from __future__ import annotations

import argparse
import copy
import json
import math
from pathlib import Path
from statistics import median


def positions(value):
    if not isinstance(value, list):
        return
    if len(value) >= 3 and all(isinstance(v, (int, float)) for v in value[:3]):
        yield value
        return
    for child in value:
        yield from positions(child)


def feature_centre(feature):
    props = feature.get("properties") or {}
    lon = props.get("centroid_lon")
    lat = props.get("centroid_lat")
    if isinstance(lon, (int, float)) and isinstance(lat, (int, float)):
        return float(lon), float(lat)
    coords = list(positions((feature.get("geometry") or {}).get("coordinates", [])))
    if not coords:
        return None
    return (
        sum(point[0] for point in coords) / len(coords),
        sum(point[1] for point in coords) / len(coords),
    )


def main():
    parser = argparse.ArgumentParser(
        description="Build a small browser-ready sample from 3D Helsinki CityGML roof polygons."
    )
    parser.add_argument("--input", required=True, help="roof_polygons_3d.geojson from the CityGML extraction")
    parser.add_argument(
        "--output",
        default="docs/data/kalasatama_roofs_preview_3d.geojson",
        help="Output GeoJSON path inside the OpenSkyFI repository",
    )
    parser.add_argument("--max-features", type=int, default=600)
    args = parser.parse_args()

    if args.max_features < 1 or args.max_features > 5000:
        raise SystemExit("--max-features must be between 1 and 5000")

    source = Path(args.input)
    payload = json.loads(source.read_text(encoding="utf-8"))
    features = payload.get("features", [])
    candidates = []
    centres = []

    for feature in features:
        geometry = feature.get("geometry") or {}
        coords = list(positions(geometry.get("coordinates", [])))
        if not coords:
            continue
        centre = feature_centre(feature)
        if centre is None:
            continue
        candidates.append((feature, centre))
        centres.append(centre)

    if not candidates:
        raise SystemExit(
            "No 3D coordinates found. Re-run the updated CityGML extraction first."
        )

    centre_lon = median(point[0] for point in centres)
    centre_lat = median(point[1] for point in centres)
    cos_lat = math.cos(math.radians(centre_lat))

    def distance(item):
        lon, lat = item[1]
        dx = (lon - centre_lon) * 111320.0 * cos_lat
        dy = (lat - centre_lat) * 111320.0
        return dx * dx + dy * dy

    candidates.sort(key=distance)
    selected = []
    for rank, (feature, _) in enumerate(candidates[:args.max_features], start=1):
        item = copy.deepcopy(feature)
        item.setdefault("properties", {})
        item["properties"]["preview_rank"] = rank
        item["properties"]["preview_only"] = True
        selected.append(item)

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    result = {
        "type": "FeatureCollection",
        "name": "OpenSkyFI Kalasatama 3D roof geometry preview",
        "metadata": {
            "dataset": "Helsinki Kalasatama semantic CityGML roof geometry pilot",
            "source_vintage": "2019-03-26",
            "source_crs": "EPSG:3879",
            "vertical_crs": "N2000",
            "source_license": "CC-BY-4.0",
            "attribution": "City of Helsinki",
            "selection": "Features nearest to the median roof centroid",
            "preview_features": len(selected),
            "source_features_with_3d_coordinates": len(candidates),
            "preview_only": True,
            "operational_approval": False,
            "limitations": [
                "Kalasatama 2019 pilot only; not a citywide inventory.",
                "The preview contains semantic roof surfaces, not complete building solids.",
                "Roof geometry does not establish structural load capacity or safe landing area.",
                "Airspace, obstacle clearance, ownership, access, noise and regulatory checks are separate.",
                "The animated route on the website is illustrative, not a flight plan.",
            ],
        },
        "features": selected,
    }
    output.write_text(
        json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    print("3D preview written:", output)
    print("3D source features:", len(candidates))
    print("Preview roof polygons:", len(selected))
    print("Output size (MiB):", round(output.stat().st_size / (1024 * 1024), 3))
    print("Attribution: City of Helsinki · CC BY 4.0 · 2019 CityGML")


if __name__ == "__main__":
    main()
