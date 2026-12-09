-- OpenSkyFI Vertiport Atlas - PostGIS schema for the production database
-- (e.g. CSC Pukki database-as-a-service, or any PostgreSQL >= 14 with PostGIS >= 3.3).
-- Analysis files (GeoParquet) remain the system of record; this schema serves APIs, dashboards and
-- client deliveries. Metric CRS: EPSG:3067 (ETRS-TM35FIN).

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE SCHEMA IF NOT EXISTS openskyfi_atlas;
SET search_path = openskyfi_atlas, public;

-- --------------------------------------------------------------------- provenance
CREATE TABLE IF NOT EXISTS source (
    source_id        text PRIMARY KEY,
    name             text NOT NULL,
    publisher        text,
    licence          text NOT NULL,
    redistribution   text NOT NULL CHECK (redistribution IN ('open','share_alike','internal','prohibited')),
    attribution      text NOT NULL,
    url              text,
    verified_on      date
);

CREATE TABLE IF NOT EXISTS retrieval (            -- one row per downloaded file (from manifest.jsonl)
    retrieval_id     bigserial PRIMARY KEY,
    source_id        text REFERENCES source,
    city             text,
    retrieved_utc    timestamptz NOT NULL,
    file_name        text,
    sha256           char(64),
    request          jsonb
);

CREATE TABLE IF NOT EXISTS model_run (
    run_id           uuid PRIMARY KEY,
    city             text NOT NULL,
    profile          text NOT NULL,           -- passenger_air_taxi | airport_shuttle | medical_logistics | cargo_drone_hub
    aircraft_class   text NOT NULL,
    code_version     text NOT NULL,
    config_hash      text NOT NULL,
    created_utc      timestamptz NOT NULL DEFAULT now(),
    sources          text[] NOT NULL,          -- lineage of every layer used
    effective_licence text NOT NULL,
    manifest         jsonb
);

-- --------------------------------------------------------------------- reference geography
CREATE TABLE IF NOT EXISTS city (
    city             text PRIMARY KEY,
    name             text NOT NULL,
    municipality_code char(3),
    boundary         geometry(MultiPolygon, 3067)
);

-- --------------------------------------------------------------------- candidate sites (stable across runs)
CREATE TABLE IF NOT EXISTS site (
    site_id          text NOT NULL,
    city             text NOT NULL REFERENCES city,
    site_type        text NOT NULL,           -- rooftop | ground_parking | ground_heliport | ground_waterfront ...
    source_ref       text,                    -- building id / parcel id in the source data
    footprint        geometry(MultiPolygon, 3067) NOT NULL,
    pad_point        geometry(Point, 3067) NOT NULL,
    pad_elev_m       real,
    area_m2          real,
    inscribed_d_m    real,
    public_owner     boolean,
    PRIMARY KEY (city, site_id)
);
CREATE INDEX IF NOT EXISTS site_footprint_gix ON site USING gist (footprint);
CREATE INDEX IF NOT EXISTS site_pad_gix ON site USING gist (pad_point);

-- --------------------------------------------------------------------- results per run
CREATE TABLE IF NOT EXISTS site_result (
    run_id           uuid REFERENCES model_run ON DELETE CASCADE,
    city             text,
    site_id          text,
    gate_status      text NOT NULL CHECK (gate_status IN ('FEASIBLE','CONDITIONAL','EXCLUDED')),
    gate_flags       jsonb,
    feasibility_class char(1) NOT NULL CHECK (feasibility_class IN ('A','B','C','D','X')),
    readiness_level  smallint,
    implementation_horizon text,
    score_total      real, score_p10 real, score_p50 real, score_p90 real, p_top10 real, topsis real,
    score_t real, score_r real, score_e real, score_d real, score_o real, score_s real, score_c real,
    data_completeness real,
    pad_capacity     smallint,
    facility_type    text,
    corridors        text,
    rank             integer,
    in_network       boolean,
    PRIMARY KEY (run_id, site_id),
    FOREIGN KEY (city, site_id) REFERENCES site (city, site_id)
);
CREATE INDEX IF NOT EXISTS site_result_class_idx ON site_result (run_id, feasibility_class, score_total DESC);

-- Long-format indicator store: every raw indicator value with unit, so new indicators need no DDL.
CREATE TABLE IF NOT EXISTS site_indicator (
    run_id           uuid REFERENCES model_run ON DELETE CASCADE,
    site_id          text,
    indicator        text,
    value            double precision,
    unit             text,
    score_0_1        real,
    PRIMARY KEY (run_id, site_id, indicator)
);

CREATE TABLE IF NOT EXISTS noise_footprint (
    run_id           uuid REFERENCES model_run ON DELETE CASCADE,
    site_id          text,
    metric           text,                    -- Lden | N60
    level_db         real,
    geom             geometry(MultiPolygon, 3067),
    PRIMARY KEY (run_id, site_id, metric, level_db)
);
CREATE INDEX IF NOT EXISTS noise_footprint_gix ON noise_footprint USING gist (geom);

CREATE TABLE IF NOT EXISTS h3_summary (
    run_id           uuid REFERENCES model_run ON DELETE CASCADE,
    h3               text,
    h3_res           smallint,
    n_candidates     integer, n_eligible integer, n_class_a integer, n_class_b integer,
    best_score       real, median_score real,
    geom             geometry(Polygon, 3067),
    PRIMARY KEY (run_id, h3)
);

CREATE TABLE IF NOT EXISTS network_solution (
    run_id           uuid REFERENCES model_run ON DELETE CASCADE,
    k                smallint,
    method           text,
    objective        double precision,
    selected_sites   text[],
    PRIMARY KEY (run_id, k)
);

-- --------------------------------------------------------------------- product views
-- Only rows whose run lineage is free of internal/prohibited sources may be served to clients.
CREATE OR REPLACE VIEW sellable_site_results AS
SELECT r.*, s.site_type, s.pad_point, s.footprint, m.profile, m.effective_licence
FROM site_result r
JOIN model_run m USING (run_id)
JOIN site s ON s.city = r.city AND s.site_id = r.site_id
WHERE m.effective_licence IN ('CC-BY-4.0', 'ODbL-1.0');

CREATE OR REPLACE VIEW best_sites AS
SELECT DISTINCT ON (r.city, m.profile, r.site_id) r.city, m.profile, r.site_id, r.feasibility_class,
       r.score_total, r.score_p10, r.score_p90, r.gate_status, r.readiness_level, s.pad_point
FROM site_result r JOIN model_run m USING (run_id)
JOIN site s ON s.city = r.city AND s.site_id = r.site_id
WHERE r.gate_status <> 'EXCLUDED'
ORDER BY r.city, m.profile, r.site_id, m.created_utc DESC;
