"""Isolated model calls: Claude or Codex gets the text and a question, and no tools, files, settings or web access."""
import json
import os
import re
import shutil
import threading
import time

from . import joblog, providers
from .errors import DipDiveError
from .proc import run
from .prompts import ask_message, system_prompt, user_message
from .tmp import tempdir

# "sonnet" is Claude Code's own name for the newest Sonnet; NEWEST_CODEX is replaced by the newest Terra this account is
# offered (codex_model). When an account or an older program does not know one, the next is tried and the answer is
# remembered until the helper restarts. None means "whatever that program uses by default".
CODEX_FAMILY = "terra"
NEWEST_CODEX = "newest-terra"
MODELS = {"claude": ["sonnet", "haiku", None], "codex": [NEWEST_CODEX, "gpt-6.1-terra", None]}
for _p in MODELS:
    if os.environ.get(f"DIPDIVE_{_p.upper()}_MODEL"):
        MODELS[_p] = [os.environ[f"DIPDIVE_{_p.upper()}_MODEL"]]
TIMEOUT = {"dip": 60, "dive": 120, "ask": 60}
EFFORT = {"dip": "low", "dive": "medium", "ask": "low"}
OUT_CAP = 20_000
STDERR_LOG_CAP = 20_000

# Isolation settings passed as -c overrides: --ignore-user-config makes config.toml dead, -c still applies.
CODEX_OVERRIDES = [
    "web_search=\"disabled\"", "mcp_servers={}", "approval_policy=\"never\"", "sandbox_mode=\"read-only\"",
]
CODEX_DISABLED_FEATURES = [
    "shell_tool", "unified_exec", "apps", "plugins", "hooks", "memories", "multi_agent", "view_image",
    "browser_use", "browser_use_external", "browser_use_full_cdp_access", "computer_use",
    "image_generation", "goals", "skill_search", "remote_plugin", "tool_suggest", "worktrees",
    "write_stdin_approval", "workspace_dependencies",
]
# Allowlist of Codex exec item types (a backstop). Anything else kills the call.
# todo_list (plan tool) and non-fatal error items are harmless.
CODEX_ALLOWED_ITEMS = {"agent_message", "reasoning", "todo_list", "error"}

# `codex features list` reports this one as enabled whatever is passed; shell_tool=false is the gate for running commands.
# Everything else we disable must read false, or the call is refused.
CODEX_CANNOT_DISABLE = {"unified_exec"}
# A feature whose stage column reads "removed" no longer exists in that Codex build, so its true/false value means
# nothing (0.165.0-alpha lists `worktrees  removed  true` and ignores --disable). shell_tool is never excused this way.

_AUTH = re.compile(r"\b(not logged in|please run /login|invalid (api key|authentication)|unauthorized|401|"
                   r"failed to authenticate|oauth session expired)\b", re.I)
_QUOTA = re.compile(r"\b(usage limit|quota|limit reached|credit balance)\b", re.I)
_RATE = re.compile(r"\b(rate.?limit(ed)?|429|overloaded|too many requests)\b", re.I)
# The provider's own service is down or unreachable (OpenAI's 503s of 20 November 2026): worth trying the other provider.
_OUTAGE = re.compile(r"\b(50[0234]|service unavailable|bad gateway|gateway time-?out|internal server error|"
                     r"no healthy upstream|upstream connect error|remote connection failure|failed to connect|"
                     r"connection (reset|refused)|stream disconnected|request timed out)\b", re.I)


_NO_MODEL = re.compile(r"(model_not_found|model[^.\n]{0,80}(not found|does not exist|not supported|not available|may not exist)|"
                       r"issue with the selected model|requires a newer version)", re.I)


def _classify_error_message(msg: str) -> str:
    """Only ever called on CLI- or API-generated error text, never on model output. Quota before auth."""
    if _NO_MODEL.search(msg):
        return "model_unavailable"
    if _QUOTA.search(msg):
        return "quota"
    if _AUTH.search(msg):
        return "auth"
    if _RATE.search(msg):
        return "rate_limited"
    if _OUTAGE.search(msg):
        return "provider_unavailable"
    return "model_failed"


def ensure_codex_home():
    """Create the DipDive Codex home and a belt-and-braces config.toml; prune state Codex adds."""
    os.makedirs(providers.CODEX_HOME, exist_ok=True)
    cfg = os.path.join(providers.CODEX_HOME, "config.toml")
    want = "\n".join(CODEX_OVERRIDES) + "\n[features]\n" + \
        "".join(f"{f} = false\n" for f in CODEX_DISABLED_FEATURES)
    try:
        with open(cfg, encoding="utf-8") as f:
            have = f.read()
    except OSError:
        have = None
    if have != want:
        with open(cfg, "w", encoding="utf-8") as f:
            f.write(want)
    # Plugin clones and shell snapshots are re-creatable; drop those older than a day. Never touch auth.json.
    cutoff = time.time() - 86400
    for sub in (".tmp", "shell_snapshots"):
        d = os.path.join(providers.CODEX_HOME, sub)
        if os.path.isdir(d):
            for n in os.listdir(d):
                p = os.path.join(d, n)
                try:
                    if os.path.getmtime(p) < cutoff:
                        shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else os.remove(p)
                except OSError:
                    pass


_isolation = None   # (program, its modification time, [features to disable]) that was last checked
_iso_lock = threading.Lock()


def _feature_states(disable):
    path = providers.find("codex")
    args = providers.command("codex")
    for c in CODEX_OVERRIDES:
        args += ["-c", c]
    for f in disable:
        args += ["--disable", f]
    r = run(args + ["features", "list"], 30, env=providers.environment("codex", path), max_bytes=200_000)
    if r.rc != 0:
        raise DipDiveError("codex_isolation_unverified", f"codex features list failed: {r.err_text.strip()[-200:]}")
    state, removed = {}, set()
    for line in r.text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-1] in ("true", "false"):
            state[parts[0]] = parts[-1] == "true"
            if len(parts) >= 3 and parts[-2] == "removed":
                removed.add(parts[0])
    return state, removed


def verify_codex_features(force=False):
    """Which features to turn off in this Codex, after checking that turning them off works. Fails closed: the call is
    refused when any of them still reads as enabled (except CODEX_CANNOT_DISABLE) or when shell_tool is not listed as off.
    A feature this Codex does not have needs no turning off, so people on other versions are not locked out. Checked
    again when the program changes, since Codex updates itself."""
    global _isolation
    path = providers.find("codex")
    if not path:
        raise DipDiveError("not_installed", "Codex is not installed on this computer.")
    key = (path, os.path.getmtime(path))
    with _iso_lock:
        if _isolation and _isolation[:2] == key and not force:
            return _isolation[2]
        ensure_codex_home()
        known, _ = _feature_states([])
        disable = [f for f in CODEX_DISABLED_FEATURES if f in known]
        state, removed = _feature_states(disable)
        problems = [f"{f} still enabled" for f in disable
                    if state.get(f, True) and f not in CODEX_CANNOT_DISABLE and f not in removed]
        if state.get("shell_tool", True) and "shell_tool still enabled" not in problems:
            problems.append("shell_tool not confirmed off")
        if problems:
            _isolation = None
            raise DipDiveError("codex_isolation_unverified", "; ".join(problems))
        _isolation = (*key, disable)
        return disable


def _log(provider, level, r, extra):
    data = {"provider": provider, "level": level, "rc": r.rc, "timed_out": r.timed_out,
            "aborted": r.aborted, "stderr": r.err_text[-STDERR_LOG_CAP:], **extra}
    try:
        return joblog.write(data)
    except OSError:
        return None


def _finish(text: str) -> str:
    text = text.strip()
    if not text:
        raise DipDiveError("model_failed", "empty result")
    if len(text) > OUT_CAP:
        raise DipDiveError("output_truncated", f"output over {OUT_CAP} characters")
    return text


def _message(level, title, url, text, question, history, summary=None):
    if level == "ask":
        return ask_message(title, url, text, question, history or [], summary)
    return user_message(title, url, text)


def call_claude(level: str, title: str, url: str, text: str, raw_out: dict = None, question=None, history=None,
                summary=None, model=None) -> str:
    path = providers.find("claude")
    if not path:
        raise DipDiveError("not_installed", "Claude Code is not installed on this computer.")
    args = [*providers.command("claude"), "-p", "--output-format", "json", "--safe-mode", "--strict-mcp-config",
            "--tools", "", "--no-session-persistence", *(["--model", model] if model else []),
            "--system-prompt", system_prompt(level)]
    with tempdir("empty cwd for an isolated claude call") as d:
        r = run(args, TIMEOUT[level], _message(level, title, url, text, question, history, summary), cwd=os.path.join(d, "work"),
                env=providers.environment("claude", path), max_bytes=2_000_000)
    if raw_out is not None:
        raw_out.update(rc=r.rc, stdout=r.text, stderr=r.err_text)
    j = None
    try:
        j = json.loads(r.text)
        if not isinstance(j, dict):
            j = None
    except json.JSONDecodeError:
        pass
    _log("claude", level, r, {"result_meta": {k: j.get(k) for k in (
        "subtype", "stop_reason", "terminal_reason", "is_error", "api_error_status", "num_turns",
        "permission_denials")} if j else None})
    if r.timed_out:
        raise DipDiveError("timeout", f"claude exceeded {TIMEOUT[level]}s")
    if r.aborted:
        raise DipDiveError("model_failed", f"claude output aborted: {r.aborted}")
    if j is None:
        raise DipDiveError("model_failed", f"claude exit {r.rc}, no JSON result: {r.err_text.strip()[-200:]}")
    if j.get("is_error") or r.rc != 0:
        status = j.get("api_error_status")
        msg = str(j.get("result") or "")
        code = _classify_error_message(msg)
        if code == "model_failed" and status in (401, 403):
            code = "auth"
        elif code == "model_failed" and status == 429:
            code = "rate_limited"
        raise DipDiveError(code, msg[:300] or f"claude exit {r.rc}")
    if j.get("permission_denials"):
        raise DipDiveError("tool_use", f"permission denials: {j['permission_denials']}")
    if j.get("subtype") != "success" or j.get("stop_reason") != "end_turn":
        raise DipDiveError("output_truncated" if j.get("stop_reason") == "max_tokens" else "model_failed",
                           f"incomplete: subtype={j.get('subtype')} stop_reason={j.get('stop_reason')}")
    return _finish(j.get("result") or "")


def _codex_event_check(tool_events):
    def on_line(line: bytes):
        try:
            ev = json.loads(line)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None
        if not isinstance(ev, dict):
            return None
        item = ev.get("item")
        if isinstance(item, dict) and item.get("type") not in CODEX_ALLOWED_ITEMS:
            tool_events.append(item)
            return f"tool_use:{item.get('type')}"
        return None
    return on_line


_codex_model = {"slug": None, "at": None}


def newest_codex_model(catalog, family=CODEX_FAMILY):
    """The highest version of a family among the models this account is offered, e.g. gpt-6.1-terra; None if there is none."""
    best = None
    for m in catalog.get("models") or []:
        slug = m.get("slug") if isinstance(m, dict) else None
        hit = re.fullmatch(rf"gpt-(\d+(?:\.\d+)*)-{re.escape(family)}", slug) if isinstance(slug, str) else None
        if hit and m.get("visibility") != "hide":  # hidden: on its way out
            v = tuple(int(x) for x in hit.group(1).split("."))
            if best is None or v > best[0]:
                best = (v, slug)
    return best[1] if best else None


def codex_model():
    """The newest model of CODEX_FAMILY, asked from Codex at most once an hour. None when the list cannot be read."""
    now = time.monotonic()
    if _codex_model["at"] is None or now - _codex_model["at"] > 3600:
        _codex_model["at"] = now
        try:
            r = run([*providers.command("codex"), "debug", "models"], 20,
                    env=providers.environment("codex", providers.find("codex")), max_bytes=5_000_000)
            _codex_model["slug"] = (newest_codex_model(json.loads(r.text)) if r.rc == 0 else None) or _codex_model["slug"]
        except (OSError, ValueError, AttributeError, TypeError):
            pass
    return _codex_model["slug"]


def call_codex(level: str, title: str, url: str, text: str, raw_out: dict = None, question=None, history=None,
               summary=None, model=None) -> str:
    ensure_codex_home()
    disable = verify_codex_features()
    path = providers.find("codex")
    env = providers.environment("codex", path)
    tool_events = []
    with tempdir("empty cwd and output file for an isolated codex call") as d:
        outfile = os.path.join(d, "out.txt")
        work = os.path.join(d, "work")
        args = [*providers.command("codex"), "exec", "--json", "--ignore-user-config", "--ignore-rules", "--ephemeral",
                "--sandbox", "read-only", "--skip-git-repo-check", *(["-m", model] if model else []),
                "-c", f"model_reasoning_effort={EFFORT[level]}"]
        for c in CODEX_OVERRIDES:
            args += ["-c", c]
        for f in disable:
            args += ["--disable", f]
        args += ["-C", work, "-o", outfile, "-"]
        prompt = system_prompt(level) + "\n\n" + _message(level, title, url, text, question, history, summary)
        r = run(args, TIMEOUT[level], prompt, cwd=work, env=env, max_bytes=5_000_000,
                on_line=_codex_event_check(tool_events))
        final = ""
        if os.path.exists(outfile):
            with open(outfile, encoding="utf-8", errors="replace") as f:
                final = f.read()
    if raw_out is not None:
        raw_out.update(rc=r.rc, stdout=r.text, stderr=r.err_text)
    completed, errors = False, []
    seen = {}
    for line in r.text.splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(ev, dict):
            continue
        t = ev.get("type")
        key = f"{t}/{(ev.get('item') or {}).get('type')}" if isinstance(ev.get("item"), dict) else str(t)
        seen[key] = seen.get(key, 0) + 1
        if t == "turn.completed":
            completed = True
        elif t == "turn.failed":
            errors.append(str((ev.get("error") or {}).get("message", "")))
        elif t == "error":
            errors.append(str(ev.get("message", "")))
    _log("codex", level, r, {"tool_events": tool_events, "errors": errors, "completed": completed, "event_types": seen})
    if tool_events:
        raise DipDiveError("tool_use", f"codex emitted item type {tool_events[0].get('type')}")
    if r.aborted:
        raise DipDiveError("model_failed", f"codex output aborted: {r.aborted}")
    if r.timed_out:
        raise DipDiveError("timeout", f"codex exceeded {TIMEOUT[level]}s")
    if errors or r.rc != 0 or not completed:
        msg = " | ".join(errors) or r.err_text.strip()[-300:] or f"codex exit {r.rc}, no turn.completed"
        code = _classify_error_message(" ".join(errors) + " " + (r.err_text if not completed else ""))
        raise DipDiveError(code, msg[:300])
    return _finish(final)


def call_model(provider: str, level: str, title: str, url: str, text: str, question=None, history=None,
               summary=None) -> str:
    if provider not in ("claude", "codex") or level not in ("dip", "dive", "ask"):
        raise DipDiveError("invalid_mode", f"{provider}-{level}")
    if level == "ask" and not (isinstance(question, str) and question.strip()):
        raise DipDiveError("invalid_mode", f"{provider}-ask needs a question")
    fn = call_claude if provider == "claude" else call_codex
    chain, skipped = MODELS[provider], False
    for i in range(_works.get(provider, 0), len(chain)):
        model = chain[i]
        if model == NEWEST_CODEX:
            model = codex_model()
            if not model:  # the list could not be read this time: use the next one, and ask again later
                skipped = True
                continue
        try:
            out = fn(level, title, url, text, question=question, history=history, summary=summary, model=model)
            if not skipped:
                _works[provider] = i
            return out
        except DipDiveError as e:
            if e.code != "model_unavailable" or i == len(chain) - 1:
                raise


_works = {}  # provider -> position in MODELS of the first model this account accepts
