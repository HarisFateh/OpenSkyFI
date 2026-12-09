# OpenSkyFI
A nationwide, three-dimensional geospatial intelligence platform for assessing the feasibility,
environmental impact, economic viability and infrastructure requirements of future urban aviation
(eVTOL / UAM vertiports, medical and cargo drones) in Finland.

## Development status
Research prototype **v0.3.0-dev**. Two layers:

* **Pilot (fail-closed acquisition)**: bounded Helsinki building acquisition with source manifests,
  footprint metrics, and interval scoring on pre-scored features (`fetch-helsinki`, `pilot-helsinki`,
  `footprints`, `score`).
* **Vertiport Atlas model**: Finnish data catalogue with licence enforcement, rooftop/ground candidate
  generation, obstacle screening, eVTOL noise, Nordic weather, demand, CO2, equity, cost, gates, multi-criteria
  scoring with Monte Carlo robustness, feasibility classes, readiness levels and network optimisation. It is
  tested end to end on a synthetic city. Real-data runs start with the Helsinki region.

No site is certified or approved (`operational_approval` is always false). No trained model or real-world
suitability labels are supplied.

## What it produces

For every candidate rooftop or ground site in a city, and for each use case:

| question | output |
|---|---|
| Does a pad physically fit? | inscribed diameter vs FATO + safety area (EASA PTS-VPT-DSN), number of pads, vertiport/vertistop |
| Can aircraft get in and out? | obstacle screening on 24 bearings, two clear paths ≥ 150° apart, in "vertical" and conservative "standard" mode |
| Is it allowed / easy to approve? | gates: prohibited/restricted airspace, CTR, Natura 2000, RKY heritage, roof structure |
| Who hears it? | Lden 45/55 exposure, N60 events, highly annoyed persons (WHO curve + UAM penalty), ambient masking |
| Who benefits, who pays? | catchment, time savings vs car, indicative trips/day, fare, equity ratio, ground risk, residential overflight |
| Does Finnish weather allow it? | availability from FMI wind/gust/icing/visibility climatology, roof wind speed-up, wind alignment of corridors |
| Is it climate-positive? | CO2 per passenger-km vs car with the Finnish grid factor (Fingrid) |
| What does it cost? | capex range, power demand, grid connection distance, public land |
| How confident are we? | Monte Carlo P10–P90 score, P(top-10), data completeness |
| **Bottom line** | **class A–D / X**, implementation sub-scores (technical, regulatory, societal, operational, commercial), Vertiport Readiness Level 1–4, horizon (2027–30 / 2031–35 / later), optimal k-site network |

```mermaid
flowchart LR
  A[Finnish open data<br/>MML · Stat. Finland · Syke · FMI · Fingrid<br/>Fintraffic/Digitraffic · Traficom/AIS · HRI · Museovirasto] -->|fetch + provenance| B[(raw)]
  B -->|normalise<br/>layer_mappings.yaml| C[(standard layers<br/>GeoParquet EPSG:3067)]
  C --> D[candidates<br/>rooftops + ground]
  D --> E[obstacle screening]
  E --> F[indicators x32<br/>7 pillars]
  F --> G{gates}
  G --> H[MCDA + Monte Carlo]
  H --> I[classes · readiness · network MILP]
  I --> J[(GeoParquet / GPKG / DuckDB / PostGIS)]
  J -->|licence check| K[Hugging Face · Zenodo · clients]
```

![Demo report on the synthetic city](docs/img/demo_report_synthetic.png)
*Demo report for the synthetic test city "Synthetica" (not a real place). Colours show feasibility class; rings mark the optimised 6-site network.*

![Demo report on the synthetic city](docs/img/demo_report_synthetic.png)
*Vertiport Atlas demo report for the synthetic test city "Synthetica" (not a real place).*

## Quickstart
```bash
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
python -m pytest -q
openskyfi score examples/synthetic_scenarios.json outputs/demo.json      # pilot interval screening
openskyfi demo --data outputs/demo_data --out outputs/demo_runs          # Vertiport Atlas, synthetic city
```

## Live Helsinki pilot
On a network-connected workstation (also runs as the `Helsinki data pilot` GitHub Action):
```bash
openskyfi pilot-helsinki --bbox 385000 6670000 386000 6671000 --output-dir outputs/helsinki-pilot --limit 500
```
The bounding box is in EPSG:3067 metres. It is a generic study window, not a recommended site. The pilot
subdivides capped responses, deduplicates stable feature IDs and records raw hashes. Incomplete acquisition
fails closed. Check provider terms before redistribution. No raw or derived location-specific data is
published automatically.

## Real data (Helsinki example)

```bash
export MML_API_KEY=...        # free, MML "My Account"
export FINGRID_API_KEY=...    # free, data.fingrid.fi
openskyfi catalog                                  # sources, licences, redistribution class
openskyfi fetch mml_topo_ogc helsinki --param collections=rakennus
openskyfi fetch statfi_pop_1km helsinki
openskyfi fetch syke_protected_areas helsinki
openskyfi fetch museovirasto_protected helsinki
openskyfi fetch hel_noise helsinki
openskyfi fetch hsl_gtfs helsinki
openskyfi fetch digitraffic_tms helsinki
openskyfi fetch fmi_open_data helsinki --param years=3
openskyfi inspect data/helsinki/raw/mml_topo_ogc/rakennus.geojson   # check attribute names once
openskyfi normalise helsinki
openskyfi run helsinki --profile passenger_air_taxi \
    --ttm Helsinki_Travel_Time_Matrix_2023.csv.zst --ttm-grid Helsinki_Travel_Time_Matrix_2023_grid.gpkg
openskyfi export runs pkg --channel public && openskyfi build-db runs
```

Some inputs need a URL or a manual step: Syke END noise zip, AIS obstacle CSV, FINAP GTFS for other
cities, Helsinki CityGML → GeoPackage, DSM mosaics, and airspace polygons from AIP ENR 2.1/5.1. See
[docs/data_sources.md](docs/data_sources.md).

## Running on CSC (Roihu + Allas)
Use CSC resources only under an approved project. See [hpc/csc/README.md](hpc/csc/README.md) for Slurm
arrays (9 cities × 4 profiles), the Tykky environment and Allas buckets. `scripts/roihu_cpu.sbatch` is the
minimal pilot job.

## Licences and data rights
* Code: **MIT**. The code licence does not apply to third-party data.
* Every layer carries lineage to `openskyfi/configs/sources.yaml`. `openskyfi export --channel public|commercial`
  refuses packages that contain internal or unreviewed sources. Google imagery and 3D content are never used.
* See [docs/data_publication.md](docs/data_publication.md) and
  [docs/licensing_and_commercial.md](docs/licensing_and_commercial.md).

## Documentation
[Architecture](docs/architecture.md) · [Methodology](docs/methodology.md) ·
[Data sources](docs/data_sources.md) · [Data model](docs/data_model.md) ·
[Validation](docs/validation.md) · [Roadmap](docs/roadmap.md) · [Contributing / AI working rules](AGENTS.md)

`config/sources.csv` is the original human-readable catalogue. The machine-readable catalogue used by
the code is `openskyfi/configs/sources.yaml`.

## Important limitations

Results are screening-level. They are **not** an aeronautical study (Traficom/ANSP), a structural survey, a
noise assessment under the Environmental Protection Act or a permit. Aircraft parameters are generic
placeholders. Trees and terrain are left out of obstacle screening unless supplied. Demand figures are
scenario indicators. Finland had no designated U-space airspace as of 2026. Read
[docs/methodology.md](docs/methodology.md) before using any number.

This research software is not an aviation approval or navigation tool.
