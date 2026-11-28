#!/usr/bin/env bash
# Build Nix targets. On failure, triage the log with `rrn triage` and retry
# once only when config/triage.yaml allows it (cache timeout, quarantined test).
# Usage: scripts/nix-build-triaged.sh .#rr-nav .#rr-planner ...
set -euo pipefail

if [ "$#" -eq 0 ]; then
  echo "nothing to build"
  exit 0
fi

log="$(mktemp)"
summary="${GITHUB_STEP_SUMMARY:-/dev/null}"

attempt() {
  set +e
  nix build --print-build-logs --no-link "$@" 2>&1 | tee "$log"
  local rc="${PIPESTATUS[0]}"
  set -e
  return "$rc"
}

if attempt "$@"; then
  exit 0
fi

set +e
rrn triage "$log" | tee -a "$summary"
verdict="${PIPESTATUS[0]}"
set -e

if [ "$verdict" -eq 75 ]; then
  echo "triage: retry allowed by policy, retrying once" | tee -a "$summary"
  if attempt "$@"; then
    exit 0
  fi
  rrn triage "$log" | tee -a "$summary" || true
fi
exit 1
