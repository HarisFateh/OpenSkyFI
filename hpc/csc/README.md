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
