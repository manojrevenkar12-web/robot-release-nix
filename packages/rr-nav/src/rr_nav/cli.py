"""rr-nav command line: `serve` runs the HTTP server, `plan` plans once."""

from __future__ import annotations

import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from rr_msgs import Pose2D, dumps
from rr_planner import NoPath

from . import NavConfig, Navigator, __version__


def make_handler(nav: Navigator) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: dict) -> None:
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/healthz":
                ok, detail = nav.self_test()
                self._send(
                    200 if ok else 503, {"status": "ok" if ok else "failing", "detail": detail, "version": __version__}
                )
            elif self.path == "/version":
                self._send(200, {"version": __version__})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/plan":
                self._send(404, {"error": "not found"})
                return
            try:
                req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                path = nav.plan(req["map"], Pose2D(*req["start"]), Pose2D(*req["goal"]), req.get("resolution", 0.5))
            except (KeyError, ValueError, TypeError) as exc:
                self._send(400, {"error": str(exc)})
                return
            except NoPath as exc:
                self._send(422, {"error": str(exc)})
                return
            self._send(200, json.loads(dumps(path)))

        def log_message(self, fmt: str, *args) -> None:
            sys.stderr.write("rr-nav: " + fmt % args + "\n")

    return Handler


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="rr-nav")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8701)
    s.add_argument("--params")
    t = sub.add_parser("self-test")
    t.add_argument("--params")
    args = ap.parse_args(argv)
    nav = Navigator(NavConfig.from_file(args.params))
    if args.cmd == "self-test":
        ok, detail = nav.self_test()
        print(detail)
        return 0 if ok else 1
    server = ThreadingHTTPServer((args.host, args.port), make_handler(nav))
    print(f"rr-nav {__version__} listening on {args.host}:{args.port}", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
