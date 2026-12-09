#!/bin/bash
# Stage raw data and results between Roihu scratch and Allas object storage.
#   ./allas_sync.sh push-raw   -> upload data/<city>/raw to bucket <project>-openskyfi-raw
#   ./allas_sync.sh pull-raw   -> download raw data to scratch before a run
#   ./allas_sync.sh push-runs  -> upload model outputs to bucket <project>-openskyfi-runs
# Allas is S3-compatible; after `allas-conf --mode s3cmd` the same buckets work with rclone/boto3/DuckDB.
set -euo pipefail
PROJECT=${PROJECT:?set PROJECT=project_XXXXXXX}
SCR=/scratch/${PROJECT}/openskyfi
module load allas
allas-conf --mode swift "${PROJECT}" >/dev/null 2>&1 || true   # interactive the first time
case "${1:-}" in
  push-raw)  rclone copy -P "${SCR}/data"  "allas:${PROJECT}-openskyfi-raw"  --include "*/raw/**" ;;
  pull-raw)  rclone copy -P "allas:${PROJECT}-openskyfi-raw" "${SCR}/data" ;;
  push-std)  rclone copy -P "${SCR}/data"  "allas:${PROJECT}-openskyfi-std"  --include "*/std/**" ;;
  push-runs) rclone copy -P "${SCR}/runs"  "allas:${PROJECT}-openskyfi-runs" ;;
  *) echo "usage: $0 push-raw|pull-raw|push-std|push-runs"; exit 1 ;;
esac
