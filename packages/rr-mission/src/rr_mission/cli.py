"""rr-mission serve: watch navigation health and report queue state."""

from __future__ import annotations

import argparse
import time

from . import MissionQueue, http_health


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="rr-mission")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--nav-url", default="http://127.0.0.1:8701/healthz")
    s.add_argument("--interval", type=float, default=5.0)
    s.add_argument("--iterations", type=int, default=0, help="0 = run forever")
    args = ap.parse_args(argv)
    healthy = {"ok": False}

    def check() -> bool:
        healthy["ok"] = http_health(args.nav_url)
        return healthy["ok"]

    queue = MissionQueue(check)
    n = 0
    while True:
        out = queue.tick(lambda g: None)
        state = "nav healthy" if healthy["ok"] else "nav unhealthy, holding missions"
        print(f"rr-mission: {state}; dispatched={len(out.dispatched)} held={len(out.held)}", flush=True)
        n += 1
        if args.iterations and n >= args.iterations:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
