#!/bin/bash
#SBATCH --job-name=openskyfi-cpu-smoke
#SBATCH --account=project_2023200
#SBATCH --partition=test
#SBATCH --time=00:10:00
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=6G
#SBATCH --output=/scratch/project_2023200/openskyfi/logs/cpu-smoke-%j.out

set -euo pipefail
module load python-geo
export CW_FORCE_CONDA_ACTIVATE=1
source /projappl/project_2023200/openskyfi-venv-cpu/bin/activate
cd /projappl/project_2023200/OpenSkyFI

RUN="/scratch/project_2023200/openskyfi/runs/cpu-smoke-${SLURM_JOB_ID}"
mkdir -p "${RUN}"
printf 'Revision: '; git rev-parse --short HEAD
printf 'Started: '; date -u
python3 -m pytest -q | tee "${RUN}/test-results.txt"
python3 -m openskyfi.emissions examples/emissions_scenario.json --draws 100 --out "${RUN}/emissions-synthetic.json"
python3 -m openskyfi.hexgrid --city Helsinki --resolution 9 --ring 8 --out "${RUN}/helsinki-h3-reference.geojson"
python3 -m openskyfi.grid_carbon \
  --input examples/fingrid_synthetic_15min.json \
  --required-kwh 20 --max-kw 40 \
  --out "${RUN}/charging-synthetic.json"
printf 'Finished: '; date -u
printf 'Result directory: %s\n' "${RUN}"
