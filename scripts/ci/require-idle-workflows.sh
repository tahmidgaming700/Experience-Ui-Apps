#!/usr/bin/env bash
#
# Fail if a dispatched run of any of the given workflows is queued or running
# (needs GH_TOKEN with actions:read).
#
#   require-idle-workflows.sh <workflow file name>...
#
# The 2.0 workflows use it before rewriting an Android 11 manifest (experience-ui-11-*.json) to
# offer 2.0: the 1.x workflows rewrite the same file when they publish and use other concurrency
# groups, so a 1.x publish running at the same time could overwrite the offer, or be overwritten
# by it. Only workflow_dispatch runs count (push runs of the 1.x workflows never publish).
set -euo pipefail
repo="${GITHUB_REPOSITORY:?}"
busy=0
for wf in "$@"; do
  for status in queued in_progress waiting pending requested; do
    n="$(gh api "repos/$repo/actions/workflows/$wf/runs?event=workflow_dispatch&status=$status&per_page=1" --jq '.total_count')"
    if [[ "$n" != 0 ]]; then
      echo "::error::$wf has $n dispatched run(s) $status. Wait until it has finished (it rewrites the same Android 11 OTA manifest), then re-run this job."
      busy=1
    fi
  done
done
exit "$busy"
