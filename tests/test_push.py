from fastapi.testclient import TestClient

from app import config as C, main, notify, push


def test_plain_text_for_phone():
    assert notify.plain("🚨 <b>GBP/USD BUY</b> &amp; more") == "🚨 GBP/USD BUY & more"


def test_alert_goes_to_phone_app(monkeypatch):
    got = []
    monkeypatch.setattr(notify, "enabled", lambda: False)
    monkeypatch.setattr(push, "enabled", lambda: True)
    monkeypatch.setattr(push, "send", lambda t, b, k: got.append((t, b, k)) or 1)
    notify._sent.clear()
    a = dict(symbol="GBP/USD", decimals=5, unit="pips", status="WAIT", side="SELL", price=1.27,
             bias="Look for SELLS", zone=["At resistance"], signal=None,
             checklist=[{"ok": True}, {"ok": True}], news_block=None)
    assert notify.maybe_alert(a) == "headsup:SELL"
    title, body, kind = got[0]
    assert kind == "headsup" and title == "👀 GBP/USD heads-up: possible SELL" and "<" not in body


def test_app_login_and_device_register(monkeypatch, tmp_path):
    monkeypatch.setattr(C, "DASHBOARD_PASSWORD", "pw")
    monkeypatch.setattr(push, "DEVICES_FILE", tmp_path / "devices.json")
    c = TestClient(main.app)   # no "with": the background loops don't start
    assert c.post("/api/login", json={"username": "daniel", "password": "bad"}).status_code == 401
    tok = c.post("/api/login", json={"username": "Daniel", "password": "pw"}).json()["token"]
    assert c.post("/api/devices", json={"token": "x" * 40}).status_code == 401
    h = {"Authorization": f"Bearer {tok}"}
    r = c.post("/api/devices", json={"token": "x" * 40}, headers=h)
    assert r.status_code == 200 and push.devices() == ["x" * 40]
    c.post("/api/devices", json={"token": "x" * 40}, headers=h)
    assert push.devices() == ["x" * 40]                      # same phone saved once
    assert c.get("/api/state", headers=h).status_code == 200
