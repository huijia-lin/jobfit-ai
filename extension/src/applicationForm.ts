import type { Fact } from "./types";

export type ContactFields = { email?: string; phone?: string };

export function contactFields(entries: Fact[]): ContactFields {
  const contact = entries.filter(({ section }) => section === "contact").map(({ text }) => text).join("\n");
  const emails = new Set(contact.match(/[\w.!#$%&'*+/=?^{}|~-]+@[A-Z0-9.-]+\.[A-Z]{2,}/gi) ?? []);
  const phones = new Set([...contact.matchAll(/(?:^|(?:phone|tel|mobile)\s*:\s*)(\+?\d[\d(). -]{6,20}\d)\s*$/gim)]
    .map((match) => match[1].trim()).filter((value) => value.replace(/\D/g, "").length >= 8));
  return {
    email: emails.size === 1 ? [...emails][0] : undefined,
    phone: phones.size === 1 ? [...phones][0] : undefined,
  };
}

export function fillVisibleApplicationForm(expectedOrigin: string, expectedPath: string, fields: ContactFields): number {
  const path = location.pathname.replace(/\/$/, "");
  if (!expectedPath || location.protocol !== "https:" || location.origin !== expectedOrigin ||
      (path !== expectedPath && !path.startsWith(expectedPath + "/"))) return 0;
  const isVisible = (element: HTMLElement) => {
    if (!element.getClientRects().length || element.closest("[hidden], [inert], [aria-hidden='true']")) return false;
    for (let parent: HTMLElement | null = element; parent; parent = parent.parentElement) {
      if (getComputedStyle(parent).opacity === "0" || getComputedStyle(parent).visibility === "hidden") return false;
    }
    return true;
  };
  const forms = [...document.forms].filter((form) => {
    if (!isVisible(form)) return false;
    const upload = [...form.querySelectorAll<HTMLInputElement>("input[type='file']")].some(isVisible);
    const submit = [...form.querySelectorAll<HTMLElement>("button, input[type='submit']")].some((node) =>
      isVisible(node) && /\b(?:submit application|apply now)\b/i.test(
        node instanceof HTMLInputElement ? node.value : node.innerText
      ));
    return upload && submit;
  });
  if (forms.length !== 1) return 0;
  const form = forms[0];
  const action = new URL(form.getAttribute("action") || location.href, location.href);
  if (action.origin !== expectedOrigin) return 0;
  const fill = (selector: string, value: string | undefined) => {
    const candidates = [...form.querySelectorAll<HTMLInputElement>(selector)].filter((input) =>
      isVisible(input) && !input.disabled && !input.readOnly
    );
    const input = candidates.length === 1 ? candidates[0] : undefined;
    if (!value || !input || input.value) return 0;
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
    return 1;
  };
  return fill("input[type='email'], input[autocomplete='email']", fields.email)
    + fill("input[type='tel'], input[autocomplete='tel']", fields.phone);
}

export async function prefillApplication(postingUrl: string, fields: ContactFields) {
  const expected = new URL(postingUrl);
  let filled = 0;
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (tab?.id !== undefined) {
      const [frame] = await chrome.scripting.executeScript({
        target: { tabId: tab.id }, func: fillVisibleApplicationForm,
        args: [expected.origin, expected.pathname.replace(/\/$/, ""), fields],
      });
      filled = frame?.result ?? 0;
    }
  } catch {
    throw new Error("Open JobFit from the Chrome toolbar on the employer’s application form.");
  }
  if (!filled) throw new Error("No empty verified contact fields were found on a supported form. Enter them manually.");
  return filled;
}
