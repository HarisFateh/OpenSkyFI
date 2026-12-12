import importlib.util
from pathlib import Path
import json
from openskyfi.model import assess, WEIGHTS, GATES
spec=importlib.util.spec_from_file_location("builder",Path(__file__).resolve().parents[1]/"scripts"/"build_synthetic_dataset.py")
builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)

def test_reproducibility(tmp_path):
    a=builder.build(tmp_path/"a",32);b=builder.build(tmp_path/"b",32)
    assert a["sha256"]==b["sha256"]
    rows=[json.loads(x) for x in (tmp_path/"a"/"screening.jsonl").read_text().splitlines()]
    assert len(rows)==len({r["record_id"] for r in rows})==32
    assert all(r["data_origin"]=="synthetic_rule_test" and not r["operational_approval"] for r in rows)
    for r in rows:
        expected=assess({k:r["feature_"+k] for k in WEIGHTS},{k:r["gate_"+k] for k in GATES})
        assert all(r[k]==v for k,v in expected.items())
        assert (r["score"] is not None)==(r["profile"]=="complete")
