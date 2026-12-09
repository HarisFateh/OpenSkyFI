# Validation plan

A screening model earns trust through transparent checks. Each check below should leave an artefact in
`validation/` (notebook, figures, numbers).

| # | check | method | pass criterion |
|---|---|---|---|
| V1 | Unit physics | `pytest` (noise calibration point, Lden arithmetic, WHO curve, OFV geometry, PTS dimensions, roof plane fit) | all tests pass in CI |
| V2 | Geometry fit | Sample 50 rooftops per city; compare inscribed diameter with manual measurement on orthophotos | median abs. error < 3 m |
| V3 | Building heights | MML floors × 3.2 m vs Helsinki LoD2 `measuredHeight` vs DSM−DEM | report the bias. Prefer LoD2/DSM where available. |
| V4 | Obstacle screening | Compare `ofv_pass` with manual sky-view checks on 3D models for 30 sites. Re-run with tree canopy obstacles. | ≥ 80 % agreement; report the tree effect |
| V5 | Noise | Compare modelled LAmax vs published eVTOL/helicopter measurements. Later: own measurements at a demo flight (Class 1 SLM) | within ±3 dB at reference distances |
| V6 | Face validity | Compare top-ranked Helsinki sites with sites discussed in Helsinki City Aviation studies (e.g. the 2026 Pitäjänmäki vertiport-in-existing-buildings concept) and Finavia plans. Interview 5–8 experts. | Experts recognise the top decile as plausible. Disagreements explained. |
| V7 | Sensitivity | One-at-a-time ± ranges for every placeholder in `aircraft.yaml` and `scenario.yaml`, plus Monte Carlo. Report rank stability (Spearman ρ, P(top-10)). | Key conclusions stable or explicitly flagged |
| V8 | Weights | AHP workshops per profile (city planners, ANSP, operators, residents' associations). Consistency ratio < 0.1. | Documented weight sets with CR |
| V9 | Demand | Calibrate trip generation and the air constant against the HSL travel survey and stated-preference literature for UAM | Mode share in the 0.1–3 % range reported in the literature |
| V10 | Reproducibility | Re-run from raw data on Roihu with the same config fingerprint | identical outputs |
