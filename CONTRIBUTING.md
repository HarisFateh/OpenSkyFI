# Contributing

* Open an issue before larger changes. Keep pull requests focused and covered by tests (`pytest -q`).
* **New data source**: add it to `openskyfi/configs/sources.yaml` with a correct `redistribution`
  class and the date you verified the licence, a fetcher in `ingest/fetchers.py`, and a mapping in
  `ingest/layer_mappings.yaml`. Never add sources whose terms forbid derived data (see the Google entry).
* **New indicator**: compute it as a column in a `features/` module, register it in
  `configs/criteria.yaml` (pillar, direction, reference range, sigma), document it in `docs/methodology.md`
  and add a unit test.
* Do not commit data, API keys or model outputs (`.gitignore` covers the usual paths).
* Style: `ruff check src tests`, line length 110.
