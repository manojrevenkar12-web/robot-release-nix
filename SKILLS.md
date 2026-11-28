# SKILLS.md

Repeatable tasks in this repository.

## Add a package to the monorepo

1. Create `packages/<name>/` with `meta.json` (`name`, `kind` python|go|c|data|script, `version`, `deps`, `risk`, `owners`, `description`) and `README.md`.
2. Python: `pyproject.toml` with the same version and dependencies, code in `src/<module>/`, tests in `tests/test_<module>.py`.
3. `rrn check-meta`, `pytest -q packages/<name>`, then `nix build .#<name> .#checks.x86_64-linux.<name>-tests`.
4. If robots need it, wire it into `nix/modules/robot.nix` and run the VM test.

## Bump nixpkgs

1. `nix flake update nixpkgs` on a branch named `staging/nixpkgs-<date>`.
2. `rrn affected --base origin/main` should say "mass rebuild"; let the staging lane build it.
3. Check `scripts/closure-report.sh` against the budgets, run the VM test, then open the PR.

## Investigate a red build

`rrn triage <log>`; follow the action. If the class is `unknown`, add a signature to `src/rrn/triage.py` with a test in `tests/test_triage.py` using the real log lines.

## Plan a fleet rollout

`rrn closure-diff OLD NEW` for the risk class, then `rrn rollout-plan --risk <class> --fleet <inventory.yaml>`.

## Rerun the lab

`rrn lab dev && rrn lab report`. Never `rrn lab heldout` again (see AGENTS.md, invariant 10).
