import { SETUP_PAGE } from "./lib/connect.js";
import { installShim } from "./lib/shim.js";
import { HANDOFF_SITES, validateHandoffUrl } from "./lib/handoff-sites.js";

installShim();  // inert inside the extension; lets the page run as a plain page against the dev harness
const $ = (id) => document.getElementById(id);
const say = (t) => { $("msg").textContent = t; };

const st = await chrome.storage.local.get([HANDOFF_SITES.claude.urlKey, HANDOFF_SITES.chatgpt.urlKey]);
$("handoffClaude").value = st[HANDOFF_SITES.claude.urlKey] || HANDOFF_SITES.claude.defaultUrl;
$("handoffChatgpt").value = st[HANDOFF_SITES.chatgpt.urlKey] || HANDOFF_SITES.chatgpt.defaultUrl;
const watchedSetting = await chrome.storage.local.get("recordWatchedVideos");
$("recordWatched").checked = watchedSetting.recordWatchedVideos === true;
// The recorder only runs with the optional "tabs" permission, which the background never requests itself; ask for it
// here, inside a click, and say so while it is missing so recording is never silently idle.
const tabsGranted = async () => { try { return !!(await chrome.permissions.contains({ permissions: ["tabs"] })); } catch { return false; } };
const showWatchedAccess = async () => { $("watchedAccess").hidden = !$("recordWatched").checked || await tabsGranted(); };
const askTabs = async () => { try { await chrome.permissions.request({ permissions: ["tabs"] }); } catch {} await showWatchedAccess(); };
$("recordWatched").addEventListener("change", async () => {
  await chrome.storage.local.set({ recordWatchedVideos: $("recordWatched").checked });
  if ($("recordWatched").checked && !(await tabsGranted())) await askTabs(); else await showWatchedAccess();
});
$("watchedAllow").addEventListener("click", askTabs);
await showWatchedAccess();

$("save").addEventListener("click", async () => {
  const claudeUrl = validateHandoffUrl($("handoffClaude").value, "claude");
  if (!claudeUrl.ok) { say(`Claude: ${claudeUrl.error}`); return; }
  const chatgptUrl = validateHandoffUrl($("handoffChatgpt").value, "chatgpt");
  if (!chatgptUrl.ok) { say(`ChatGPT: ${chatgptUrl.error}`); return; }
  await chrome.storage.local.set({ [HANDOFF_SITES.claude.urlKey]: claudeUrl.value, [HANDOFF_SITES.chatgpt.urlKey]: chatgptUrl.value });
  say("Saved.");
});
$("opensetup").addEventListener("click", () => { chrome.tabs.create({ url: chrome.runtime.getURL(SETUP_PAGE) }); });
