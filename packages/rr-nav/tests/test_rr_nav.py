import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest
from rr_nav import SELF_TEST_MAP, NavConfig, Navigator
from rr_nav.cli import main, make_handler


def serve(nav):
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(nav))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_self_test_passes_and_fault_fails():
    assert Navigator(NavConfig(), fault=False).self_test()[0]
    assert not Navigator(NavConfig(), fault=True).self_test()[0]


def test_health_endpoint_reflects_fault():
    good, url = serve(Navigator(NavConfig(), fault=False))
    bad, bad_url = serve(Navigator(NavConfig(), fault=True))
    try:
        assert get(url + "/healthz")[0] == 200
        code, body = get(bad_url + "/healthz")
        assert code == 503 and body["status"] == "failing"
    finally:
        good.shutdown()
        bad.shutdown()


def test_plan_endpoint():
    server, url = serve(Navigator(NavConfig(), fault=False))
    try:
        req = json.dumps({"map": SELF_TEST_MAP, "start": [0.25, 0.25], "goal": [4.75, 1.25]}).encode()
        with urllib.request.urlopen(urllib.request.Request(url + "/plan", data=req), timeout=5) as r:
            body = json.loads(r.read())
        assert body["type"] == "Path" and len(body["data"]["poses"]) > 3
    finally:
        server.shutdown()


def test_params_file(tmp_path):
    p = tmp_path / "nav.ini"
    p.write_text("[nav]\nfootprint_m = 0.25\nmax_speed = 0.8\n")
    cfg = NavConfig.from_file(str(p))
    assert cfg.max_speed == 0.8 and cfg.footprint_m == 0.25
    with pytest.raises(FileNotFoundError):
        NavConfig.from_file(str(tmp_path / "missing.ini"))


def test_cli_self_test(monkeypatch, capsys):
    monkeypatch.delenv("RR_NAV_FAULT", raising=False)
    assert main(["self-test"]) == 0
    monkeypatch.setenv("RR_NAV_FAULT", "1")
    assert main(["self-test"]) == 1
