#!/bin/bash
#SBATCH --job-name=va-fetch
#SBATCH --account=project_XXXXXXX
#SBATCH --partition=small
#SBATCH --time=24:00:00
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=8G
#SBATCH --array=1-9
#SBATCH --output=logs/fetch_%A_%a.out
# Download open data for one city per array task (network-bound; keep CPU small).
# Secrets: put MML_API_KEY / FINGRID_API_KEY in ~/.openskyfi.env (chmod 600), never in the repo.
set -euo pipefail
export CSC_ENV_INIT_NON_INTERACTIVE=yes
source ~/.openskyfi.env
export PATH=/projappl/${SLURM_JOB_ACCOUNT}/openskyfi-env/bin:$PATH
CITY=$(sed -n "${SLURM_ARRAY_TASK_ID}p" cities.txt)
DATA=/scratch/${SLURM_JOB_ACCOUNT}/openskyfi/data
for SRC in statfi_pop_1km statfi_paavo mml_topo_ogc syke_protected_areas museovirasto_protected digitraffic_tms; do
  openskyfi fetch "$SRC" "$CITY" --data "$DATA" || echo "WARN: $SRC failed for $CITY"
done
openskyfi fetch fmi_open_data "$CITY" --data "$DATA" --param years=3 || echo "WARN: FMI failed"
openskyfi normalise "$CITY" --data "$DATA"
