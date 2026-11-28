# ADR 0006: Measure in a simulated world with a held-out run

Status: accepted

## Context

The interesting numbers (missed rebuilds over months of commits, robot-hours lost to bad releases, minutes lost to mis-routed failures) need a monorepo, a fleet and a failure history this repository does not have.

## Decision

- `config/lab/world.yaml` (dev) and `config/lab/heldout.yaml` describe hidden worlds; only `src/rrn/lab/world.py` reads them.
- Strategies are compared on the same random streams (keyed by seed and purpose).
- The platform strategies call the real code with the real settings: `rrn.rollout.plan` with `config/rollout.yaml`, `rrn.triage.classify` with `config/triage.yaml`.
- The held-out world was written before its only run; `rrn lab heldout` refuses to run twice and `reports/heldout.lock` pins the result file, the world file and the commit.

## Consequences

Simulated numbers compare designs under stated assumptions; they are not field measurements, and the README says so.
