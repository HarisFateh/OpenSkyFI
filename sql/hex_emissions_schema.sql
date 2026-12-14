-- Additive research schema: integrate with existing source_snapshot and candidate tables later.
-- H3 cells represent spatial sampling units, NOT vertiport candidates.
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE SCHEMA IF NOT EXISTS openskyfi_research;
CREATE TABLE IF NOT EXISTS openskyfi_research.hex_cell (
  h3_index text NOT NULL,
  resolution smallint NOT NULL CHECK (resolution BETWEEN 0 AND 15),
  city_context text NOT NULL,
  study_area_version text NOT NULL,
  geometry geometry(Polygon,4326) NOT NULL,
  is_administrative_coverage boolean NOT NULL DEFAULT false,
  PRIMARY KEY(h3_index,study_area_version)
);
CREATE INDEX IF NOT EXISTS hex_geom_gix ON openskyfi_research.hex_cell USING gist (geometry);
CREATE TABLE IF NOT EXISTS openskyfi_research.cell_observation (
  h3_index text NOT NULL,
  study_area_version text NOT NULL,
  scenario_id text NOT NULL,
  feature_name text NOT NULL,
  source_snapshot_id text,
  observed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  numeric_value double precision,
  lower_value double precision,
  upper_value double precision,
  unit text,
  provenance text NOT NULL CHECK (provenance IN ('measured','derived','assumed','synthetic','missing')),
  method_version text NOT NULL,
  attribution text,
  PRIMARY KEY(h3_index,study_area_version,scenario_id,feature_name,method_version),
  FOREIGN KEY(h3_index,study_area_version) REFERENCES openskyfi_research.hex_cell,
  CHECK(lower_value IS NULL OR upper_value IS NULL OR lower_value<=upper_value)
);
CREATE TABLE IF NOT EXISTS openskyfi_research.emission_scenario (
  scenario_id text PRIMARY KEY,
  study_area_version text,
  functional_unit text NOT NULL,
  aircraft_model_id text,
  counterfactual_mode text,
  electricity_basis text NOT NULL,
  mission_inputs jsonb NOT NULL,
  lifecycle_inputs jsonb NOT NULL,
  ground_reference_inputs jsonb,
  source_snapshots jsonb NOT NULL DEFAULT '[]'::jsonb,
  assumptions_version text NOT NULL,
  is_verified boolean NOT NULL DEFAULT false
);
CREATE TABLE IF NOT EXISTS openskyfi_research.emission_result (
  run_id text PRIMARY KEY,
  scenario_id text NOT NULL REFERENCES openskyfi_research.emission_scenario,
  generated_at timestamptz NOT NULL DEFAULT now(),
  operational_co2_kg double precision,
  lifecycle_co2e_kg double precision,
  per_passenger_km_co2e double precision,
  net_vs_ground_co2e_kg double precision,
  completeness jsonb NOT NULL,
  sensitivity jsonb,
  operational_approval boolean NOT NULL DEFAULT false CHECK(NOT operational_approval)
);
