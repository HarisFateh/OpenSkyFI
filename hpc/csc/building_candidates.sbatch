#!/bin/bash
#SBATCH --job-name=openskyfi-building-roofs
#SBATCH --account=project_2023200
#SBATCH --partition=small
#SBATCH --time=00:30:00
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=12G
#SBATCH --output=/scratch/project_2023200/openskyfi/logs/building-roofs-%j.out

set -euo pipefail

module load python-geo
export CW_FORCE_CONDA_ACTIVATE=1
source /projappl/project_2023200/openskyfi-venv-cpu/bin/activate
cd /projappl/project_2023200/OpenSkyFI

INPUT=/scratch/project_2023200/openskyfi/features/kalasatama_roof_candidates_2019
OUTPUT=/scratch/project_2023200/openskyfi/features/kalasatama_building_roof_candidates_2019

mkdir -p "$(dirname "$OUTPUT")"

python -m openskyfi.building_candidates \
  --input-dir "$INPUT" \
  --output-dir "$OUTPUT"

echo "Building-level rooftop candidates and QA report:"
ls -lh "$OUTPUT"
cat "$OUTPUT/qa_report.json"
