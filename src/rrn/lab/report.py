"""Generate the README dashboard, reports/RESULTS.md and the chart from lab results."""

from __future__ import annotations

import json
import re
from pathlib import Path

from ..config import repo_root

START, END = "<!-- lab:start -->", "<!-- lab:end -->"


def _m(res: dict, comp: str, strat: str, metric: str) -> float | None:
    v = res["components"][comp]["strategies"][strat][metric]
    return None if v is None else v["mean"]


def _order(res: dict, comp: str) -> list[tuple[str, str]]:
    c = res["components"][comp]
    return [(s, c["labels"][s]) for s in c.get("order", list(c["labels"]))]


def _f(v: float | None, fmt: str) -> str:
    return "–" if v is None else format(v, fmt)


def _pct(v: float | None) -> str:
    return "–" if v is None else f"{100 * v:.0f}%"


def ci_table(res: dict) -> list[str]:
    rows = [
        "| CI strategy | CI compute per commit | PR wait p50 / p90 | nixpkgs-bump PR wait | missed rebuilds per 100 commits | cache hits |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for s, label in _order(res, "ci"):
        b = "**" if s == "platform" else ""
        rows.append(
            f"| {b}{label}{b} | {_f(_m(res, 'ci', s, 'compute_min_per_commit'), '.0f')} min "
            f"| {_f(_m(res, 'ci', s, 'pr_wall_p50'), '.0f')} / {_f(_m(res, 'ci', s, 'pr_wall_p90'), '.0f')} min "
            f"| {_f(_m(res, 'ci', s, 'lock_bump_pr_wall'), '.0f')} min "
            f"| {_f(_m(res, 'ci', s, 'missed_rebuilds_per_100_commits'), '.0f')} "
            f"| {_pct(_m(res, 'ci', s, 'cache_hit_rate'))} |"
        )
    return rows


def rollout_table(res: dict) -> list[str]:
    rows = [
        "| Rollout strategy | robot-hours lost per bad release | bad releases that reached every robot they break | hours to full rollout (good release) |",
        "|---|---:|---:|---:|",
    ]
    for s, label in _order(res, "rollout"):
        b = "**" if s == "platform" else ""
        rows.append(
            f"| {b}{label}{b} | {_f(_m(res, 'rollout', s, 'robot_hours_lost_per_bad_release'), '.1f')} "
            f"| {_pct(_m(res, 'rollout', s, 'bad_reached_all_affected_share'))} "
            f"| {_f(_m(res, 'rollout', s, 'hours_to_full_rollout_good'), '.1f')} |"
        )
    return rows


def triage_table(res: dict) -> list[str]:
    rows = [
        "| Triage strategy | reaches the right owner | failure class right | engineer minutes per failure | useless retries per 100 |",
        "|---|---:|---:|---:|---:|",
    ]
    for s, label in _order(res, "triage"):
        b = "**" if s == "platform" else ""
        rows.append(
            f"| {b}{label}{b} | {_pct(_m(res, 'triage', s, 'right_owner_share'))} "
            f"| {_pct(_m(res, 'triage', s, 'class_accuracy'))} "
            f"| {_f(_m(res, 'triage', s, 'minutes_per_failure'), '.1f')} "
            f"| {_f(_m(res, 'triage', s, 'wasted_retries_per_100'), '.0f')} |"
        )
    return rows


def headline(dev: dict, held: dict | None) -> list[str]:
    def pair(comp, strat, metric, fmt):
        d = _m(dev, comp, strat, metric)
        h = _m(held, comp, strat, metric) if held else None
        return fmt(d), fmt(h) if held else "not run"

    rows = ["| Measure (platform) | dev (5 seeds) | held-out (run once) |", "|---|---:|---:|"]
    items = [
        ("CI compute per commit vs building everything", "ci", None, None),
        ("Missed rebuilds per 100 commits (path-based CI → platform)", "ci", "missed", None),
        ("nixpkgs-bump PR wait", "ci", "platform", "lock_bump_pr_wall"),
        ("Robot-hours lost per bad release (big-bang manual → platform)", "rollout", None, None),
        ("Failures reaching the right owner", "triage", "platform", "right_owner_share"),
    ]
    for label, comp, strat, metric in items:
        if comp == "ci" and strat is None:

            def red(r):
                a, b = (
                    _m(r, "ci", "build-all", "compute_min_per_commit"),
                    _m(r, "ci", "platform", "compute_min_per_commit"),
                )
                return f"−{100 * (1 - b / a):.0f}% ({a:.0f} → {b:.0f} min)"

            rows.append(f"| {label} | {red(dev)} | {red(held) if held else 'not run'} |")
        elif strat == "missed":

            def mr(r):
                return f"{_m(r, 'ci', 'path-based', 'missed_rebuilds_per_100_commits'):.0f} → {_m(r, 'ci', 'platform', 'missed_rebuilds_per_100_commits'):.0f}"

            rows.append(f"| {label} | {mr(dev)} | {mr(held) if held else 'not run'} |")
        elif comp == "rollout":

            def rl(r):
                return f"{_m(r, 'rollout', 'big-bang-manual', 'robot_hours_lost_per_bad_release'):.0f} → {_m(r, 'rollout', 'platform', 'robot_hours_lost_per_bad_release'):.1f}"

            rows.append(f"| {label} | {rl(dev)} | {rl(held) if held else 'not run'} |")
        else:
            fmt = _pct if "share" in metric else (lambda v: _f(v, ".1f") + " min")
            d, h = pair(comp, strat, metric, fmt)
            rows.append(f"| {label} | {d} | {h} |")
    return rows


def chart(dev: dict, path: Path) -> None:
    """Horizontal bars: CI compute minutes per commit, one hue, direct labels."""
    items = [(label, _m(dev, "ci", s, "compute_min_per_commit"), s == "platform") for s, label in _order(dev, "ci")]
    w, left, bar, gap, top = 760, 330, 22, 14, 44
    h = top + len(items) * (bar + gap) + 30
    vmax = max(v for _, v, _ in items)
    scale = (w - left - 70) / vmax
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-family="Inter, -apple-system, Segoe UI, sans-serif">',
        f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
        '<text x="16" y="26" font-size="15" font-weight="600" fill="#1b2430">CI compute per commit (minutes, PR + merge run, simulated monorepo, mean of 5 seeds)</text>',
    ]
    for k, (label, v, hi) in enumerate(items):
        y = top + k * (bar + gap)
        out.append(
            f'<text x="{left - 10}" y="{y + bar * 0.7:.1f}" font-size="12.5" text-anchor="end" fill="#3a4350">{label}</text>'
        )
        out.append(
            f'<rect x="{left}" y="{y}" width="{max(2, v * scale):.1f}" height="{bar}" rx="4" fill="{"#1f5fae" if hi else "#9bb3d3"}"/>'
        )
        out.append(
            f'<text x="{left + v * scale + 8:.1f}" y="{y + bar * 0.7:.1f}" font-size="12.5" fill="#1b2430">{v:.0f}</text>'
        )
    out.append(f'<line x1="{left}" y1="{top - 6}" x2="{left}" y2="{h - 26}" stroke="#c8ced6"/>')
    out.append("</svg>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out) + "\n")


def build(dev: dict, held: dict | None, nix: dict | None) -> str:
    lines = [START, "", "### Measured in simulation (generated by `rrn lab report`)", ""]
    lines += headline(dev, held) + [""]
    lines += ["#### CI on a simulated 60-package monorepo (dev world)", ""] + ci_table(dev) + [""]
    lines += ["![CI compute per commit](docs/charts/ci-compute.svg)", ""]
    lines += (
        ["#### Fleet rollout, 60 releases to 52 simulated robots per seed (dev world)", ""] + rollout_table(dev) + [""]
    )
    lines += ["#### Triage of 600 simulated failed Nix builds per seed (dev world)", ""] + triage_table(dev) + [""]
    if nix:
        lines += ["#### Measured on the real flake in GitHub Actions", ""]
        lines += ["| Robot image | system closure | store paths | budget |", "|---|---:|---:|---:|"]
        for h in nix.get("closures", []):
            lines.append(f"| {h['host']} | {h['closure_mib']} MiB | {h['store_paths']} | {h['budget_mib']} MiB |")
        lines.append("")
        vm = nix.get("vm_test")
        if vm:
            lines.append(
                f"NixOS VM test (robot + controller VMs, {vm['subtests']} subtests, {vm['script_seconds']} s): "
                f"bad release {vm['bad_release']}; good release {vm['good_release']}."
            )
            lines.append("")
    lines += [END]
    return "\n".join(lines)


def results_md(dev: dict, held: dict | None) -> str:
    out = [
        "# Results",
        "",
        "Generated by `rrn lab report` from reports/dev.json and reports/heldout.json. Do not edit by hand.",
        "",
    ]
    for name, res in (("Dev world", dev), ("Held-out world", held)):
        if res is None:
            out += [f"## {name}", "", "Not run yet.", ""]
            continue
        out += [f"## {name} (seeds {', '.join(map(str, res['seeds']))})", ""]
        out += ci_table(res) + [""] + rollout_table(res) + [""] + triage_table(res) + [""]
    return "\n".join(out)


def write_all(root: Path | None = None) -> None:
    root = root or repo_root()
    dev = json.loads((root / "reports" / "dev.json").read_text())
    hp = root / "reports" / "heldout.json"
    held = json.loads(hp.read_text()) if hp.exists() else None
    np_ = root / "reports" / "nix-ci.json"
    nix = json.loads(np_.read_text()) if np_.exists() else None
    chart(dev, root / "docs" / "charts" / "ci-compute.svg")
    (root / "reports" / "RESULTS.md").write_text(results_md(dev, held))
    readme = root / "README.md"
    text = readme.read_text()
    block = build(dev, held, nix)
    text = re.sub(re.escape(START) + r".*?" + re.escape(END), lambda _: block, text, flags=re.S)
    readme.write_text(text)
