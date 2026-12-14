import {assess,DEFAULT_WEIGHTS,LABELS} from "./model.mjs";
import {emissions} from "./emissions.mjs";
const $=id=>document.getElementById(id);
const keys=Object.keys(DEFAULT_WEIGHTS);
const cityList=["Helsinki","Espoo","Vantaa","Tampere","Turku","Oulu","Jyväskylä","Kuopio","Lahti","Vaasa","Rovaniemi","Lappeenranta","Seinäjoki","Joensuu"];
const slug=s=>s.toLowerCase().replaceAll("ä","a").replaceAll("ö","o");
const fmt=(v,n=1)=>v==null?"Not available":v.toFixed(n);
const clamp=v=>Math.max(0,Math.min(1,v));
let hmap=null,layer=null,cells=[],selected=null,caseData=null,loading=0;
let cache=new Map(),mode="demo",currentWeights={...DEFAULT_WEIGHTS},observed=new Map(),observationAvailable=false;
const spec=[
 ["mission.distance_km","Route length (km)",1,200,.5],
 ["mission.passengers","Passengers",0,6,1],
 ["mission.cruise_power_kw","Cruise power (kW)",0,700,5],
 ["mission.hover_minutes","Hover duration (min)",0,20,.5],
 ["mission.reposition_flights_per_revenue","Empty flights per revenue flight",0,3,.05],
 ["mission.charging_efficiency","Charging efficiency",.5,1,.01],
 ["grid.consumption_co2_g_per_kwh","Electricity CO₂ (g/kWh)",0,800,5],
 ["grid.lifecycle_co2e_g_per_kwh","Lifecycle electricity CO₂e (g/kWh)",0,1000,5],
 ["lifecycle.aircraft_embodied_kg_co2e","Aircraft manufacturing (kg CO₂e)",0,500000,1000],
 ["lifecycle.battery_embodied_kg_co2e","Battery manufacturing (kg CO₂e)",0,100000,1000],
 ["lifecycle.vertiport_embodied_kg_co2e","Vertiport construction (kg CO₂e)",0,10000000,10000],
 ["ground_reference.kg_co2e_per_passenger_km","Ground alternative (kg CO₂e/pkm)",0,1,.01]
];
function setVal(obj,path,val){const [a,b]=path.split(".");obj[a][b]=val;}
function initModel(){
 $("carbonControls").replaceChildren();
 for(const [path,label,min,max,step] of spec){
  const div=document.createElement("div"),lab=document.createElement("label"),inp=document.createElement("input"),out=document.createElement("output");
  const [a,b]=path.split(".");
  lab.textContent=label;inp.type="number";inp.min=min;inp.max=max;inp.step=step;inp.value=caseData[a][b]??0;inp.id="carbon-"+b;
  lab.htmlFor=inp.id;inp.setAttribute("aria-label",label);inp.dataset.path=path;
  div.append(lab,inp);$("carbonControls").append(div);
  inp.addEventListener("change",()=>{
   const value=Number(inp.value);
   if(inp.value===""||!Number.isFinite(value)||value<min||value>max||(path==="mission.passengers"&&!Number.isInteger(value))){
    $("carbonMessage").textContent="Invalid value: "+label;return;
   }
   setVal(caseData,path,value);
   $("carbonMessage").textContent="Illustrative model assumptions — not measured aircraft or grid data.";
   renderEmission();updateCells();
  });
 }
}
function renderEmission(){
 if(!caseData)return;
 try{
  const r=emissions(caseData);
  $("carbonOps").textContent=fmt(r.electricity_consumption_co2_kg,2)+" kg CO₂";
  $("carbonLca").textContent=fmt(r.total_lifecycle_kg_co2e,2)+" kg CO₂e";
  $("carbonPkm").textContent=fmt(r.kg_co2e_per_passenger_km,3)+" kg CO₂e/pkm";
  $("carbonNet").textContent=fmt(r.net_vs_displaced_ground_kg_co2e,2)+" kg CO₂e / trip";
  $("carbonGrid").textContent=fmt(r.total_grid_kwh,2)+" kWh / revenue departure (incl. repositioning)";
  $("carbonReserve").textContent=r.battery_energy_feasible_under_assumptions===null?"Not checked":r.battery_energy_feasible_under_assumptions?"Passes assumed energy reserve check":"Fails assumed energy reserve check";
  $("carbonMissing").textContent=r.missing_inputs.length?"Missing: "+r.missing_inputs.join(", "):"Complete inputs for illustrative model boundary; real-world validation pending.";
 }catch(e){$("carbonMessage").textContent="Check model inputs: "+e.message;}
}
function currentW(){const w={};for(const k of keys){const el=$("weight-"+k);w[k]=el?Number(el.value):DEFAULT_WEIGHTS[k];}return w;}
function entropy(features,weights){
 const values=keys.filter(k=>features[k]!=null&&weights[k]>0).map(k=>features[k]*weights[k]);
 const sum=values.reduce((a,b)=>a+b,0);
 if(sum<=0)return null;if(values.length<2)return 0;
 return -values.filter(v=>v>0).reduce((s,v)=>{const p=v/sum;return s+p*Math.log(p);},0)/Math.log(values.length);
}
function demoFeatures(cell){
 const [lon,lat]=cell.geometry.coordinates[0][0];
 const centre=cell.properties.ring_distance;
 const value=(a,b,c)=>clamp(.52+.28*Math.sin(lat*a+lon*b+c)+.1*Math.cos(centre/2+c));
 const f={geometry:value(7,3,1),noise:value(13,4,2),weather:value(4,5,4),mobility:value(11,7,5),environment:value(9,8,2),economics:value(5,9,5)};
 let carbon=null,intensity=null;
 if(caseData){
  try{
   const scenario=structuredClone(caseData);
   scenario.mission.distance_km=caseData.mission.distance_km+centre*.6;
   const r=emissions(scenario);
   intensity=r.kg_co2e_per_passenger_km;
   carbon=intensity==null?null:clamp(1-intensity/Math.max(.0001,Number($("carbonThreshold").value)||.7));
  }catch{}
 }
 f.energy=carbon;
 return {features:f,carbon_intensity:intensity};
}
function featureCell(f){
 if(mode!=="demo")return {status:"unassessed",score:null,coverage:0,entropy:null,intensity:null,features:{},observedCount:mode==="observed"?(observed.get(f.id)?.building_count??null):null};
 const d=demoFeatures(f);
 const a=assess(d.features,{},currentW());
 const h=entropy(d.features,currentW());
 const blend=Number($("hexEntropyBlend").value)/100;
 const priority=h==null?null:(1-blend)*a.score_lower_bound + blend*100*h;
 return {status:a.status,score:a.score_lower_bound,score_upper:a.score_upper_bound,priority,
  coverage:a.weighted_feature_coverage,entropy:h,intensity:d.carbon_intensity,features:d.features};
}
function color(c){
 if(mode==="unknown")return "#6b7984";
 if(mode==="observed"){
  if($("hexMetric").value!=="buildings"||c.observedCount==null)return "#6b7984";
  const max=Math.max(1,...Array.from(observed.values(),r=>r.building_count));
  const v=Math.log1p(c.observedCount)/Math.log1p(max);
  return v<.2?"#9b4942":v<.4?"#cf8953":v<.6?"#cfb26e":v<.8?"#5fa596":"#40cda9";
 }
 const overlay=$("hexMetric").value;
 const value=overlay==="entropy"?c.entropy:overlay==="coverage"?c.coverage:overlay==="priority"?c.priority==null?null:c.priority/100:overlay==="carbon"?c.intensity==null?null:1-clamp(c.intensity/1):overlay==="buildings"?null:c.score/100;
 if(value==null||!Number.isFinite(value))return "#6b7984";
 const v=clamp(value);
 return v<.2?"#9b4942":v<.4?"#cf8953":v<.6?"#cfb26e":v<.8?"#5fa596":"#40cda9";
}
function info(c){const p=c.properties;return (mode==="unknown"?"NO ASSESSMENT · ":mode==="observed"?"ACTUAL FOOTPRINT OBSERVATIONS · ":"SYNTHETIC SCENARIO · ")+p.cell_id+"<br>Ring "+p.ring_distance+" · H3 resolution "+p.h3_resolution;}
function detail(feature){
 selected=feature;
 const p=feature.properties,s=featureCell(feature);
 $("hexSelected").textContent="Cell "+p.cell_id+" · "+p.city_context+" · ring "+p.ring_distance;
 $("hexScore").textContent=s.score==null?"Not assessed":(fmt(s.score)+"–"+fmt(s.score_upper)+"/100 (illustrative)");
 $("hexBuildings").textContent=s.observedCount==null?"Unknown":s.observedCount+" (pilot)";
 $("hexEntropy").textContent=fmt(s.entropy,3);
 $("hexCoverage").textContent=fmt(s.coverage*100,1)+"%";
 $("hexCarbon").textContent=s.intensity==null?"Unknown":fmt(s.intensity,3)+" kg CO₂e/pkm (assumed)";
 $("hexEvidence").textContent=mode==="unknown"?"No observed cell-level features have been ingested. All gates and factors are unknown.":mode==="observed"?(s.observedCount==null?"No published observations for this cell; outside the bounded pilot is NOT zero buildings.":("City of Helsinki CC BY 4.0, bounded WFS footprint pilot: "+s.observedCount+" buildings assigned by polygon centroid. These are not verified sites; no airspace or roof suitability observations.")):("Synthetic feature values: "+keys.map(k=>LABELS[k]+" "+(s.features[k]==null?"unknown":fmt(s.features[k],2))).join(" · ")+". Aviation/structural gates are unknown.");
 $("hexStatus").textContent=mode==="unknown"?"Unknown evidence · no ranking":mode==="observed"?"Measured building counts only · no feasibility score":("Unverified demonstration · "+(s.status==="requires_review"?"gates need review":s.status));
}
function renderHexRanking(visible){
 const table=$("hexRanking");table.replaceChildren();
 let rows=[];
 if(mode==="demo"){
  rows=visible.map(f=>({f,c:featureCell(f)})).filter(r=>r.c.priority!=null);
  rows.sort((a,b)=>b.c.priority-a.c.priority);
  $("hexRankingNote").textContent="Top 15 synthetic priority cells. The score is a modelling illustration, not site suitability.";
 }else if(mode==="observed"){
  rows=visible.map(f=>({f,c:featureCell(f)})).filter(r=>r.c.observedCount!=null);
  rows.sort((a,b)=>b.c.observedCount-a.c.observedCount);
  $("hexRankingNote").textContent="Largest observed footprint counts in the bounded Helsinki pilot; this is NOT a vertiport ranking.";
 }else{
  $("hexRankingNote").textContent="No feature observations. A defensible suitability ranking cannot be computed.";
 }
 for(const x of rows.slice(0,15)){
  const tr=document.createElement("tr"),button=document.createElement("button"),td=document.createElement("td");
  button.textContent=x.f.id;button.addEventListener("click",()=>{
   detail(x.f);
   if(hmap){const p=x.f.properties.center_latlon;if(p)hmap.panTo(p);}
  });
  td.append(button);tr.append(td);
  const c=x.f.properties.center_latlon??[];
  for(const val of [
    c.length?fmt(c[0],4)+", "+fmt(c[1],4):"n/a",
    mode==="demo"?fmt(x.c.priority):"Not ranked",
    fmt(x.c.entropy,3),
    mode==="demo"?fmt(x.c.coverage*100)+"% (assumed)":"Not assessed",
    x.c.observedCount??"Unknown"
  ]){const cell=document.createElement("td");cell.textContent=String(val);tr.append(cell);}
  table.append(tr);
 }
 if(!rows.length){const tr=document.createElement("tr"),td=document.createElement("td");td.colSpan=6;td.textContent="No comparable values available.";tr.append(td);table.append(tr);}
}
function renderHexWeights(){
 const root=$("hexWeights");root.replaceChildren();
 for(const k of keys){
  const box=document.createElement("div"),row=document.createElement("div"),label=document.createElement("label"),out=document.createElement("output"),slider=document.createElement("input");
  row.className="between";label.textContent=LABELS[k];slider.type="range";slider.min="0";slider.max="100";slider.step="1";
  const original=$("weight-"+k);slider.value=original?.value??DEFAULT_WEIGHTS[k];out.textContent=slider.value;
  row.append(label,out);box.append(row,slider);root.append(box);
  slider.addEventListener("input",()=>{
   out.textContent=slider.value;
   const source=$("weight-"+k);if(source){source.value=slider.value;source.dispatchEvent(new Event("input",{bubbles:true}));}
   else updateCells();
  });
 }
}
function updateCells(){
 if(!cells.length)return;
 const visible=cells.filter(f=>f.properties.ring_distance<=Number($("hexRings").value));
 $("hexCount").textContent=visible.length+" H3 cells displayed (study-area context, not sites)";
 $("hexLegend").textContent=mode==="unknown"?"Grey: no observed evidence":mode==="observed"?(observationAvailable?"City of Helsinki CC BY 4.0 · green = more observed buildings; grey = not observed (NOT zero)":"No real hex aggregate available from the current site build"):$("hexMetric").selectedOptions[0].textContent+" · red = lower · green = higher · synthetic";
 if(layer&&hmap)hmap.removeLayer(layer);
 const display=visible.map(f=>({...f,properties:{...f.properties,...featureCell(f)}}));
 if(hmap&&globalThis.L){
  layer=L.geoJSON({type:"FeatureCollection",features:display},{
   style:f=>({color:"#10302c",weight:.65,fillColor:color(f.properties),fillOpacity:.75}),
   onEachFeature:(f,l)=>{l.bindTooltip(info(f),{direction:"top"});l.on("click",()=>detail(f));}
  }).addTo(hmap);
  hmap.fitBounds(layer.getBounds(),{padding:[12,12]});
 }
 if(selected&&visible.some(f=>f.id===selected.id))detail(selected);
 else if(visible[0])detail(visible[0]);
 $("hexExport").disabled=!visible.length;
 renderHexRanking(visible);
}
async function loadHex(){
 const city=$("hexCity").value,res=Number($("hexResolution").value),seq=++loading;
 $("hexCount").textContent="Loading canonical H3 geometry…";
 const filename="data/hex/"+slug(city)+"-r"+res+".geojson";
 try{
  if(!cache.has(filename)){
   const r=await fetch(filename);if(!r.ok)throw Error("HTTP "+r.status);
   const v=await r.json();if(v.type!=="FeatureCollection"||!v.metadata?.does_not_identify_aviation_sites)throw Error("Unexpected H3 study grid");
   cache.set(filename,v);
  }
  if(seq!==loading)return;
  cells=cache.get(filename).features;
  observed=new Map();observationAvailable=false;
  if(city==="Helsinki"){
   try{
    const obs=await fetch("data/observed/helsinki-hex-obs-r"+res+".json");
    if(obs.ok){
     const payload=await obs.json();
     if(payload.data_origin==="real_derived_footprint"&&payload.license==="CC-BY-4.0"&&payload.h3_resolution===res){
      observed=new Map(payload.cells.map(x=>[x.cell_id,x]));
      observationAvailable=true;
     }
    }
   }catch{}
  }
  if(seq!==loading)return;
  selected=null;
  updateCells();
 }catch(e){cells=[];$("hexCount").textContent="H3 geometry unavailable: "+e.message+". Run Pages build workflow.";if(layer&&hmap)hmap.removeLayer(layer);}
}
function init(){
 cityList.forEach(c=>{const e=document.createElement("option");e.value=c;e.textContent=c;$("hexCity").append(e);});
 if(globalThis.L){
  hmap=L.map("hexMap",{preferCanvas:true}).setView([63,25],5);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",{maxZoom:17,attribution:'© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'}).addTo(hmap);
 }else $("hexMap").textContent="The mapping library is unavailable. Use the download when the static H3 data loads.";
 $("hexMode").addEventListener("change",e=>{mode=e.target.value;selected=null;if(mode==="observed")$("hexMetric").value="buildings";else if($("hexMetric").value==="buildings")$("hexMetric").value="score";updateCells();});
 $("hexEntropyBlend").addEventListener("input",()=>{$("hexEntropyBlendOut").textContent=$("hexEntropyBlend").value+"%";updateCells();});
 for(const id of ["hexCity","hexResolution"]){$(id).addEventListener("change",loadHex);}
 for(const id of ["hexMetric","hexRings","carbonThreshold"]){$(id).addEventListener("change",updateCells);}
 $("hexExport").addEventListener("click",()=>{
  const visible=cells.filter(f=>f.properties.ring_distance<=Number($("hexRings").value));
  const result={type:"FeatureCollection",metadata:{city_context:$("hexCity").value,
   h3_resolution:Number($("hexResolution").value),ring_max:Number($("hexRings").value),
   data_origin:mode==="demo"?"synthetic_demonstration":mode==="observed"?"real_derived_footprint_aggregate":"unassessed_h3_geometry",
   source_attribution:mode==="observed"?"City of Helsinki, City Survey Services (CC BY 4.0)":null,
   suitability_labels_are_real:false,operational_approval:false,
   study_area_is_municipality_boundary:false,weight_profile:currentW(),
   emission_inputs:mode==="demo"?caseData:null},
   features:visible.map(f=>({...f,properties:{...f.properties,...featureCell(f),features:mode==="demo"?featureCell(f).features:{},observed_building_count:mode==="observed"?(observed.get(f.id)?.building_count??null):null}}))};
  const url=URL.createObjectURL(new Blob([JSON.stringify(result)],{type:"application/geo+json"})),a=document.createElement("a");
  a.href=url;a.download="openskyfi-"+slug($("hexCity").value)+"-h3-r"+$("hexResolution").value+"-"+mode+".geojson";a.click();
  setTimeout(()=>URL.revokeObjectURL(url),2000);
 });
 for(const id of ["weights","preset","resetWeights"]){
  $(id)?.addEventListener(id==="weights"?"input":"click",()=>setTimeout(()=>{if(id!=="weights")renderHexWeights();updateCells();},0));
 }
 $("preset")?.addEventListener("change",()=>setTimeout(()=>{renderHexWeights();updateCells();},0));
 for(const id of ["hexRings","hexMetric"]){$(id).addEventListener("input",updateCells);}
 renderHexWeights();loadHex();
 fetch("data/emissions-example.json").then(r=>r.json()).then(data=>{caseData=data;initModel();renderEmission();updateCells();})
 .catch(e=>{$("carbonMessage").textContent="Emission scenario failed to load: "+e.message;});
}
init();
