#!/usr/bin/env bash
# Execute from CPU LOGIN after: module load allas; allas-conf project_2023200
# No secrets stored in the repository. Never use generic s3allas: remote here.
set -euo pipefail

PROJECT=project_2023200
REMOTE="s3allas-\${PROJECT}"
PREFIX="project-2023200-openskyfi"
SCR="/scratch/\${PROJECT}/openskyfi"

command -v rclone >/dev/null || { echo "Run 'module load allas' first"; exit 2; }
if ! rclone listremotes | grep -Fxq "\${REMOTE}:"; then
  echo "Missing project-specific Allas remote \${REMOTE}:"
  echo "Run: module load allas && allas-conf \${PROJECT}"; exit 2
fi

# Namespaced, private-by-default buckets. Create does not change public policy.
for BUCKET in raw standard features models runs exports; do
  rclone mkdir "\${REMOTE}:\${PREFIX}-\${BUCKET}"
done

backup_and_check() {
  local name="$1"
  local source="\${SCR}/\${name}"
  local target="\${REMOTE}:\${PREFIX}-\${name}"
  if [[ ! -d "\${source}" ]] || [[ -z "$(find "\${source}" -mindepth 1 -maxdepth 1 -print -quit)" ]]; then
    echo "Skipping empty or missing \${source}"
    return
  fi
  echo "Copying \${name} to private Allas bucket..."
  rclone copy -P "\${source}" "\${target}"
  echo "Verifying \${name}..."
  rclone check "\${source}" "\${target}" --one-way
}

# Durable derived products and experiment artefacts.
backup_and_check runs
backup_and_check features
backup_and_check models
backup_and_check exports

# Raw source snapshots and the full standardised archive can be much larger.
# Copy those deliberately after checking source terms, data volume and allocation.
echo "Verified backup pass complete. Raw and standard archives were not copied automatically."
echo "All buckets must remain PRIVATE. Public data release is a separate review."
