from datetime import datetime, timezone

from app import config as C, sessions


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


def test_winter_hours(monkeypatch):
    monkeypatch.setattr(C, "TRADING_SESSIONS", "london,newyork")
    assert sessions.block(utc(2026, 12, 16, 7, 59)) == "Outside London / New York hours. London opens at 08:00 UTC (Ghana time)"
    assert sessions.open_now(utc(2026, 12, 16, 8, 0)) == ["London"]
    assert sessions.open_now(utc(2026, 12, 16, 14, 0)) == ["London", "New York"]
    assert sessions.open_now(utc(2026, 12, 16, 21, 59)) == ["New York"]
    assert sessions.block(utc(2026, 12, 16, 22, 0)).endswith("London opens Thursday at 08:00 UTC (Ghana time)")


def test_summer_time(monkeypatch):
    monkeypatch.setattr(C, "TRADING_SESSIONS", "london,newyork")
    assert sessions.open_now(utc(2026, 7, 15, 7, 0)) == ["London"]
    assert sessions.block(utc(2026, 7, 15, 21, 0)) is not None


def test_weekend_and_off(monkeypatch):
    monkeypatch.setattr(C, "TRADING_SESSIONS", "london,newyork")
    assert "Monday" in sessions.block(utc(2026, 12, 19, 12, 0))   # Saturday
    monkeypatch.setattr(C, "TRADING_SESSIONS", "london")
    assert sessions.block(utc(2026, 12, 16, 18, 0)).startswith("Outside London hours")
    monkeypatch.setattr(C, "TRADING_SESSIONS", "all")
    assert sessions.block(utc(2026, 12, 19, 3, 0)) is None
