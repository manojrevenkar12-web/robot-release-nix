"""rrn: build and release tooling for the robot monorepo.

rrn affected --base origin/main [--head HEAD] [--format md|json|names]
rrn closure-diff OLD_TOPLEVEL NEW_TOPLEVEL        (or --old-json/--new-json)
rrn rollout-plan --risk nav [--fleet config/fleet.yaml]
rrn triage build.log [--json]
rrn check-meta
rrn lab dev|heldout|report|check|smoke
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

from . import affected as affected_mod
from . import closure, meta, nixcli, rollout
from .config import load, repo_root


def cmd_affected(a) -> int:
    root = repo_root()
    res = affected_mod.from_git(root, a.base, a.head, load("ci.yaml"), hosts=not a.no_hosts)
    if a.json_out:
        Path(a.json_out).write_text(res.to_json() + "\n")
    if a.format == "json":
        print(res.to_json())
    elif a.format == "names":
        print("\n".join(res.changed))
    else:
        print(res.markdown(), end="")
    return 0


def cmd_closure_diff(a) -> int:
    old = json.loads(Path(a.old_json).read_text()) if a.old_json else nixcli.path_info(a.old)
    new = json.loads(Path(a.new_json).read_text()) if a.new_json else nixcli.path_info(a.new)
    d = closure.diff(old, new, meta.discover(repo_root()))
    if a.json:
        print(
            json.dumps(
                {
                    "old_size": d.old_size,
                    "new_size": d.new_size,
                    "download_bytes": d.download_bytes,
                    "robot_packages": d.robot_packages,
                    "risk": d.risk,
                    "upgraded": [[x.name, x.version, y.version] for x, y in d.upgraded],
                    "added": [[e.name, e.version] for e in d.added],
                    "removed": [[e.name, e.version] for e in d.removed],
                },
                indent=2,
            )
        )
    else:
        print(closure.markdown(d, a.title), end="")
    return 0


def cmd_rollout_plan(a) -> int:
    path = Path(a.fleet)
    fleet = yaml.safe_load(path.read_text()) if path.exists() else load(a.fleet)
    p = rollout.plan(rollout.robots_with_site(fleet), a.risk, load("rollout.yaml"))
    if a.json:
        print(json.dumps({"risk": p.risk, "waves": [w.__dict__ for w in p.waves]}, indent=2))
    else:
        print(p.markdown(), end="")
    return 0


def cmd_triage(a) -> int:
    from .drafter import make_drafter
    from .triage import classify

    log = Path(a.log).read_text(errors="replace") if a.log != "-" else sys.stdin.read()
    finding = classify(log, meta.discover(repo_root()), load("triage.yaml"))
    if a.json:
        print(json.dumps(finding.__dict__, indent=2))
    else:
        print(make_drafter().draft(finding, log))
    # Exit 75 (EX_TEMPFAIL) tells the CI wrapper that a single retry is allowed.
    return 75 if finding.retry else 0


def cmd_check_meta(_a) -> int:
    probs = meta.problems(meta.discover(repo_root()))
    for p in probs:
        print(p, file=sys.stderr)
    return 1 if probs else 0


def cmd_lab(a) -> int:
    from .lab import evaluate, report

    root = repo_root()
    reports = root / "reports"
    if a.action == "dev":
        evaluate.write(evaluate.run("world"), reports / "dev.json")
        report.write_all(root)
    elif a.action == "heldout":
        lock = reports / "heldout.lock"
        if lock.exists():
            print("held-out already run and locked; it is never re-run (see AGENTS.md)", file=sys.stderr)
            return 1
        evaluate.write(evaluate.run("heldout"), reports / "heldout.json")
        print(json.dumps(evaluate.lock_heldout(reports / "heldout.json", lock), indent=2))
        report.write_all(root)
    elif a.action == "report":
        report.write_all(root)
    elif a.action == "check":
        problems = evaluate.check_lock(reports / "heldout.json", reports / "heldout.lock")
        for p in problems:
            print(p, file=sys.stderr)
        return 1 if problems else 0
    elif a.action == "smoke":
        res = evaluate.run("world", seeds=[11])
        print(json.dumps({c: list(v["strategies"]) for c, v in res["components"].items()}))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="rrn", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("affected", help="packages whose derivation changed between two revisions")
    p.add_argument("--base", required=True)
    p.add_argument("--head", default=None, help="default: the working tree")
    p.add_argument("--format", choices=["md", "json", "names"], default="md")
    p.add_argument("--no-hosts", action="store_true", help="skip evaluating the NixOS hosts")
    p.add_argument("--json-out", help="also write the JSON result to this file")
    p.set_defaults(fn=cmd_affected)

    p = sub.add_parser("closure-diff", help="what changed between two system closures")
    p.add_argument("old", nargs="?")
    p.add_argument("new", nargs="?")
    p.add_argument("--old-json")
    p.add_argument("--new-json")
    p.add_argument("--json", action="store_true")
    p.add_argument("--title", default="What changed on the robot")
    p.set_defaults(fn=cmd_closure_diff)

    p = sub.add_parser("rollout-plan", help="staged rollout waves for a release")
    p.add_argument("--risk", required=True, choices=meta.RISK_ORDER)
    p.add_argument("--fleet", default="fleet.yaml")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_rollout_plan)

    p = sub.add_parser("triage", help="explain a failed nix build log and pick the action")
    p.add_argument("log")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_triage)

    p = sub.add_parser("check-meta", help="validate packages/*/meta.json")
    p.set_defaults(fn=cmd_check_meta)

    p = sub.add_parser("lab", help="simulation lab")
    p.add_argument("action", choices=["dev", "heldout", "report", "check", "smoke"])
    p.set_defaults(fn=cmd_lab)

    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
