"""What a commit really changes: compare derivation hashes of two revisions.

Path-based CI guesses from file names. Here Nix decides: a package must be
rebuilt exactly when its derivation path changed, which already includes
every transitive dependency and nothing outside its filtered source.
"""

from __future__ import annotations

import contextlib
import json
from dataclasses import asdict, dataclass, field
from fnmatch import fnmatch
from pathlib import Path

from . import nixcli
from .meta import Package, riskiest


@dataclass
class Affected:
    changed: list[str]
    direct: list[str]
    via_deps: list[str]
    added: list[str]
    removed: list[str]
    unchanged: list[str]
    hosts_changed: list[str] = field(default_factory=list)
    mass_rebuild: bool = False
    risk: str = "tooling"
    owners: dict[str, list[str]] = field(default_factory=dict)
    files: list[str] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)

    def markdown(self) -> str:
        if not self.changed and not self.removed and not self.hosts_changed:
            return "No package derivation changed: nothing to build or ship.\n"
        lines = [f"**{len(self.changed)} derivation(s) to build**, highest risk class `{self.risk}`."]
        if self.mass_rebuild:
            lines.append("This is a mass rebuild (nixpkgs or global build change): build it on the staging lane.")
        for n in self.direct:
            lines.append(f"- `{n}` changed ({', '.join(self.owners.get(n, [])) or 'no owner'})")
        for n in self.via_deps:
            lines.append(
                f"- `{n}` rebuilt because a dependency changed ({', '.join(self.owners.get(n, [])) or 'no owner'})"
            )
        for n in self.added:
            lines.append(f"- `{n}` is new")
        for n in self.removed:
            lines.append(f"- `{n}` was removed")
        if self.hosts_changed:
            lines.append("Robot images changed: " + ", ".join(f"`{h}`" for h in self.hosts_changed))
        return "\n".join(lines) + "\n"


def compare(
    base: dict[str, str],
    head: dict[str, str],
    metas: dict[str, Package],
    files: list[str],
    *,
    base_hosts: dict[str, str] | None = None,
    head_hosts: dict[str, str] | None = None,
    mass_rebuild_fraction: float = 0.6,
    global_inputs: tuple[str, ...] = (),
) -> Affected:
    added = sorted(set(head) - set(base))
    removed = sorted(set(base) - set(head))
    changed = sorted(n for n in head if n in base and head[n] != base[n]) + added
    changed = sorted(set(changed))
    touched_dirs = {f.split("/")[1] for f in files if f.startswith("packages/") and f.count("/") >= 2}
    touched_dirs |= {f"{d}-tests" for d in touched_dirs}
    global_touch = any(fnmatch(f, g) for f in files for g in global_inputs)
    direct = sorted(n for n in changed if n in touched_dirs and n not in added)
    via_deps = sorted(n for n in changed if n not in direct and n not in added)
    hosts_changed = sorted(h for h in (head_hosts or {}) if (base_hosts or {}).get(h) != (head_hosts or {})[h])
    mass = bool(head) and len(changed) / len(head) > mass_rebuild_fraction and global_touch

    def pkg(n: str) -> Package | None:
        return metas.get(n) or metas.get(n.removesuffix("-tests"))

    return Affected(
        changed=changed,
        direct=direct,
        via_deps=via_deps,
        added=added,
        removed=removed,
        unchanged=sorted(n for n in head if n not in changed),
        hosts_changed=hosts_changed,
        mass_rebuild=mass,
        risk=riskiest(p.risk for n in changed if (p := pkg(n))),
        owners={n: list(p.owners) for n in changed if (p := pkg(n))},
        files=files,
    )


def from_git(repo: Path, base_rev: str, head_rev: str | None, cfg: dict, hosts: bool = True) -> Affected:
    """Evaluate both revisions with Nix and compare. head_rev=None means the working tree."""
    from .meta import from_nix_meta

    def evaluate(tree: Path) -> tuple[dict, dict, dict]:
        try:
            drvs = nixcli.eval_json(tree, cfg["drv_attr"])
            if cfg.get("test_attr"):
                with contextlib.suppress(nixcli.NixError):  # older revision without split tests
                    drvs |= nixcli.eval_json(tree, cfg["test_attr"])
            meta = nixcli.eval_json(tree, cfg["meta_attr"])
        except nixcli.NixError:
            return {}, {}, {}  # base without the flake (first commit): everything is new
        host = nixcli.eval_json(tree, cfg["host_attr"]) if hosts else {}
        return drvs, host, meta

    if nixcli.rev_exists(repo, base_rev):
        with nixcli.checkout(repo, base_rev) as base_tree:
            base_drvs, base_hosts, _ = evaluate(base_tree)
        files = nixcli.changed_files(repo, base_rev, head_rev)
    else:  # first commit, or a shallow clone without the base: everything is new
        base_drvs, base_hosts = {}, {}
        files = nixcli.tracked_files(repo)
    if head_rev:
        with nixcli.checkout(repo, head_rev) as head_tree:
            head_drvs, head_hosts, head_meta = evaluate(head_tree)
    else:
        head_drvs, head_hosts, head_meta = evaluate(repo)
    return compare(
        base_drvs,
        head_drvs,
        from_nix_meta(head_meta),
        files,
        base_hosts=base_hosts,
        head_hosts=head_hosts,
        mass_rebuild_fraction=cfg.get("mass_rebuild_fraction", 0.6),
        global_inputs=tuple(cfg.get("global_inputs", [])),
    )
