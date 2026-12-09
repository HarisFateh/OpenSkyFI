#!/bin/bash
#SBATCH --job-name=va-roofs
#SBATCH --account=project_XXXXXXX
#SBATCH --partition=small
#SBATCH --time=06:00:00
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=48G
#SBATCH --array=1-9
#SBATCH --output=logs/roofs_%A_%a.out
# Roof slope/roughness/clutter from a DSM mosaic per city (built beforehand from MML laser 0.5 p
# tiles with PDAL/GDAL, e.g. `pdal pipeline dsm.json` -> dsm_<city>.tif at 0.5-1 m, EPSG:3067).
set -euo pipefail
export CSC_ENV_INIT_NON_INTERACTIVE=yes
export PATH=/projappl/${SLURM_JOB_ACCOUNT}/openskyfi-env/bin:$PATH
CITY=$(sed -n "${SLURM_ARRAY_TASK_ID}p" cities.txt)
SCR=/scratch/${SLURM_JOB_ACCOUNT}/openskyfi
openskyfi roofs "$CITY" "$SCR/dsm/dsm_${CITY}.tif" --data "$SCR/data" --source mml_laser_05p
