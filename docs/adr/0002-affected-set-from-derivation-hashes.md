# ADR 0002: CI builds the affected set from derivation hashes

Status: accepted

## Context

Path-based CI ("build what changed, plus the dependents we listed") depends on a hand-kept dependents map. Real maps miss edges, and a missed edge ships a package built against an old dependency.

## Decision

`rrn affected` evaluates `legacyPackages.<system>.rrDrvPaths` (and `rrTestDrvPaths`, `hostDrvPaths`) at the base and head revisions in throwaway worktrees and builds exactly the derivations whose path changed. It also reports owners, the riskiest class and whether the change is a mass rebuild.

## Consequences

- No dependents map to maintain: the graph is the build.
- Evaluation costs time on every run (about half a minute here); the lab charges it to every Nix strategy.
- With input-addressed derivations, a change that does not alter a package's output still rebuilds its dependents. Content-addressed derivations would cut that off early; not adopted yet because they are still experimental in Nix.
