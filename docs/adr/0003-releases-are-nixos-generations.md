# ADR 0003: Releases are NixOS generations with agent-side rollback

Status: accepted

## Context

A release that breaks navigation must not keep a robot down until a technician re-images it on site.

## Decision

- `fleet-agent apply` records the current system, runs `switch-to-configuration test` for the new one, then polls the health URLs. It accepts only after `required-ok` healthy checks in a row inside the soak window; otherwise it switches back to the recorded system.
- `test` activation leaves the boot entry alone, so a reboot during a bad release also returns to the last good system.
- Every apply is appended to `/var/lib/fleet-agent/history.jsonl` and shown on `/status`.
- Exit codes: 0 applied, 3 rolled back, 4 rollback failed (a person must go).

## Consequences

The NixOS VM test (`nix/tests/robot-vm.nix`) uses specialisations as releases: the bad one injects a navigation fault and must be rolled back; the good one must stay.
