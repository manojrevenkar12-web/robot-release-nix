"""Fleet rollout: robot-hours lost to bad releases under each rollout strategy.

Hidden truth per release: which package classes it touches (observable, it is
in the closure diff), whether it carries a defect, which robots the defect
hits (all, one model, one hardware revision, one aisle type) and whether it
shows on /healthz at once or only as failed missions over time.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .. import rollout as planner
from ..config import load as load_config
from ..meta import riskiest
from .rng import stream

STRATEGIES = ["big-bang-manual", "big-bang-auto-rollback", "staged-by-count", "platform"]
LABELS = {
    "big-bang-manual": "All robots at once, manual re-image on failure",
    "big-bang-auto-rollback": "All at once, NixOS generations + health-gate rollback",
    "staged-by-count": "Staged 1 robot → 25% → all, fixed 2 h soak",
    "platform": "Platform: coverage canaries + risk-based soak + gates",
}


@dataclass
class Release:
    touched: list[str]
    defect: bool
    scope: tuple[str, str] | None  # ("model", "picker") etc., ("all", "")
    latent: bool


def make_fleet(cfg: dict, seed: int) -> list[dict]:
    rng = stream(seed, "fleet")
    robots = []
    for site in cfg["sites"]:
        for k in range(site["robots"]):
            robots.append(
                {
                    "id": f"{site['name']}-{k:02d}",
                    "site": site["name"],
                    "aisle": site["aisle"],
                    "model": "carrier" if rng.random() < site["carrier_share"] else "picker",
                    "hw_rev": "B" if rng.random() < cfg["hw_rev_b_share"] else "A",
                }
            )
    return robots


def make_releases(cfg: dict, seed: int, fleet: list[dict]) -> list[Release]:
    rng = stream(seed, "releases")
    out = []
    scopes = list(cfg["scope_mix"])
    sp = [cfg["scope_mix"][s] for s in scopes]
    total = sum(sp)
    for _ in range(cfg["releases"]):
        touched = [c for c, p in cfg["touch_probability"].items() if rng.random() < p] or ["platform"]
        p_defect = min(0.9, cfg["defect_base"] + sum(cfg["defect_add"].get(c, 0) for c in touched))
        defect = bool(rng.random() < p_defect)
        scope = None
        if defect:
            kind = str(rng.choice(scopes, p=[x / total for x in sp]))
            if kind == "all":
                scope = ("all", "")
            else:
                values = sorted({r[kind] for r in fleet})
                scope = (kind, str(rng.choice(values)))
        out.append(Release(touched, defect, scope, bool(rng.random() < cfg["latent_share"])))
    return out


def affected(robot: dict, rel: Release) -> bool:
    if not rel.defect or rel.scope is None:
        return False
    kind, value = rel.scope
    return kind == "all" or robot[kind] == value


def manual_rollback_hours(robots: list[dict], cfg: dict) -> dict[str, float]:
    """Technicians re-image affected robots site by site; return per-robot finish time."""
    finish: dict[str, float] = {}
    by_site: dict[str, list[str]] = {}
    for r in robots:
        by_site.setdefault(r["site"], []).append(r["id"])
    for ids in by_site.values():
        for k, rid in enumerate(sorted(ids)):
            finish[rid] = (k // cfg["techs_per_site"] + 1) * cfg["manual_rollback_h"]
    return finish


def waves_for(strategy: str, fleet: list[dict], rel: Release, seed: int, idx: int, rollout_cfg: dict):
    if strategy.startswith("big-bang"):
        return [([r["id"] for r in fleet], 0.0)]
    if strategy == "staged-by-count":
        rng = stream(seed, "canary", idx)
        ids = [r["id"] for r in fleet]
        order = [ids[i] for i in rng.permutation(len(ids))]
        q = max(1, round(0.25 * len(ids)))
        return [(order[:1], 2.0), (order[1:q], 2.0), (order[q:], 0.0)]
    p = planner.plan(fleet, riskiest(rel.touched), rollout_cfg)
    return [(w.robots, w.soak_hours) for w in p.waves]


def run_release(
    strategy: str, fleet: list[dict], rel: Release, cfg: dict, seed: int, idx: int, rollout_cfg: dict
) -> dict:
    by_id = {r["id"]: r for r in fleet}
    waves = waves_for(strategy, fleet, rel, seed, idx, rollout_cfg)
    hit = {r["id"] for r in fleet if affected(r, rel)}
    rng = stream(seed, "detect", idx, strategy)
    auto = strategy != "big-bang-manual"
    gated = strategy in ("staged-by-count", "platform")
    lost = 0.0
    deployed: list[str] = []
    rolled_back: set[str] = set()
    stopped = False
    for w, (ids, soak) in enumerate(waves):
        deployed += ids
        bad_here = [i for i in ids if i in hit]
        last = w == len(waves) - 1
        if not bad_here:
            continue
        if not rel.latent and auto:
            # /healthz fails within the window: each bad robot rolls itself back.
            lost += len(bad_here) * cfg["auto_rollback_h"]
            rolled_back |= set(bad_here)
            if gated:
                stopped = True
                break
            continue
        if rel.latent and gated and not last and soak > 0:
            bad_deployed = [i for i in deployed if i in hit]
            # Mission-success gate: chance to notice grows with exposed robot-hours.
            rate = len(bad_deployed) / cfg["latent_detect_tau_h"]
            t_detect = float(rng.exponential(1 / rate)) if rate > 0 else math.inf
            if t_detect <= soak:
                lost += len(bad_deployed) * (t_detect + cfg["auto_rollback_h"])
                stopped = True
                break
            lost += len(bad_deployed) * soak
    bad = [i for i in deployed if i in hit and i not in rolled_back]
    if not stopped and bad:
        detect = cfg["manual_detect_h"]["latent" if rel.latent else "health"]
        if auto:
            lost += len(bad) * (detect + cfg["auto_rollback_h"])
        else:
            finish = manual_rollback_hours([by_id[i] for i in bad], cfg)
            lost += sum(detect + finish[i] for i in bad)
    reached = len(set(deployed) & hit) / len(hit) if hit else 0.0
    full_rollout_h = sum(s for _, s in waves[:-1])
    return {
        "lost": lost,
        "bad": bool(hit),
        "reached_share": reached,
        "stopped": stopped,
        "full_rollout_h": full_rollout_h,
    }


def simulate(cfg: dict, seed: int, strategy: str) -> dict:
    fleet = make_fleet(cfg, seed)
    releases = make_releases(cfg, seed, fleet)
    rollout_cfg = load_config("rollout.yaml")
    results = [run_release(strategy, fleet, r, cfg, seed, i, rollout_cfg) for i, r in enumerate(releases)]
    bad = [x for x in results if x["bad"]]
    good = [x for x in results if not x["bad"]]
    return {
        "robots": len(fleet),
        "bad_releases": len(bad),
        "robot_hours_lost_per_release": sum(x["lost"] for x in results) / len(results),
        "robot_hours_lost_per_bad_release": (sum(x["lost"] for x in bad) / len(bad)) if bad else 0.0,
        "bad_reached_all_affected_share": (sum(1 for x in bad if x["reached_share"] >= 0.999) / len(bad))
        if bad
        else 0.0,
        "hours_to_full_rollout_good": (sum(x["full_rollout_h"] for x in good) / len(good)) if good else 0.0,
    }
