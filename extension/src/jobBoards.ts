export const boardPermissions = [
  "https://*.greenhouse.io/*",
  "https://*.lever.co/*",
  "https://jobs.ashbyhq.com/*",
  "https://*.myworkdayjobs.com/*",
];

export function isExtension() {
  return Boolean(globalThis.chrome?.runtime?.id);
}

export function isSupportedPosting(rawUrl: string) {
  const url = new URL(rawUrl);
  if (url.protocol !== "https:") return false;
  const host = url.hostname;
  const path = url.pathname;
  return (
    (["boards.greenhouse.io", "job-boards.greenhouse.io", "job-boards.eu.greenhouse.io", "boards.eu.greenhouse.io"].includes(host)
      && /\/jobs\/\d+\/?$/.test(path)) ||
    (["jobs.lever.co", "jobs.eu.lever.co"].includes(host) && /^\/[^/]+\/[\da-f-]{36}\/?$/i.test(path)) ||
    (host === "jobs.ashbyhq.com" && /^\/[^/]+\/[\da-f-]{36}\/?$/i.test(path)) ||
    (host.endsWith(".myworkdayjobs.com") && !/\/apply(?:\/|$)/i.test(path) && /\/job\/[^/]+(?:\/[^/]+)*\/?$/i.test(path))
  );
}
