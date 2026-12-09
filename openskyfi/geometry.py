"""Metric footprint proxies. Never infer usable rooftop area from them."""
from math import isfinite
from shapely.geometry import shape
from shapely.ops import transform
from pyproj import Transformer

def footprint_metrics(geojson_geometry, source_crs="EPSG:4326"):
    g=shape(geojson_geometry)
    if g.geom_type not in ("Polygon","MultiPolygon") or g.is_empty or not g.is_valid:
        raise ValueError("valid polygon required")
    metric=transform(Transformer.from_crs(source_crs,"EPSG:3067",always_xy=True).transform,g)
    if not all(isfinite(x) for x in metric.bounds) or metric.area<=0 or not metric.is_valid:
        raise ValueError("invalid metric geometry")
    return {"footprint_area_m2":round(metric.area,2),
            "footprint_perimeter_m":round(metric.length,2),
            "centroid_e3067":round(metric.centroid.x,2),
            "centroid_n3067":round(metric.centroid.y,2),
            "roof_usable_area_m2":None,"roof_slope_deg":None,"structural_capacity_kn_m2":None}
