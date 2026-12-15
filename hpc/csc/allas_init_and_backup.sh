#!/usr/bin/env bash
# Execute from CPU LOGIN after: module load allas; allas-conf project_2023200
# No secrets stored in the repository. Never use generic s3allas: remote here.
set -euo pipefail

PROJECT=project_2023200
REMOTE="s3allas-${PROJECT}"
PREFIX="project-2023200-openskyfi"
SCR="/scratch/${PROJECT}/openskyfi"

command -v rclone >/dev/null || { echo "Run 'module load allas' first"; exit 2; }
if ! rclone listremotes | grep -Fxq "${REMOTE}:"; then
  echo "Missing project-specific Allas remote ${REMOTE}:"
  echo "Run: module load allas && allas-conf ${PROJECT}"; exit 2
fi

# Namespaced, private-by-default buckets. Create does not change public policy.
for BUCKET in raw standard features models runs exports; do
  rclone mkdir "${REMOTE}:${PREFIX}-${BUCKET}"
done

if [[ ! -d "${SCR}/runs" ]]; then
  echo "No run directory yet; first submit CPU experiments"; exit 2
fi
echo "Uploading CSC research outputs by COPY (no local deletions)..."
rclone copy -P "${SCR}/runs" "${REMOTE}:${PREFIX}-runs"
echo "Verifying transferred objects..."
rclone check "${SCR}/runs" "${REMOTE}:${PREFIX}-runs" --one-way
echo "Allas project backup verified: ${REMOTE}:${PREFIX}-runs"
echo "These buckets must remain PRIVATE. Public data release is separate."
