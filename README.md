# OpenSkyFI

![OpenSkyFI urban air mobility digital twin](docs/assets/openskyfi-digital-twin.svg)

**A nationwide, evidence-led geospatial intelligence platform for assessing the feasibility, environmental impact, economic viability and infrastructure requirements of future urban aviation in Finland.**

[Open the interactive research website](https://harisfateh.github.io/OpenSkyFI/) · [Explore the source code](https://github.com/HarisFateh/OpenSkyFI)

## Traffic simulator

[`simulator/`](simulator/README.md) holds OpenSkySim, an open-source urban air mobility traffic simulator with a 3D view of central Helsinki. It models vertiports, wind, battery use and separation, and accepts your own flight controllers.

## Development status
Research prototype v0.3.0-dev. Implements bounded Helsinki building data acquisition, semantic CityGML roof extraction, 2D and 3D roof GeoJSON, H3 roof metrics, uncertainty-aware feasibility screening, and energy/noise mathematical utilities. The website includes a Three.js 3D roof viewer and an illustrative eVTOL route animation. No site is certified or approved; no trained model or real-world suitability labels are supplied. Roof surfaces are not complete building solids.


## 3D digital twin and route demonstration

The research website includes an interactive Three.js scene with:

- 3D roof-surface rendering from the City of Helsinki Kalasatama CityGML pilot.
- Roof inspection with building/roof identifiers, plan area, slope and N2000 elevation.
- Slope/elevation colour modes, camera controls and an animated illustrative eVTOL route.
- A clearly labelled synthetic fallback scene until the browser-sized real-data preview is published.

**Important data boundary:** the source dataset is a 2019 Kalasatama pilot, not a current citywide inventory. The 3D export contains semantic roof surfaces, not complete building solids. The route animation is a visual demonstration, not a flight dynamics model, route optimisation result, navigation aid or flight plan. Structural capacity, access, obstacle clearance, airspace, noise and regulatory checks remain separate.

### Build the browser-sized 3D sample on CSC Roihu

After running the updated CityGML extraction, create a compact sample for GitHub Pages:

\`\`\`bash
python scripts/build_citygml_3d_preview.py \\
  --input /scratch/project_2023200/openskyfi/standard/helsinki_kalasatama_citygml_2019/roof_polygons_3d.geojson \\
  --output docs/data/kalasatama_roofs_preview_3d.geojson \\
  --max-features 600
\`\`\`

The sample preserves 3D coordinates and carries City of Helsinki attribution and CC BY 4.0 provenance. Review the generated file size and applicable source terms before publishing. Then commit the generated preview to the \`docs/data/\` folder and push it to the repository. Until that file is published, the website deliberately displays the labelled synthetic fallback.

## Quickstart
```bash
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
python -m pytest -q
openskyfi score examples/synthetic_scenarios.json outputs/demo.json
```

## Live Helsinki pilot
On a network-connected workstation:
```bash
openskyfi pilot-helsinki --bbox 385000 6670000 386000 6671000 --output-dir outputs/helsinki-pilot --limit 500
```
Bounding box is EPSG:3067 metres; a generic study window, not a recommended site. The pilot subdivides capped responses, deduplicates stable feature IDs, and records raw hashes. Incomplete acquisition fails closed. Check provider terms before redistribution. No raw or derived location-specific data is automatically published.

## Roadmap
- Helsinki pilot validation, followed by Espoo and Vantaa.
- PostGIS and national 3D geometry integration, with explicit vertical datum.
- Baseline noise, public transport, weather, protected areas, energy, and population features.
- Expert-reviewed scenario labels, spatial/temporal holdouts, independent validation.
- Rights-cleared research benchmark and commercial value-added products.
- CSC resources only under an appropriately approved project.

See docs/architecture.md, config/sources.csv and docs/data_publication.md. The existing repository code licence does not automatically apply to third-party data. This research software is not an aviation approval or navigation tool.

## Research website and benchmark
- Intended Pages URL: https://harisfateh.github.io/OpenSkyFI/ (enable GitHub Actions in Settings → Pages if needed).
- Helsinki pilot verified: 405 building records, 404 valid footprint geometries, one invalid; [execution](https://github.com/HarisFateh/OpenSkyFI/actions/runs/48364599866).
- Interactive synthetic scenario editor, adjustable weighting, city context map, comparisons, evidence gaps and source catalogue in docs/.
- Deterministic 1,024-record synthetic benchmark: `python scripts/build_synthetic_dataset.py --out outputs/hf-synthetic`. See [dataset card](datasets/synthetic/README.md) and [release guide](docs/release-guide.md). Hugging Face publication requires an authorised token and manual workflow run.

- Separate real Helsinki footprint metrics dataset (CC BY 4.0): [dataset card](datasets/helsinki_footprints/README.md), generated by **Build real Helsinki footprint dataset**. No coordinates or suitability labels; optional authorised HF publication.

## Emissions and spatial hex research (feature branch)
- Complete parameterised accounting *model structure* for operational electricity CO2, repositioning, charging, battery/aircraft/infrastructure embodied CO2e allocation, mode-shift counterfactual and bounded sensitivities. No aircraft-specific or site-validated LCA claims.
- `python -m openskyfi.emissions examples/emissions_scenario.json --draws 200`
- `python -m openskyfi.hexgrid --city Helsinki --resolution 9 --ring 8 --out outputs/helsinki_hex.geojson` generates 217 H3 cells (context-only, not municipal boundaries or approved sites).
- See [emissions scientific methodology](docs/emissions-methodology.md). Missing lifecycle factors yield null full-LCA totals, not zero.

## Real H3 aggregation
The website can optionally display attributed **observed** building-count aggregates from the bounded Helsinki WFS pilot. Missing cells are not zero and are not scored. On a network-connected workstation:
```bash
openskyfi pilot-helsinki --bbox 385000 6670000 386000 6671000 --output-dir outputs/hel-real --limit 500
python -m openskyfi.grid_evidence --pilot-dir outputs/hel-real --out outputs/hel-hex
```
The GitHub Pages build attempts this acquisition as an optional step; if the source is unavailable, the website remains usable with explicitly unassessed cells. Citywide coverage and H3-based feasibility depend on additional licensed data and validation.
