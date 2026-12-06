import { defineConfig } from "@playwright/test";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const temp = mkdtempSync(join(tmpdir(), "jobfit-e2e-"));
const port = 8765;
process.on("exit", () => rmSync(temp, { recursive: true, force: true }));

export default defineConfig({
  testDir: "./tests",
  workers: 1,
  timeout: 45_000,
  reporter: "list",
  use: { baseURL: "http://127.0.0.1:" + port },
  webServer: {
    command: (process.env.JOBFIT_TEST_PYTHON ?? "./.venv/bin/python") +
      " -m uvicorn jobfit.main:create_app --factory --host 127.0.0.1 --port " + port,
    cwd: "../backend",
    url: "http://127.0.0.1:" + port + "/api/health",
    env: {
      JOBFIT_MODE: "demo", JOBFIT_DB_PATH: join(temp, "test.sqlite3"),
      JOBFIT_GMAIL_CLIENT_ID: "", JOBFIT_GMAIL_CLIENT_SECRET: "",
      JOBFIT_AUTOMATION_TOKEN: "synthetic-for-tests-only-automation-token",
    },
    reuseExistingServer: false,
  },
});
