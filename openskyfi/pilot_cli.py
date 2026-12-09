import argparse,json
from pathlib import Path
from .ingest import download_helsinki, acquire_tiles, write_json
from .geometry import footprint_metrics
from .model import assess

def footprint_rows(data, crs, source_id):
    rows=[]
    seen=set()
    for f in data["features"]:
        fid=f.get("id")
        if fid is None or str(fid) in seen:
            raise ValueError("missing or duplicate source feature ID")
        seen.add(str(fid))
        row={"candidate_id":str(fid),"source_id":source_id,"candidate_type":"building_footprint_proxy"}
        try:
            row.update(footprint_metrics(f["geometry"],crs))
            row["geometry_status"]="computed"
        except (ValueError,TypeError,KeyError,AttributeError) as e:
            row["geometry_status"]="invalid"
            row["geometry_error"]=str(e)
        rows.append(row)
    return rows

def main():
    p=argparse.ArgumentParser(description="OpenSkyFI research prototype")
    sub=p.add_subparsers(dest="cmd",required=True)
    for cmd in ("fetch-helsinki","pilot-helsinki"):
        a=sub.add_parser(cmd)
        a.add_argument("--bbox",nargs=4,type=float,required=True)
        a.add_argument("--limit",type=int,default=500)
        if cmd=="fetch-helsinki":
            a.add_argument("--output",required=True)
        else:
            a.add_argument("--output-dir",required=True)
            a.add_argument("--max-depth",type=int,default=3)
            a.add_argument("--max-requests",type=int,default=85)
    a=sub.add_parser("footprints")
    a.add_argument("input");a.add_argument("output");a.add_argument("--crs",required=True);a.add_argument("--source-id",required=True)
    a=sub.add_parser("score");a.add_argument("input");a.add_argument("output")
    args=p.parse_args()
    if args.cmd=="fetch-helsinki":
        print(json.dumps(download_helsinki(args.bbox,args.output,args.limit),indent=2));return
    if args.cmd=="pilot-helsinki":
        directory=Path(args.output_dir)
        if directory.exists() and any(directory.iterdir()):
            p.error("pilot output directory must be new or empty")
        report=acquire_tiles(args.bbox,directory,args.limit,args.max_depth,args.max_requests)
        if not report["complete_within_requested_scope"]:
            p.exit(2,"Acquisition incomplete; inspect acquisition_report.json\n")
        rows=footprint_rows(json.loads((directory/"buildings.geojson").read_text()),"EPSG:4326","helsinki-pilot")
        write_json(directory/"footprint_metrics.json",rows)
        summary={"building_count":len(rows),"valid_geometry_count":sum(r["geometry_status"]=="computed" for r in rows),
                 "invalid_geometry_count":sum(r["geometry_status"]!="computed" for r in rows),
                 "request_count":report["request_count"],"roof_geometry_available":False,"operational_approval":False}
        write_json(directory/"summary.json",summary)
        print(json.dumps(summary,indent=2));return
    data=json.loads(Path(args.input).read_text())
    if args.cmd=="footprints":
        rows=footprint_rows(data,args.crs,args.source_id)
    else:
        rows=[{"candidate_id":r["candidate_id"],"scenario_id":r["scenario_id"],"data_origin":r["data_origin"],**assess(r["features"],r["gates"])} for r in data]
    write_json(args.output,rows)
    print(f"{len(rows)} records -> {args.output}")

if __name__=="__main__":
    main()
