"""Starts the helper at login, without a window, and starts it again if it ever stops.

macOS: launchd runs this with `serve` and does the restarting. Windows: the Run key starts it with pythonw.exe and no
arguments, and this process watches over a second one that serves. `stop` ends both (used by the installer)."""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.dirname(HERE)  # the app's own folder: app/ (this), env/, bin/uv, data/
sys.path.insert(0, HERE)
os.environ.setdefault("PYTHONUTF8", "1")

from dipdive import osdep  # noqa: E402

DATA = osdep.support_dir()
LOCK, STOP = os.path.join(DATA, "running.lock"), os.path.join(DATA, "stop")


def environment():
    with open(os.path.join(HOME, "config.json"), encoding="utf-8") as f:
        c = json.load(f)
    uv = os.path.join(HOME, "bin", "uv.exe" if osdep.WINDOWS else "uv")
    return dict(os.environ, PYTHONUTF8="1", PYTHONPATH=HERE, DIPDIVE_PORT=str(c["port"]), DIPDIVE_VERSION=c["version"],
                DIPDIVE_EXTENSION_ID=c["extension_id"], DIPDIVE_UV=uv, UV_CACHE_DIR=os.path.join(HOME, "cache"))


def open_logs():
    out = []
    for n in ("helper.out.log", "helper.err.log"):
        p = os.path.join(DATA, n)
        try:
            if os.path.getsize(p) > 1_000_000:
                os.replace(p, p + ".1")
        except OSError:
            pass
        out.append(open(p, "ab"))
    return out


def serve():
    os.makedirs(DATA, exist_ok=True)
    out, err = open_logs()
    os.dup2(out.fileno(), 1)
    os.dup2(err.fileno(), 2)
    os.execve(sys.executable, [sys.executable, "-m", "dipdive.server"], environment())


def supervise():
    """Windows. One at a time: the lock is held for as long as this process lives."""
    import msvcrt
    os.makedirs(DATA, exist_ok=True)
    lock = open(LOCK, "a+b")
    lock.seek(0)
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        return 0  # already running
    if os.path.exists(STOP):
        os.remove(STOP)
    wait = 1
    while True:
        started = time.monotonic()
        out, err = open_logs()
        p = subprocess.Popen([osdep.python(), "-m", "dipdive.server"], cwd=HERE, env=environment(), stdin=subprocess.DEVNULL,
                             stdout=out, stderr=err, **osdep.popen_options())
        out.close(), err.close()
        tree = osdep.Tree(p)  # the child ends with this process, whatever happens to it
        while p.poll() is None and not os.path.exists(STOP):
            time.sleep(0.5)
        tree.kill()
        if os.path.exists(STOP):
            return 0
        wait = 1 if time.monotonic() - started > 60 else min(wait * 2, 60)
        until = time.monotonic() + wait
        while time.monotonic() < until and not os.path.exists(STOP):
            time.sleep(0.5)
        if os.path.exists(STOP):
            return 0


def running():
    """Windows: is a supervisor holding the lock?"""
    import msvcrt
    try:
        with open(LOCK, "a+b") as f:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        return False
    except FileNotFoundError:
        return False
    except OSError:
        return True


def stop(limit=20):
    if not os.path.isdir(DATA) or not running():
        return True
    with open(STOP, "w", encoding="utf-8") as f:
        f.write("stop\n")
    until = time.monotonic() + limit
    while time.monotonic() < until:
        if not running():
            time.sleep(1)  # lets Windows let go of the files
            return True
        time.sleep(0.3)
    return False


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "stop":
        sys.exit(0 if stop() else 1)
    if what == "serve" or not osdep.WINDOWS:
        serve()
    sys.exit(supervise())
