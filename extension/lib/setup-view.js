// What one provider's card on the setup page shows, worked out from the helper's GET /setup answer. DOM-free, so it can be
// tested. `test` is this page's own record of the try-out: undefined, "running", {ok:true} or {ok:false, message}.
const NAME = { claude: "Claude", codex: "Codex" };
const WHO = { claude: "Claude Code, Anthropic's own program", codex: "Codex, OpenAI's own program" };

export function cardView(id, p, test) {
  const name = NAME[id];
  const t = p.task && p.task.state === "running" ? p.task : null;
  const failed = p.task && p.task.state === "failed" ? p.task : null;
  if (p.installed && p.signed_in) {
    if (test === "running") return { busy: `Trying ${name} out...` };
    if (test && test.ok === false) return { error: `${name} is signed in but did not answer: ${test.message}`, action: "test", button: "Try again", signout: true };
    if (test && test.ok) return { ready: true, badge: "Ready", text: `${name} answered a test question.`, signout: true };
    return { action: "test", auto: true, busy: `Trying ${name} out...` };
  }
  if (t && t.kind === "install") return { busy: `Installing ${name}... this can take a few minutes.` };
  if (t && t.kind === "signin") {
    return { busy: `Sign in on the ${name === "Codex" ? "ChatGPT" : "Claude"} page that opened in your browser. This page continues by itself.`,
             link: t.url || null, code: !!t.wants_code, action: "signin", again: true };
  }
  if (!p.installed) {
    return { action: "install", button: `Install ${name}`, text: `Installs ${WHO[id]}, from its official site.`,
             error: failed ? `The installation did not finish. ${failed.message}`.trim() : "" };
  }
  return { action: "signin", button: `Sign in to ${name}`, text: "",
           error: failed ? (failed.kind === "signin" ? "The sign-in did not finish. Please try again." : "") : "" };
}

export const anyReady = (views) => Object.values(views).some((v) => v && v.ready);
