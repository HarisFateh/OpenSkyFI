import json
from openskyfi.ingest import acquire_tiles, download_helsinki, write_json

def feature(fid):
    return {"type":"Feature","id":fid,"geometry":None,"properties":{}}

def test_wfs_mock(tmp_path):
    class Response:
        url="https://example.invalid/mock"
        content=b'{"type":"FeatureCollection","features":[]}'
        def raise_for_status(self): pass
        def json(self): return json.loads(self.content)
    class Session:
        def get(self,*a,**kw): return Response()
    path=tmp_path/"raw.geojson"
    m=download_helsinki([1,2,3,4],path,5,session=Session())
    assert path.exists() and path.with_suffix(".geojson.manifest.json").exists() and m["feature_count"]==0

def test_split_and_deduplicate(tmp_path):
    def fetch(box,path,limit):
        fs=[feature("a"),feature("b")] if path.stem=="root" else [feature("a")]
        write_json(path,{"type":"FeatureCollection","features":fs})
        return {"possibly_truncated":len(fs)>=limit}
    report=acquire_tiles([1,2,3,4],tmp_path,limit=2,max_depth=1,fetch=fetch)
    assert report["complete_within_requested_scope"] and report["feature_count"]==1 and report["request_count"]==5

def test_capped_fail_closed(tmp_path):
    def fetch(box,path,limit):
        write_json(path,{"type":"FeatureCollection","features":[feature("a")]})
        return {"possibly_truncated":True}
    report=acquire_tiles([1,2,3,4],tmp_path,limit=1,max_depth=0,fetch=fetch)
    assert not report["complete_within_requested_scope"] and not (tmp_path/"buildings.geojson").exists()

def test_request_budget(tmp_path):
    def fetch(box,path,limit):
        return {"possibly_truncated":True}
    report=acquire_tiles([1,2,3,4],tmp_path,max_requests=1,fetch=fetch)
    assert not report["complete_within_requested_scope"] and len(report["unresolved_tiles"])==4

def test_empty_is_not_complete(tmp_path):
    def fetch(box,path,limit):
        write_json(path,{"type":"FeatureCollection","features":[]})
        return {"possibly_truncated":False}
    assert not acquire_tiles([1,2,3,4],tmp_path,fetch=fetch)["complete_within_requested_scope"]
