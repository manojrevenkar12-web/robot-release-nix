#!/usr/bin/env bash
# Build exactly the packages whose derivation changed since BASE.
# Usage: scripts/ci-affected.sh [BASE]   (default: origin/main)
set -euo pipefail

base="${1:-origin/main}"
out="${AFFECTED_JSON:-affected.json}"
summary="${GITHUB_STEP_SUMMARY:-/dev/stdout}"

{
  echo "## Affected since \`$base\`"
  echo
  rrn affected --base "$base" --head HEAD --json-out "$out"
} >> "$summary"

mapfile -t pkgs < <(python3 -c 'import json, sys; print("\n".join(json.load(open(sys.argv[1]))["changed"]))' "$out")
targets=()
for p in "${pkgs[@]}"; do
  # Packages and their split-out test derivations are both flake checks.
  [ -n "$p" ] && targets+=(".#checks.x86_64-linux.$p")
done

echo "affected: ${#targets[@]} package(s): ${pkgs[*]:-none}"
"$(dirname "$0")/nix-build-triaged.sh" "${targets[@]}"
