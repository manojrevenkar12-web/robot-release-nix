# ADR 0001: One Nix flake for packages, robot images and CI

Status: accepted

## Context

Robot software, its build environment and the robot operating system drift apart when they are managed by different tools (apt, pip, Dockerfiles, Ansible). A field robot that cannot be reproduced cannot be debugged.

## Decision

- One flake builds every package, both robot NixOS systems, the container image of the fleet agent and the dev shell, pinned by `flake.lock`.
- Each package is described by `packages/<name>/meta.json`. `nix/packages.nix` picks a builder by `kind` (python, go, c, data, script).
- Sources are filtered per package (`nix/lib/filteredSrc`): only files under the package's own directory, without docs, Markdown and `meta.json`. Editing a README or an owner list keeps the derivation hash.
- `nix/lib` uses builtins only, so its tests and the scratch-monorepo tests run without nixpkgs.

## Consequences

- A package cannot silently read a file from another package's directory; it has to declare the dependency.
- Writing `src = ./.` would make every commit rebuild everything; AGENTS.md forbids it and the lab measures the cost (the "Nix, src = ./." row).
