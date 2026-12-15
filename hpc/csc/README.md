# OpenSkyFI deployment on CSC Roihu and Allas

**CSC project:** `project_2023200` — dedicated OpenSkyFI allocation.
**Status:** deployment scripts are prepared and syntax-checked; they have **not** been executed on the user's CSC project by GitHub Actions. Run on the specified login node, then inspect Slurm jobs.

## Where to run
- CPU LOGIN: `ssh harism@roihu-cpu.csc.fi`; do Git operations, installation and Allas setup here.
- CPU COMPUTE: Slurm scripts `cpu_smoke.sbatch` (queue `test`) and `helsinki_pilot.sbatch` (queue `small`).
- GPU LOGIN: `ssh harism@roihu-gpu.csc.fi`; submit `gpu_smoke.sbatch` only from here.
- GPU COMPUTE: `gputest` with one GH200 and `python-pytorch/2.13`.
- Allas: a project-scoped S3 rclone remote, not the generic `s3allas:` which may target another one of your CSC projects.

## 1. CPU login: initialise
```bash
ssh harism@roihu-cpu.csc.fi
bash /projappl/project_2023200/OpenSkyFI/hpc/csc/bootstrap_cpu.sh
```
For a brand-new workspace, clone first:
```bash
cd /projappl/project_2023200
git clone https://github.com/HarisFateh/OpenSkyFI.git
bash OpenSkyFI/hpc/csc/bootstrap_cpu.sh
```
The installer uses `python-geo` and creates a project-local venv in `/projappl/project_2023200/openskyfi-venv-cpu`. CSC recommends `--system-site-packages` so installed geo packages are visible. If CSC virtualenv activation fails, check `CW_FORCE_CONDA_ACTIVATE=1` and use the Python usage guide.

## 2. CPU login: scientific test and real pilot
```bash
cd /projappl/project_2023200/OpenSkyFI
sbatch hpc/csc/cpu_smoke.sbatch
squeue -u harism
tail -n 50 /scratch/project_2023200/openskyfi/logs/cpu-smoke-*.out
sbatch hpc/csc/helsinki_pilot.sbatch
squeue -u harism
tail -n 60 /scratch/project_2023200/openskyfi/logs/helsinki-*.out
```
Only inspect logs after job completes; `tail` while it runs may return partial logs. `sacct -j <jobid> --format=JobID,State,Elapsed,AllocCPUS,MaxRSS,ExitCode` provides accounting.
Outputs are under `/scratch/project_2023200/openskyfi/runs/`. The CPU test uses synthetic assumptions. Helsinki pilot uses a bounded real WFS dataset and may fail if the compute nodes cannot reach the city endpoint. Do not equate footprints to rooftops or suitability labels.

## 3. CPU login: private Allas buckets and backup
```bash
module load allas
allas-conf project_2023200    # enter your CSC password in terminal
rclone listremotes
rclone lsd s3allas-project_2023200:
bash /projappl/project_2023200/OpenSkyFI/hpc/csc/allas_init_and_backup.sh
```
Allas S3 rclone remotes are named `s3allas-project_2023200:`. Keys are stored in the user's home directory; do not print or share them. Script uses `rclone copy` and verifies with `rclone check`. Allas is object storage, not POSIX disk; do not expect to `cd` into buckets.

## 4. GPU login: hardware validation
```bash
ssh harism@roihu-gpu.csc.fi
cd /projappl/project_2023200/OpenSkyFI
sbatch hpc/csc/gpu_smoke.sbatch
squeue -u harism
tail -n 70 /scratch/project_2023200/openskyfi/logs/gpu-smoke-*.out
```
The smoke job only confirms CUDA/PyTorch. No model is currently trained or validated. Do not use the x86 CPU Python venv on the ARM GH200 nodes. For actual model training create a separate GPU environment with labelled imagery and a validation split.

## Notes
- Avoid substantial work on login nodes. Launch resource-consuming code through Slurm.
- The project's scratch quota is 250 GB with a 180-day cleanup policy. Allas serves as longer-lived storage; proactively back up immutable run results.
- Source code is in `/projappl/project_2023200/OpenSkyFI`. If you upload ZIPs manually, their usual arrival location is `/users/harism/`; transfer into project scratch before processing. Never store bulk datasets or venvs in the personal home directory.
- `csc-projects` shows BUs. `csc-workspaces` shows filesystem quotas. These are distinct from Allas bucket capacities/permissions.
- Sample emissions inputs in `examples/emissions_scenario.json` are invented, not aircraft measured values. Fingrid live data requires a safely stored `FINGRID_API_KEY`; do not commit it.
- This deployment does not merge conflicting Vertiport Atlas PR #2. The scripts use the currently merged `main` research engine.

References:
- https://docs.csc.fi/support/tutorials/python-usage-guide/
- https://docs.csc.fi/supercomputing/running/batch-job-partitions/
- https://docs.csc.fi/apps/pytorch/
- https://docs.csc.fi/data/Allas/using_allas/allas-conf/
- https://docs.csc.fi/data/Allas/using_allas/rclone/


## 5. Helsinki CityGML semantic roof extraction pilot

The Kalasatama 2019 CityGML sample is a real semantic CityGML 2.0 source. The extractor reads Building, BuildingPart, RoofSurface, Polygon, exterior and interior rings. It creates:
- buildings.jsonl: one record per Building / BuildingPart with aggregated roof evidence.
- roof_surfaces.jsonl: one record per semantic RoofSurface.
- roof_polygons.geojson: roof polygon geometries transformed horizontally to WGS84; vertical N2000 values remain explicit properties rather than being incorrectly placed in RFC 7946 GeoJSON Z coordinates.
- h3_roof_metrics_r9.json and h3_roof_metrics_r10.json: real derived roof-geometry aggregates.
- manifest.json: checksums, attribution, licence, CRS, QA counts and limitations.

The extractor verifies the expected GML and ZIP SHA-256 values supplied for the Kalasatama sample. It uses EPSG:3879 horizontally and N2000 vertically according to City of Helsinki model metadata. Planar 3D surface area and slope are only reported when the polygon is planar within the configured tolerance. Invalid and non-planar geometries remain explicitly flagged; no automatic geometry repair is applied.

These are geometry measurements, not rooftop suitability, structural capacity or aviation approvals. The 2019 Kalasatama sample is not a citywide or current inventory.

### Run on Roihu CPU login
    cd /projappl/project_2023200/OpenSkyFI
    git pull --ff-only

### Submit on Roihu CPU login
    sbatch hpc/csc/citygml_extract.sbatch
    squeue -u harism

### Inspect after completion
    sacct -j JOBID --format=JobID,JobName,State,Elapsed,AllocCPUS,MaxRSS,ExitCode
    tail -n 100 /scratch/project_2023200/openskyfi/logs/citygml-roofs-JOBID.out

### Back up to Allas
    rclone copy -P /scratch/project_2023200/openskyfi/standard/helsinki_kalasatama_citygml_2019 s3allas-project_2023200:project-2023200-openskyfi-standard/helsinki_kalasatama_citygml_2019
    rclone check /scratch/project_2023200/openskyfi/standard/helsinki_kalasatama_citygml_2019 s3allas-project_2023200:project-2023200-openskyfi-standard/helsinki_kalasatama_citygml_2019 --one-way


## 6. Rooftop candidate geometry preparation

This step creates one geometry-only screening unit per semantic CityGML RoofSurface. It is not a suitability model and does not infer a safe landing area.

Run from the CPU login node after the CityGML extraction has completed:

    cd /projappl/project_2023200/OpenSkyFI
    git pull --ff-only
    sbatch hpc/csc/roof_candidates.sbatch
    squeue -u harism

Inspect the completed job:

    sacct -j JOBID --format=JobID,JobName,State,Elapsed,AllocCPUS,MaxRSS,ExitCode
    cat /scratch/project_2023200/openskyfi/features/kalasatama_roof_candidates_2019/summary.json

Outputs are written to:

    /scratch/project_2023200/openskyfi/features/kalasatama_roof_candidates_2019/

The GeoJSON contains one feature per semantic roof surface, with source identifiers, geometry completeness, roof plan area, available 3D area, median slope, source vintage and explicit missing-feature flags. It deliberately produces no suitability score.

After the Allas credentials have been rotated and the project-specific remote has been reconfigured, create the features bucket and copy/verify the output:

    module load allas
    allas-conf project_2023200
    rclone mkdir s3allas-project_2023200:project-2023200-openskyfi-features
    rclone copy -P /scratch/project_2023200/openskyfi/features/kalasatama_roof_candidates_2019 s3allas-project_2023200:project-2023200-openskyfi-features/kalasatama_roof_candidates_2019
    rclone check /scratch/project_2023200/openskyfi/features/kalasatama_roof_candidates_2019 s3allas-project_2023200:project-2023200-openskyfi-features/kalasatama_roof_candidates_2019 --one-way


## 7. Validate the generated rooftop screening units

After the candidate-generation job, the same output can be checked without repeating geometry extraction:

    module load python-geo
    export CW_FORCE_CONDA_ACTIVATE=1
    source /projappl/project_2023200/openskyfi-venv-cpu/bin/activate
    cd /projappl/project_2023200/OpenSkyFI

    OUT=/scratch/project_2023200/openskyfi/features/kalasatama_roof_candidates_2019
    python -m openskyfi.validate_candidates --input-dir "$OUT" --output-dir "$OUT"
    cat "$OUT/qa_report.json"

The validator checks GeoJSON and JSONL agreement, unique IDs, geometry validity, Finland/WGS84 bounds, centroid consistency, area/slope ranges, provenance and summary counts. Two missing geometries are reported as unresolved warnings, not silently discarded. A passed geometry QA report does not mean a candidate is suitable or approved.
