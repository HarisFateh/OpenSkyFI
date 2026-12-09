#!/bin/bash
# One-time environment setup on Roihu (run on a CPU login node: ssh <user>@roihu-cpu.csc.fi).
# Uses CSC's Tykky container wrapper so thousands of Python files do not stress the parallel file system.
# Check the current module names with `module avail` - CSC may rename modules on Roihu.
set -euo pipefail
PROJECT=${PROJECT:?set PROJECT=project_XXXXXXX}
PREFIX=/projappl/${PROJECT}/openskyfi-env

module purge
module load tykky
pip-containerize new --prefix "${PREFIX}" "$(dirname "$0")/requirements.txt"
export PATH="${PREFIX}/bin:$PATH"
# install the package itself inside the container (Tykky runs the post-install script in the image)
echo "pip install --no-deps /projappl/${PROJECT}/OpenSkyFI" > /tmp/va_post_install.sh
pip-containerize update "${PREFIX}" --post-install /tmp/va_post_install.sh
echo "Add to your jobs:  export PATH=${PREFIX}/bin:\$PATH"
