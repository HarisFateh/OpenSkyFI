#!/bin/bash
#SBATCH --job-name=openskyfi-test
#SBATCH --partition=small
#SBATCH --time=00:20:00
#SBATCH --cpus-per-task=2
#SBATCH --mem=4G
#SBATCH --output=openskyfi-%j.log
set -euo pipefail
: "${OPENSKYFI_ROOT:?Set approved project path}"
: "${OPENSKYFI_PYTHON:?Set installed Python environment path}"
cd "$OPENSKYFI_ROOT"
export OMP_NUM_THREADS="$SLURM_CPUS_PER_TASK"
"$OPENSKYFI_PYTHON" -m openskyfi.cli score examples/synthetic_scenarios.json "outputs/synthetic-${SLURM_JOB_ID}.json"
