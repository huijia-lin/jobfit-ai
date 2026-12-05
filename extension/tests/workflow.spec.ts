import { chromium, expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

test("MV3 side panel imports, captures, analyzes, exports, detects and tracks an application", async ({ request }) => {
  const temp = await mkdtemp(join(tmpdir(), "jobfit-workflow-"));
  const extension = resolve("dist");
  const context = await chromium.launchPersistentContext(join(temp, "chrome"), {
    channel: "chromium",
    headless: true,
    acceptDownloads: true,
    args: ["--disable-extensions-except=" + extension, "--load-extension=" + extension],
  });
  try {
    const python = process.env.JOBFIT_TEST_PYTHON ?? "../backend/.venv/bin/python";
    const fixture = join(temp, "synthetic.docx");
    execFileSync(python, ["../evaluation/make_resume.py", fixture]);
    const worker = context.serviceWorkers()[0] ?? await context.waitForEvent("serviceworker");
    const extensionId = new URL(worker.url()).host;
    const posting = "http://127.0.0.1:8000/fixture/job?utm_source=test&jobId=42";
    await context.route("**/fixture/job?*", (route) => route.fulfill({ contentType: "text/html", body: [
      "<html><head><title>Data Analyst</title></head><body><main><h1>Data Analyst</h1>",
      "<div data-testid='company-name'>Example Analytics Inc.</div>",
      "<section id='job-description'><p>Location: Seattle, WA</p><p>Requisition ID: R-42</p>",
      "<h2>Required skills</h2><p>Python and SQL</p><p>Visa sponsorship is available.</p>",
      "<p>Salary range: USD 90,000 to USD 110,000 annually.</p>",
      "<p hidden>Unverified hidden requirement: COBOL.</p>",
      "<p style='opacity:0'>Unverified hidden requirement: Rust.</p>",
      "</section></main></body></html>",
    ].join("") }));
    const jobTab = await context.newPage();
    await jobTab.goto(posting);
    const panel = await context.newPage();
    await panel.setViewportSize({ width: 390, height: 860 });
    await panel.goto("chrome-extension://" + extensionId + "/index.html");
    const jobTabId = await panel.evaluate(async () => {
      const tabs = await chrome.tabs.query({});
      return tabs.find((tab) => tab.url?.includes("/fixture/job"))?.id;
    });
    expect(jobTabId).toBeDefined();
    await panel.evaluate((id) => {
      const original = chrome.tabs.query.bind(chrome.tabs);
      Object.defineProperty(chrome.tabs, "query", { value: () => original({}).then((tabs) => tabs.filter((tab) => tab.id === id)) });
    }, jobTabId);

    await expect(panel.getByText("Demo mode", { exact: true })).toBeVisible();
    expect(await panel.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
    await panel.getByRole("button", { name: "Profile", exact: true }).click();
    await panel.getByLabel("Import a resume").setInputFiles(fixture);
    await expect(panel.getByText("Draft imported.", { exact: false })).toBeVisible();
    await expect(panel.getByRole("textbox", { name: "Entry 2", exact: true })).toHaveValue(/Python and SQL/);
    await panel.getByRole("combobox", { name: "Do you need visa sponsorship?" }).selectOption("yes");
    await panel.getByRole("button", { name: "Confirm & save" }).click();
    await expect(panel.getByText("Profile confirmed and saved.")).toBeVisible();

    await panel.getByRole("button", { name: "Workspace", exact: true }).click();
    await panel.getByRole("button", { name: "Read active tab" }).click();
    await expect(panel.getByLabel("Job description")).toHaveValue(/Python and SQL/);
    await expect(panel.getByLabel("Job description")).not.toHaveValue(/COBOL|Rust/);
    await expect(panel.getByLabel("Source URL")).toHaveValue(/jobId=42$/);
    await expect(panel.getByRole("heading", { name: "New opportunity" })).toBeVisible();
    await panel.getByRole("button", { name: "Save job", exact: true }).click();
    await panel.getByRole("button", { name: "Analyze fit" }).click();
    await expect(panel.getByLabel("Priority S")).toBeVisible();
    await expect(panel.getByText("Explicitly supported")).toBeVisible();
    await expect(panel.getByText("Built Python and SQL pipelines", { exact: false }).first()).toBeVisible();

    const download = panel.waitForEvent("download");
    await panel.getByRole("button", { name: "Download tailored Word resume" }).click();
    expect((await download).suggestedFilename()).toBe("jobfit-resume.docx");
    await expect(panel.getByText("Word resume ready.")).toBeVisible();
    const tracked = await (await request.get("http://127.0.0.1:8000/api/jobs")).json();
    expect(tracked[0].stage).toBe("resume_generated");
    expect(tracked[0].applied_at).toBeNull();
    await panel.getByRole("button", { name: "Mark as Applied", exact: true }).click();
    await expect(panel.getByRole("button", { name: "Mark as Applied", exact: true })).toHaveCount(0);

    await panel.getByRole("button", { name: "Read active tab" }).click();
    await expect(panel.getByRole("heading", { name: "Already applied" })).toBeVisible();
    await expect(panel.getByText(/Previous match 100%/)).toBeVisible();
    await panel.getByRole("button", { name: "View previous application" }).click();
    await expect(panel.getByRole("heading", { name: "Application dashboard" })).toBeVisible();
    await panel.getByRole("combobox", { name: "Market filter" }).selectOption("hk");
    await expect(panel.getByText("No matching applications.")).toBeVisible();
    await panel.getByRole("combobox", { name: "Market filter" }).selectOption("us");
    await expect(panel.getByRole("button", { name: "View application", exact: true })).toHaveCount(1);
    const csv = panel.waitForEvent("download");
    await panel.getByRole("button", { name: "Export CSV" }).click();
    expect((await csv).suggestedFilename()).toBe("jobfit-applications.csv");
  } finally {
    await context.close();
    await rm(temp, { recursive: true, force: true });
  }
});
