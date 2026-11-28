"""Release diff: what changed in a robot's system closure, in plain words.

Input is `nix path-info --json --recursive --closure-size` of two system
toplevels. Output says which packages were added, removed or upgraded, how
much the update download grows, and which robot packages (and risk classes)
are in the change, which is what QA and the rollout planner need.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .meta import Package, riskiest

_HASH = re.compile(r"^/nix/store/[0-9a-z]{32}-")


def parse_name(store_path: str) -> tuple[str, str]:
    """Split like builtins.parseDrvName: the version starts at the first '-' followed by a digit."""
    base = _HASH.sub("", store_path)
    parts = base.split("-")
    for i in range(1, len(parts)):
        if parts[i][:1].isdigit():
            return "-".join(parts[:i]), "-".join(parts[i:])
    return base, ""


def normalise(info) -> dict[str, dict]:
    """Accept both path-info JSON shapes: a list with 'path' keys (Nix < 2.19) or a dict keyed by path."""
    if isinstance(info, list):
        return {e["path"]: e for e in info}
    return dict(info)


@dataclass
class Entry:
    name: str
    version: str
    nar_size: int
    path: str


@dataclass
class ClosureDiff:
    added: list[Entry] = field(default_factory=list)
    removed: list[Entry] = field(default_factory=list)
    upgraded: list[tuple[Entry, Entry]] = field(default_factory=list)
    rebuilt: list[tuple[Entry, Entry]] = field(default_factory=list)
    old_size: int = 0
    new_size: int = 0
    download_bytes: int = 0
    robot_packages: list[str] = field(default_factory=list)
    risk: str = "tooling"

    @property
    def size_delta(self) -> int:
        return self.new_size - self.old_size


def entries(info) -> dict[str, list[Entry]]:
    out: dict[str, list[Entry]] = {}
    for path, e in normalise(info).items():
        name, version = parse_name(path)
        out.setdefault(name, []).append(Entry(name, version, int(e.get("narSize", 0)), path))
    return out


def diff(old_info, new_info, metas: dict[str, Package] | None = None) -> ClosureDiff:
    old, new = entries(old_info), entries(new_info)
    d = ClosureDiff()
    old_paths = {e.path for es in old.values() for e in es}
    d.old_size = sum(e.nar_size for es in old.values() for e in es)
    d.new_size = sum(e.nar_size for es in new.values() for e in es)
    # A robot downloads every path it does not already have.
    d.download_bytes = sum(e.nar_size for es in new.values() for e in es if e.path not in old_paths)
    for name in sorted(set(old) | set(new)):
        o, n = old.get(name, []), new.get(name, [])
        if not o:
            d.added.extend(n)
        elif not n:
            d.removed.extend(o)
        else:
            ov, nv = sorted(e.version for e in o), sorted(e.version for e in n)
            op, np_ = {e.path for e in o}, {e.path for e in n}
            if ov != nv:
                d.upgraded.append((o[0], n[0]))
            elif op != np_:
                d.rebuilt.append((o[0], n[0]))
    if metas:
        touched = {e.name for e in d.added} | {a.name for a, _ in d.upgraded} | {a.name for a, _ in d.rebuilt}
        robot = sorted(m for m in metas if any(t == m or t.endswith("-" + m) for t in touched))
        d.robot_packages = robot
        d.risk = riskiest(metas[m].risk for m in robot)
    return d


def _mib(n: int) -> str:
    return f"{n / 1024 / 1024:.1f} MiB"


def markdown(d: ClosureDiff, title: str = "What changed on the robot") -> str:
    lines = [f"### {title}", ""]
    lines.append(
        f"Closure {_mib(d.old_size)} → {_mib(d.new_size)} ({'+' if d.size_delta >= 0 else ''}{_mib(d.size_delta)}); "
        f"each robot downloads **{_mib(d.download_bytes)}**."
    )
    if d.robot_packages:
        lines.append(
            f"Robot packages in this release: {', '.join(f'`{p}`' for p in d.robot_packages)} "
            f"(riskiest class: `{d.risk}`)."
        )
    if d.upgraded:
        lines += ["", "| Upgraded | from | to |", "|---|---|---|"]
        lines += [f"| {a.name} | {a.version} | {b.version} |" for a, b in d.upgraded[:40]]
    if d.added:
        lines += ["", "Added: " + ", ".join(f"{e.name} {e.version}".strip() for e in d.added[:40])]
    if d.removed:
        lines += ["", "Removed: " + ", ".join(f"{e.name} {e.version}".strip() for e in d.removed[:40])]
    if d.rebuilt:
        lines += ["", f"Rebuilt with the same version (inputs changed): {len(d.rebuilt)} paths."]
    if not (d.upgraded or d.added or d.removed or d.rebuilt):
        lines += ["", "Identical closures: nothing to roll out."]
    return "\n".join(lines) + "\n"
