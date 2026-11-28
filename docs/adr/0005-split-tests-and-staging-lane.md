# ADR 0005: Split Python tests out of builds; build nixpkgs bumps ahead

Status: accepted

## Context

With tests inside a package's build (`doCheck`), editing a test in a base library rebuilds every package that depends on it. A nixpkgs bump changes every derivation and blocks the pull request that carries it for as long as a full rebuild takes.

## Decision

- Python packages build with `doCheck = false`; their tests are a separate derivation (`passthru.tests`, exposed as `checks.<system>.<name>-tests`) whose source is only the package's `tests/` directory.
- `rrn affected` flags a mass rebuild (most derivations changed and a global input such as `flake.lock` changed). Such changes are built on a staging lane into the shared cache before the PR runs.

## Consequences

Go and C packages keep their fast tests in the build. The staging lane itself is measured in the simulation; this repository's CI has no separate staging branch.
