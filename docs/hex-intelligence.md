# Hexagonal intelligence and entropy: design and scientific limitations

## Why city-centre pins were inadequate
Pins identify a city context only. Spatial screening requires a systematic tessellation and, separately, building or parcel candidate identification. The preview generates **H3 spatial cells at resolutions 8–10 and rings 4/8/12 around 11 city context centres**. A disk around a point is NOT the city's administrative boundary. A future national computation will fill official municipal/urban polygons, apply disjoint restrictions, and intersect real parcel/building features.

H3 cells are indices used to aggregate and compare spatial observations, not approved landing sites, coordinates of guaranteed infrastructure, or survey boundaries. Hexes have slightly varying areas; densities should use H3-reported cell area, not raw counts, in cross-resolution comparisons.

## One spatial cell, many evidence records
Key each record by H3 ID, time validity, source snapshot, feature name, scenario and version. Retain source CRS (EPSG:3067 metric processing), provenance, redistribution class, missingness and unit. Observations must be distinguishable from estimates, synthetic values, and expert assumptions. Rooftop suitability is a *separate facility-level problem* within candidate hexes, not an outcome of hex-level foot-print density.

## Multi-criteria desirability
Features are oriented so high f means preferable, not simply higher noise/emission. Each f_j in [0,1] and scenario user weights w_j≥0, Σw=1. The Python and JS screening implementations give missing-feature intervals:
 S_low = 100 Σ_known w_j f_j
 S_high = S_low + 100 Σ_missing w_j.
Critical regulatory/engineering gates remain pass/fail/unknown. A fail excludes a candidate; unknown gates prohibit a complete result.

## Contribution entropy
Among *observed* feature contributions c_j=w_j f_j, define p_j=c_j / Σc and H=-Σ p_j ln p_j / ln(K), K being the number of observed positively weighted criteria. All-zero contributions return null; K=1 returns zero. H∈[0,1] reports whether positive contributions are concentrated or spread across criteria. High H is not high feasibility, higher data quality, safety, or confidence. Entropy is not substituted for missing-feature interval width. For illustrative cells, the values and scores are **synthetic**, deterministic and not empirical labels.

## Spatial heterogeneity entropy — next layer
With verified neighbours from H3 one-ring adjacency, group *observed, comparable* scores into predefined bins, then compute normalized Shannon entropy of the local bin-count proportions. Report separately as neighbourhood heterogeneity; do not interpret as confidence. Spatial autocorrelation, sample size and support size matter.

## Emissions as a measured criterion
Run emissions from time-stamped mission, grid-intensity and asset-lifecycle factors. Convert to a desirability orientation only by an explicitly chosen, versioned scenario threshold (the browser currently uses a visible **invented demonstration threshold**). National grid factor is common across Finnish cells at the same time and must not be spatially fabricated; cells can differ in travel distance, ground baseline, exposure and infrastructure requirements. A real feature is **unknown** until its necessary data are available.

## Real Helsinki observations (bounded pilot)
A dedicated aggregator reuses the successful WFS pilot outputs, transforms centroids to H3, and publishes **attributed, aggregated building counts and footprint area** per occupied H3. It keeps official source coverage geometry and provenance, and clearly marks all other cells unobserved, not zero. This does not produce a suitability score. Any real publication carries City of Helsinki CC BY 4.0 attribution and methods.

## On scientific completion
This is an implemented research baseline, not a fully validated aviation emissions LCA or nationwide siting solution. Before scientific/commercial claims: real city boundaries; H3 build footprint statistics; actual NLS LOD/roof geometry, airspace, noise and weather; aircraft-specific power curves, embodied LCA inventory and marginal electricity scenarios; consistent travel demand baselines; on-site engineering review; data licences; temporal/spatial holdouts; calibrated intervals; practitioner review.

References:
- https://h3geo.org/docs/
- https://data.fingrid.fi/en/datasets/265
- https://data.fingrid.fi/en/datasets/396
- https://avoindata.suomi.fi/data/fi/dataset/helsingin-rakennukset
