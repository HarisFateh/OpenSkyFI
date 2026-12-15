# OpenSkyFI platform 1.0 — product, data and model roadmap

## Product direction

OpenSkyFI is a research platform for evidence-led screening of urban air mobility (UAM) and eVTOL infrastructure across Finland. The platform must remain understandable to planners and researchers while preserving scientific traceability.

The public website is organised into six areas:

1. **Overview** — scope, evidence status, verified pilot metrics and workflow.
2. **Explore Finland** — city context, H3 study grids, building footprints and 3D rooftop geometry.
3. **Feasibility** — multiple candidate locations per city, constraints, uncertainty-aware assessment and comparison.
4. **Environmental impact** — noise, weather, mobility, energy and lifecycle emissions.
5. **Data and evidence** — source registry, licences, versions, provenance, coverage and quality.
6. **Research and computing** — model status, reproducible pipelines, CSC compute, datasets and backlog.

## Scientific model: keep two layers separate

### Layer A — AI-assisted feature extraction

Use machine learning to derive measurable or predictive features from source data, with a confidence estimate and provenance:

- Orthophoto / satellite imagery: roof segmentation, land-cover classes, vegetation and impervious surface.
- LiDAR / DSM / DTM: terrain elevation, slope, surface height, obstacles and building-height consistency.
- Building / CityGML: roof planes, slope, aspect, surface area, geometry validity and building-part relationships.
- Mobility and population: accessibility, demand proxies and population exposure.
- Weather and environmental sources: seasonal wind, precipitation, baseline noise, protected areas and flood exposure.

GPU use is appropriate for large raster/image inference, segmentation training or fine-tuning, batch model inference and profiling. CPU remains the default for vector overlays, CityGML parsing, coordinate transforms, H3 aggregation, network construction and data QA. Do not move a CPU-friendly GIS operation to GPU without a measured performance benefit.

### Layer B — explainable feasibility assessment

Keep the existing deterministic engine as the baseline. Its feature groups are geometry, noise, weather, mobility, environment, energy and economics. Its critical gates are airspace, planning, structure/ground capacity, obstacle assessment and emergency access.

The final assessment should:
- distinguish observed, derived, model-predicted, assumed and missing inputs;
- retain source version, timestamp, unit, CRS, method and uncertainty for every feature;
- apply hard constraints before ranking;
- report score intervals and coverage rather than hiding missing evidence;
- show feature contributions and sensitivity to weights;
- never treat an unknown gate as a pass.

Do not train a site-suitability classifier using synthetic demonstration scores as ground truth. Real expert-reviewed labels, a documented labelling protocol and independent spatial validation are required before supervised suitability claims.

## Candidate generation and spatial scale

Use a hierarchical approach:

1. National / municipal study context.
2. H3 cells for coarse spatial aggregation and prioritisation.
3. Building footprints and land parcels for candidate discovery.
4. Individual semantic roof surfaces and open ground polygons for detailed screening.
5. Top-N candidates per city, retained with exclusion reasons and evidence gaps.

A city-centre pin or H3 cell is not a candidate vertiport. Multiple candidates must be generated and compared in each city, and the system must preserve the difference between rooftop and ground-based concepts.

## Data architecture

Keep source data and derived products separate:

- raw/ — immutable source snapshots, original files and acquisition manifests.
- standard/ — normalised geometries, coordinate systems, vertical datums and canonical schemas.
- features/ — building, roof, H3, terrain, accessibility, environmental and mission feature tables.
- models/ — model weights, training configuration, metrics, model cards and checksums.
- runs/ — experiment outputs, logs, metrics and reproducible run manifests.
- exports/ — rights-cleared public datasets and website-sized previews.

Recommended formats:
- GeoParquet / Parquet for large vector and feature tables.
- Cloud Optimized GeoTIFF (COG) for raster products when supported by the source and workflow.
- Preserve CityGML / source-native formats for archival and semantic source fidelity.
- GeoJSON only for small web previews and interoperable samples.
- Keep large raw and intermediate datasets out of GitHub.

Use CSC scratch for active processing and Allas for durable project object storage. Store manifests, checksums, source licences, retrieval dates, CRS and vertical datum metadata with every dataset. PostGIS is a future serving/query layer; do not describe it as deployed until it exists.

## CSC compute strategy

The OpenSkyFI CSC allocation is project project_2023200. The GH200 / PyTorch CUDA environment has passed a hardware smoke test. This validates access to GPU compute, not a trained model.

- **Roihu CPU:** acquisition, CityGML parsing, geometry validation, CRS harmonisation, vector overlays, H3 aggregation, accessibility networks and data packaging.
- **Roihu GH200 GPU:** orthophoto/LiDAR raster inference, segmentation models, batch feature extraction, model training and GPU profiling.
- **Allas:** private, project-scoped storage for immutable raw inputs, standardised data, model artefacts and verified experiment backups.
- **Scratch:** temporary staging and active run space. Copy and verify durable outputs in Allas before scratch cleanup.

Do not run heavy processing on login nodes. Use Slurm jobs, record resource requests, and inspect sacct after completion. Keep CPU and GPU environments separate where required by the GH200 architecture.

## First model-development campaign

### Campaign 0 — data and compute readiness
- Confirm source rights and acquisition methods for orthophotos, LiDAR, 3D buildings, planning and environmental layers.
- Revoke and rotate any previously exposed Allas credentials before further object-storage transfers.
- Define immutable source manifests and directory conventions.
- Benchmark CPU geometry processing and GPU raster inference separately.

### Campaign 1 — Helsinki spatial feature store
- Extend the existing bounded Helsinki footprint pilot.
- Process the Kalasatama 2019 CityGML source and retain geometry QA flags.
- **Completed on Roihu:** generated 13,437 semantic roof-surface screening units from 19,450 source polygons; 13,435 units have geometry, while two remain explicitly unresolved. This is geometry preparation, not site suitability.
- **Next feature-store stage:** aggregate roof surfaces by the root `building_key` into building-level roof screening units. Preserve the union of available roof polygons as roof geometry only (not a building footprint), retain partial/unavailable geometry states, and report measurement coverage for every building.
- Zero-valued area placeholders on unresolved surfaces are treated as unknown (`null`), not as measured zero area. Original source-native records remain unchanged for provenance.
- Building-level vector aggregation and geometry unions remain CPU-first; reserve GH200 GPU time for raster/image inference and workloads that demonstrate a benchmarked acceleration.
- Acquire rights-cleared elevation / orthophoto data for a bounded pilot area.
- Derive building, roof, terrain and H3 features with explicit coverage polygons.
- Export GeoParquet tables and a compact web preview.

### Campaign 2 — GPU feature extraction
- Establish a GPU environment on GH200 without changing the existing CPU environment.
- Start with a pretrained segmentation backbone for roof / land-cover feature extraction.
- Build a small, manually reviewed validation sample before fine-tuning.
- Store model weights, config, dataset version, metrics and checksums in Allas.
- Compare GPU throughput and accuracy against a CPU baseline.

### Campaign 3 — candidate discovery and screening
- Generate multiple rooftop and ground candidates per pilot city.
- Apply exclusion gates and retain reasons for every excluded candidate.
- Calculate feature-level uncertainty and evidence coverage.
- Rank top-N only among candidates with comparable evidence; show unresolved constraints.

### Campaign 4 — multi-city validation
- Expand from Helsinki to Espoo and Vantaa, then additional Finnish cities.
- Use spatially separated train/validation/test splits and city holdouts.
- Validate predictions with independent expert review.
- Publish a documented benchmark only after rights and validation checks.

## Minimum acceptance criteria

- Website navigation is segmented, responsive and understandable without technical background.
- Each map layer states whether it is real, derived, synthetic or unassessed.
- Every candidate has a persistent ID, geometry type, city, evidence record and exclusion status.
- Multiple candidates can be compared within and across cities.
- Unknown constraints never become passes or zero-valued measurements.
- Every model result is reproducible from a versioned dataset, configuration and code commit.
- GPU use is justified by benchmarked workloads; no training claim without saved model artefacts and validation metrics.
- Public datasets have a dataset card, licence review, attribution, provenance and documented limitations.

## Security and publication

Never commit credentials, API keys, Allas secrets, private raw datasets or restricted infrastructure details. Allas buckets remain private by default. Public releases are a separate rights and privacy review. The code licence does not grant rights to third-party source data.


## Priority public data sources checked for the first Finland pilot

The following official catalogue pages confirm useful public data access, but each dataset still needs a scoped download, coverage check, licence/provenance manifest and quality assessment before it is treated as integrated:

- **NLS orthophotos:** nationwide aerial-photo coverage; the newest imagery is typically 1–3 years old and the product is open data. Use the image-year index and select matching acquisition dates for training labels where possible.
- **NLS LiDAR 0.5 p/m²:** open point-cloud data, with coverage varying by area. Check the coverage map before selecting the pilot AOI.
- **NLS 3D buildings:** open LoD2 building surfaces with semantic surface information, but currently only in selected example areas.
- **City of Helsinki 3D:** CC BY 4.0 urban model and direct CityGML downloads; keep the 2019 Kalasatama sample clearly separated from newer citywide sources.
- **SYKE:** open downloadable geospatial packages include 2022 environmental noise maps, protected areas and flood-hazard layers. Environmental noise is a baseline exposure layer, not eVTOL aircraft noise.
- **Statistics Finland:** 1 km population grid with historical years through 2025 and WFS access; consider privacy and aggregation limitations before joining.
- **Finnish Meteorological Institute:** open machine-readable weather and air-quality data through WFS/WMS and observation downloads.

The first acquisition batch should focus on a bounded Helsinki/Espoo/Vantaa pilot AOI. Do not download nationwide imagery or point clouds until the AOI, product year, source terms, expected size and processing plan are documented.
