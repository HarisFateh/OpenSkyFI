"""Generate stable city-centre H3 reference polygons for the static site.

These cells are a *study neighbourhood*, NOT a municipal boundary or identified
vertiport locations. Runs during Pages build; publishes no personal/source data.
"""
import argparse,json
from pathlib import Path
import h3
from openskyfi.hexgrid import CITY_CENTRES,study_cells,cells_geojson

def build(out):
    target=Path(out);target.mkdir(parents=True,exist_ok=True)
    results={}
    for city,loc in CITY_CENTRES.items():
        results[city]={}
        for res in (8,9,10):
            origin=h3.latlng_to_cell(*loc,res)
            cells=study_cells(city,resolution=res,ring=12)
            geo=cells_geojson(city,cells)
            for f in geo["features"]:
                f["properties"]["ring_distance"]=h3.grid_distance(origin,f["id"])
                f["properties"]["center_latlon"]=list(h3.cell_to_latlng(f["id"]))
            geo["metadata"].update({"ring_max":12,"centre_latlon":list(loc),
                                     "does_not_identify_aviation_sites":True,
                                     "data_origin":"H3 geometry only; no observed suitability"})
            filename=city.lower().replace("ä","a").replace("ö","o")+"-r"+str(res)+".geojson"
            (target/filename).write_text(json.dumps(geo,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
            results[city][str(res)]=len(cells)
    (target/"index.json").write_text(json.dumps({"cells_per_city_resolution":results,
      "note":"H3 disk study context only; city administrative boundaries not represented."},indent=2)+"\n")
    return results

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--out",default="docs/data/hex")
    a=p.parse_args()
    print(json.dumps(build(a.out),indent=2,ensure_ascii=False))
