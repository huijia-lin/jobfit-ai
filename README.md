# JobFit AI

JobFit AI is a local-first Chrome side panel for comparing job postings with a user-confirmed resume, tailoring a factual Word export, and managing applications across hiring markets.

| Workspace | What it does |
| --- | --- |
| Candidate profile | Imports text-based PDF or Word DOCX, gives users an editable draft, and requires confirmation before use. |
| Fit analysis | Captures visible postings, cites JD and confirmed profile text, flags hard requirements for review, screens sponsorship, and recommends an S–C priority. |
| Word export | Review each requirement, include confirmed evidence, or skip it. Saved applications retain downloadable resume versions. |
| Smart Tracker | Checks for prior applications, tracks status and activity, filters by market, and exports CSV. Mark as Applied records the actual confirmation time. |
| Markets | Supports custom markets with separate matching, salary, authorization, sponsorship, language, location, availability, and resume preferences. |

## Quick start

Requirements are Python 3.12+, Node.js 22.12+ (Node 22 LTS recommended), and Chrome 116+.

```sh
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements-dev.txt
cd backend
.venv/bin/python -m uvicorn jobfit.main:create_app --factory --host 127.0.0.1 --port 8000
```

In a second terminal, from the repository root:

```sh
cd extension
npm ci
npm run build
```

1. Open `chrome://extensions`, enable Developer mode, and choose **Load unpacked**.
2. Select `extension/dist`. Pin **JobFit AI** to the toolbar and open it from a posting.
3. In **Profile**, import a resume, edit the entries, and choose **Confirm & save**.
4. In **Workspace**, choose **Read active tab** or paste a description. Review the capture and run **Analyze fit**.
5. Under **Requirements & evidence**, choose **I meet this · Add evidence** to select a confirmed entry or confirm a new fact in your own words. Use **Skip** for a requirement you do not meet. Download the tailored Word resume after review. Saving the posting keeps a copy of the exported version in Tracker.
6. In **Tracker**, use **Mark as Applied** after submitting. Status changes and logged activity build the history. **Markets** manages per-market preferences and custom markets.

To opt into automatic duplicate checks, select **Enable** in the side panel and grant access to supported ATS pages on Greenhouse, Lever, Ashby and Workday. For other pages use toolbar-triggered capture or manual paste. Open JobFit from the target tab again if Chrome revoked temporary access.

## Synthetic demo and tests

From the repository root, generate a fictional Word resume and serve the demo posting:

```sh
backend/.venv/bin/python evaluation/make_resume.py /tmp/jobfit-demo.docx
cd extension
npm run dev
```

Open `http://127.0.0.1:5173/demo-posting.html` in Chrome and run the quick-start workflow with the generated resume. The labeled corpus in [evaluation/synthetic_cases.json](evaluation/synthetic_cases.json) covers support, denial and ambiguous sponsorship across markets.

```sh
backend/.venv/bin/python -m pytest -c backend/pytest.ini -q
cd extension
npx playwright install chromium --no-shell
npm run build
npm test
```

Playwright runs a separate API on port 8765 with a temporary Demo Mode database. The browser test builds an MV3 test bundle pointed at that API, loads the bundle in isolated Chromium, and injects into a synthetic job tab. The installed Chrome toolbar gesture and optional ATS permission prompt remain manual checks.

## OpenAI mode and data

Demo Mode uses local keyword rules and works without credentials. For OpenAI mode:

1. Copy `.env.example` to a private `.env` in the repository root. Set `JOBFIT_MODE=openai`
   and `OPENAI_API_KEY` there. The key is read only by the backend. The project ignores `.env` in Git.
2. Restart the API **without** the `JOBFIT_MODE=demo` prefix. That prefix overrides `.env`.
3. Reopen the side panel and confirm it says **OpenAI mode**. The backend model is configurable
   through `JOBFIT_OPENAI_MODEL` and must support [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs).

In OpenAI mode, resume import sends extracted text for classification. Analysis sends the JD
for requirement extraction, then sends the extracted requirements and relevant confirmed experience,
project, skill and education entries for evidence matching. Contact entries and market preferences
are excluded from analysis requests. The backend checks every source quote, applies scoring and
sponsorship rules, and renders Word resumes locally. It passes `store=False` to the Responses API.
Provider failures are surfaced in the extension. Re-running identical analysis can use the local cache.

The API is designed for a single local user and binds to loopback. SQLite stores confirmed facts, postings, application activity, snapshots, market settings and saved exports. Unsaved edits live in memory. Use **Delete profile**, application deletion, or **Delete workspace data** to manage local data. Workspace deletion clears all applications, files and events and resets market preferences. Existing downloads and external backups require separate deletion.

## Scope and limitations

- PDF extraction requires selectable text. Legacy Word `.doc`, scanned PDFs and OCR are outside the MVP. Review multi-column layouts and split lines after import.
- Coverage scores and priorities are heuristics. Verify incomplete hard requirements, unknown visa status and market eligibility before applying.
- Duplicate detection uses normalized company and requisition ID, canonical URL, role and location, and description hash. Weak matches need user review and confirmation before merging.
- Market inference uses the posting's location and configured aliases. Edit ambiguous assignments. Salary comparisons require the same currency and period. Dashboard conversions are descriptive across available history and may include pending cohorts.
- The extension reads visible text. The local MVP has no job-board search crawler, Gmail connection, automatic application submission, account system or hosted backend.

See [Architecture and data design](docs/ARCHITECTURE.md), [API reference](docs/API.md), [Roadmap](ROADMAP.md), and [Changelog](CHANGELOG.md).
