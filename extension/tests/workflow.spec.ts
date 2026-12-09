import { chromium, expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

test("MV3 side panel reviews evidence, exports and tracks an application", async ({ request, baseURL }) => {
  const temp = await mkdtemp(join(tmpdir(), "jobfit-workflow-"));
  try {
    const extension = join(temp, "dist");
    const testOrigin = new URL(baseURL!);
    execFileSync(process.execPath, ["node_modules/vite/bin/vite.js", "build", "--mode", "test", "--outDir", extension], {
      env: { ...process.env, VITE_JOBFIT_TEST_API_PORT: testOrigin.port },
    });
    const manifestPath = join(extension, "manifest.json");
    const manifest = JSON.parse(await readFile(manifestPath, "utf8"));
    manifest.content_security_policy.extension_pages =
      manifest.content_security_policy.extension_pages.replace("http://127.0.0.1:8000", testOrigin.origin);
    manifest.host_permissions.push("https://example.test/*");
    await writeFile(manifestPath, JSON.stringify(manifest));
    const context = await chromium.launchPersistentContext(join(temp, "chrome"), {
      channel: "chromium",
      headless: true,
      acceptDownloads: true,
      args: ["--disable-extensions-except=" + extension, "--load-extension=" + extension],
    });
    try {
      await verifyWorkflow(context, temp, request, testOrigin.origin);
    } finally {
      await context.close();
    }
  } finally {
    await rm(temp, { recursive: true, force: true });
  }
});

function installSyntheticMicrophone() {
  const tracks: MediaStreamTrack[] = [];
  Object.defineProperty(window, "mockMediaTracks", { value: tracks });
  navigator.mediaDevices.getUserMedia = async (constraints) => {
    if (!constraints?.audio || constraints.video) throw new Error("Expected a microphone-only request.");
    const audio = new AudioContext();
    const tone = audio.createOscillator();
    const output = audio.createMediaStreamDestination();
    tone.connect(output);
    tone.start();
    tone.stop(audio.currentTime + 2);
    tone.onended = () => void audio.close();
    tracks.push(...output.stream.getTracks());
    return output.stream;
  };
}

async function verifyWorkflow(context: import("@playwright/test").BrowserContext, temp: string,
  request: import("@playwright/test").APIRequestContext, origin: string) {
    const python = process.env.JOBFIT_TEST_PYTHON ?? "../backend/.venv/bin/python";
    const fixture = join(temp, "synthetic.docx");
    execFileSync(python, ["../evaluation/make_resume.py", fixture]);
    const worker = context.serviceWorkers()[0] ?? await context.waitForEvent("serviceworker");
    const extensionId = new URL(worker.url()).host;
    const posting = origin + "/fixture/job?utm_source=test&jobId=42";
    await context.route("**/fixture/job?*", (route) => route.fulfill({ contentType: "text/html", body: [
      "<html><head><title>Data Analyst</title></head><body><main><h1>Data Analyst</h1>",
      "<div data-testid='company-name'>Example Analytics Inc.</div>",
      "<section id='job-description'><p>Location: Seattle, WA</p><p>Requisition ID: R-42</p>",
      "<h2>Required skills</h2><p>Python and SQL</p><p>Visa sponsorship is available.</p>",
      "<p>Salary range: USD 90,000 to USD 110,000 annually.</p>",
      "<p>Tableau is a plus.</p><p>ETL would be advantageous.</p>",
      "<p>Only shortlisted candidates will be notified.</p>",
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
    await panel.getByRole("button", { name: "Email Agent", exact: true }).click();
    await expect(panel.getByRole("heading", { name: "Email Agent" })).toBeVisible();
    await expect(panel.getByText("Set the Google Desktop OAuth client", { exact: false })).toBeVisible();
    await panel.getByRole("button", { name: "Workspace", exact: true }).click();
    const faq = origin + "/fixture/resources";
    await context.route(faq, (route) => route.fulfill({ contentType: "text/html", body:
      "<main><h1>Customer resources</h1><article>Find requirements for your enterprise account and read about " +
      "the experience customers can expect when they use our fictional support service.</article></main>",
    }));
    await jobTab.goto(faq);
    await panel.getByRole("button", { name: "Read active tab" }).click();
    await expect(panel.getByText("Check this capture before analyzing")).toBeVisible();
    await expect(panel.getByRole("button", { name: "Save Job", exact: true })).toHaveCount(0);
    await expect(panel.getByRole("button", { name: "Run Quick Fit" })).toHaveCount(0);
    await expect(panel.getByRole("button", { name: "Confirm posting", exact: true })).toBeVisible();
    await panel.getByRole("button", { name: "Discard capture" }).click();
    await jobTab.goto(posting);
    await panel.getByRole("button", { name: "Read active tab" }).click();
    await expect(panel.getByText(/Posting captured/)).toBeVisible();
    await panel.getByLabel("Import resume to start").setInputFiles(fixture);
    await expect(panel.getByText("Draft imported.", { exact: false })).toBeVisible();
    await expect(panel.getByRole("textbox", { name: "Entry 2", exact: true })).toHaveValue(/Python and SQL/);
    await panel.getByRole("button", { name: "+ Add entry", exact: true }).click();
    await panel.getByLabel("Section for entry 5").selectOption("contact");
    await panel.getByRole("textbox", { name: "Entry 5", exact: true }).fill("test.candidate@example.test");
    await panel.getByRole("combobox", { name: "Do you need visa sponsorship?" }).selectOption("yes");
    await panel.getByRole("button", { name: "Confirm & save" }).click();
    await expect(panel.getByText("Profile confirmed and saved.")).toBeVisible();
    await expect(panel.getByRole("region", { name: "Quick Fit" })).toBeVisible();

    const { fiscal_years: years } = await (await request.get("/api/h1b/datasets")).json();
    const latest = years.at(-1);
    await panel.getByRole("button", { name: "Markets", exact: true }).click();
    await panel.getByText("USCIS H-1B datasets", { exact: true }).click();
    await panel.getByLabel("USCIS CSV").setInputFiles({
      name: "synthetic-uscis.csv", mimeType: "text/csv",
      buffer: Buffer.from("Fiscal Year,Employer,Tax ID,State,Initial Approval,Initial Denial,Continuing Approval,Continuing Denial\n"
        + latest + ",Example Analytics Inc.,0123,WA,7,1,3,0\n"),
    });
    await panel.getByRole("checkbox", { name: /complete fiscal year through Q4/ }).check();
    await panel.getByRole("button", { name: "Import USCIS CSV" }).click();
    await expect(panel.getByText("Imported FY " + latest + " complete export.")).toBeVisible();

    await panel.getByRole("button", { name: /^Data Health/ }).click();
    const coverageAlert = panel.locator("article").filter({ hasText: "Incomplete USCIS fiscal-year coverage" });
    await expect(coverageAlert).toBeVisible();
    await coverageAlert.getByRole("button", { name: "False positive" }).click();
    await expect(panel.getByText("No alerts need review.")).toBeVisible();
    await panel.getByRole("button", { name: "History (1)" }).click();
    await expect(coverageAlert.getByText("False positive", { exact: true })).toBeVisible();

    await panel.getByRole("button", { name: "Workspace", exact: true }).click();
    await panel.getByRole("button", { name: "Read active tab" }).click();
    const screening = panel.getByRole("region", { name: "Quick Fit" });
    await expect(screening.getByRole("heading", { name: "Data Analyst" })).toBeVisible();
    await expect(screening.getByText("Verify First", { exact: true })).toBeVisible();
    await expect(screening.getByRole("button", { name: "Review what to verify" })).toBeVisible();
    const history = screening.getByRole("region", { name: "USCIS H-1B history" });
    await expect(history).toBeHidden();
    const fitDetails = screening.getByText("Scores, evidence and employer history", { exact: true });
    await fitDetails.click();
    await expect(history.getByText("Petition history found", { exact: true })).toBeVisible();
    await expect(history.getByText(/1\/3 complete exports loaded/)).toBeVisible();
    await history.getByText("Fiscal years and petition counts", { exact: true }).click();
    await expect(history.getByRole("cell", { name: "7 / 1", exact: true })).toBeVisible();
    await history.getByText("Fiscal years and petition counts", { exact: true }).click();
    await fitDetails.click();
    await expect(screening.getByText("Requirements & evidence", { exact: true })).toHaveCount(0);
    if (process.env.JOBFIT_SCREENSHOT_DIR) {
      await screening.screenshot({ path: join(process.env.JOBFIT_SCREENSHOT_DIR, "quick-fit.png"), animations: "disabled" });
      await fitDetails.click();
      const pythonEvidence = screening.locator("details.screen-evidence").filter({ has: panel.getByText("Python", { exact: true }) });
      await pythonEvidence.locator("summary").click();
      await expect(pythonEvidence.getByText("Python and SQL", { exact: true })).toBeVisible();
      await pythonEvidence.screenshot({ path: join(process.env.JOBFIT_SCREENSHOT_DIR, "screening-evidence.png"), animations: "disabled" });
      await fitDetails.click();
    }
    await panel.getByText("Posting details", { exact: true }).click();
    await expect(panel.getByLabel("Job description")).toHaveValue(/Python and SQL/);
    await expect(panel.getByLabel("Job description")).not.toHaveValue(/COBOL|Rust/);
    await expect(panel.getByLabel("Source URL")).toHaveValue(/jobId=42$/);
    await expect(panel.getByRole("heading", { name: "New opportunity" })).toBeVisible();
    await panel.getByRole("button", { name: "Save Job", exact: true }).click();
    await panel.getByText("More actions", { exact: true }).click();
    await screening.getByRole("button", { name: "Override Recommendation" }).click();
    await screening.getByRole("textbox", { name: "Reason" }).fill("Synthetic override for the workflow test");
    await screening.getByRole("button", { name: "Record decision" }).click();
    await expect(screening.getByText(/Your decision · Override · Apply/)).toBeVisible();
    await expect(screening.getByText("Verify First", { exact: true })).toBeVisible();
    await panel.getByRole("button", { name: "Analyze in Depth" }).click();
    await expect(panel.getByLabel("Priority A")).toBeHidden();
    await panel.getByText("Deep analysis scores and sponsorship details", { exact: true }).click();
    await expect(panel.getByLabel("Priority A")).toBeVisible();
    await expect(panel.getByText("Explicitly supported", { exact: true })).toBeVisible();
    await panel.getByRole("button", { name: "Resume review", exact: true }).click();
    await expect(panel.locator("#resume-review")).toBeFocused();
    await expect(panel.locator("#resume-review").getByText("Built Python and SQL pipelines", { exact: false }).first()).toBeVisible();

    const exportButton = panel.getByRole("button", { name: "Download tailored Word resume" });
    await expect(exportButton).toBeDisabled();
    const pythonFinding = panel.locator("article.finding").filter({ hasText: "Python · Required" });
    await pythonFinding.getByRole("button", { name: "I meet this · Add evidence" }).click();
    await pythonFinding.getByLabel("Confirmed profile entry").selectOption({ label: "Experience · Built Python and SQL pipelines for 3 internal reports." });
    await pythonFinding.getByRole("button", { name: "Emphasize selected entry" }).click();
    await expect(pythonFinding.getByText("Emphasized:")).toBeVisible();
    const etlFinding = panel.locator("article.finding").filter({ hasText: "ETL would be advantageous." });
    await etlFinding.getByRole("button", { name: "I meet this · Add evidence" }).click();
    await etlFinding.getByLabel("Describe your actual experience").fill("Designed an ETL workflow for a fictional reporting project.");
    await etlFinding.getByRole("button", { name: "Confirm & add to resume" }).click();
    await expect(etlFinding.getByText("Emphasized:")).toBeVisible();
    const tableauFinding = panel.locator("article.finding").filter({ hasText: "Tableau is a plus." });
    await tableauFinding.getByRole("button", { name: "Skip requirement" }).click();
    await expect(tableauFinding.getByText(/Requirement skipped/)).toBeVisible();
    await panel.getByRole("button", { name: /^Tracker/ }).click();
    await panel.getByRole("button", { name: "View application", exact: true }).click();
    await panel.getByRole("button", { name: "Open in workspace" }).click();
    await expect(pythonFinding.getByText("Emphasized:")).toBeVisible();
    await expect(etlFinding.getByText("Emphasized:")).toBeVisible();
    await expect(tableauFinding.getByText(/Requirement skipped/)).toBeVisible();
    await panel.getByRole("button", { name: "Skip remaining (1)", exact: true }).click();
    const preview = panel.getByRole("region", { name: "Word resume preview" });
    const project = preview.getByRole("checkbox", { name: /Keep Created a Tableau dashboard/ });
    await expect(project).toBeChecked();
    async function downloadResume(filename: string) {
      const download = panel.waitForEvent("download");
      await exportButton.click();
      const exported = await download;
      expect(exported.suggestedFilename()).toBe("jobfit-resume.docx");
      const resumePath = join(temp, filename);
      await exported.saveAs(resumePath);
      await expect(panel.getByText("Word resume ready.")).toBeVisible();
      return execFileSync(python, ["-c", "import sys; from docx import Document; print('\\n'.join(item.text for item in Document(sys.argv[1]).paragraphs))", resumePath], { encoding: "utf8" });
    }
    expect(await downloadResume("kept.docx")).toContain("Created a Tableau dashboard");
    const experience = preview.getByRole("checkbox", { name: /Keep Built Python and SQL pipelines/ });
    await experience.uncheck();
    await expect(pythonFinding.getByText(/Excluded from this Word file/)).toBeVisible();
    await experience.check();
    await expect(pythonFinding.getByText("Emphasized:")).toBeVisible();
    await project.uncheck();
    const text = await downloadResume("trimmed.docx");
    expect(text).toContain("Designed an ETL workflow for a fictional reporting project.");
    expect(text).toContain("Built Python and SQL pipelines for 3 internal reports.");
    expect(text).not.toContain("Created a Tableau dashboard");
    await expect(panel.getByText("Word resume ready.")).toBeVisible();
    const tracked = await (await request.get("/api/jobs")).json();
    expect(tracked[0].stage).toBe("resume_generated");
    expect(tracked[0].applied_at).toBeNull();
    await panel.getByRole("button", { name: "Read active tab" }).click();
    await expect(panel.getByRole("heading", { name: "Previously saved" })).toBeVisible();
    await expect(panel.getByText("Saved to Tracker", { exact: true })).toBeVisible();
    await expect(panel.getByRole("button", { name: "Save Job", exact: true })).toHaveCount(0);
    await expect(project).not.toBeChecked();
    await panel.getByText("More actions", { exact: true }).click();
    await panel.getByRole("button", { name: "Mark as Applied", exact: true }).click();
    await expect(panel.getByRole("button", { name: "Mark as Applied", exact: true })).toHaveCount(0);

    await panel.getByRole("button", { name: "Read active tab" }).click();
    await expect(panel.getByRole("heading", { name: "Already applied" })).toBeVisible();
    await expect(panel.getByText(/Previous match 75%/)).toBeVisible();
    await panel.getByRole("button", { name: "View previous application" }).click();
    await expect(panel.getByRole("heading", { name: "Application dashboard" })).toBeVisible();
    await expect(panel.getByText(/Screening · Override · Apply/)).toBeVisible();
    const prep = panel.locator("details.interview-prep");
    await prep.getByText("Interview preparation", { exact: true }).click();
    await prep.getByRole("button", { name: "Add round" }).click();
    await prep.getByLabel("Round name").fill("Technical screen");
    await prep.getByLabel("Interview format").selectOption("video");
    await prep.getByLabel("Interview date and time").fill("2030-01-18T10:30");
    await prep.getByLabel("Interview time zone").fill("Asia/Hong_Kong");
    await prep.getByLabel("Personal notes").fill("Review a fictional validation example.");
    await prep.getByRole("button", { name: "Save round" }).click();
    await expect(prep.getByText("2030-01-18 10:30 · Asia/Hong_Kong")).toBeVisible();
    await panel.route("**/api/jobs/*/interviews/*/mock", async (route) => {
      const result = await route.fetch();
      await route.fulfill({ response: result, json: { ...(await result.json()), feedback_available: true } });
    });
    const spokenAnswer = "I validate row counts on the fictional tables before joining.";
    let uploaded = 0;
    await panel.route("**/mock/transcribe", async (route) => {
      const req = route.request();
      expect(req.headers()["x-jobfit-audio-consent"]).toBe("yes");
      const clip = req.postDataBuffer();
      expect(clip?.subarray(0, 4).toString("hex")).toBe("1a45dfa3");
      uploaded++;
      await route.fulfill({ json: { text: spokenAnswer } });
    });
    await panel.route("**/mock/questions/*/score", async (route) => {
      expect(route.request().postDataJSON()).toEqual({ answer: spokenAnswer, confirmed_send: true });
      const dimension = { points: 4, feedback: "Synthetic feedback.", quote: "validate row counts" };
      await route.fulfill({ json: {
        score: 80, rubric_version: "mock-answer-v1", next_step: "Describe how you handle duplicates.",
        dimensions: { relevance: dimension, structure: dimension, specificity: dimension, reasoning: dimension },
      } });
    });
    await panel.evaluate(installSyntheticMicrophone);
    const mock = prep.locator("details.prep-mock");
    await mock.getByText("Interview research & mock", { exact: true }).click();
    await expect(mock.getByText(/OpenAI mode enables public interview research/)).toBeVisible();
    await mock.getByRole("button", { name: "Start mock interview" }).click();
    await expect(mock.getByText(/Question 1 of/)).toBeVisible();
    await mock.getByRole("button", { name: "Show answer checklist" }).click();
    await expect(mock.getByText(/State assumptions, explain your method/)).toBeVisible();
    const answer = mock.getByLabel("Your practice answer (optional)");
    const setupTab = context.waitForEvent("page");
    await mock.getByRole("link", { name: "Microphone setup" }).click();
    const setup = await setupTab;
    await setup.bringToFront();
    await setup.evaluate(installSyntheticMicrophone);
    await setup.getByRole("button", { name: "Allow microphone" }).click();
    await expect(setup.getByRole("status")).toContainText("Microphone access granted");
    await setup.close();
    await mock.getByRole("button", { name: "Record answer" }).click();
    await expect(mock.getByText("Recording · up to 2 minutes")).toBeVisible();
    await panel.waitForTimeout(350); // Capture a brief fake microphone sample.
    await mock.getByRole("button", { name: "Stop recording" }).click();
    await expect(mock.locator("audio")).toBeVisible();
    expect(uploaded).toBe(0);
    await mock.getByRole("button", { name: "Send for transcription" }).click();
    await expect(answer).toHaveValue(spokenAnswer);
    expect(uploaded).toBe(1);
    await mock.getByRole("button", { name: "Score answer" }).click();
    await expect(mock.getByText("Practice score · 80/100", { exact: true })).toBeVisible();
    await expect(mock.getByText("Describe how you handle duplicates.", { exact: false })).toBeVisible();
    await answer.fill(spokenAnswer + " I also check for duplicates.");
    await expect(mock.getByText("Practice score · 80/100", { exact: true })).toHaveCount(0);
    await answer.fill(spokenAnswer);
    await expect(mock.getByText("Practice score · 80/100", { exact: true })).toBeVisible();
    await mock.getByRole("button", { name: "Next question" }).click();
    await expect(mock.getByText(/Question 2 of/)).toBeVisible();
    await mock.getByRole("button", { name: "Previous question" }).click();
    await expect(answer).toHaveValue(spokenAnswer);
    await mock.getByRole("button", { name: "Record answer" }).click();
    await expect(mock.getByText("Recording · up to 2 minutes")).toBeVisible();
    await mock.getByText("Interview research & mock", { exact: true }).click();
    await expect(answer).toHaveCount(0);
    await expect.poll(() => panel.evaluate(() =>
      Reflect.get(window, "mockMediaTracks").map((track: MediaStreamTrack) => track.readyState),
    )).toEqual(["ended", "ended"]);
    expect(uploaded).toBe(1);
    await prep.getByLabel("Preparation time (minutes)").fill("45");
    await prep.getByRole("button", { name: "Generate practice pack" }).click();
    await expect(prep.getByRole("heading", { name: "Practice questions" })).toBeVisible();
    await prep.getByLabel("Search practice questions").fill("STAR");
    await expect(prep.getByRole("article")).toHaveCount(1);
    await prep.getByRole("checkbox", { name: "Practiced" }).click();
    await expect(prep.getByRole("checkbox", { name: "Practiced" })).toBeChecked();
    await expect(prep.getByText(/1 of .* complete/)).toBeVisible();
    await prep.getByRole("button", { name: "Regenerate practice pack" }).click();
    await expect(prep.getByRole("checkbox", { name: "Practiced" })).toBeChecked();
    await expect(prep.getByRole("button", { name: "Export HTML" })).toBeEnabled();
    const interviewDownload = panel.waitForEvent("download");
    await prep.getByRole("button", { name: "Export HTML" }).click();
    const interviewReport = await interviewDownload;
    expect(interviewReport.suggestedFilename()).toBe("jobfit-interview-prep.html");
    const interviewFile = join(temp, "interview-report.html");
    await interviewReport.saveAs(interviewFile);
    expect(await readFile(interviewFile, "utf8")).toContain("Review a fictional validation example.");
    expect(await panel.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
    await panel.getByRole("combobox", { name: "Market filter" }).selectOption("hk");
    await expect(panel.getByText("No matching applications.")).toBeVisible();
    await panel.getByRole("combobox", { name: "Market filter" }).selectOption("us");
    await expect(panel.getByRole("button", { name: "View application", exact: true })).toHaveCount(1);
    const csv = panel.waitForEvent("download");
    await panel.getByRole("button", { name: "Export CSV" }).click();
    expect((await csv).suggestedFilename()).toBe("jobfit-applications.csv");

    const intake = await request.post("/api/automation/intake", {
      headers: { "X-JobFit-Token": "synthetic-for-tests-only-automation-token" },
      data: {
        title: "Workflow Analyst", company: "Synthetic Operations", location: "Seattle, WA",
        url: "https://example.test/jobs/workflow-analyst",
        description: "Required skills\nBuild internal analysis with Python and SQL. Visa sponsorship is available.",
      },
    });
    expect(intake.status()).toBe(201);
    const intakeRecord = await intake.json();
    await panel.getByRole("button", { name: /^Tracker/ }).click();
    await panel.getByRole("button", { name: "Pending workflow review (1)" }).click();
    await expect(panel.locator("article.tracked")).toHaveCount(1);
    await panel.getByRole("button", { name: "View application", exact: true }).click();
    await expect(panel.getByRole("heading", { name: "Workflow review pending" })).toBeVisible();
    await panel.getByRole("button", { name: "Review in workspace" }).click();
    await expect(panel.getByRole("heading", { name: "Requirements & evidence" })).toBeVisible();
    await panel.getByRole("button", { name: /Skip remaining/ }).click();
    const workflowProject = panel.getByRole("region", { name: "Word resume preview" })
      .getByRole("checkbox", { name: /Keep Created a Tableau dashboard/ });
    await workflowProject.uncheck();
    await panel.getByRole("button", { name: /^Tracker/ }).click();
    await expect(panel.getByRole("heading", { name: "Draft needs update" })).toBeVisible();
    await expect(panel.getByRole("button", { name: "Approve draft for application" })).toHaveCount(0);
    await expect(panel.getByRole("button", { name: "Download prepared resume" })).toHaveCount(0);
    await panel.getByRole("button", { name: "Open resume review" }).click();
    await expect(panel.locator("#resume-review")).toBeFocused();
    await expect(workflowProject).not.toBeChecked();
    expect(await downloadResume("latest-workflow.docx")).not.toContain("Created a Tableau dashboard");
    await panel.getByRole("button", { name: /^Tracker/ }).click();
    await panel.getByRole("button", { name: "Mark reviewed", exact: true }).click();
    await expect(panel.getByRole("button", { name: "Pending workflow review (0)" })).toBeVisible();
    const finalRecords = await (await request.get("/api/jobs")).json();
    const reviewed = finalRecords.find((item: { id: string }) => item.id === intakeRecord.application_id);
    expect(reviewed.stage).toBe("resume_generated");
    expect(reviewed.applied_at).toBeNull();
    expect(reviewed.intake_review).toBe("reviewed");
    expect(reviewed.application_packet.state).toBe("draft_ready");

    await panel.getByRole("checkbox", { name: /I reviewed this Word draft/ }).check();
    await panel.getByRole("button", { name: "Approve draft for application" }).click();
    await expect(panel.getByRole("heading", { name: "Awaiting submission confirmation" })).toBeVisible();
    const formUrl = "https://example.test/jobs/workflow-analyst/apply";
    await context.route(formUrl, (route) => route.fulfill({ contentType: "text/html", body:
      "<form method='post'><label>Email <input type='email'></label><label>Resume <input type='file'></label>" +
      "<label>Work authorization <input type='text'></label><button>Submit application</button></form>",
    }));
    await jobTab.goto(formUrl);
    await panel.getByText("Confirmed contact details for the form", { exact: true }).click();
    await panel.getByRole("button", { name: "Fill confirmed contact fields on this tab" }).click();
    await expect(jobTab.getByLabel("Email")).toHaveValue("test.candidate@example.test");
    await expect(jobTab.getByLabel("Work authorization")).toHaveValue("");
    await expect(jobTab.getByLabel("Resume")).toHaveValue("");
    const awaiting = (await (await request.get("/api/jobs")).json())
      .find((item: { id: string }) => item.id === reviewed.id);
    expect(awaiting.applied_at).toBeNull();
    const receiptUrl = "https://example.test/jobs/workflow-analyst/confirmation";
    await context.route(receiptUrl, (route) => route.fulfill({ contentType: "text/html", body:
      "<main><h1>Application submitted successfully.</h1><p>Workflow Analyst</p><p>Synthetic Operations</p><p>Application ID: QA-42</p></main>",
    }));
    await jobTab.goto(receiptUrl);
    await panel.getByRole("button", { name: "Verify active receipt" }).click();
    await expect(panel.getByText("Receipt verified. Application recorded.")).toBeVisible();
    await expect(panel.getByText("Application reference QA-42")).toBeVisible();
    const events = await (await request.get("/api/jobs/" + reviewed.id + "/events")).json();
    expect(events.find((event: { kind: string }) => event.kind === "application_submitted").source).toBe("browser_receipt");

    await panel.getByRole("button", { name: "Workspace", exact: true }).click();
    const remoteUrl = origin + "/fixture/remote";
    await context.route(remoteUrl, (route) => route.fulfill({ contentType: "text/html", body:
      "<main><h1>Remote Analyst</h1><div data-testid='job-location'>Remote - US</div>" +
      "<section id='job-description'><h2>Required skills</h2><p>Python and SQL</p>" +
      "<p>Visa sponsorship is available for this role.</p></section></main>",
    }));
    await jobTab.goto(remoteUrl);
    await panel.getByRole("button", { name: "Read active tab" }).click();
    await expect(panel.getByText("Detected market · United States", { exact: true })).toBeVisible();

    await context.route(posting, (route) => route.fulfill({ contentType: "text/html", body:
      "<main><h1>Data Analyst</h1><div data-testid='company-name'>Example Analytics Inc.</div>" +
      "<section id='job-description'><p>Location: Seattle, WA</p><p>Requisition ID: R-42</p>" +
      "<h2>Required skills</h2><p>Python and SQL</p><p>New synthetic responsibilities for analytics reporting.</p></section></main>",
    }));
    await jobTab.goto(posting);
    await panel.getByRole("button", { name: "Read active tab" }).click();
    await expect(panel.getByText(/Opened the saved record/)).toBeVisible();
    const savedEndpoint = "/api/jobs";
    let original = (await (await request.get(savedEndpoint)).json()).find((row: { id: string }) => row.id === tracked[0].id);
    expect(original.description).not.toContain("New synthetic responsibilities");
    await panel.getByRole("button", { name: "Update snapshot & reanalyze" }).click();
    await expect.poll(async () => (await (await request.get(savedEndpoint)).json())
      .find((row: { id: string }) => row.id === original.id).description).toContain("New synthetic responsibilities");

    const distinctPosting = origin + "/fixture/different-job";
    await context.route(distinctPosting, (route) => route.fulfill({ contentType: "text/html", body:
      "<main><h1>Data Analyst</h1><div data-testid='company-name'>Example Analytics Inc.</div>" +
      "<section id='job-description'><p>Location: Seattle, WA</p><p>Requisition ID: R-600</p>" +
      "<h2>Required skills</h2><p>Python and SQL for another synthetic department.</p></section></main>",
    }));
    await jobTab.goto(distinctPosting);
    await panel.getByRole("button", { name: "Read active tab" }).click();
    await expect(panel.getByRole("heading", { name: "Possible duplicate" })).toBeVisible();
    await expect(panel.getByRole("button", { name: "Save Job", exact: true })).toBeVisible();

    const oldMarketPosting = {
      title: "Synthetic Regional Planner", company: "Fictional Market Labs", location: "Remote - SG",
      description: "Required skills\nPython and SQL\nApplicants must already be authorized to work in Singapore.\nVisa sponsorship is available.",
    };
    const older = await (await request.post("/api/jobs", { data: oldMarketPosting })).json();
    expect(older.market_id).toBeNull();
    const historyPath = "/api/jobs/" + older.id + "/screenings";
    const earlier = await (await request.post("/api/screening?application_id=" + older.id, { data: oldMarketPosting })).json();
    expect(earlier.result.recommendation).toBe("verify_first");
    await panel.getByRole("button", { name: "Markets", exact: true }).click();
    await panel.getByRole("button", { name: "Add market", exact: true }).click();
    await panel.getByLabel("Market ID", { exact: true }).fill("sg");
    await panel.getByLabel("Market name", { exact: true }).fill("Singapore");
    await panel.getByLabel("Country or region code", { exact: true }).fill("SG");
    await panel.locator("label.field").filter({ hasText: "Work authorization" }).locator("select").selectOption("not_authorized");
    await panel.getByRole("button", { name: "Save market preferences" }).click();
    await expect(panel.getByText("Market preferences saved.")).toBeVisible();
    await panel.getByRole("button", { name: /^Tracker/ }).click();
    await panel.getByRole("combobox", { name: "Market filter" }).selectOption("");
    const oldRecord = panel.locator("article.tracked").filter({ hasText: oldMarketPosting.title });
    await expect(oldRecord).toBeVisible();
    await oldRecord.getByRole("button", { name: "View application" }).click();
    await panel.getByRole("button", { name: "Open in workspace" }).click();
    await panel.getByRole("button", { name: "Refresh Quick Fit" }).click();
    await expect(panel.getByText("Detected market · Singapore", { exact: true })).toBeVisible();
    await expect(panel.locator(".screening").getByText("Ineligible", { exact: true })).toBeVisible();
    const [currentScreen, originalScreen] = await (await request.get(historyPath)).json();
    expect(currentScreen.snapshot.posting.market_id).toBe("sg");
    expect(originalScreen.snapshot.id).toBe(earlier.snapshot_id);
    await expect(panel.getByText("Saved to Tracker", { exact: true })).toBeVisible();

    const experimentPosting = {
      title: "Fictional Experiment Analyst", company: "Example Experiment Co.", location: "Seattle, WA",
      requisition_id: "AB-201", description: "Use Python and SQL to maintain synthetic data quality reports.",
    };
    const experimentRecord = await request.post("/api/jobs", { data: experimentPosting });
    expect(experimentRecord.status()).toBe(201);
    await panel.getByRole("button", { name: /^Tracker/ }).click();
    const trackerRecord = panel.locator("article.tracked").filter({ hasText: experimentPosting.title });
    await expect(trackerRecord).toBeVisible();
    await trackerRecord.getByRole("button", { name: "View application" }).click();
    await panel.getByText("Resume A/B experiment", { exact: true }).click();
    await panel.getByRole("checkbox", { name: /I meet the eligibility requirements/ }).check();
    await panel.getByRole("button", { name: "Randomly assign resume strategy" }).click();
    await expect(panel.getByText(/Assigned strategy/)).toBeVisible();
    const genericFile = panel.waitForEvent("download");
    await panel.getByRole("button", { name: "Download generic Word resume" }).click();
    expect((await genericFile).suggestedFilename()).toBe("jobfit-generic-resume.docx");
    await trackerRecord.getByRole("button", { name: "Mark as Applied", exact: true }).click();
    await panel.getByLabel("Submitted resume variant").selectOption("generic");
    const versionSelector = panel.getByLabel("Submitted resume version");
    await expect(versionSelector.locator("option")).toHaveCount(2);
    await versionSelector.selectOption({ index: 1 });
    await panel.getByRole("button", { name: "Save submitted resume" }).click();
    await expect(panel.getByText(/Recorded · Generic resume · /)).toBeVisible();
    await panel.getByText("Resume A/B results", { exact: true }).click();
    await expect(panel.getByText(/1 still observing/)).toBeVisible();
    await panel.getByRole("combobox", { name: "Market filter" }).selectOption("hk");
    await panel.getByText("Resume A/B results", { exact: true }).click();
    await expect(panel.getByText(/0 still observing/)).toHaveCount(2);

    await panel.getByRole("combobox", { name: "Market filter" }).selectOption("");
    await panel.getByText("Job retrieval review lab", { exact: true }).click();
    await panel.getByText("New review batch", { exact: true }).click();
    await panel.getByLabel("Query title").fill("Fictional Experiment Analyst Repost");
    await panel.getByLabel("Query company").fill(experimentPosting.company);
    await panel.getByLabel("Query location").fill(experimentPosting.location);
    await panel.getByLabel("Query requisition ID").fill(experimentPosting.requisition_id);
    await panel.getByLabel("Query description").fill(experimentPosting.description);
    await panel.getByRole("checkbox", { name: /Fictional Experiment Analyst.*AB-201/ }).check();
    await panel.getByRole("checkbox", { name: /Workflow Analyst.*Synthetic Operations/ }).check();
    await panel.getByRole("checkbox", { name: /Synthetic Regional Planner/ }).check();
    await panel.getByRole("button", { name: "Create review batch" }).click();
    const pairReview = panel.getByRole("region", { name: "Pair review" });
    await expect(pairReview.getByText(/Query · Fictional Experiment Analyst Repost/)).toBeVisible();
    async function ratePairs(choices: string[]) {
      for (const [index, name] of choices.entries()) {
        await pairReview.getByLabel("Review pair").selectOption({ index });
        await pairReview.getByRole("button", { name, exact: true }).click();
        await expect(pairReview.getByText("Your label · " + name)).toBeVisible();
      }
    }
    await ratePairs(["Same requisition", "Related but different", "Unrelated"]);
    await pairReview.getByRole("button", { name: "Finalize Reviewer A" }).click();
    await pairReview.getByLabel("Review role").selectOption("b");
    await expect(pairReview.getByText(/Your label/)).toHaveCount(0);
    await ratePairs(["Same requisition", "Unrelated", "Unrelated"]);
    await pairReview.getByRole("button", { name: "Finalize Reviewer B" }).click();
    await pairReview.getByLabel("Review role").selectOption("adjudicator");
    await pairReview.getByLabel("Review pair").selectOption({ index: 1 });
    await expect(pairReview.getByText("A · Related but different · B · Unrelated · Final · Pending")).toBeVisible();
    await pairReview.getByRole("button", { name: "Related but different", exact: true }).click();
    await expect(pairReview.getByText(/Final · Related but different/)).toBeVisible();
    await panel.getByText("Human evaluation results", { exact: true }).click();
    await expect(panel.getByText(/1 of 1 batches with complete/)).toBeVisible();

    const biRole = {
      title: "BI Analyst", company: "Fictional Taxonomy Labs", location: "Seattle, WA", requisition_id: "TAX-51",
      description: "Build Power BI dashboards and maintain the reporting catalog for weekly business reviews.",
    };
    const basicRole = await request.post("/api/jobs", { data: biRole });
    expect(basicRole.status()).toBe(201);
    const expandedRole = await request.post("/api/jobs", { data: {
      ...biRole, title: "Business Intelligence Analyst", requisition_id: "TAX-52",
    } });
    expect(expandedRole.status()).toBe(201);
    await panel.getByRole("button", { name: /^Tracker/ }).click();
    await panel.getByRole("combobox", { name: "Job family filter" }).selectOption("business_intelligence");
    const listed = panel.locator("article.tracked");
    await expect(listed).toHaveCount(2);
    await expect(listed.getByText("BI Analyst", { exact: true })).toBeVisible();
    await expect(listed.getByText("Business Intelligence Analyst", { exact: true })).toBeVisible();
    const familyCsv = panel.waitForEvent("download");
    await panel.getByRole("button", { name: "Export CSV", exact: true }).click();
    const taxonomyExport = await readFile(await (await familyCsv).path(), "utf8");
    expect(taxonomyExport).toContain("job_family_taxonomy_version");
    expect(taxonomyExport).toContain("TAX-51");
    expect(taxonomyExport).toContain("TAX-52");
    expect(taxonomyExport).not.toContain("AB-201");

    await listed.filter({ has: panel.getByText("BI Analyst", { exact: true }) }).getByRole("button", { name: "View application" }).click();
    await panel.getByText("Original title evidence", { exact: true }).click();
    await expect(panel.locator("blockquote").getByText("BI Analyst", { exact: true })).toBeVisible();
    await panel.getByLabel("Job family override").selectOption("data_analytics");
    await panel.getByRole("button", { name: "Save application details", exact: true }).click();
    await expect(panel.getByText("Job family · Data Analytics · User selected", { exact: true })).toBeVisible();
    await expect(listed).toHaveCount(1);

    const staffRole = { ...biRole, title: "Lead BI Analyst", requisition_id: "TAX-53",
      description: "This role has no direct reports. Set technical direction across multiple engineering teams. "
        + "Define architecture standards for multiple engineering teams." };
    const savedStaff = await request.post("/api/jobs", { data: staffRole });
    expect(savedStaff.status()).toBe(201);
    await panel.getByRole("button", { name: /^Tracker/ }).click();
    await panel.getByRole("combobox", { name: "Job level filter" }).selectOption("staff");
    await expect(listed).toHaveCount(1);
    await expect(listed.getByText("Lead BI Analyst", { exact: true })).toBeVisible();
    const levelCsv = panel.waitForEvent("download");
    await panel.getByRole("button", { name: "Export CSV", exact: true }).click();
    const levelExport = await readFile(await (await levelCsv).path(), "utf8");
    expect(levelExport).toContain("job_level_track");
    expect(levelExport).toContain("TAX-53");
    expect(levelExport).not.toContain("TAX-52");
    await listed.getByRole("button", { name: "View application" }).click();
    await expect(panel.getByText("Job level · Staff · Inferred from scope", { exact: true })).toBeVisible();
    await expect(panel.getByText("Individual contributor", { exact: true })).toBeVisible();
    await panel.getByText("Job level evidence", { exact: true }).click();
    await expect(panel.locator("blockquote").getByText("This role has no direct reports.", { exact: true })).toBeVisible();
    await panel.getByLabel("Job level override").selectOption("senior");
    await panel.getByRole("button", { name: "Save application details", exact: true }).click();
    await expect(panel.getByText("Job level · Senior · User selected", { exact: true })).toBeVisible();
    await expect(listed).toHaveCount(0);

    await panel.route(origin + "/api/**", (route) => route.abort("connectionrefused"));
    await panel.reload();
    await expect(panel.getByText("Offline", { exact: true })).toBeVisible();
    await panel.getByText("Start the local JobFit backend", { exact: true }).click();
    await expect(panel.locator(".offline-setup pre")).toContainText("uvicorn jobfit.main:create_app");
}
