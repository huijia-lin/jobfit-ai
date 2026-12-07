import { api } from "./api";
import { captureTab } from "./capture";
import { isSupportedPosting } from "./jobBoards";

chrome.runtime.onInstalled.addListener(() => {
  chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(console.error);
});

async function scan(tabId: number, url?: string) {
  if (!url || !isSupportedPosting(url)) return null;
  const origin = new URL(url).origin;
  if (!await chrome.permissions.contains({ origins: [origin + "/*"] })) return null;
  const capture = await captureTab(tabId);
  if (!capture || capture.needsReview || new URL(capture.posting.url ?? url).pathname !== new URL(url).pathname) return null;
  return api.duplicate(capture.posting, true);
}

chrome.tabs.onUpdated.addListener((tabId, change, tab) => {
  if (change.status === "loading") {
    void chrome.action.setBadgeText({ tabId, text: "" }).catch(() => {});
    void chrome.runtime.sendMessage({ type: "jobfit-duplicate-result", tabId, result: null }).catch(() => {});
  }
  if (change.status !== "complete" && !(change.url && tab.status === "complete")) return;
  void (async () => {
    const result = await scan(tabId, tab.url);
    if (!result || (await chrome.tabs.get(tabId)).url !== tab.url) return;
    await chrome.action.setBadgeText({ tabId, text: result.result === "already_applied" ? "!" : "" });
    if (result.result === "already_applied") await chrome.action.setBadgeBackgroundColor({ tabId, color: "#9c3346" });
    await chrome.runtime.sendMessage({ type: "jobfit-duplicate-result", tabId, result }).catch(() => {});
  })().catch(() => {});
});

chrome.permissions.onRemoved.addListener(() => {
  void chrome.tabs.query({}).then((tabs) => Promise.allSettled(tabs.flatMap((tab) =>
    tab.id === undefined ? [] : [chrome.action.setBadgeText({ tabId: tab.id, text: "" })]
  ))).catch(() => {});
});

chrome.runtime.onMessage.addListener((message, sender, respond) => {
  if (message?.type !== "jobfit-scan-current" || sender.id !== chrome.runtime.id ||
      !sender.url?.startsWith(chrome.runtime.getURL("index.html"))) return false;
  void chrome.tabs.query({ active: true, currentWindow: true }).then(async ([tab]) => {
    respond(tab?.id !== undefined ? await scan(tab.id, tab.url) : null);
  }).catch(() => respond(null));
  return true;
});
