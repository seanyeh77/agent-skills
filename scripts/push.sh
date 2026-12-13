#!/usr/bin/env bash
# Push only if scripts/check.sh passes and everything is committed.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
[ -z "$(git status --porcelain)" ] || { echo "uncommitted changes: commit them first" >&2; exit 1; }
git fetch -q origin
scripts/check.sh
git push origin HEAD
