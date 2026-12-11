"""Claude Code and Codex on this computer: where they are, whether they are signed in, and the setup page's buttons
(install, sign in, try it). Both are the person's own subscription programs; this helper never sees a password or a key."""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

from . import joblog, osdep
from .proc import run

NAMES = ("claude", "codex")
SIGNIN_LIMIT = 900   # seconds a sign-in or an install may take before it is ended
CODEX_HOME = os.path.join(joblog.SUPPORT, "codex-home")  # Codex runs here with its own sign-in, away from ~/.codex
INSTALL = {  # each company's own installer, run only when the person presses Install
    "claude": {"nt": "irm https://claude.ai/install.ps1 | iex", "posix": "curl -fsSL https://claude.ai/install.sh | bash"},
    "codex": {"nt": "irm https://chatgpt.com/codex/install.ps1 | iex", "posix": "curl -fsSL https://chatgpt.com/codex/install.sh | sh"},
}


def _candidates(name):
    h = os.path.expanduser("~")
    override = os.environ.get(f"DIPDIVE_{name.upper()}")
    if override:
        yield override
        return
    if osdep.WINDOWS:
        local, roaming = os.environ.get("LOCALAPPDATA", ""), os.environ.get("APPDATA", "")
        yield os.path.join(h, ".local", "bin", name + ".exe")
        if name == "codex":
            yield from sorted(glob.glob(os.path.join(local, "Programs", "OpenAI", "Codex", "**", "codex.exe"), recursive=True))
            yield from sorted(glob.glob(os.path.join(local, "OpenAI", "Codex", "bin", "**", "codex.exe"), recursive=True))
        yield os.path.join(local, "Microsoft", "WinGet", "Links", name + ".exe")
        found = shutil.which(name + ".exe")
        if found:
            yield found
        # npm installs a .cmd wrapper, which mangles long arguments; the real program is inside the package.
        for pat in {"codex": (r"npm\node_modules\@openai\codex\**\bin\codex.exe", r"npm\node_modules\@openai\codex\**\codex.exe"),
                    "claude": (r"npm\node_modules\@anthropic-ai\claude-code\**\claude.exe",)}[name]:
            yield from sorted(glob.glob(os.path.join(roaming, pat), recursive=True))
        return
    yield os.path.join(h, ".local/bin", name)
    if name == "codex":
        for apps in ("/Applications", os.path.join(h, "Applications")):
            yield apps + "/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"
            yield apps + "/Codex.app/Contents/Resources/codex"
    else:
        yield os.path.join(h, ".claude/local/claude")
    for d in ("/opt/homebrew/bin", "/usr/local/bin"):
        yield os.path.join(d, name)
    found = shutil.which(name)
    if found:
        yield found
    yield from sorted(glob.glob(os.path.join(h, ".nvm/versions/node/*/bin", name)), reverse=True)


OVERRIDE = {}  # tests only: name -> argument list that stands in for the program


def find(name):
    """The program's path, or None. Looked up every time, so one installed a moment ago is found without a restart."""
    if name in OVERRIDE:
        return OVERRIDE[name][-1] if OVERRIDE[name] and os.path.exists(OVERRIDE[name][-1]) else None
    for p in _candidates(name):
        if p and os.path.isfile(p) and (osdep.WINDOWS or os.access(p, os.X_OK)):
            return p
    return None


def command(name):
    """The start of its command line."""
    if name in OVERRIDE:
        return list(OVERRIDE[name])
    path = find(name)
    if sys.platform == "darwin":  # see own_identity.py
        return [osdep.python(), "-I", os.path.join(os.path.dirname(os.path.abspath(__file__)), "own_identity.py"), path]
    return [path]


def environment(name, path=None):
    """The environment for running it. Its own folder goes on PATH, because an npm install needs the node beside it."""
    env = dict(os.environ)
    path = path or find(name)
    extra = [os.path.dirname(path)] if path else []
    if not osdep.WINDOWS:
        extra += ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin"]
    env["PATH"] = os.pathsep.join(extra + [env.get("PATH", "")])
    if name == "codex":
        env["CODEX_HOME"] = CODEX_HOME
    return env


def _cmd(name, args, timeout=45):
    path = find(name)
    try:
        r = run([*command(name), *args], timeout, env=environment(name, path), max_bytes=100_000)
        return (r.text + r.err_text).strip()[:4000], r.rc
    except OSError as e:
        return f"{type(e).__name__}: {e}", -1


def signed_in(name):
    if not find(name):
        return False
    if name == "claude":
        out, _ = _cmd("claude", ["auth", "status"])
        try:
            return bool(json.loads(out[out.index("{"):out.rindex("}") + 1]).get("loggedIn"))
        except (ValueError, AttributeError):
            return False
    os.makedirs(CODEX_HOME, exist_ok=True)
    out, rc = _cmd("codex", ["login", "status"])
    return rc == 0 and "not logged in" not in out.lower()


def version(name):
    out = _cmd(name, ["--version"])[0] if find(name) else ""
    return out.splitlines()[0][:100] if out else ""  # a program's very first start can be slow enough to time out


# ---------- sign-in and install, started by a button on the setup page ----------
_URL = re.compile(r"https://\S+")
_AUTH_HOSTS = {"claude": re.compile(r"^https://(claude\.(ai|com)|platform\.claude\.com|console\.anthropic\.com)/"),
               "codex": re.compile(r"^https://auth\.openai\.com/")}


class Task:
    """One running sign-in or install. Its output is read for the sign-in link and the last line, and never stored."""
    def __init__(self, name, kind, args, env, limit=SIGNIN_LIMIT):
        self.name, self.kind = name, kind
        self.state, self.url, self.wants_code, self.message = "running", None, False, ""
        self._tail = ""
        self.p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  env=env, cwd=os.path.expanduser("~"), **osdep.popen_options())
        self.tree = osdep.Tree(self.p)
        self._timer = threading.Timer(limit, self.stop, ("It took too long. Please try again.",))
        self._timer.daemon = True
        self._timer.start()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        while True:
            chunk = self.p.stdout.read1(4096)
            if not chunk:
                break
            self._tail = (self._tail + chunk.decode("utf-8", "replace"))[-8000:]
            if self.kind == "signin":
                # only a link that is complete (something follows it) and on the company's own sign-in site is offered
                for m in _URL.finditer(self._tail):
                    if m.end() < len(self._tail) and _AUTH_HOSTS[self.name].match(m.group(0)):
                        self.url = m.group(0)
                if "paste code" in self._tail.lower():
                    self.wants_code = True
        self.p.wait()
        self._timer.cancel()
        self.tree.kill()
        if self.state == "running":
            lines = [re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", x).strip() for x in self._tail.splitlines()]
            last = next((x for x in reversed(lines) if x and not _URL.search(x)), "")
            self.state, self.message = ("done", "") if self.p.returncode == 0 else ("failed", last[:300])
        self._tail = ""

    def send(self, code):
        """The code some sign-ins show in the browser instead of finishing by themselves."""
        try:
            self.p.stdin.write((code.strip() + "\n").encode())
            self.p.stdin.flush()
            return True
        except (OSError, ValueError):
            return False

    def stop(self, why=""):
        if self.state == "running":
            self.state, self.message = "failed" if why else "stopped", why
        self.tree.kill()

    def public(self):
        return {"kind": self.kind, "state": self.state, "url": self.url, "wants_code": self.wants_code, "message": self.message}


_tasks = {}
_lock = threading.Lock()


def _start(name, kind, args, env):
    with _lock:
        old = _tasks.get(name)
        if old and old.state == "running":
            if old.kind == kind == "install":
                return old  # one install at a time; pressing again only watches it
            old.stop()
            time.sleep(0.2)  # lets a stopped sign-in give its port back
        t = _tasks[name] = Task(name, kind, args, env)
        return t


def start_signin(name):
    path = find(name)
    if not path:
        raise FileNotFoundError(name)
    if name == "codex":
        from .models import ensure_codex_home
        ensure_codex_home()
    return _start(name, "signin", [*command(name), *(["auth", "login"] if name == "claude" else ["login"])], environment(name, path))


def start_install(name):
    script = INSTALL[name][os.name]
    env = dict(os.environ, CODEX_NON_INTERACTIVE="true")
    if osdep.WINDOWS:
        args = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                "[Net.ServicePointManager]::SecurityProtocol = 'Tls12'; $ProgressPreference='SilentlyContinue'; " + script]
    else:
        args = ["/bin/bash", "-c", "set -o pipefail; " + script]
        env["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin:" + env.get("PATH", "")
    return _start(name, "install", args, env)


def send_code(name, code):
    t = _tasks.get(name)
    return bool(t and t.kind == "signin" and t.state == "running" and t.send(code))


def status(name):
    path = find(name)
    t = _tasks.get(name)
    return {"installed": bool(path), "signed_in": signed_in(name) if path else False,
            "version": version(name) if path else "", "task": t.public() if t else None}


def status_all():
    out = {}
    threads = [threading.Thread(target=lambda n=n: out.__setitem__(n, status(n))) for n in NAMES]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return {"platform": "windows" if osdep.WINDOWS else "mac" if sys.platform == "darwin" else "linux",
            "providers": {n: out.get(n) or {"installed": False, "signed_in": False, "version": "", "task": None} for n in NAMES}}
