# AGENTS.md

Rules for people and coding agents working in this repository.

## Commands

- `pytest -q -m "not nix"`: tooling, every package's tests, lab invariants. Seconds, no Nix needed.
- `pytest -q -m nix`: real Nix (lib tests, affected set on a scratch monorepo). Needs `nix`.
- `nix flake check`: every package, split test derivation, lib test, closure budget and the NixOS VM test.
- `ruff check . && ruff format --check .`, `go vet ./... && go test ./...` in `packages/fleet-agent`, `shellcheck scripts/*.sh packages/rr-bringup/bin/*`.
- `rrn lab dev` reruns the dev world; `rrn lab report` regenerates the README dashboard and `reports/RESULTS.md`.

## Invariants

1. **The graph lives in `meta.json`.** A package's dependencies, owners, risk class and version are in `packages/<name>/meta.json`; `nix/lib` and `src/rrn/meta.py` read the same files and a test checks they agree. Python versions and dependencies must match `pyproject.toml`.
2. **Sources are filtered per package.** A package's derivation may depend only on files under its own directory (minus docs, Markdown and `meta.json`). Never use `src = ./.` for a package.
3. **Python tests are separate derivations.** Do not turn `doCheck` back on for Python packages; add tests under the package's `tests/`.
4. **CI decides from derivation hashes, not paths.** Do not add path filters that skip Nix evaluation.
5. **Releases only switch with a way back.** `fleet-agent apply` uses `switch-to-configuration test` and keeps the previous system until the soak passes. Do not add a code path that activates a system without a rollback target.
6. **Safety parameters are checked at build time.** Every `safety.conf` in `rr-params` must pass `rr-safety-check`; never skip that build phase.
7. **The model drafts, code decides.** In `rrn triage` the class, package, owners and action come from code and `config/triage.yaml`. A language model only writes the explanation, always below the decision line, and only ever sees redacted logs.
8. **Settings live in `config/`.** CI, rollout, triage and budget settings are not hard-coded.
9. **The hidden world stays hidden.** Only `src/rrn/lab/world.py` reads `config/lab/`. Tools outside `rrn.lab` never do (`config.load` refuses and a test checks it).
10. **Held-out runs once.** `reports/heldout.json` and `reports/heldout.lock` are written by `rrn lab heldout` once and never rewritten. Never change the tools to improve held-out numbers; if you study its failures, move them into the dev world and write a new held-out world.
11. **Reports are generated.** Do not hand-edit `reports/` or the README block between the `lab` markers.

## Commits

Author: Manoj Kumar Prakash <manojrevenkar12@gmail.com>. Small commits with a clear subject; CI must be green.
