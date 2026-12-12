"""Deterministic screening regression benchmark, not empirical ML training data."""
import argparse, hashlib, json, random
from pathlib import Path
from openskyfi import __version__
from openskyfi.model import WEIGHTS, GATES, assess

SEED = 26012
PROFILES = ("complete", "missing_features", "unknown_gates", "failed_gate")
def records(count=1024, seed=SEED):
    if count < 4: raise ValueError("count >= 4")
    rng = random.Random(seed)
    for i in range(count):
        profile = PROFILES[i % len(PROFILES)]
        features = {k: round(rng.uniform(0, 1), 4) for k in WEIGHTS}
        gates = dict.fromkeys(GATES, "pass")
        if profile == "missing_features":
            for k in rng.sample(list(WEIGHTS), rng.randint(1, 7)): features[k] = None
        elif profile == "unknown_gates":
            for k in rng.sample(list(GATES), rng.randint(1, 5)): gates[k] = "unknown"
        elif profile == "failed_gate":
            gates[rng.choice(GATES)] = "fail"
            if i % 8 == 3: features[rng.choice(list(WEIGHTS))] = None
        a = assess(features, gates)
        yield {"record_id": f"syn-{i:06d}", "data_origin": "synthetic_rule_test",
               "profile": profile, "seed": seed, "model_version": __version__,
               **{"feature_"+k: v for k,v in features.items()},
               **{"gate_"+k: v for k,v in gates.items()}, **a}

def build(out, count=1024, seed=SEED):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    data = out/"screening.jsonl"
    content = "".join(json.dumps(r, sort_keys=True, allow_nan=False)+"\n" for r in records(count,seed))
    data.write_bytes(content.encode("utf-8"))
    manifest = {"schema_version":"1.0", "record_count":count, "seed":seed, "model_version":__version__,
                "data_origin":"synthetic_rule_test","sha256":hashlib.sha256(data.read_bytes()).hexdigest(),
                "profiles":list(PROFILES),"operational_approval":False}
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    card=Path(__file__).resolve().parents[1]/"datasets"/"synthetic"/"README.md"
    (out/"README.md").write_text(card.read_text(encoding="utf-8"),encoding="utf-8")
    license_file=Path(__file__).resolve().parents[1]/"LICENSE"
    (out/"LICENSE").write_bytes(license_file.read_bytes())
    return manifest

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--out",required=True);p.add_argument("--count",type=int,default=1024)
    args=p.parse_args();print(json.dumps(build(args.out,args.count),indent=2))
