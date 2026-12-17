from pathlib import Path
from runpy import run_path

DEMO = run_path("tools/demo.py")


def test_live_demo_uses_copilot_and_offline_stays_isolated(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "run"
    root.mkdir()
    offline = DEMO["demo_configuration"](root, False)
    assert offline["provider"] == "mock" and offline["environment"]["DHF_CACHE_ROOT"] != "out"
    assert Path(offline["environment"]["DHF_ENV_FILE"]).read_text(encoding="utf-8") == ""
    live = DEMO["demo_configuration"](root, True)
    assert "DHF_ENV_FILE" not in live["environment"]
    assert live["environment"]["DHF_CACHE_ROOT"] == "out" and live["provider"] == "copilot"
