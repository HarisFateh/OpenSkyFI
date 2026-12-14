# OpenSkyFI emission accounting specification — research prototype

## Functional unit and counterfactual
One passenger revenue flight, including allocated empty repositioning flights and vertiport operations. Derived functional unit: kg CO2e/passenger-km using *revenue passenger-km*, never empty-leg passenger-km. Cargo-only missions have no passenger-km denominator and require a cargo-specific functional unit in a future release. Compare with a separately defined displaced ground transportation service (mode, ground distance, occupancy, counterfactual marginal emissions), not with arbitrary vehicle tailpipe emissions.

## Operational energy
\`\`\`text
Cruise battery energy  = P_cruise [kW] × (mission distance [km] / cruise speed [km/h])
Hover battery energy   = P_hover [kW] × hover duration [h]
Climb/descent/taxi     = power × duration, each
Auxiliary energy       = hotel power × total elapsed operational and turnaround hours
Repositioning energy  = empty legs / revenue leg × corresponding mission energy
Charge electricity    = (revenue battery energy + attributed reposition battery energy) / charging efficiency
Site electricity      = site grid electricity / departure × (1 + empty legs / revenue leg)
\`\`\`
Battery reserve is *dispatch margin*, never automatically consumed or counted as emissions. Mission dispatchability is tested with usable battery energy and reserve fraction; no certification implication. Grid CO2 is charging electricity times the time-weighted *consumption* CO2 intensity in g CO2/kWh. Fingrid dataset **265** (real-time) or **396** (15-minute) is an appropriate observed electricity-consumption CO2 factor when retrieved and time-aligned; neither equals complete lifecycle CO2e.
Source: https://data.fingrid.fi/en/datasets/265 and https://data.fingrid.fi/en/datasets/396.

## Lifecycle
A separate **lifecycle CO2e electricity factor** is required to compute full-model total lifecycle CO2e; this factor includes upstream generation lifecycle as chosen by analyst, and must not be added to the operating CO2 value to avoid double counting.
Life-cycle total = grid life-cycle CO2e + allocated aircraft production + allocated battery production/replacement + allocated vertiport production + maintenance + access trips. Allocate embodied impacts by independently sourced lifetime departures; reposition departures consume asset lifetime. Document recycling/end-of-life in any actual LCA and extend factors as sourced.
Missing lifecycle inputs produce **null total** and an explicit missing-items array, not zero. Emissions attributed to induced traffic vs displaced ground travel depend on **displacement fraction**: net impact = full scenario CO2e − displaced ground CO2e. If no verified ground baseline, net effect is null.

## Time-dependent grids
An optional vector of charging-energy fractions and matching time-specific emission factors allows dispatch/charging schedules without treating average power mix as marginal emission causality. Average vs marginal electricity intensity should be separate scenarios, not silently equated.

## Uncertainty
Bounded seeded uniform perturbation for energy/power, grid intensity and repositioning is a **what-if sensitivity experiment**, not a statistically calibrated confidence interval. Uncertainty distributions need expert elicitation or empirical training before probabilistic claims.

## Evidence and validation plan
Inputs in examples/emissions_scenario.json are **invented demonstration values**, not measured aircraft performance or Finnish electricity statistics. Future validation must use aircraft-specific OEM energy curves, site-level electrical losses, time-aligned Fingrid data, documented construction bills of materials and grounded counterfactual mode choice. Commission independent review against ISO 14040/14044 and current aviation LCA guidance before calling a model 'complete LCA'.

References:
- https://data.fingrid.fi/en/datasets/265
- https://data.fingrid.fi/en/datasets/396
- https://reports.nlr.nl/items/11c60715-70cf-4c59-94-af1599ca31f7
- https://link.springer.com/article/10.1007/s13272-026-00969-9
