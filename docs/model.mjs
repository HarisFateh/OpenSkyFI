// Mirrors the Python research engine; inputs are normalised assumptions.
export const DEFAULT_WEIGHTS={geometry:20,noise:18,weather:13,mobility:18,environment:12,energy:9,economics:10};
export const GATES=["airspace","planning","structure_or_ground","obstacle_assessment","emergency_access"];
export const LABELS={geometry:"Physical geometry",noise:"Noise suitability",weather:"Weather suitability",mobility:"Mobility & demand",environment:"Environment",energy:"Energy & emissions",economics:"Economics",airspace:"Airspace",planning:"Land-use planning",structure_or_ground:"Structural / ground capacity",obstacle_assessment:"Obstacle assessment",emergency_access:"Emergency access"};
export function assess(features,gates,weights=DEFAULT_WEIGHTS){
 const keys=Object.keys(DEFAULT_WEIGHTS);
 if(Object.keys(weights).length!==keys.length||keys.some(k=>!Number.isFinite(weights[k])||weights[k]<0)||Object.keys(features).some(k=>!keys.includes(k))||Object.keys(gates).some(k=>!GATES.includes(k)))throw Error("Invalid input");
 if(Object.values(features).some(x=>x!=null&&(!Number.isFinite(x)||x<0||x>1))||Object.values(gates).some(x=>!["pass","fail","unknown"].includes(x)))throw Error("Invalid evidence");
 const total=keys.reduce((s,k)=>s+weights[k],0);if(total<=0)throw Error("Positive total weight required");
 let known=0,lo=0;for(const k of keys){if(features[k]!=null){known+=weights[k]/total;lo+=weights[k]/total*features[k];}}
 const missing=keys.filter(k=>features[k]==null),failed=GATES.filter(k=>gates[k]==="fail"),unresolved=GATES.filter(k=>(gates[k]??"unknown")==="unknown");
 const complete=known>=1-1e-8&&!failed.length&&!unresolved.length;
 const round=(v,n)=>Number(v.toFixed(n));
 return {status:failed.length?"excluded_under_scenario":complete?"screening_complete_not_approved":"requires_review",score:complete?round(lo*100,3):null,score_lower_bound:round(lo*100,3),score_upper_bound:round(Math.min(1,lo+1-known)*100,3),weighted_feature_coverage:round(known,6),missing_features:missing,failed_gates:failed,unresolved_gates:unresolved,operational_approval:false};
}
