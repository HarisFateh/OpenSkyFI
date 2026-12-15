#!/usr/bin/env bash
# Execute from ROIHU CPU LOGIN node as harism. No computing jobs run here.
set -euo pipefail

PROJECT=project_2023200
APP="/projappl/${PROJECT}"
SCR="/scratch/${PROJECT}/openskyfi"
REPO="${APP}/OpenSkyFI"
VENV="${APP}/openskyfi-venv-cpu"

test -d "${APP}" && test -d "/scratch/${PROJECT}" || {
  echo "CSC project application/scratch area missing. Check csc-workspaces."; exit 2;
}

mkdir -p "${SCR}"/{logs,runs,raw,standard,features,models,exports,staging}
cd "${APP}"

if [[ -d "${REPO}/.git" ]]; then
  echo "Repository already exists. Preserving local changes; check git status first."
  cd "${REPO}"
  git status --short
else
  git clone https://github.com/HarisFateh/OpenSkyFI.git
fi

cd "${REPO}"
echo "Repository revision: $(git rev-parse --short HEAD)"
echo "Current branch: $(git branch --show-current)"

module load python-geo
if [[ ! -x "${VENV}/bin/python" ]]; then
  python3 -m venv --system-site-packages "${VENV}"
fi
# Some CSC module wrappers require this when activating venv.
export CW_FORCE_CONDA_ACTIVATE=1
source "${VENV}/bin/activate"
export PIP_CACHE_DIR="${SCR}/staging/pip-cache"

python3 -m pip install --no-cache-dir -e '.[dev]'
python3 -c 'import h3, shapely, pyproj; import openskyfi; print("OpenSkyFI CPU dependencies OK")'
echo "Ready. Submit hpc/csc/cpu_smoke.sbatch from this CPU login node."
echo "Project: ${PROJECT}; venv: ${VENV}; logs: ${SCR}/logs"
