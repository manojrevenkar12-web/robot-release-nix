# ADR 0004: Build triage — the model drafts, code decides

Status: accepted

## Context

Most red Nix builds are one of a few kinds: a changed fixed-output hash, a missing dependency, network access inside the sandbox, a real test failure, a flaky test, an evaluation error, an out-of-memory kill, a full disk or a binary-cache timeout. People lose time finding the derivation that really failed and its owner; "re-run failed jobs" wastes runner time on failures that will fail again.

## Decision

- `rrn triage` finds the deepest derivation whose own builder failed, classifies with ordered signatures (current and older Nix wording), maps the store path to a package and its owners, and takes the action from `config/triage.yaml`.
- Retries are allowed only for binary-cache timeouts and tests on the quarantine list, once (`exit 75` tells the CI wrapper).
- A language model (Claude, optional) may write the explanation from a redacted log tail. Its text goes below the decision line; it cannot change the class, owner or action.

## Consequences

Unknown signatures go to a person and become a new signature with a test. The held-out world measures how the rules cope with wording they were not written against.
