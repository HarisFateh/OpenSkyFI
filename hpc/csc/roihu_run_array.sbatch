#!/bin/bash
#SBATCH --job-name=va-run
#SBATCH --account=project_XXXXXXX
#SBATCH --partition=small
#SBATCH --time=12:00:00
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --array=0-35            # 9 cities x 4 profiles
#SBATCH --output=logs/run_%A_%a.out
# One model run per (city, profile). Helsinki-size runs take minutes; the Monte Carlo part dominates.
set -euo pipefail
export CSC_ENV_INIT_NON_INTERACTIVE=yes
export PATH=/projappl/${SLURM_JOB_ACCOUNT}/openskyfi-env/bin:$PATH
export OMP_NUM_THREADS=${SLURM_CPUS_PER_TASK}
mapfile -t CITIES < cities.txt
PROFILES=(passenger_air_taxi airport_shuttle medical_logistics cargo_drone_hub)
CITY=${CITIES[$((SLURM_ARRAY_TASK_ID / 4))]}
PROFILE=${PROFILES[$((SLURM_ARRAY_TASK_ID % 4))]}
SCR=/scratch/${SLURM_JOB_ACCOUNT}/openskyfi
# local fast disk for temporary files
cd "${TMPDIR:-/tmp}"
openskyfi run "$CITY" --data "$SCR/data" --out "$SCR/runs" --profile "$PROFILE"
