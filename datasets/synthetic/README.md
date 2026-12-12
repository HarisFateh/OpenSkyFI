---
license: mit
tags:
- synthetic
- geospatial
- urban-air-mobility
- decision-support
- benchmark
configs:
- config_name: default
  data_files:
  - split: test
    path: screening.jsonl
---
# OpenSkyFI Synthetic Screening Benchmark v0.1

A deterministic benchmark of the OpenSkyFI multi-criteria screening engine. The default release contains 1,024 entirely synthetic cases across four equal profiles: complete assumed evidence, missing features, unresolved gates, and failed gates. Inputs are uniformly sampled normalised desirability values, not measurements. Gate states are invented. No coordinates, real properties, personal records or provider-derived geospatial data are included.

## Schema
Each row has a synthetic record ID, generation seed, scenario profile, seven nullable normalised feature values, five categorical constraint states, model version, computed interval bounds, weighted coverage, missing/unresolved/failed fields and a non-approval flag. A null final score signifies incomplete evidence or exclusion. The manifest contains the file SHA-256 and generation metadata.

## Intended use and limitations
Regression testing, rule consistency, interface demos, missing-data behaviour. The labels are calculated by the same rules as the software; they cannot establish predictive accuracy, real-world feasibility, calibrated uncertainty or aircraft safety. No training split is supplied because reproducing deterministic labels is not independent validation. No use for navigation, certification, or operational approvals.

## Reproduction
From the OpenSkyFI repository, install the package, then run:
```bash
python scripts/build_synthetic_dataset.py --out outputs/hf-synthetic
```
Original synthetic benchmark content follows the repository MIT licence. No third-party data rights are conveyed. For real datasets, source-by-source licensing, aggregation, provenance and independent review are separate prerequisites.

Source: https://github.com/HarisFateh/OpenSkyFI
