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


def test_app_login_and_device_register(monkeypatch):
    monkeypatch.setattr(C, "DASHBOARD_PASSWORD", "pw")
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


def test_history_saved_even_without_phone_setup(monkeypatch):
    monkeypatch.setattr(notify, "any_enabled", lambda: False)
    a = dict(symbol="GBP/USD", decimals=5, unit="pips", status="WAIT", side="BUY", price=1.27,
             bias="Look for BUYS", zone=["At support"], signal=None,
             checklist=[{"ok": True}, {"ok": True}], news_block=None)
    notify.maybe_alert(a)
    notify.maybe_alert(a)                       # same heads-up again: one arrow, not two
    h = notify.history()
    assert len(h) == 1 and h[0]["kind"] == "headsup" and h[0]["side"] == "BUY" and h[0]["price"] == 1.27


def test_chart_endpoint(monkeypatch):
    import pandas as pd
    monkeypatch.setattr(C, "DASHBOARD_PASSWORD", "pw")
    df = pd.DataFrame({"time": pd.to_datetime(["2026-12-11 10:00", "2026-12-11 10:15"], utc=True),
                       "open": [1.27, 1.271], "high": [1.272, 1.273], "low": [1.269, 1.27], "close": [1.271, 1.272]})
    monkeypatch.setitem(main._cache, "15min", (0, df))
    c = TestClient(main.app)
    tok = c.post("/api/login", json={"username": "daniel", "password": "pw"}).json()["token"]
    js = c.get("/api/chart?tf=15min", headers={"Authorization": f"Bearer {tok}"}).json()
    assert js["candles"][0] == [1796983200, 1.27, 1.272, 1.269, 1.271] and js["markers"] == []
    assert c.get("/api/chart?tf=1min", headers={"Authorization": f"Bearer {tok}"}).status_code == 400


def test_forming_candle_moves_with_live_price(monkeypatch):
    import pandas as pd
    monkeypatch.setattr(main, "market_open", lambda now: True)
    m15 = pd.DataFrame({"time": pd.to_datetime(["2026-12-11 12:00", "2026-12-11 12:15"], utc=True),
                        "open": [1.27, 1.271], "high": [1.272, 1.274], "low": [1.269, 1.268], "close": [1.271, 1.273]})
    m15.attrs["forming"] = dict(time=pd.Timestamp("2026-12-11 12:30", tz="UTC"), open=1.273, high=1.275,
                                low=1.272, close=1.2745)
    monkeypatch.setitem(main._cache, "15min", (0, m15))
    monkeypatch.setitem(main.STATE, "live_price", 1.276)
    monkeypatch.setattr(main, "TICKS", main.deque([(1797006000 + 600, 1.276)]))
    t = lambda s: int(pd.Timestamp(s, tz="UTC").timestamp())
    # 4H chart: last closed candle 08:00, forming one opened 12:00 and holds the 15m candles since then
    rows = [[t("2026-12-11 04:00"), 1.26, 1.27, 1.25, 1.265], [t("2026-12-11 08:00"), 1.265, 1.27, 1.26, 1.27]]
    c = main.forming_candle(rows, "4h", now=t("2026-12-11 12:40"))
    assert c == [t("2026-12-11 12:00"), 1.27, 1.276, 1.268, 1.276]
    # 15m chart: forming candle is the 12:30 one
    rows15 = [[t("2026-12-11 12:00"), 1.27, 1.272, 1.269, 1.271], [t("2026-12-11 12:15"), 1.271, 1.274, 1.268, 1.273]]
    c = main.forming_candle(rows15, "15min", now=t("2026-12-11 12:40"))
    assert c == [t("2026-12-11 12:30"), 1.273, 1.276, 1.272, 1.276]
    # chart data too old (e.g. weekend gap): no made-up candle
    assert main.forming_candle(rows15, "15min", now=t("2026-12-11 14:00")) is None
