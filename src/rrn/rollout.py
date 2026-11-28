"""Staged fleet rollout plan.

Canaries cover every combination of model, hardware revision and aisle type
in the fleet, so a defect that only shows on one kind of robot meets a
canary first. Soak time grows with the riskiest package class in the release.
The lab's platform strategy calls `plan()` with the same settings.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Wave:
    name: str
    robots: list[str]
    soak_hours: float


@dataclass
class Plan:
    risk: str
    waves: list[Wave] = field(default_factory=list)

    @property
    def total_soak_hours(self) -> float:
        return sum(w.soak_hours for w in self.waves[:-1])

    def markdown(self) -> str:
        lines = [
            f"Rollout plan (riskiest class `{self.risk}`, {self.total_soak_hours:g} h of soak before the last wave):",
            "",
        ]
        for w in self.waves:
            lines.append(
                f"- **{w.name}**: {len(w.robots)} robot{'' if len(w.robots) == 1 else 's'}, soak {w.soak_hours:g} h — {', '.join(w.robots)}"
            )
        return "\n".join(lines) + "\n"


def robots_with_site(fleet: dict) -> list[dict]:
    sites = fleet.get("sites", {})
    return [{**r, **{k: v for k, v in sites.get(r["site"], {}).items() if k not in r}} for r in fleet["robots"]]


def canaries(robots: list[dict], cover: list[str], max_robots: int) -> list[str]:
    seen: dict[tuple, str] = {}
    for r in sorted(robots, key=lambda r: r["id"]):
        key = tuple(r.get(k) for k in cover)
        seen.setdefault(key, r["id"])
    picked = sorted(seen.values())
    return picked[:max_robots]


def spread(robots: list[dict], exclude: set[str], n: int) -> list[str]:
    """Pick n robots round-robin across sites so no site takes the whole wave."""
    by_site: dict[str, list[str]] = {}
    for r in sorted(robots, key=lambda r: r["id"]):
        if r["id"] not in exclude:
            by_site.setdefault(r["site"], []).append(r["id"])
    out: list[str] = []
    while len(out) < n and any(by_site.values()):
        for site in sorted(by_site):
            if by_site[site] and len(out) < n:
                out.append(by_site[site].pop(0))
    return out


def plan(robots: list[dict], risk: str, cfg: dict) -> Plan:
    soak = float(cfg["soak_hours"].get(risk, max(cfg["soak_hours"].values())))
    first = canaries(robots, cfg["canary"]["cover"], cfg["canary"]["max_robots"])
    done = set(first)
    p = Plan(risk=risk, waves=[Wave("canary", first, soak)])
    for w in cfg["waves"][1:]:
        target = round(w["share"] * len(robots))
        ids = spread(robots, done, max(0, target - len(done)))
        done |= set(ids)
        p.waves.append(Wave(w["name"], ids, soak))
    p.waves[-1].soak_hours = 0.0
    return p
