// Browser representation of the transparent research model in openskyfi/emissions.py.
// Assumptions only; not an audited life-cycle assessment.
const num=(d,k,def=null)=>{const v=d[k]??def;if(typeof v!=="number"||!Number.isFinite(v)||v<0)throw Error(k+" must be nonnegative and finite");return v;};
const positive=(d,k,def=null)=>{const v=num(d,k,def);if(!v)throw Error(k+" must be positive");return v;};
const frac=(d,k,def=null,strict=false)=>{const v=num(d,k,def);if(v>1||(strict&&v>=1))throw Error("Invalid fraction "+k);return v;};
export function emissions(s){
 const m=s.mission,g=s.grid,l=s.lifecycle??{},ref=s.ground_reference??{};
 const distance=positive(m,"distance_km"),speed=positive(m,"cruise_speed_kmh"),people=num(m,"passengers");
 if(!Number.isInteger(people))throw Error("passengers must be integer");
 const calc=km=>{
  const cruiseH=km/speed;
  const seg={cruise:cruiseH*num(m,"cruise_power_kw"),hover:num(m,"hover_minutes")/60*num(m,"hover_power_kw"),
   climb:num(m,"climb_minutes")/60*num(m,"climb_power_kw"),
   descent:num(m,"descent_minutes")/60*num(m,"descent_power_kw"),
   taxi:num(m,"taxi_minutes")/60*num(m,"taxi_power_kw")};
  const h=cruiseH+(num(m,"hover_minutes")+num(m,"climb_minutes")+num(m,"descent_minutes")+num(m,"taxi_minutes")+num(m,"turnaround_minutes"))/60;
  seg.auxiliary=h*num(m,"auxiliary_power_kw");
  return Object.values(seg).reduce((a,b)=>a+b,0);
 };
 const revenue=calc(distance),ratio=num(m,"reposition_flights_per_revenue",0);
 const reposition=calc(num(m,"reposition_distance_km",distance));
 const eta=frac(m,"charging_efficiency");if(!eta)throw Error("charging_efficiency must exceed 0");
 const reserve=frac(m,"reserve_fraction",0,true),battery=m.usable_battery_kwh;
 const site=num(m,"site_kwh_per_departure",0),departures=1+ratio;
 const gridKwh=(revenue+ratio*reposition)/eta + site*departures;
 let op,life;
 if(Array.isArray(g.charging_profile)){
  const profile=g.charging_profile;
  if(!profile.length)throw Error("Empty charging profile");
  let weight=0;op=0;life=0;
  let complete=true;
  for(const seg of profile){
   const f=frac(seg,"energy_fraction");weight+=f;op+=f*num(seg,"consumption_co2_g_per_kwh");
   if(seg.lifecycle_co2e_g_per_kwh==null)complete=false;
   else life+=f*num(seg,"lifecycle_co2e_g_per_kwh");
  }
  if(Math.abs(weight-1)>1e-6)throw Error("Charging shares must sum to 1");
  if(!complete)life=null;
 }else{
  op=num(g,"consumption_co2_g_per_kwh");
  life=g.lifecycle_co2e_g_per_kwh==null?null:num(g,"lifecycle_co2e_g_per_kwh");
 }
 const embodied=(key,lifeKey)=>l[key]==null&&l[lifeKey]==null?null:departures*num(l,key)/positive(l,lifeKey);
 const body={
  aircraft_kg_co2e:embodied("aircraft_embodied_kg_co2e","aircraft_lifetime_departures"),
  battery_kg_co2e:embodied("battery_embodied_kg_co2e","battery_lifetime_departures"),
  vertiport_kg_co2e:embodied("vertiport_embodied_kg_co2e","vertiport_lifetime_departures"),
  maintenance_kg_co2e:l.maintenance_kg_co2e_per_departure==null?null:departures*num(l,"maintenance_kg_co2e_per_departure"),
  ground_access_kg_co2e:l.ground_access_kg_co2e_per_revenue==null?null:num(l,"ground_access_kg_co2e_per_revenue")
 };
 const operational=gridKwh*op/1000,lifecycleElectricity=life==null?null:gridKwh*life/1000;
 const known=lifecycleElectricity!=null&&Object.values(body).every(x=>x!=null);
 const total=known?lifecycleElectricity+Object.values(body).reduce((a,b)=>a+b,0):null;
 let baseline=null;
 if(Object.keys(ref).length){
  if(people<=0)throw Error("passenger baseline only");
  baseline=positive(ref,"ground_distance_km")*people*num(ref,"kg_co2e_per_passenger_km")*frac(ref,"displaced_ground_trip_fraction",1);
 }
 const round=n=>n==null?null:Number(n.toFixed(6));
 return {
  revenue_aircraft_kwh:round(revenue),
  empty_repositioning_aircraft_kwh:round(ratio*reposition),
  total_grid_kwh:round(gridKwh),
  electricity_consumption_co2_kg:round(operational),
  electricity_lifecycle_co2e_kg:round(lifecycleElectricity),
  total_lifecycle_kg_co2e:round(total),
  kg_co2e_per_passenger_km:round(total==null||people<=0?null:total/(people*distance)),
  displaced_ground_baseline_kg_co2e:round(baseline),
  net_vs_displaced_ground_kg_co2e:round(total==null||baseline==null?null:total-baseline),
  battery_energy_feasible_under_assumptions:battery==null?null:(revenue<=positive(m,"usable_battery_kwh")*(1-reserve)+1e-9&&reposition<=battery*(1-reserve)+1e-9),
  components:body,
  missing_inputs:[...Object.keys(body).filter(k=>body[k]==null),...(life==null?["electricity_lifecycle_co2e_g_per_kwh"]:[]),...(baseline==null?["ground_reference"]:[])],
  operational_approval:false
 };
}
