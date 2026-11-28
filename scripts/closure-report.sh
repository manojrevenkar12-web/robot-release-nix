#!/usr/bin/env bash
# Build both robot images, enforce their closure budgets and write
# reports/nix-ci.json plus a carrier-vs-picker closure diff for the summary.
set -euo pipefail

summary="${GITHUB_STEP_SUMMARY:-/dev/stdout}"
out="${1:-nix-ci.json}"
tmp="$(mktemp -d)"

for host in carrier picker; do
  nix build --print-build-logs -o "$tmp/budget-$host" ".#checks.x86_64-linux.closure-budget-$host"
  nix build -o "$tmp/$host" ".#$host"
  nix path-info --json --recursive --closure-size "$tmp/$host" > "$tmp/$host.json"
done

python3 - "$tmp" "$out" <<'PY'
import json, sys, pathlib
tmp, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
closures = [json.loads((tmp / f"budget-{h}").read_text()) for h in ("carrier", "picker")]
out.write_text(json.dumps({"closures": closures}, indent=2) + "\n")
print(json.dumps(closures, indent=2))
PY

{
  echo "## Robot images"
  echo
  rrn closure-diff --title "Carrier image vs picker image" --old-json "$tmp/carrier.json" --new-json "$tmp/picker.json"
} >> "$summary"
