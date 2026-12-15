"""Trading sessions: the bot only suggests trades while London or New York is open.

London: 08:00-17:00 London time. New York: 08:00-17:00 New York time.
Both follow their own summer time, so in UTC (= Ghana time) they are:
  winter: London 08:00-17:00, New York 13:00-22:00
  summer: London 07:00-16:00, New York 12:00-21:00
"""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from . import config as C

SESSIONS = {
    "london": ("London", ZoneInfo("Europe/London"), time(8), time(17)),
    "newyork": ("New York", ZoneInfo("America/New_York"), time(8), time(17)),
}


def chosen() -> list[str]:
    """Sessions picked in TRADING_SESSIONS (e.g. "london,newyork"). Empty or "all" = trade any time."""
    raw = C.TRADING_SESSIONS.lower().replace(" ", "").replace("_", "").replace("-", "")
    if raw in ("", "all", "any", "off", "24h"):
        return []
    return [s for s in raw.split(",") if s in SESSIONS]


def open_now(now: datetime) -> list[str]:
    """Names of the chosen sessions open at `now` (weekdays only)."""
    names = []
    for key in chosen():
        name, tz, start, end = SESSIONS[key]
        local = now.astimezone(tz)
        if local.weekday() < 5 and start <= local.time() < end:
            names.append(name)
    return names


def next_open(now: datetime) -> tuple[str, datetime] | None:
    """The next chosen session to open after `now`, as (name, UTC time)."""
    best = None
    for key in chosen():
        name, tz, start, _ = SESSIONS[key]
        local = now.astimezone(tz)
        for days in range(8):
            day = (local + timedelta(days=days)).date()
            t = datetime.combine(day, start, tz)
            if t > now and t.weekday() < 5:
                if best is None or t < best[1]:
                    best = (name, t.astimezone(timezone.utc))
                break
    return best


def block(now: datetime) -> str | None:
    """None when trading is allowed now, else a short reason for the website, app and alerts."""
    if not chosen() or open_now(now):
        return None
    allowed = " / ".join(SESSIONS[k][0] for k in chosen())
    nxt = next_open(now)
    when = ""
    if nxt:
        day = "" if nxt[1].date() == now.astimezone(timezone.utc).date() else nxt[1].strftime(" %A")
        when = f". {nxt[0]} opens{day} at {nxt[1]:%H:%M} UTC (Ghana time)"
    return f"Outside {allowed} hours{when}"


def status(now: datetime) -> str:
    names = open_now(now)
    if not chosen():
        return "Any time (no session filter)"
    return (" + ".join(names) + " session open") if names else (block(now) or "")
