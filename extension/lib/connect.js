// How the extension finds the helper on this computer: the installer writes local-config.json (address and key) into the
// extension's own folder. Nobody types or sees the key, and web pages cannot read the file.
export async function loadLocalConfig(chrome, fetchImpl = (...a) => fetch(...a)) {
  try {
    const r = await fetchImpl(chrome.runtime.getURL("local-config.json"), { cache: "no-store" });
    const c = await r.json();
    if (!/^http:\/\/127\.0\.0\.1:\d{2,5}$/.test(c.base) || typeof c.token !== "string" || c.token.length < 32) return null;
    const now = await chrome.storage.local.get(["base", "token"]);
    if (now.base !== c.base || now.token !== c.token) await chrome.storage.local.set({ base: c.base, token: c.token });
    return { base: c.base, token: c.token };
  } catch {
    return null;  // not installed through the installer yet
  }
}

// The installer replaces the files in the folder; Chrome keeps running the old ones until the extension reloads. One
// reload per new version, so a folder Chrome refuses to load can never cause a loop.
export async function reloadIfUpdated(chrome, fetchImpl = (...a) => fetch(...a)) {
  try {
    const r = await fetchImpl(chrome.runtime.getURL("manifest.json"), { cache: "no-store" });
    const { version } = await r.json();
    if (!version || version === chrome.runtime.getManifest().version) return false;
    const { reloadedFor } = await chrome.storage.local.get("reloadedFor");
    if (reloadedFor === version) return false;
    await chrome.storage.local.set({ reloadedFor: version });
    chrome.runtime.reload();
    return true;
  } catch {
    return false;
  }
}

export const SETUP_PAGE = "setup.html";
