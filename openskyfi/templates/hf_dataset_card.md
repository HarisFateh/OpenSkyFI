---
license: {{licence}}
pretty_name: OpenSkyFI Vertiport Atlas
language:
- en
- fi
tags:
- urban-air-mobility
- evtol
- vertiport
- geospatial
- site-selection
- finland
- noise
- transport
size_categories:
- 10K<n<100K
configs:
- config_name: sites
  data_files: data/sites.parquet
  default: true
- config_name: h3_summary
  data_files: data/h3_summary.parquet
- config_name: noise_footprints
  data_files: data/noise_footprints.parquet
---

# OpenSkyFI Vertiport Atlas

Screening-level feasibility of candidate vertiport sites for urban air mobility (eVTOL air taxis, medical
logistics and cargo drones) in Finnish cities. The sites are building rooftops and ground-level areas.
Each one has hard-gate checks, 32 indicators in 7 pillars (technical, airspace/regulatory, environmental,
demand, operational/weather, social and economic), a 0–100 score with a Monte Carlo uncertainty band, a
feasibility class (A–D, X = excluded), a readiness level and modelled noise footprints.

* **Cities:** {{cities}}
* **Use-case profiles:** {{profiles}}
* **Producer:** `openskyfi` {{version}} — https://github.com/HarisFateh/OpenSkyFI
* **Geometry:** GeoParquet (WKB, EPSG:4326). Original metric CRS: EPSG:3067 (ETRS-TM35FIN).

## Configurations

| config | one row per | key fields |
|---|---|---|
| `sites` | candidate site × profile | `site_id`, `feasibility_class`, `gate_status`, `score_total`, `score_p10/p90`, pillar scores, noise, demand, cost |
| `h3_summary` | H3 cell (res 9) × profile | `n_candidates`, `n_eligible`, `best_score` |
| `noise_footprints` | top site × level | Lden 45/55 dB contours of the modelled operations |

```python
from datasets import load_dataset

sites = load_dataset("{{repo_id}}", "sites", split="train").to_pandas()
```

## Intended use and limitations

The dataset supports early planning, research and comparing sites. It is **not** an aeronautical study,
structural assessment, environmental impact assessment or permit decision. Obstacle screening approximates
the EASA PTS-VPT-DSN obstacle-free volume with building outlines and registered obstacles. Trees and
terrain are excluded unless the producer added a canopy/DEM layer. Noise comes from a point-source model
with assumed source levels. Demand is a scenario indicator, not a forecast. Aircraft parameters are
generic placeholders. See `docs/methodology.md` in the repository.

## Licence and attribution

{{attribution}}
