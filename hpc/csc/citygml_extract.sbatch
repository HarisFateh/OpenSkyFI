#!/bin/bash
#SBATCH --job-name=openskyfi-roof-extract
#SBATCH --account=project_2023200
#SBATCH --partition=small
#SBATCH --time=00:45:00
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=12G
#SBATCH --output=/scratch/project_2023200/openskyfi/logs/citygml-roofs-%j.out

set -euo pipefail

module load python-geo
export CW_FORCE_CONDA_ACTIVATE=1
source /projappl/project_2023200/openskyfi-venv-cpu/bin/activate
cd /projappl/project_2023200/OpenSkyFI

BASE=/scratch/project_2023200/openskyfi/raw/helsinki_3d
GML="$BASE/extracted/Helsinki3D_CityGML_Kalasatama_20190326.gml"
ZIP="$BASE/Helsinki3D_Kalasatama.zip"
OUT=/scratch/project_2023200/openskyfi/standard/helsinki_kalasatama_citygml_2019

test -s "$GML"
test -s "$ZIP"
mkdir -p "$OUT"

python -m openskyfi.citygml \
  --input "$GML" \
  --output-dir "$OUT" \
  --source-crs EPSG:3879 \
  --vertical-crs N2000 \
  --h3-resolutions 9,10 \
  --planarity-tolerance-m 0.05 \
  --source-archive "$ZIP" \
  --expected-gml-sha256 2e375fd3c87384369ff7743cd13c6aba857868905324a557289023dfada8d773 \
  --expected-archive-sha256 ef6a787068b82642e5a0be5e20268e137075bb41fdbf0ec88619ad79926e2299

echo "Outputs: $OUT"
ls -lh "$OUT"
