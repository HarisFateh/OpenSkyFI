# Research architecture
Raw source snapshots -> rights/provenance checks -> CRS and vertical datum harmonisation -> candidate geometry -> spatial feature observations -> scenario gates -> uncertainty-aware scoring -> independent review -> versioned datasets/API/3D visualisation.

Use EPSG:3067 for national horizontal metric analysis, preserve original CRS, and explicitly track N2000 or other vertical datums. Never assume a vertical datum from a horizontal EPSG code. Separate building footprints, actual roof surfaces, land parcels and zones. Source IDs must be namespaced across providers and dataset versions.

Feature groups: geometry, acoustic exposure, weather availability, mobility/demand, environment, energy/emissions, economics. Hard gates: airspace, planning, structural/ground engineering, obstacle assessment, emergency access. Missing information must remain unknown. No model result authorises flight.

The pilot is an acquisition and geometry QA test only. Future modules require source-specific data rights, validation against surveyed geometry, aircraft-specific engineering inputs and an independent reviewer. Keep baseline noise separate from simulated aircraft noise; separate electricity-only CO2 from lifecycle CO2e.

Validation: unit/integration tests; completeness and CRS QA; city/spatial block/temporal holdouts; expert inter-rater agreement; calibration and uncertainty coverage; compare to simple transparent baselines. Do not train on synthetic score labels as if they were real ground truth.
