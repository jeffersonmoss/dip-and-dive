import { registerBackground } from "./lib/background-core.js";
import { request } from "./lib/api.js";
import { SETUP_PAGE, loadLocalConfig, reloadIfUpdated } from "./lib/connect.js";

registerBackground(chrome);

// Every start of this worker: take the address and key the installer left, and pick up files it replaced.
void loadLocalConfig(chrome).then(() => reloadIfUpdated(chrome));

chrome.runtime.onInstalled.addListener(({ reason }) => {
  void loadLocalConfig(chrome).then((cfg) => {
    if (reason === "install") chrome.tabs.create({ url: chrome.runtime.getURL(SETUP_PAGE) });
    // say hello, so the installer's page can see that the extension is connected
    if (cfg) request((...a) => fetch(...a), cfg, "GET", "/health").catch(() => { /* the setup page says what is wrong */ });
  });
});
