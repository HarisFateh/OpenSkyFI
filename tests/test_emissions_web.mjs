import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {emissions} from "../docs/emissions.mjs";
const scenario=JSON.parse(readFileSync("examples/emissions_scenario.json","utf8"));
const js=emissions(scenario);
const py=JSON.parse(readFileSync(process.argv[2]??"outputs/emissions-parity.json","utf8"));
for(const field of ["revenue_aircraft_kwh","empty_repositioning_aircraft_kwh","total_grid_kwh",
 "electricity_consumption_co2_kg","electricity_lifecycle_co2e_kg","total_lifecycle_kg_co2e",
 "kg_co2e_per_passenger_km","displaced_ground_baseline_kg_co2e","net_vs_displaced_ground_kg_co2e"]){
 assert.ok(Math.abs(js[field]-py[field])<0.000002,field+": "+js[field]+" vs "+py[field]);
}
assert.equal(js.operational_approval,false);
let incomplete=structuredClone(scenario);delete incomplete.grid.lifecycle_co2e_g_per_kwh;
assert.equal(emissions(incomplete).total_lifecycle_kg_co2e,null);
console.log("Python/JavaScript lifecycle emissions parity passed");
