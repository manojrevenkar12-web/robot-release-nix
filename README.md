# robot-release-nix

[![ci](https://github.com/manojrevenkar12-web/robot-release-nix/actions/workflows/ci.yml/badge.svg)](https://github.com/manojrevenkar12-web/robot-release-nix/actions/workflows/ci.yml)

A Nix build and release platform for a fleet of mobile robots. It is one flake monorepo where:

- **robot software** lives in `packages/` (Python navigation stack, a C safety-field checker, a Go on-robot agent, parameter bundles and bring-up scripts). Each package has a small `meta.json`; Nix turns that into derivations.
- **robots are NixOS systems** (`nix/modules/robot.nix`): hardened systemd services, a firewall that exposes only the fleet agent, tmpfs `/tmp`, a small journal, and only signed paths from the fleet cache.
- **CI builds only what changed**, because Nix tells it: `rrn affected` compares derivation hashes of two commits. A README edit builds nothing. A change to `rr-msgs` rebuilds everything that depends on it, including dependencies nobody wrote down.
- **releases are NixOS generations**: `fleet-agent apply` switches a robot to the new system, soaks it against health checks and switches back on its own when it never becomes healthy. A NixOS VM test proves this on every push.
- **red builds reach the right person**: `rrn triage` reads a failed `nix build` log, finds the derivation that really failed (not the top-level job that only lost a dependency), names the failure class and the owner, and picks the action from a policy table. A language model may write the explanation; it never chooses the action.

Everything that needs a fleet, a big monorepo or months of CI history is measured in a simulated world with its own hidden truth (`config/lab/`). The dev world was used to build the tools; a held-out world was run once and locked. Real Nix work (builds, NixOS evaluation, the VM test, closure budgets) runs in GitHub Actions on every push.

<!-- lab:start -->
<!-- lab:end -->

## How the pieces fit

| Problem in a robotics build and release team | What this repository does | Where |
|---|---|---|
| "Works on my machine", different robots drift apart | Every package and every robot image is a Nix derivation pinned by `flake.lock`; robots differ only by the module options they set | `flake.nix`, `nix/modules/robot.nix`, `nix/hosts/` |
| CI rebuilds the world, or misses a dependent | Per-package filtered sources (docs, README, owner edits keep the hash) and an affected set from derivation hashes | `nix/lib/default.nix`, `src/rrn/affected.py`, `scripts/ci-affected.sh` |
| A test edit in a base library rebuilds every dependent | Python tests are their own derivations (`passthru.tests`, flake checks) | `nix/packages.nix` |
| nixpkgs bumps block pull requests for an hour | Mass-rebuild detection; bumps are built on a staging lane before the PR | `config/ci.yaml`, ADR 0005 |
| Robot images grow until site Wi-Fi can't update them | Closure-size budgets as flake checks; release diff shows the download size | `nix/checks/closure-budget.nix`, `src/rrn/closure.py` |
| A bad release takes robots down until a technician re-images them | NixOS generation switch with health soak and automatic rollback | `packages/fleet-agent`, `nix/tests/robot-vm.nix` |
| A release breaks only one model, revision or aisle type | Canaries cover every (model, hardware revision, aisle) combination; soak time follows the riskiest package class in the release | `src/rrn/rollout.py`, `config/rollout.yaml` |
| An unsafe safety field reaches a robot | `rr-params` runs `rr-safety-check` on every field config at build time; the robot runs it again before navigation may start | `packages/rr-params`, `packages/rr-safety` |
| Red CI pages the wrong team or retries real failures | Triage agent: deepest failed derivation, ordered signatures, owners from `meta.json`, retry only what the policy allows | `src/rrn/triage.py`, `config/triage.yaml` |

## Try it

```bash
nix develop                      # Go, Python, shellcheck, ruff, rrn
nix flake check                  # all packages, split test derivations, lib tests, closure budgets, VM test
nix build .#carrier              # the carrier robot's NixOS system
nix build .#checks.x86_64-linux.robot-vm -L   # boot, firewall, bad release rolled back, good release kept

rrn affected --base origin/main  # what this branch really changes, and who owns it
rrn closure-diff ./result-old ./result      # "what changed on the robot" for QA
rrn rollout-plan --risk nav      # canary waves for the demo fleet in config/fleet.yaml
rrn triage build.log             # class, package, owner, action; exit 75 = one retry allowed

pytest -q -m "not nix"           # fast: tooling, package tests, lab invariants (no Nix needed)
pytest -q -m nix                 # real Nix: lib tests and the affected set on a scratch monorepo
rrn lab dev && rrn lab report    # rerun the dev world and regenerate the dashboard above
```

Without Nix, `pip install -e . && pytest -q` runs the tooling, every package's own tests and the lab.

### What `rrn affected` prints

For a commit that edits `packages/rr-controller/src/`:

```text
**6 derivation(s) to build**, highest risk class `nav`.
- `rr-controller` changed (@navigation)
- `rr-controller-tests` changed (@navigation)
- `rr-mission` rebuilt because a dependency changed (@fleet-integration)
- `rr-mission-tests` rebuilt because a dependency changed (@fleet-integration)
- `rr-nav` rebuilt because a dependency changed (@navigation)
- `rr-nav-tests` rebuilt because a dependency changed (@navigation)
Robot images changed: `carrier`, `picker`
```

### What `rrn triage` prints

```text
**test-failure** in `rr-planner` → page-owner (@navigation).
A test failed deterministically; see the first FAILED line.
Failing test: `tests/test_rr_planner.py::test_plans_around_rack`
Evidence:
    > FAILED tests/test_rr_planner.py::test_plans_around_rack - assert False
```

The job that went red was `rr-nav`; the failure was in its dependency `rr-planner`, so `@navigation` is paged for `rr-planner`, not the `rr-nav` job owner. With `ANTHROPIC_API_KEY` set, Claude writes the explanation under that first line; the first line is always written by code.

## Robot NixOS module

`robot.enable`, `robot.model` (`carrier` or `picker`), `robot.fleetId`, `robot.release`, `robot.cache.{url,publicKey}`. It gives:

- `rr-safety-check.service` (oneshot, must pass before `rr-nav` starts), `rr-nav.service` (bound to 127.0.0.1), `rr-mission.service` (holds missions while navigation is unhealthy) and `fleet-agent.service` (port 9100, the only port open besides SSH).
- Every unit runs with `DynamicUser`, `ProtectSystem=strict`, no capabilities, `MemoryDenyWriteExecute` and restricted address families.
- systemd-networkd, firewall on, SSH keys only, journald capped at 256 MiB, tmpfs `/tmp`, weekly store garbage collection, and `require-sigs` with the fleet cache key.

## Limits

- The fleet, the 60-package monorepo, the 400-commit history and the 600 failed builds in the dashboard are **simulated**. Their numbers show how the designs compare under stated assumptions, not what any real team measured.
- The robot packages are small stand-ins for a real autonomy stack (no ROS, no hardware drivers). The Nix structure is the point: how they are built, tested, imaged, diffed and rolled out.
- The VM test exercises the real `switch-to-configuration` path with NixOS specialisations as releases. A real fleet would push closures from a signed binary cache and set the boot entry after a successful soak (`fleet-agent` keeps `test` activation so a reboot always returns to the last good system).
- The CI binary cache is GitHub's runner plus cache.nixos.org; the shared-cache and staging-lane results come from the simulation.
- `.gitlab-ci.yml` mirrors the GitHub workflow but is not run for this repository.

## Layout

```
flake.nix                 packages, NixOS hosts, checks, dev shell
nix/lib/                  builtins-only monorepo helpers + their tests
nix/packages.nix          one builder per package kind
nix/modules/robot.nix     the robot NixOS module
nix/hosts/                carrier and picker images
nix/tests/robot-vm.nix    NixOS VM test: boot, firewall, rollback
nix/checks/               closure-size budgets
packages/                 the robot software (meta.json per package)
src/rrn/                  tooling: affected, closure diff, rollout, triage, lab
config/                   CI, rollout, triage and budget settings; config/lab = hidden simulated world
scripts/                  CI entry points (Bash)
reports/                  generated results; heldout.lock pins the held-out run
docs/adr/                 decisions, docs/runbooks/ how-tos
```

Built by Manoj Kumar Prakash. Licensed MIT.
