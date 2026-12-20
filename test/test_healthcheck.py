import time

from ebAlert.core import healthcheck
from ebAlert.core.config import settings


def test_healthcheck_lifecycle(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "HEALTH_FILE_LOCATION", str(tmp_path / "health.json"))
    run = healthcheck.record_run

    # normal run with some legitimately empty niche searches: never alerts
    for _ in range(5):
        assert run("kleinanzeigen", 76, 0, 13) is None
    # first bad run is tolerated, second raises the alarm exactly once
    assert run("vinted", 2, 2, 0) is None
    event, since = run("vinted", 2, 2, 0)
    assert event == "down" and since <= time.time()
    assert run("vinted", 2, 2, 0) is None
    # reminder after HEALTH_REMINDER_HOURS while still down
    monkeypatch.setattr(settings, "HEALTH_REMINDER_HOURS", 0)
    assert run("vinted", 2, 2, 0)[0] == "reminder"
    monkeypatch.setattr(settings, "HEALTH_REMINDER_HOURS", 6)
    assert run("vinted", 2, 2, 0) is None
    # sources are independent
    assert run("kleinanzeigen", 76, 0, 13) is None
    # recovery is announced once, a single flaky run afterwards is not an alarm
    assert run("vinted", 2, 0, 0)[0] == "recovered"
    assert run("vinted", 2, 0, 0) is None
    assert run("vinted", 2, 1, 0) is None
    assert run("vinted", 2, 0, 0) is None  # never alerted -> no "recovered"

    text = healthcheck.alert_text("down", "vinted", 2, 2, 0, time.time() - 90000)
    assert "STÖRUNG: VINTED" in text and "1 T 1 Std" in text
    assert "läuft wieder" in healthcheck.alert_text("recovered", "vinted", 2, 2, 0, time.time() - 600)
