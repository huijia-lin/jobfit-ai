# Local n8n job intake

The workflow accepts one job posting per authenticated webhook call. It checks for duplicates
before doing any analysis. FastAPI runs sponsorship and evidence checks in the configured mode,
then saves a new posting as **Discovered** and **Pending review** in one SQLite transaction.
Existing or possible duplicates return a reference for review and create no second record.

## Set up locally

1. Generate a secret with `openssl rand -hex 32`, set `JOBFIT_AUTOMATION_TOKEN` in the repository
   root's `.env`, and restart FastAPI on `127.0.0.1:8000`. Confirm a profile in JobFit first.
2. Start self-hosted n8n on the same machine. This example uses the npm release validated by the
   smoke test and supplies Node 24 without replacing the project's Node installation:

   ```sh
   N8N_LISTEN_ADDRESS=127.0.0.1 N8N_HOST=127.0.0.1 N8N_DIAGNOSTICS_ENABLED=false \
     npm exec --yes --package=node@24 --package=n8n@2.50.7 -- n8n start
   ```

3. Open `http://127.0.0.1:5678` and import [jobfit-intake.n8n.json](../automation/jobfit-intake.n8n.json).
   Create a **Header Auth** credential named **JobFit Intake Header**. Set the header name to
   `X-JobFit-Token` and its value to the secret from step 1. Select it in the **Job description webhook**
   and **Check duplicates, validate evidence and queue** nodes.
4. In the webhook node, click **Listen for test event**. Send the
   [synthetic example](../automation/example-job.json) to `http://127.0.0.1:5678/webhook-test/jobfit/intake`
   using a JSON POST and the credential header. After testing, publish the workflow **within your
   local n8n instance** and use `/webhook/jobfit/intake` for repeated calls.

To send the test request from the repository root, enter the secret when prompted:

```sh
printf 'JobFit token: '
read -rs JOBFIT_AUTOMATION_TOKEN
printf '\n'
curl --silent --show-error --include \
  -H 'Content-Type: application/json' \
  -H "X-JobFit-Token: ${JOBFIT_AUTOMATION_TOKEN}" \
  --data-binary @automation/example-job.json \
  http://127.0.0.1:5678/webhook-test/jobfit/intake
unset JOBFIT_AUTOMATION_TOKEN
```

## Review and notifications

- `201 queued_for_review` returns the application ID, score, priority, sponsorship status and
  requirement counts. In **Tracker**, select **Pending workflow review**, open an application,
  click **Review in workspace**, then return to Tracker and choose **Mark reviewed**.
- `200 previously_saved`, `already_applied` or `possible_duplicate` returns the existing application
  ID and matching method. Compare any uncertain match before saving the new posting manually.
- `401`, `409`, `422`, `502` or `503` reports authentication, profile, input, provider, or configuration
  issues. Correct the cause before retrying.

The webhook response is the workflow notification. Application submission and the **Mark as Applied**
action stay manual. n8n only receives the posting and summary response. The workflow disables
retention of execution data and has no email or messaging steps. Keep both services bound to loopback.

## Reproduce the end-to-end check

From the repository root, with the project's virtual environment installed:

```sh
npm exec --yes --package=node@24 --package=n8n@2.50.7 -- \
  backend/.venv/bin/python automation/smoke_test.py
```

This imports the workflow and an ephemeral credential, starts isolated instances, sends synthetic
postings through the real webhook, and verifies rejection, tracking, deduplication and human review.
