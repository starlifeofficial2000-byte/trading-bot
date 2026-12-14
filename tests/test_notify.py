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


def test_whatsapp_formatting():
    from app import whatsapp
    assert whatsapp.to_whatsapp("🚨 <b>GBP/USD BUY</b>\nA &amp; B") == "🚨 *GBP/USD BUY*\nA & B"


def test_signal_also_goes_to_whatsapp(monkeypatch):
    from app import whatsapp
    wa = []
    monkeypatch.setattr(notify, "enabled", lambda: False)
    monkeypatch.setattr(whatsapp, "enabled", lambda: True)
    monkeypatch.setattr(whatsapp, "send", lambda m: wa.append(m) or True)
    notify._sent.clear()
    assert notify.maybe_alert(base(side="SELL"))
    assert len(wa) == 1 and "possible SELL" in wa[0]
