import json
from openskyfi.citygml import extract_citygml

import pytest

CITYGML = """<?xml version="1.0" encoding="UTF-8"?>
<core:CityModel
 xmlns:core="http://www.opengis.net/citygml/2.0"
 xmlns:bldg="http://www.opengis.net/citygml/building/2.0"
 xmlns:gml="http://www.opengis.net/gml">
 <core:cityObjectMember>
  <bldg:Building gml:id="building-1">
   <bldg:boundedBy>
    <bldg:RoofSurface gml:id="roof-1">
     <bldg:lod2MultiSurface>
      <gml:MultiSurface><gml:surfaceMember>
       <gml:Polygon gml:id="roof-poly-1">
        <gml:exterior><gml:LinearRing>
         <gml:posList srsDimension="3">25497750 6676280 10 25497760 6676280 10 25497760 6676290 12 25497750 6676290 12 25497750 6676280 10</gml:posList>
        </gml:LinearRing></gml:exterior>
       </gml:Polygon>
      </gml:surfaceMember></gml:MultiSurface>
     </bldg:lod2MultiSurface>
    </bldg:RoofSurface>
   </bldg:boundedBy>
   <bldg:consistsOfBuildingPart>
    <bldg:BuildingPart gml:id="part-1">
     <bldg:boundedBy>
      <bldg:RoofSurface gml:id="roof-2">
       <bldg:lod2MultiSurface><gml:MultiSurface><gml:surfaceMember>
        <gml:Polygon gml:id="roof-poly-2">
         <gml:exterior><gml:LinearRing>
          <gml:posList srsDimension="3">25497750 6676280 8 25497760 6676280 8 25497760 6676290 8 25497750 6676290 8 25497750 6676280 8</gml:posList>
         </gml:LinearRing></gml:exterior>
        </gml:Polygon>
       </gml:surfaceMember></gml:MultiSurface></bldg:lod2MultiSurface>
      </bldg:RoofSurface>
     </bldg:boundedBy>
    </bldg:BuildingPart>
   </bldg:consistsOfBuildingPart>
  </bldg:Building>
 </core:cityObjectMember>
</core:CityModel>
"""


def test_extract_semantic_roofs_and_h3(tmp_path):
    source = tmp_path / "tiny.gml"
    source.write_text(CITYGML, encoding="utf-8")
    out = tmp_path / "out"
    manifest = extract_citygml(
        source, out, source_crs="EPSG:3879",
        h3_resolutions=(9,), planarity_tolerance_m=0.05,
    )

    assert manifest["counts"]["buildings"] == 1
    assert manifest["counts"]["building_parts"] == 1
    assert manifest["counts"]["roof_surfaces"] == 2
    assert manifest["counts"]["roof_polygons"] == 2
    assert manifest["counts"]["exported_roof_polygons"] == 2
    assert manifest["counts"]["exported_roof_polygons_3d"] == 2

    roof_3d = json.loads((out / "roof_polygons_3d.geojson").read_text())
    assert len(roof_3d["features"]) == 2
    first_position = roof_3d["features"][0]["geometry"]["coordinates"][0][0]
    assert len(first_position) == 3
    assert first_position[2] == pytest.approx(10.0)
    assert roof_3d["features"][0]["properties"]["vertical_crs"] == "N2000"

    surfaces = [json.loads(line) for line in (out / "roof_surfaces.jsonl").read_text().splitlines()]
    assert len(surfaces) == 2
    sloped = next(row for row in surfaces if row["source_roof_gml_id"] == "roof-1")
    flat = next(row for row in surfaces if row["source_roof_gml_id"] == "roof-2")
    assert sloped["roof_plan_area_m2"] == pytest.approx(100.0)
    assert sloped["roof_surface_area_3d_m2"] == pytest.approx((10400.0) ** 0.5, abs=0.001)
    assert sloped["median_roof_slope_deg"] == pytest.approx(11.3099, abs=0.01)
    assert flat["roof_plan_area_m2"] == pytest.approx(100.0)
    assert flat["roof_surface_area_3d_m2"] == pytest.approx(100.0)
    assert flat["median_roof_slope_deg"] == pytest.approx(0.0)

    h3_data = json.loads((out / "h3_roof_metrics_r9.json").read_text())
    assert len(h3_data["cells"]) >= 1
    assert sum(row["roof_polygon_count"] for row in h3_data["cells"]) == 2
    assert sum(row["building_count"] for row in h3_data["cells"]) == 1
    assert h3_data["does_not_establish_site_feasibility"] is True


def test_rejects_wrong_checksum(tmp_path):
    source = tmp_path / "tiny.gml"
    source.write_text(CITYGML, encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256"):
        extract_citygml(source, tmp_path / "out", expected_gml_sha256="bad")
