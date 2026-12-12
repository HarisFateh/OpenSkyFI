---
license: cc-by-4.0
tags:
- geospatial
- finland
- helsinki
- urban-mobility
configs:
- config_name: default
  data_files:
  - split: train
    path: footprints.jsonl
---
# OpenSkyFI Helsinki Footprint Metrics v0.1

Real, derived two-dimensional building footprint measurements from a bounded Helsinki WFS study window, not a citywide building inventory. The source is the City of Helsinki's **Rakennukset_alue** layer. This dataset contains no addresses, source feature identifiers, individual building coordinates, aviation suitability labels or structural engineering claims.

## Attribution and licence
Data and maps © City of Helsinki, City Survey Services (Urban Environment Division). Source: [Helsingin rakennukset](https://avoindata.suomi.fi/data/fi/dataset/helsingin-rakennukset), [City of Helsinki open geographic data](https://www.hel.fi/en/decision-making/information-on-helsinki/maps-and-geospatial-data/make-better-use-of-geospatial-data/open-geographic-data). Licensed under [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/). OpenSkyFI transformed the source polygons to EPSG:3067, calculated rounded footprint area and perimeter, derived compactness from those measurements, removed geometry and identifiers, excluded invalid geometries and assigned release-specific sequential identifiers. Changes are not endorsed by the source provider. The derived dataset is distributed under CC BY 4.0, distinct from the software MIT licence.

## Data and provenance
Each valid record contains a release-specific identifier, municipality, footprint area in square metres, perimeter in metres, dimensionless compactness, and explicitly null roof/structural measurements. The manifest contains the retrieval time, source request and raw hashes, study window, counts, method and output checksum. Record count may change because the provider updates its source. Source coverage excludes small and minor buildings as described by the catalogue. Geometry validity is not a survey quality certificate.

## Limitations
A convenience sample, not statistically representative of Finland, Helsinki, or candidate vertiports. There are no ground-truth feasibility labels. Footprints must not be interpreted as roofs or usable landing areas. The Hub's conventional train split is a file grouping only, not a validated ML training set. Not for navigation, flight operations, property-level decision-making or certification.

## Reproduction
```bash
pip install .
openskyfi pilot-helsinki --bbox 385000 6670000 386000 6671000 --output-dir outputs/helsinki-release-source --limit 500
python scripts/build_helsinki_dataset.py --pilot-dir outputs/helsinki-release-source --out outputs/hf-helsinki
```
