"""Second half of the installer, the same on macOS and Windows. install.sh and install.ps1 have already put uv, Python and
the packages into the app's own folder; this puts the helper and the extension in place, starts the helper and opens the
page that shows how to add the extension.

    python setup_app.py <source folder> <app folder>"""
import json
import os
import plistlib
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

SRC, APP = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
sys.path.insert(0, os.path.join(SRC, "helper"))
from dipdive import osdep  # noqa: E402
from dipdive.server import load_token  # noqa: E402

LABEL = "com.dipndive.helper"  # macOS
RUN_KEY, RUN_NAME = r"Software\Microsoft\Windows\CurrentVersion\Run", "Dip and Dive"
PORTS = range(8769, 8800)
QUIET = os.environ.get("DIPDIVE_NO_BROWSER") == "1"  # tests


def say(text):
    print(f"  {text}", flush=True)


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def write_private(path, text):
    """The file holds the key: readable by this account only (on Windows the folder's own permissions do that)."""
    tmp = path + ".new"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    osdep.replace(tmp, path)


def free(port):
    with socket.socket() as s:
        if osdep.WINDOWS:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def mirror(src, dst, skip=()):
    """Make dst hold exactly src's files, replacing them one by one: Chrome has the extension folder open."""
    want = set()
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d != "__pycache__" and os.path.relpath(os.path.join(root, d), src) not in skip]
        for n in files:
            rel = os.path.relpath(os.path.join(root, n), src)
            if n == ".DS_Store" or rel in skip:
                continue
            want.add(rel)
            to = os.path.join(dst, rel)
            os.makedirs(os.path.dirname(to), exist_ok=True)
            shutil.copyfile(os.path.join(root, n), to + ".new")
            osdep.replace(to + ".new", to)
    for root, _, files in os.walk(dst, topdown=False):
        for n in files:
            rel = os.path.relpath(os.path.join(root, n), dst)
            if rel not in want and rel != "local-config.json":
                os.remove(os.path.join(root, n))
        if root != dst and not os.listdir(root):
            os.rmdir(root)


# ---------- starting and stopping ----------
def plist():
    return os.path.expanduser(f"~/Library/LaunchAgents/{LABEL}.plist")


def stop():
    if osdep.WINDOWS:
        runner = os.path.join(APP, "app", "run_helper.py")
        if os.path.exists(runner) and subprocess.run([sys.executable, runner, "stop"]).returncode:
            raise SystemExit("The running helper could not be stopped. Restart the computer and run the installer again.")
        return
    target = f"gui/{os.getuid()}/{LABEL}"
    subprocess.run(["launchctl", "bootout", target], capture_output=True)
    for _ in range(50):  # bootout returns before the program has ended
        if subprocess.run(["launchctl", "print", target], capture_output=True).returncode:
            return
        time.sleep(0.2)


def start():
    runner = os.path.join(APP, "app", "run_helper.py")
    if osdep.WINDOWS:
        import winreg
        pyw = os.path.join(APP, "env", "Scripts", "pythonw.exe")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, f'"{pyw}" "{runner}"')
        # its own process group and no console, so closing the installer window does not end it
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        for extra in (subprocess.CREATE_BREAKAWAY_FROM_JOB, 0):  # some terminals end everything they started; not all allow this
            try:
                subprocess.Popen([pyw, runner], cwd=APP, close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, creationflags=flags | extra)
                break
            except PermissionError:
                continue
        return
    os.makedirs(os.path.dirname(plist()), exist_ok=True)
    with open(plist(), "wb") as f:
        plistlib.dump({"Label": LABEL, "ProgramArguments": [os.path.join(APP, "env", "bin", "python"), runner, "serve"],
                       "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 10, "ProcessType": "Interactive",
                       "WorkingDirectory": APP}, f)
    subprocess.run(["launchctl", "enable", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)
    r = subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", plist()], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"macOS did not start the helper: {r.stderr.strip()}")


def wait_until_up(port, limit=60):
    until = time.monotonic() + limit
    while time.monotonic() < until:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/welcome/status", timeout=3) as r:
                if r.status == 200:
                    return True
        except OSError:
            time.sleep(0.5)
    return False


# ---------- showing the next step ----------
def chrome():
    if osdep.WINDOWS:
        for base in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            p = os.path.join(os.environ.get(base, ""), "Google", "Chrome", "Application", "chrome.exe")
            if os.path.exists(p):
                return p
        return None
    return next((p for p in ("/Applications/Google Chrome.app", os.path.expanduser("~/Applications/Google Chrome.app")) if os.path.exists(p)), None)


def show(url, folder):
    # Chrome does not open its extensions page when another program asks, so the welcome page says how to
    c = chrome()
    if osdep.WINDOWS:
        subprocess.Popen(["explorer.exe", folder])
        if c:
            subprocess.Popen([c, url], close_fds=True, creationflags=subprocess.DETACHED_PROCESS)
        else:
            os.startfile(url)
    else:
        subprocess.run(["open", "-R", folder])
        if c:
            subprocess.run(["open", "-a", c, url])
        else:
            subprocess.run(["open", url])
    return bool(c)


def uninstaller(user):
    if osdep.WINDOWS:
        path = os.path.join(user, "Uninstall Dip and Dive.cmd")
        text = ('@echo off\r\ncd /d "%TEMP%"\r\npowershell -NoProfile -ExecutionPolicy Bypass -File '
                '"%LOCALAPPDATA%\\Dip and Dive\\app\\uninstall.ps1"\r\npause\r\n')
        with open(path, "w", encoding="ascii", newline="") as f:
            f.write(text)
    else:
        path = os.path.join(user, "Uninstall Dip and Dive.command")
        with open(path, "w", encoding="utf-8") as f:
            f.write('#!/bin/bash\ncd /\nexec /bin/bash "$HOME/Library/Application Support/Dip and Dive/app/uninstall.sh"\n')
        os.chmod(path, 0o755)


def main():
    user, data = osdep.user_dir(), osdep.support_dir()
    with open(os.path.join(SRC, "extension", "manifest.json"), encoding="utf-8") as f:
        version = json.load(f)["version"]
    with open(os.path.join(SRC, "EXTENSION_ID"), encoding="utf-8") as f:
        extension_id = f.read().strip()
    had = read_json(os.path.join(APP, "config.json"))
    stop()
    ports = [had["port"]] if isinstance(had.get("port"), int) else []
    port = next((p for p in [*ports, *PORTS] if free(p)), None)
    if not port:
        raise SystemExit("No free port was found between 8769 and 8799.")
    osdep.private_dir(data)
    os.makedirs(user, exist_ok=True)
    mirror(os.path.join(SRC, "helper"), os.path.join(APP, "app"), skip=("tests",))
    for n in ("uninstall.ps1", "uninstall.sh"):
        shutil.copyfile(os.path.join(SRC, "installer", n), os.path.join(APP, "app", n))
    folder = os.path.join(user, "Extension")
    mirror(os.path.join(SRC, "extension"), folder, skip=("test", "package.json"))
    mirror(os.path.join(SRC, "queue-helper"), os.path.join(user, "Queue"))  # optional second extension: right-click > Queue
    token = load_token(os.path.join(data, "token"))
    write_private(os.path.join(APP, "config.json"), json.dumps({"port": port, "version": version, "extension_id": extension_id}))
    write_private(os.path.join(folder, "local-config.json"), json.dumps({"base": f"http://127.0.0.1:{port}", "token": token}))
    uninstaller(user)
    say("Starting the helper...")
    start()
    if not wait_until_up(port):
        raise SystemExit(f"The helper did not start. Its log is in {os.path.join(data, 'helper.err.log')}")
    url = f"http://127.0.0.1:{port}/welcome"
    if had and os.path.exists(os.path.join(data, "extension-connected")):
        say(f"Updated to version {version}. Restart Chrome to finish.")
        say(f"If Dip'n'Dive is no longer in Chrome, open {url}")
        return
    say("The helper is installed and running.")
    if QUIET:
        return
    if show(url, folder):
        say("Chrome is opening with the last steps.")
    else:
        say("Google Chrome was not found. Install it from https://www.google.com/chrome, then open this address in it:")
        say(url)


if __name__ == "__main__":
    main()
