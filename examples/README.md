# Examples

`openskyfi demo` builds the synthetic city "Synthetica" (a fictional ~6 x 6 km city with 2,900 buildings,
a hospital heliport, parking lots, a CTR, a prohibited area, a Natura site, an RKY heritage area, road
noise, transit, weather stations and traffic sensors) and runs all chosen profiles:

```bash
openskyfi demo --profiles passenger_air_taxi,airport_shuttle,medical_logistics,cargo_drone_hub
open demo_runs/synthetica/passenger_air_taxi/report.html
openskyfi export demo_runs pkg --channel public
openskyfi build-db demo_runs --db demo.duckdb
duckdb demo.duckdb "SELECT profile_key, feasibility_class, count(*) FROM sites GROUP BY ALL ORDER BY ALL"
```

Reference run (v0.1, one CPU core). These are synthetic numbers that only show the scale of the outputs:

| profile | candidates | feasible | conditional | excluded | class A | runtime |
|---|---|---|---|---|---|---|
| passenger_air_taxi | 2,907 | 920 | 1,215 | 772 | 3 | ~70 s |
| airport_shuttle | 2,907 | 920 | 1,215 | 772 | 17 | ~70 s |
| medical_logistics | 2,907 | 1,083 | 1,391 | 433 | 0 | ~95 s |
| cargo_drone_hub | 2,907 | 1,246 | 1,628 | 33 | 100 | ~115 s |

In all four profiles the 6-site network was solved to optimality with HiGHS. In the passenger profile it beat the
greedy heuristic by about 20 % on the objective.
