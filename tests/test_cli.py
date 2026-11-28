import json
from pathlib import Path

from rrn.cli import main

ROOT = Path(__file__).resolve().parents[1]


def test_check_meta_ok():
    assert main(["check-meta"]) == 0


def test_rollout_plan_json(capsys):
    assert main(["rollout-plan", "--risk", "safety", "--json"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["risk"] == "safety" and plan["waves"][0]["name"] == "canary"


def test_triage_exit_codes(tmp_path, capsys):
    log = tmp_path / "build.log"
    log.write_text(
        "warning: error: unable to download 'https://cache.nixos.org/nar/x.nar.xz': Timeout was reached (28)\n"
        "error: some substitutes for the outputs of derivation '/nix/store/"
        + "a" * 32
        + "-python3.13-rr-nav-3.2.0.drv' failed"
    )
    assert main(["triage", str(log)]) == 75
    assert "substituter-timeout" in capsys.readouterr().out
    log.write_text(
        "error: builder for '/nix/store/"
        + "b" * 32
        + "-rr-safety-2.3.0.drv' failed with exit code 2;\n> make: *** [Makefile:13: check] Error 1"
    )
    assert main(["triage", str(log), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["owners"] == ["@safety"]


def test_closure_diff_from_json(tmp_path, capsys):
    h = "0" * 32
    old = {f"/nix/store/{h}-python3.13-rr-nav-3.2.0": {"narSize": 100}}
    new = {f"/nix/store/{h[:-1]}1-python3.13-rr-nav-3.3.0": {"narSize": 110}}
    (tmp_path / "o.json").write_text(json.dumps(old))
    (tmp_path / "n.json").write_text(json.dumps(new))
    assert main(["closure-diff", "--old-json", str(tmp_path / "o.json"), "--new-json", str(tmp_path / "n.json")]) == 0
    assert "rr-nav" in capsys.readouterr().out
