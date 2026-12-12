import assert from "node:assert/strict";
import {assess,DEFAULT_WEIGHTS,GATES} from "../docs/model.mjs";
const passed=Object.fromEntries(GATES.map(k=>[k,"pass"]));
assert.equal(assess({},{}).score_upper_bound,100);
assert.equal(assess({},{}).score,null);
assert.equal(assess(Object.fromEntries(Object.keys(DEFAULT_WEIGHTS).map(k=>[k,.5])),passed).score,50);
assert.equal(assess({geometry:.8},{}).score_lower_bound,16);
assert.ok(Math.abs(assess({geometry:.8},{}).score_upper_bound-96)<1e-8);
assert.equal(assess({geometry:1},{planning:"fail"}).status,"excluded_under_scenario");
assert.throws(()=>assess({geometry:2},{}));
assert.throws(()=>assess({}, {},Object.fromEntries(Object.keys(DEFAULT_WEIGHTS).map(k=>[k,0]))));
console.log("Web screening regression tests passed");

// Cross-runtime validation against the deterministic Python-generated benchmark.
import {readFileSync} from "node:fs";
if(process.argv[2]){
 const rows=readFileSync(process.argv[2],"utf8").trim().split("\n").map(JSON.parse);
 assert.equal(rows.length,1024);
 for(const row of rows){
   const f=Object.fromEntries(Object.keys(DEFAULT_WEIGHTS).map(k=>[k,row["feature_"+k]]));
   const g=Object.fromEntries(GATES.map(k=>[k,row["gate_"+k]]));
   const a=assess(f,g);
   for(const k of ["status","missing_features","failed_gates","unresolved_gates","operational_approval"])assert.deepEqual(a[k],row[k]);
   for(const k of ["score","score_lower_bound","score_upper_bound","weighted_feature_coverage"]){
     if(row[k]===null)assert.equal(a[k],null);
     else assert.ok(Math.abs(a[k]-row[k])<=.00101,k+" "+row.record_id);
   }
 }
 console.log("Python/JavaScript parity checked across "+rows.length+" synthetic records");
}
