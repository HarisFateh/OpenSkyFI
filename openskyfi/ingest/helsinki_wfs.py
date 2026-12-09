"""Helsinki WFS acquisition; retain provenance; fail closed on capped tiles."""
import datetime, hashlib, json
from math import isfinite
from pathlib import Path
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

URL="https://kartta.hel.fi/ws/geoserver/avoindata/wfs"
LAYER="avoindata:Rakennukset_alue"
CATALOGUE="https://avoindata.suomi.fi/data/en_GB/dataset/helsingin-rakennukset"
ATTRIBUTION="City of Helsinki, City Survey Services"

def write_json(path, obj):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False),encoding="utf-8")

def make_session():
    session=requests.Session()
    session.headers["User-Agent"]="OpenSkyFI-research/0.2"
    session.mount("https://",HTTPAdapter(max_retries=Retry(total=3,backoff_factor=1,status_forcelist=[429,500,502,503,504],allowed_methods=["GET"])))
    return session

def validate_bbox(bbox):
    if len(bbox)!=4 or not all(isfinite(x) for x in bbox) or not bbox[0]<bbox[2] or not bbox[1]<bbox[3]:
        raise ValueError("valid EPSG:3067 bbox required")

def download_helsinki(bbox, output, limit=500, session=None):
    validate_bbox(bbox)
    if not 1<=limit<=5000:
        raise ValueError("limit must be 1..5000")
    params={"service":"WFS","version":"1.0.0","request":"GetFeature","typeName":LAYER,
            "outputFormat":"application/json","srsName":"EPSG:4326",
            "bbox":",".join(map(str,bbox))+",EPSG:3067","maxFeatures":limit}
    r=(session or make_session()).get(URL,params=params,timeout=(15,90))
    r.raise_for_status()
    d=r.json()
    if d.get("type")!="FeatureCollection" or not isinstance(d.get("features"),list):
        raise ValueError("unexpected WFS payload")
    out=Path(output)
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_bytes(r.content)
    meta={"source_url":URL,"catalogue":CATALOGUE,"request_url":r.url,"layer":LAYER,
          "retrieved_at_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),
          "sha256":hashlib.sha256(r.content).hexdigest(),"feature_count":len(d["features"]),
          "limit":limit,"bbox_epsg3067":list(bbox),"possibly_truncated":len(d["features"])>=limit,
          "crs_requested":"EPSG:4326","attribution":ATTRIBUTION,
          "license_review":"Verify exact layer terms and attribution before redistribution"}
    write_json(out.with_suffix(out.suffix+".manifest.json"),meta)
    return meta

def split_bbox(bbox):
    x,y,X,Y=bbox
    a,b=(x+X)/2,(y+Y)/2
    return [(x,y,a,b),(a,y,X,b),(x,b,a,Y),(a,b,X,Y)]

def acquire_tiles(bbox, output_dir, limit=500, max_depth=3, max_requests=85, fetch=None):
    """Subdivide capped responses; deduplicate exact matches; report unresolved caps."""
    validate_bbox(bbox)
    if not 0<=max_depth<=5 or not 1<=max_requests<=341:
        raise ValueError("invalid request budget")
    directory=Path(output_dir)
    directory.mkdir(parents=True,exist_ok=True)
    if fetch is None:
        session=make_session()
        def fetch(box,path,lim):
            return download_helsinki(box,path,lim,session=session)
    queue=[(tuple(bbox),0,"root")]
    manifests=[]
    unresolved=[]
    features={}
    conflicts=set()
    while queue and len(manifests)<max_requests:
        box,depth,key=queue.pop(0)
        raw=directory/"tiles"/(key+".geojson")
        meta=fetch(box,raw,limit)
        manifests.append(meta)
        if meta["possibly_truncated"]:
            if depth<max_depth:
                queue.extend((child,depth+1,key+str(i)) for i,child in enumerate(split_bbox(box)))
            else:
                unresolved.append(key)
            continue
        for f in json.loads(raw.read_text(encoding="utf-8"))["features"]:
            fid=f.get("id")
            if fid is None:
                raise ValueError("missing stable source ID")
            fid=str(fid)
            if fid in features and features[fid]!=f:
                conflicts.add(fid)
            features.setdefault(fid,f)
    unresolved.extend(key for _,_,key in queue)
    complete=not unresolved and not conflicts and bool(features)
    report={"scope_bbox_epsg3067":list(bbox),"request_count":len(manifests),
            "feature_count":len(features),"unresolved_tiles":unresolved,
            "conflicting_ids":len(conflicts),"complete_within_requested_scope":complete,
            "snapshots":manifests,"scope_note":"Nonempty uncapped responses only; not proof of provider coverage or operational suitability."}
    write_json(directory/"acquisition_report.json",report)
    if complete:
        write_json(directory/"buildings.geojson",{"type":"FeatureCollection","features":list(features.values())})
    return report
