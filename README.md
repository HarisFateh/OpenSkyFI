# OpenSkyFI
A nationwide, AI-powered, three-dimensional geospatial intelligence platform for assessing the feasibility, environmental impact, economic viability and infrastructure requirements of future urban aviation in Finland.

## Development status
Research prototype v0.2.0-dev. Implements bounded Helsinki building data acquisition, source manifests, footprint metrics, uncertainty-aware feasibility screening, and energy/noise mathematical utilities. No site is certified or approved; no trained model or real-world suitability labels are supplied. Footprints are not roof surfaces.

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
