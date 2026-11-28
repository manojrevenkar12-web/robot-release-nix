"""Python view of the monorepo graph. Mirrors nix/lib so tools work without Nix."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

KINDS = {"python", "go", "c", "data", "script"}
RISK_ORDER = ["safety", "nav", "perception", "platform", "data", "tooling"]


@dataclass(frozen=True)
class Package:
    name: str
    kind: str
    version: str
    risk: str
    owners: tuple[str, ...]
    deps: tuple[str, ...] = field(default_factory=tuple)


def discover(root: Path) -> dict[str, Package]:
    out = {}
    for meta in sorted((root / "packages").glob("*/meta.json")):
        raw = json.loads(meta.read_text())
        out[meta.parent.name] = Package(
            name=raw["name"],
            kind=raw["kind"],
            version=raw["version"],
            risk=raw.get("risk", ""),
            owners=tuple(raw.get("owners", [])),
            deps=tuple(raw.get("deps", [])),
        )
    return out


def from_nix_meta(raw: dict) -> dict[str, Package]:
    """Build from `nix eval .#legacyPackages.<sys>.rrMeta --json`."""
    return {
        n: Package(n, m["kind"], m["version"], m["risk"], tuple(m["owners"]), tuple(m["deps"])) for n, m in raw.items()
    }


def problems(pkgs: dict[str, Package]) -> list[str]:
    out = []
    for n, p in sorted(pkgs.items()):
        if p.name != n:
            out.append(f"{n}: meta.json name is '{p.name}'")
        if p.kind not in KINDS:
            out.append(f"{n}: unknown kind '{p.kind}'")
        if p.risk not in RISK_ORDER:
            out.append(f"{n}: unknown risk class '{p.risk}'")
        if not p.owners:
            out.append(f"{n}: no owners")
        for d in p.deps:
            if d not in pkgs:
                out.append(f"{n}: depends on unknown package '{d}'")
            elif p.kind == "python" and pkgs[d].kind != "python":
                out.append(f"{n}: python package cannot depend on non-python '{d}'")
    return out


def dependents(pkgs: dict[str, Package], name: str) -> set[str]:
    out: set[str] = set()
    frontier = [name]
    while frontier:
        cur = frontier.pop()
        for n, p in pkgs.items():
            if cur in p.deps and n not in out:
                out.add(n)
                frontier.append(n)
    return out


def riskiest(classes) -> str:
    seen = set(classes)
    present = [c for c in RISK_ORDER if c in seen]
    return present[0] if present else "tooling"


def package_of(pkgs: dict[str, Package], drv_or_name: str) -> str | None:
    """Package for a name or a store path like /nix/store/<hash>-python3.13-rr-nav-3.2.0.drv."""
    base = drv_or_name.rsplit("/", 1)[-1].removesuffix(".drv")
    for n in sorted(pkgs, key=len, reverse=True):
        if base == n or f"-{n}-" in f"-{base}-" or base.endswith(f"-{n}"):
            return n
    return None


def owner_of(pkgs: dict[str, Package], drv_or_name: str) -> tuple[str, ...]:
    n = package_of(pkgs, drv_or_name)
    return pkgs[n].owners if n else ()
