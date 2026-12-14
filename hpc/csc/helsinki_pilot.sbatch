#!/bin/bash
#SBATCH --job-name=openskyfi-helsinki
#SBATCH --account=project_2023200
#SBATCH --partition=small
#SBATCH --time=01:00:00
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=12G
#SBATCH --output=/scratch/project_2023200/openskyfi/logs/helsinki-%j.out

# Acquire one bounded 1 km x 1 km window; fail closed if WFS is unreachable.
set -euo pipefail
module load python-geo
export CW_FORCE_CONDA_ACTIVATE=1
source /projappl/project_2023200/openskyfi-venv-cpu/bin/activate
cd /projappl/project_2023200/OpenSkyFI

RUN="/scratch/project_2023200/openskyfi/runs/helsinki-${SLURM_JOB_ID}"
mkdir -p "${RUN}"

openskyfi pilot-helsinki \
  --bbox 385000 6670000 386000 6671000 \
  --output-dir "${RUN}/pilot" --limit 500 \
  --max-depth 2 --max-requests 21

python3 scripts/build_helsinki_dataset.py \
  --pilot-dir "${RUN}/pilot" \
  --out "${RUN}/hf-footprint-metrics"

python3 -m openskyfi.grid_evidence \
  --pilot-dir "${RUN}/pilot" \
  --out "${RUN}/observed-h3"

python3 scripts/build_web_h3.py \
  --out "${RUN}/h3-study-geometry"

python3 - <<'PY'
import os, json
from pathlib import Path
run=Path("/scratch/project_2023200/openskyfi/runs") / ("helsinki-"+os.environ["SLURM_JOB_ID"])
summary=json.loads((run/"pilot/summary.json").read_text())
print("Real Helsinki pilot result:",summary)
print("Actual buildings are recorded only in this bounded WFS window.")
print("Other H3 city polygons are geometries, NOT measured suitability.")
PY
echo "Results: ${RUN}"
