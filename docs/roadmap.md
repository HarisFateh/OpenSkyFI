# Roadmap

| milestone | content | output |
|---|---|---|
| **M0 – foundation** (done in v0.1) | Package, standard-layer contract, 32 indicators, gates, MCDA + Monte Carlo, network MILP, licence-aware export, DuckDB/PostGIS schema, CSC scripts, synthetic demo, tests | GitHub repo |
| **M1 – Helsinki region on real data** | API keys (MML, Fingrid), first downloads for Helsinki/Espoo/Vantaa, fix `layer_mappings.yaml` attribute names, CityGML → GPKG, airspace digitisation (EFHK CTR, P/R areas), END noise, travel-time matrix as `ground_time_fn` | First real runs. Validation checks V2–V4 and V6 |
| **M2 – nine cities** | FINAP GTFS feeds, FMI climatology for all cities, tree-canopy obstacles from laser 0.5 p, TMS congestion history | Open atlas v1 on Hugging Face + Zenodo DOI |
| **M3 – roofs with deep learning (Roihu GPU / LUMI)** | Segment roof equipment and free roof area from orthophotos + DSM, and estimate structural class from building age/type | `roof_flatness`, `free_roof_area_m2`, better capacity |
| **M4 – science** | Methods paper (e.g. *Transportation Research Part D* or *Journal of Air Transport Management*), data paper (*Scientific Data* / *Data in Brief*), software paper (JOSS) | publications |
| **M5 – product** | Commercial package (tier 2), city pilots, API prototype, quarterly refresh pipeline as a scheduled task on CSC | first customers |

## Model extensions (backlog)

* Terrain-aware OFV (DEM) and wake/turbulence proxies near tall façades.
* Ambient-noise masking with spectral/tonal metrics. Noise contours via an ECAC Doc 29-type engine
  for comparison.
* Winter operations: snow-load on roofs, de-icing need, hangar space.
* Multi-operator capacity and queueing for vertiports (turnaround, charging time).
* Agent-based demand with the national travel survey, coupled with MATSim/SUMO scenarios.
* U-space airspace layer once Traficom designates one. Dynamic geozones from Fintraffic.
* Public-acceptance layer from surveys (Helsinki, Tampere) and participatory GIS.
