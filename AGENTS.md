# Working agreement for AI assistants (ChatGPT/Codex, Claude) and humans

This repository has more than one AI assistant working on it. These rules keep the work compatible.

## Workflow
* **One branch per task, merged by pull request.** Never push to `main` directly. Name branches
  `feature/...`, `fix/...`, `docs/...`, `data/...`.
* Before starting, pull `main` and read open PRs so you don't duplicate work in progress.
* Every PR states what changed, how it was tested, and what was *not* verified (e.g. live endpoints).
* `python -m pytest -q` must pass. New behaviour needs a test. Physical or model formulas need a unit
  test against a known value.

## Architecture (do not break)
* `openskyfi/pilot_cli.py`, `ingest/helsinki_wfs.py`, `model/screening.py`, `geometry.py`: the original
  fail-closed pilot. Keep the CLI commands `fetch-helsinki`, `pilot-helsinki`, `footprints` and `score`
  working, and keep the imports `from openskyfi.ingest import ...` and `from openskyfi.model import assess`.
* Vertiport Atlas model: `configs/` (all assumptions live here, not in code), `ingest/` (fetchers +
  `normalise` + `layer_mappings.yaml`), `layers.py` (standard-layer contract), `features/`, `model/`,
  `pipeline.py`, `export.py`.
* Only `layers.py` standard layers flow from ingestion into the model. A new source needs a catalogue
  entry, a fetcher or a mapping, and no model change.

## Data rights (hard rules)
* Every source must have an entry in `openskyfi/configs/sources.yaml` with a `redistribution` class
  (`open`, `share_alike`, `internal`, `prohibited`). Unreviewed sources are `internal`.
* Never use Google Maps/Earth/3D Tiles/Street View content as data (terms forbid derived data).
* Never commit raw data, model outputs, API keys or tokens. Keys come from environment variables
  (`MML_API_KEY`, `FINGRID_API_KEY`, `DIGITRAFFIC_USER`).
* MML laser 5 p and the Statistics Finland 250 m Grid Database stay internal. The export step enforces this.
  Don't weaken `catalog.check_export`.

## Scientific integrity
* Outputs are screening results. `operational_approval` is always false. Never word results as approval,
  certification or "safe".
* Missing data stays missing. Report it (completeness, score intervals) instead of silently filling it.
* Aircraft and scenario numbers are labelled assumptions with a source or a "placeholder" note.
* Do not train or validate on synthetic labels as if they were ground truth.

## Style
* Python ≥ 3.10, `ruff check openskyfi tests` (line length 110). EPSG:3067 for metric work. Keep the
  source CRS and track vertical datums explicitly.
