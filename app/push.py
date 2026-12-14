"""Phone notifications for the Flutter app, sent with Firebase Cloud Messaging (FCM, free).

The phone app logs in, gets a device token from Firebase and sends it to /api/devices.
When an alert fires, the server sends it to every saved device.

Setup: put the Firebase service account file (a .json you download from the Firebase console)
next to docker-compose.yml as firebase-key.json. See mobile_app/README.md.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path

import httpx

from . import config as C

log = logging.getLogger("signals.push")
SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
DEVICES_FILE = Path(C.DATA_DIR) / "devices.json"
_lock = threading.Lock()
_creds = {"obj": None}
LAST: dict = {"time": None, "sent": 0, "error": None}   # result of the last send, for the app's check screen


def _key_path() -> Path:
    return Path(C.FIREBASE_KEY_FILE)


def enabled() -> bool:
    return _key_path().is_file()


def _project_id() -> str:
    return json.loads(_key_path().read_text())["project_id"]


def _token() -> str:
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account

    with _lock:
        if _creds["obj"] is None:
            _creds["obj"] = service_account.Credentials.from_service_account_file(str(_key_path()), scopes=[SCOPE])
        cr = _creds["obj"]
        if not cr.valid:
            cr.refresh(Request())
        return cr.token


# ------------------------------------------------------------------ saved devices

def devices() -> list[str]:
    try:
        return list(json.loads(DEVICES_FILE.read_text()))
    except (FileNotFoundError, ValueError):
        return []


def _save(tokens: list[str]):
    DEVICES_FILE.parent.mkdir(parents=True, exist_ok=True)
    DEVICES_FILE.write_text(json.dumps(tokens))


def add_device(token: str) -> int:
    with _lock:
        tokens = [t for t in devices() if t != token] + [token]
        _save(tokens[-20:])          # keep the 20 newest phones
        return len(tokens[-20:])


def remove_device(token: str):
    with _lock:
        _save([t for t in devices() if t != token])


# ------------------------------------------------------------------ sending

def send(title: str, body: str, kind: str = "info") -> int:
    """Send one notification to every saved phone. Returns how many phones got it."""
    if not enabled():
        return 0
    tokens = devices()
    if not tokens:
        log.info("No phones registered for push yet: log in from the app first")
        return 0
    try:
        url = f"https://fcm.googleapis.com/v1/projects/{_project_id()}/messages:send"
        headers = {"Authorization": f"Bearer {_token()}"}
    except Exception as e:
        log.warning("Firebase login failed: check firebase-key.json", exc_info=True)
        LAST.update(time=int(time.time()), sent=0, error=f"Firebase login failed: {e}")
        return 0
    ok, err = 0, None
    for t in tokens:
        msg = {"message": {
            "token": t,
            "notification": {"title": title, "body": body},
            "data": {"kind": kind, "title": title, "body": body},
            "android": {"priority": "high",
                        "notification": {"channel_id": "signals", "sound": "default"}},
        }}
        try:
            r = httpx.post(url, json=msg, headers=headers, timeout=15)
            if r.status_code == 200:
                ok += 1
            elif "UNREGISTERED" in r.text:
                log.info("Removing a phone that uninstalled the app or has an old token")
                remove_device(t)
                err = "A phone had an old token and was removed: open the app again to re-register"
            else:
                log.warning("Push failed (%s): %s", r.status_code, r.text[:300])
                err = f"Firebase said {r.status_code}: {r.text[:200]}"
        except Exception as e:
            log.warning("Push failed", exc_info=True)
            err = f"Push failed: {e}"
    LAST.update(time=int(time.time()), sent=ok, error=None if ok else err)
    return ok


def status() -> dict:
    return {"key_file": enabled(), "devices": len(devices()), "last": LAST}
