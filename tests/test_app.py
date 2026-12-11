from datetime import datetime, timezone

from app import main


def at(h, m, s=0, day=11):
    return datetime(2026, 12, day, h, m, s, tzinfo=timezone.utc)


def test_checks_right_after_each_15m_close():
    assert main.next_close(at(14, 7)) == at(14, 15, 45)
    assert main.next_close(at(14, 15, 20)) == at(14, 15, 45)
    assert main.next_close(at(14, 15, 50)) == at(14, 30, 45)


def test_weekend_is_closed():
    assert main.market_open(at(12, 0, day=11))          # Friday noon
    assert not main.market_open(at(23, 0, day=11))      # Friday 23:00
    assert not main.market_open(at(12, 0, day=12))      # Saturday
    assert main.market_open(at(22, 30, day=13))         # Sunday 22:30
