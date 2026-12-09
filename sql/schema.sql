CREATE EXTENSION IF NOT EXISTS postgis;
CREATE TABLE source_snapshot (
 source_id text PRIMARY KEY, provider text NOT NULL, dataset text NOT NULL,
 source_uri text NOT NULL, retrieved_at timestamptz NOT NULL, observed_at timestamptz,
 sha256 text NOT NULL, source_crs text, vertical_datum text, license text, attribution text,
 redistribution_status text NOT NULL CHECK(redistribution_status IN ('approved','restricted','unreviewed'))
);
CREATE TABLE candidate (
 candidate_id text PRIMARY KEY, municipality_code text NOT NULL, candidate_type text NOT NULL,
 geom geometry(MultiPolygon,3067) NOT NULL, source_id text REFERENCES source_snapshot,
 footprint_area_m2 double precision, roof_usable_area_m2 double precision, geometry_lod text,
 data_quality jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX candidate_gix ON candidate USING gist(geom);
CREATE TABLE scenario (
 scenario_id text PRIMARY KEY, aircraft_class text NOT NULL, mission_type text NOT NULL,
 assumptions jsonb NOT NULL, rule_version text NOT NULL, valid_from timestamptz NOT NULL
);
CREATE TABLE feature_observation (
 observation_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 candidate_id text REFERENCES candidate NOT NULL, scenario_id text REFERENCES scenario NOT NULL,
 feature_name text NOT NULL, numeric_value double precision, unit text, lower_bound double precision, upper_bound double precision,
 source_id text REFERENCES source_snapshot, observed_at timestamptz, computed_at timestamptz NOT NULL DEFAULT now(),
 method_version text NOT NULL, evidence_state text NOT NULL CHECK(evidence_state IN ('observed','derived','assumed','missing')),
 CHECK(lower_bound IS NULL OR upper_bound IS NULL OR lower_bound<=upper_bound)
);
CREATE INDEX feature_lookup ON feature_observation(candidate_id,scenario_id,feature_name);
CREATE TABLE gate_evidence (
 candidate_id text REFERENCES candidate, scenario_id text REFERENCES scenario, gate_name text,
 state text NOT NULL CHECK(state IN ('pass','fail','unknown')), rule_reference text NOT NULL,
 source_id text REFERENCES source_snapshot, reviewer text, valid_until timestamptz,
 PRIMARY KEY(candidate_id,scenario_id,gate_name)
);
CREATE TABLE assessment (
 candidate_id text REFERENCES candidate, scenario_id text REFERENCES scenario, run_id text,
 model_version text NOT NULL, generated_at timestamptz NOT NULL DEFAULT now(),
 score double precision CHECK(score BETWEEN 0 AND 100), lower_bound double precision NOT NULL,
 upper_bound double precision NOT NULL, coverage double precision NOT NULL CHECK(coverage BETWEEN 0 AND 1),
 status text NOT NULL, explanation jsonb NOT NULL, operational_approval boolean NOT NULL DEFAULT false CHECK(NOT operational_approval),
 CHECK(0<=lower_bound AND lower_bound<=upper_bound AND upper_bound<=100),
 PRIMARY KEY(candidate_id,scenario_id,run_id)
);
