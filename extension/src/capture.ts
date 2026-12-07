import type { Job } from "./types";

export type CapturedJob = { posting: Job; needsReview: boolean };

export function readVisibleJob(): CapturedJob | null {
  const url = new URL(location.href);
  if (!["http:", "https:"].includes(url.protocol)) return null;
  url.username = "";
  url.password = "";
  url.hash = "";
  for (const key of [...url.searchParams.keys()]) {
    if (!/^(?:gh_jid|job_?id|req_?id|requisition_?id|posting_?id|currentjobid|jk|job|id)$/i.test(key)) {
      url.searchParams.delete(key);
    }
  }

  const visible = (element: HTMLElement | null): element is HTMLElement =>
    !!element && element.getClientRects().length > 0 &&
    getComputedStyle(element).visibility === "visible" && getComputedStyle(element).opacity !== "0";

  const read = (element: HTMLElement | null) => {
    if (!visible(element) || element.closest("[inert], [hidden], [aria-hidden='true']")) return "";
    for (let parent = element.parentElement; parent; parent = parent.parentElement) {
      if (getComputedStyle(parent).opacity === "0") return "";
    }
    const parts: string[] = [];
    function visit(node: Node) {
      if (node.nodeType === Node.TEXT_NODE) {
        parts.push(node.textContent?.replace(/\s+/g, " ") ?? "");
      } else if (node instanceof HTMLElement && !node.matches("script, style, template, [inert], [hidden], [aria-hidden='true']")) {
        const style = getComputedStyle(node);
        if (style.display === "none" || style.visibility !== "visible" || style.opacity === "0") return;
        const block = node.tagName === "BR" || !style.display.startsWith("inline");
        if (block) parts.push("\n");
        for (const child of node.childNodes) visit(child);
        if (block && node.tagName !== "BR") parts.push("\n");
      }
    }
    visit(element);
    return parts.join("").split("\n").map((line) => line.trim()).filter(Boolean).join("\n");
  };

  const selectors = [
    "[itemprop='description']", "[data-testid='job-description']", "#job-description",
    "#jobDescriptionText", ".jobs-description-content__text", "#content .section-wrapper",
    ".posting-page .posting", "main article", "article", "main", "[role='main']",
  ];
  const jobTerms = /responsibilit|qualification|requirements|about the role|what you.ll do|experience|岗位|任职|职责/i;
  const jobHeading = /(?:^|\n)(?:job description|responsibilities|required skills|minimum qualifications|what you.ll do|岗位职责|任职要求)(?=\s*(?:[:：]|\n|$))/i;
  const gate = /verify you are human|access denied|enable javascript and cookies to continue/i;
  const selected = window.getSelection()?.toString().trim() ?? "";
  let description = selected.length >= 30 ? selected : "";
  let needsReview = true;
  if (!description) {
    for (const selector of selectors) {
      const explicit = selectors.indexOf(selector) < 7;
      const candidate = [...document.querySelectorAll<HTMLElement>(selector)].map(read)
        .find((text) => text.length >= (explicit ? 40 : 100) && (explicit || jobTerms.test(text)));
      if (candidate && !gate.test(candidate)) {
        description = candidate;
        needsReview = !explicit && !jobHeading.test(candidate);
        break;
      }
    }
  }
  if (!description) {
    const body = read(document.body);
    if (body.length >= 100 && body.length <= 12_000 && jobTerms.test(body) && !gate.test(body)) description = body;
  }
  if (!description || gate.test(description) || gate.test(document.title)) return null;
  const title = read(document.querySelector("main h1")) || read(document.querySelector("h1")) || document.title;
  const company = read(document.querySelector("[itemprop='hiringOrganization'] [itemprop='name']"))
    || read(document.querySelector("[data-testid='company-name']"));
  const locationText = read(document.querySelector("[itemprop='jobLocation'], [data-testid='job-location'], .location, .posting-categories .location"));
  return { needsReview, posting: {
    title: (title.trim() || "Untitled posting").slice(0, 240),
    company: company.slice(0, 240), description: description.slice(0, 30_000), url: url.href,
    location: locationText.slice(0, 240) || null,
  } };
}

export async function captureActiveJob(): Promise<CapturedJob> {
  if (!globalThis.chrome?.runtime?.id || !chrome.scripting) {
    throw new Error("Open JobFit from the Chrome toolbar to capture a page, or paste the description below.");
  }
  let result: CapturedJob | null | undefined;
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (tab?.id !== undefined) {
      result = await captureTab(tab.id);
    }
  } catch {
    throw new Error("Chrome couldn’t read this tab. Open JobFit from the toolbar on the posting, or paste the description.");
  }
  if (!result) throw new Error("No job description found. Select the visible job text and retry, or paste it below.");
  return result;
}

export async function captureTab(tabId: number): Promise<CapturedJob | null> {
  const [frame] = await chrome.scripting.executeScript({ target: { tabId }, func: readVisibleJob });
  return frame?.result ?? null;
}
