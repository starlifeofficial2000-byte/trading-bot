import time

from app import notify


def base(**kw):
    a = dict(symbol="GBP/USD", decimals=5, unit="pips", status="WAIT", side="BUY", price=1.27012,
             bias="Look for BUYS (4H uptrend)", zone=["At support 1.26950 (3 touches)"], signal=None,
             checklist=[{"ok": True}, {"ok": True}, {"ok": False}, {"ok": True}], news_block=None)
    a.update(kw)
    return a


def test_heads_up_when_trend_and_level_but_no_candle():
    key, msg, is_signal = notify.build_alert(base())
    assert key == "headsup:BUY" and not is_signal and "possible BUY" in msg


def test_no_alert_when_price_not_at_level():
    assert notify.build_alert(base(checklist=[{"ok": True}, {"ok": False}], zone=[])) is None


def test_signal_alert_has_full_plan():
    a = base(status="BUY", signal="Bullish pin bar", signal_tf="15m", entry=1.27012, stop_loss=1.26930,
             take_profit=1.27200, stop_dist=8.2, target_dist=18.8, reward_risk=2.29,
             position={"ok": True, "lots": 0.01, "risk_usd": 0.82})
    key, msg, is_signal = notify.build_alert(a)
    assert is_signal and "1.27012" in msg and "1.26930" in msg and "1.27200" in msg and "0.01 lots" in msg


def test_each_alert_sent_once(monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "enabled", lambda: True)
    monkeypatch.setattr(notify, "send", lambda m: sent.append(m) or True)
    notify._sent.clear()
    assert notify.maybe_alert(base())
    assert notify.maybe_alert(base()) is None          # same heads-up within 4 hours: skipped
    assert len(sent) == 1


def test_signals_sent_today_count_against_daily_risk(tmp_path, monkeypatch):
    monkeypatch.setattr(notify, "HISTORY_FILE", tmp_path / "alerts.json")
    sig = base(status="SELL", entry=1.27, stop_loss=1.272, take_profit=1.266,
               position={"ok": True, "lots": 0.2, "risk_usd": 40.0})
    notify.record(sig, notify.signal_key("SELL", 1.27), True)
    notify.record(sig, notify.signal_key("SELL", 1.27), True)          # same signal twice: counted once
    notify.record(dict(sig, entry=1.28, position={"ok": True, "lots": 0.1, "risk_usd": 30.0}),
                  notify.signal_key("SELL", 1.28), True)
    notify.record(base(), "headsup:BUY", False)                         # heads-ups risk nothing
    assert sum(notify.risk_spent_today().values()) == 70.0
    assert notify.risk_spent_today(now=time.time() + 86400) == {}        # new day, fresh $100


def test_signal_alert_warns_when_daily_limit_used():
    a = base(status="SELL", signal="Bearish pin bar", signal_tf="15m", entry=1.27, stop_loss=1.272,
             take_profit=1.266, reward_risk=2.0, position={"ok": True, "lots": 0.2, "risk_usd": 40.0},
             risk_warning="Today's signals already risked $120, your $100 daily limit.")
    key, msg, is_signal = notify.build_alert(a)
    assert is_signal and "0.2 lots" in msg and "⚠️ Today&#x27;s signals already risked $120" in msg  # escaped for Telegram HTML


def test_no_heads_up_outside_sessions():
    assert notify.build_alert(base(session_block="Outside London / New York hours")) is None


def test_chat_id_survives_restart(monkeypatch, tmp_path):
    """Telegram forgets messages after 24h, so a detected chat must be saved for the next start."""
    monkeypatch.setattr(notify, "CHAT_FILE", tmp_path / "telegram_chat_id")
    monkeypatch.setitem(notify._chat, "id", "")
    monkeypatch.setattr(notify, "_call", lambda m, **k: {"result": [{"message": {"chat": {"id": 42, "type": "private"}}}]})
    assert notify.chat_id() == "42"
    # restart: memory is empty and Telegram has no recent messages any more
    monkeypatch.setitem(notify._chat, "id", "")
    monkeypatch.setattr(notify, "_call", lambda m, **k: {"result": []})
    assert notify.chat_id() == "42"
