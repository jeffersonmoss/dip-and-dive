"""Keeps yt-dlp current. YouTube changes often and an old yt-dlp stops reading captions, so it is refreshed about weekly
and once more, at most every few hours, after YouTube fetches start failing. A version that does not run is put back."""
import json
import os
import sys
import threading
import time

from . import joblog, osdep
from .proc import run

STATE = os.path.join(joblog.SUPPORT, "updater.json")
EVERY, AFTER_FAILURE = 7 * 86400, 6 * 3600
_busy = threading.Lock()


def _uv():
    p = os.environ.get("DIPDIVE_UV")
    return p if p and os.path.isfile(p) else None


def _last():
    try:
        with open(STATE, encoding="utf-8") as f:
            return float(json.load(f).get("checked", 0))
    except (OSError, ValueError, TypeError, AttributeError):
        return 0.0


def installed():
    r = run([osdep.python(), "-m", "yt_dlp", "--version"], 60, max_bytes=10_000)
    return r.text.strip() if r.rc == 0 else ""


def update():
    """Returns the version now installed, or None when nothing was tried."""
    uv = _uv()
    if not uv or not _busy.acquire(blocking=False):
        return None
    try:
        before = installed()
        pip = [uv, "pip", "install", "--no-config", "--python", osdep.python()]
        r = run([*pip, "--upgrade", "yt-dlp[default]", "deno"], 600, max_bytes=1_000_000)
        now = installed()
        if not now and before:
            run([*pip, "--reinstall", f"yt-dlp[default]=={before}"], 600, max_bytes=1_000_000)
            now = installed()
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump({"checked": time.time(), "before": before, "now": now, "ok": r.rc == 0}, f)
        return now
    finally:
        _busy.release()


def _safe_update():
    try:
        update()
    except Exception as e:
        print(f"dipdive: yt-dlp update skipped: {type(e).__name__}: {e}", file=sys.stderr, flush=True)


def after_failure():
    if _uv() and time.time() - _last() > AFTER_FAILURE:
        threading.Thread(target=_safe_update, daemon=True).start()


def start():
    def loop():
        time.sleep(120)
        while True:
            if time.time() - _last() > EVERY:
                _safe_update()
            time.sleep(3600)
    if _uv():
        threading.Thread(target=loop, daemon=True).start()
