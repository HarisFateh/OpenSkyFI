# Data model

The project uses three storage tiers. Each tier keeps lineage.

| tier | format | where | purpose |
|---|---|---|---|
| raw | original files + `manifest.jsonl` (URL, time, SHA-256) | `data/<city>/raw/<source_id>/`, Allas `-raw` bucket | reproducibility, audit |
| standard layers | GeoParquet, EPSG:3067, + `.lineage.json` | `data/<city>/std/`, Allas `-std` bucket | model input contract |
| products | GeoParquet / GeoPackage / CSV, DuckDB, PostGIS | `runs/<city>/<profile>/`, packages, `sql/postgis_schema.sql` | analysis, sale, publication |

## Standard layers (model input contract)

Defined in `openskyfi/layers.py`; validated on write.

| layer | geometry | required | optional |
|---|---|---|---|
| `city_boundary` | polygon | – | – |
| `buildings` | polygon | `building_id`, `height_m` (roof height above ground) | `ground_z`, `floors`, `use_class`, `year`, `material`, `public_owner`, `roof_flatness` |
| `ground_sites` | polygon | `site_id`, `kind` (parking, brownfield, industrial_yard, waterfront, heliport) | `public_owner` |
| `population` | polygon (grid) | `cell_id`, `pop` | `jobs`, `income_median` |
| `obstacles` | point | `obstacle_id`, `height_m` (AGL) | – |
| `airspace` | polygon | `zone_id`, `kind` (CTR, TIZ, P, R, D, UAS_PROHIBITED, UAS_RESTRICTED) | `lower_m`, `upper_m`, `name` |
| `protected_nature` | polygon | – | `kind`, `name` |
| `heritage` | any | – | `kind`, `name` |
| `ambient_noise` | polygon | `lden_db` (lower band edge) | `source` |
| `transit_stops` | point | `stop_id`, `mode` (rail, metro, tram, bus, ferry) | `name` |
| `sensitive_receptors` | point | `kind` (school, kindergarten, hospital, care_home) | `name` |
| `substations` | point | – | `voltage_kv` |
| `weather` | point | `station_id`, `p_wind`, `p_gust`, `p_icing`, `p_lowvis` | `wind_rose` (16 sectors), `mean_wind_10m` |
| `traffic` | point | `station_id`, `congestion_index` | – |
| `destinations` | point | `name`, `kind` (airport, cbd, hospital) | `weight` |
| `public_land` | polygon | – | `owner` |

Only `buildings` or `ground_sites` is mandatory. Every other layer is optional. Missing layers turn the
dependent indicators into NaN, which scores a neutral 0.5 and lowers `data_completeness`.

## Model outputs (`runs/<city>/<profile>/`)

* `sites.parquet`: one row per candidate. Geometry = footprint. `pad_x`, `pad_y` = TLOF centre.
  About 120 columns: geometry fit, OFV results, all raw indicators, `ind_*` normalised scores, pillar
  scores `score_T…score_C`, `score_total`, Monte Carlo `score_p10/p50/p90`, `p_top10`, `topsis`, gates
  (`gate_status`, `gate_flags`), `feasibility_class`, `readiness_level`, `implementation_horizon`,
  implementation sub-scores, customer/societal impact fields, `rank`, `in_network`.
* `h3_summary.parquet`: H3 res-9 aggregation.
* `noise_footprints.parquet`: Lden 45/55 dB contours for the top sites.
* `run_manifest.json`: version, config fingerprint, counts, network solution, source list.

## Databases

* **DuckDB** (`openskyfi build-db`) is for local SQL analytics over all runs. For example:

```sql
SELECT city_key, profile_key, feasibility_class, count(*) AS n, round(avg(score_total),1) AS mean_score
FROM sites WHERE gate_status <> 'EXCLUDED'
GROUP BY ALL ORDER BY city_key, profile_key, feasibility_class;
```

* **PostGIS** (`sql/postgis_schema.sql`) is the serving database for APIs and client deliveries. It keeps
  stable `site` identities, per-run `site_result`, a long-format `site_indicator` table (new indicators need
  no schema change), `model_run` with lineage and effective licence, and the views `sellable_site_results`
  and `best_sites`.
