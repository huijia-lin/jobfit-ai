import type { ApplicationReceipt } from "./types";

export function readVisibleReceipt(expectedOrigin: string): ApplicationReceipt | null {
  if (location.protocol !== "https:" || location.origin !== expectedOrigin) return null;
  const pieces: string[] = [];
  for (const item of document.querySelectorAll<HTMLElement>("h1, h2, h3, p, [role='alert'], [role='status']")) {
    if (
      !item.getClientRects().length || item.closest("[hidden], [inert], [aria-hidden='true']")
      || getComputedStyle(item).visibility !== "visible"
    ) continue;
    let visible = true;
    for (let parent: HTMLElement | null = item; parent; parent = parent.parentElement) {
      if (getComputedStyle(parent).opacity === "0") {
        visible = false;
        break;
      }
    }
    if (visible && item.innerText.trim()) pieces.push(item.innerText.trim());
    if (pieces.length >= 30) break;
  }
  const text = pieces.join("\n").slice(0, 5_000);
  return text ? { url: location.origin + location.pathname, text } : null;
}

export async function captureApplicationReceipt(postingUrl: string): Promise<ApplicationReceipt> {
  if (!globalThis.chrome?.runtime?.id || !chrome.scripting) {
    throw new Error("Open the JobFit Chrome extension on the confirmation tab to verify the receipt.");
  }
  let result: ApplicationReceipt | null | undefined;
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (tab?.id !== undefined) {
      const [frame] = await chrome.scripting.executeScript({
        target: { tabId: tab.id }, func: readVisibleReceipt, args: [new URL(postingUrl).origin],
      });
      result = frame?.result;
    }
  } catch {
    throw new Error("Open JobFit from the toolbar while viewing the submission confirmation.");
  }
  if (!result) throw new Error("Open the visible receipt on the original posting site. You can also confirm manually.");
  return result;
}
