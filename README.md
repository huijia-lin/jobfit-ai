# JobFit AI

JobFit AI is a local-first Chrome side panel for comparing job postings with a user-confirmed resume, tailoring a factual Word export, and managing applications across hiring markets.

| Workspace | What it does |
| --- | --- |
| Candidate profile | Imports text-based PDF or Word DOCX, gives users an editable draft, and requires confirmation before use. |
| Fit analysis | Screens visible postings with exact JD quotes, confirmed profile evidence, separate eligibility gates and a configurable 1–5 recommendation. |
| Word export | Review each requirement, include confirmed evidence, or skip it. Saved applications retain downloadable resume versions. |
| Smart Tracker | Checks for prior applications, tracks status and activity, filters by market, and exports CSV. Mark as Applied records the actual confirmation time. |
| Interview preparation | Save multiple rounds on a Tracker job, generate local practice questions and a time-boxed study plan, research candidate reports and rehearse a mock interview. |
| Email Agent | Optionally detects Gmail interview invitations, updates matching Tracker records, and queues ambiguous invites for review. |
| n8n intake | Accepts job JSON, checks duplicates, analyzes new postings, and queues results for review in Tracker. |
| Assisted applications | Prepares an A/S resume, offers limited contact-field prefill, and records verified submission receipts. |
| Markets | Supports custom markets with separate matching, salary, authorization, sponsorship, language, location, availability, and resume preferences. |
| U.S. H-1B history | Checks imported USCIS employer data for the last three completed federal fiscal years and shows coverage and possible legal-employer matches. |
| Data Health | Surfaces local data-quality and automation warnings, records feedback, and tracks the daily OpenAI call limit. |
| Resume A/B experiment | Randomly assigns eligible postings to generic or tailored resumes, records what the user submits, and reports 30-day interview outcomes by assigned group. |
| Job retrieval review lab | Collects two independent local judgments per pair, adjudicates disagreements, and scores fully judged shortlists. |
| Job title normalization | Groups aliases into eight versioned job families. Shows evidence, supports corrections, and adds Tracker and CSV filters. |
| Job level classification | Reads explicit levels and conservative technical-scope evidence. Shows management track separately and supports corrections. |

## Product website

The [live product website](https://huijia-lin.github.io/jobfit-ai/) is deployed from the tracked
files in [`website/`](website/) through GitHub Pages. The landing page introduces screening, résumé tailoring,
Tracker and mock interviews. It includes an interactive fictional demo, proposed Free, Plus
and Pro plans, a monthly/yearly toggle and a local plan-selection preview.

Open `website/index.html` directly in Chrome, or serve the directory from the repository root.

```sh
python3 -m http.server 4178 --bind 127.0.0.1 --directory website
```

The HTTP preview runs at `http://127.0.0.1:4178`. The site is static and independent of the
extension and local API. Proposed pricing is in USD. The dialog saves only the selected plan
and interval to browser storage and offers a clear action. There is no payment provider, account
creation, email collection or subscription enforcement in the preview.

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
3. In **Workspace**, import a resume, review the entries, and choose **Confirm & save**. JobFit returns to the workspace and checks a posting you already captured there.
4. Choose **Read active tab**, or paste a description and select **Run Quick Fit**. Confirm or discard a capture from general page text before analysis. Quick Fit shows one recommendation with a next action. Expand **Scores, evidence and employer history** for supporting detail or **More actions** for deep analysis and overrides.
5. Select **Generate Tailored Resume**. Choose which confirmed entries to emphasize or skip requirements. In the Word preview, uncheck entries you want to omit from this file, then download. Save the posting and reopen it from **Tracker** for the stored review and any exported Word version.
6. In **Tracker**, use **Mark as Applied** after submitting. Status changes and logged activity build the history. **Markets** manages per-market preferences and custom markets.

To opt into automatic duplicate checks, select **Enable** in the side panel and grant access to supported ATS pages on Greenhouse, Lever, Ashby and Workday. For other pages use toolbar-triggered capture or manual paste. Open JobFit from the target tab again if Chrome revoked temporary access.

Reading a confirmed duplicate opens its Tracker record and any saved resume review. If the page text
has changed, choose **Update snapshot & reanalyze** to replace the saved posting. Possible duplicates
remain separate until reviewed. Quick Fit shows the market used for screening, including explicit
remote country labels such as **Remote - US**. An unknown or ambiguous market can be set in Workspace.
Use **Refresh Quick Fit** on an older Tracker entry to save current market detection and append a
new assessment to the same entry. Earlier assessments remain in its history.

## Evidence-grounded screening

Quick Fit uses local rules, the visible posting and confirmed profile evidence. **Analyze in Depth**
reuses the same screening rules and can add validated OpenAI evidence links when configured. Both
passes require exact JD quotations. Candidate citations must refer to the current confirmed profile
and, for provider results, contain a verbatim excerpt. Unsupported quotations and links are discarded.
Transferable evidence can earn a partial rating. Status, confidence, evidence IDs and the source quote
are available for each requirement. Confidence describes the type of support for an assessment.

| Fit rating | Rubric |
| --- | --- |
| 5 | Strong, directly supported match |
| 4 | Meets most requirements with minor gaps |
| 3 | Partial match or meaningful transferable experience |
| 2 | Significant gaps in applicable requirements |
| 1 | Confirmed evidence that a requirement is unmet |
| Unknown | Available evidence cannot establish a rating |

Default weights are 35% must-have skills, 20% relevant experience, 15% seniority, 10% domain,
10% preferred qualifications and 10% location/work compatibility. Dimension scores average their
requirement ratings. Dimensions without a weighted requirement are excluded. Unresolved requirements
within an applicable dimension retain their weight and contribute a **possible range** from 1 to 5.
Evidence coverage is the weighted share of requirements rated with known evidence. A numeric fit
score is withheld when a weighted requirement is unresolved. The score is a fit heuristic.

The defaults are **Strong Apply** from 4.5, **Apply** from 4.0, **Consider** from 3.5 and **Skip**
below 3.5. Open **Markets → Screening weights and thresholds** to set your own weights and minimum,
including a strict 4/5 cutoff. If the possible range crosses a decision threshold, Quick Fit asks
you to **Verify First**. A range that spans Apply and Strong Apply is shown as Apply.

Eligibility gates independently evaluate evidence such as sponsorship denials, current authorization,
explicit overseas restrictions, mandatory languages, licenses and active security clearance. A confirmed failure yields **Skip**,
even at 5/5. Unresolved eligibility yields **Verify First**. Set market-specific declarations under
**Markets**, including whether authorization is current, approved and awaiting activation, or expected
in the future. Missing sponsorship language remains unknown. Quick Fit surfaces up to two specific
questions where verification could change the decision.

**Skip** and **Override Recommendation** save a separate decision in Tracker against the observed
assessment. The original score and eligibility remain intact. Explicit submission records the
applicable screening and decision at that time. Recruiter responses, interview stages and offers stay
in the outcome history. [Architecture and SQLite migration](docs/ARCHITECTURE.md) · [Local API](docs/API.md)

<img src="docs/screenshots/quick-fit.png" alt="Quick Fit side panel for a fictional data analyst role showing the Verify First decision and a suggested next action" width="360">
<img src="docs/screenshots/screening-evidence.png" alt="Expanded Python requirement showing its exact source quotation and two fictional confirmed profile entries" width="320">

## U.S. H-1B employer history

1. Open the [USCIS H-1B Employer Data Hub](https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub). Choose **Crosstab View**, filter to one fiscal year per export, then choose **Download to Excel → CSV**.
2. In JobFit **Markets → USCIS H-1B datasets**, import the CSV. Check the full-year box only if the release includes Q4 and the export covers all employers with no other filters. Partial files can still establish a positive record for a matching employer.
3. Open a U.S. posting and run **Quick Fit**. Open **Scores, evidence and employer history** for the three most recently completed U.S. federal fiscal years, ending September 30 each year. Reimport a complete release to refresh a year.

The history uses published USCIS first decisions. Counts are grouped into initial (new employment and new concurrent employment) and continuing (continuation, change with the same employer, change of employer, and amendment). Missing values stay blank. Similar names and conflicting petitioner identities require verification. A company with no matching row in the imported releases may have used a different petitioner name. [USCIS data definitions](https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub/understanding-our-h-1b-employer-data-hub)

Employer history is an informational signal. The current posting still determines its sponsorship and eligibility labels. Imported files are indexed locally in SQLite. JobFit does not send search terms to USCIS or OpenAI, and you can delete individual fiscal years from the same settings. The importer supports the USCIS CSV Crosstab and archive CSV formats in UTF-8 or UTF-16, up to 40 MB per file.

## Data Health

Open **Data Health** in the side panel to view alerts, compare linked Tracker records, and confirm,
dismiss or mark a warning as a false positive. Reviewed and resolved items appear under **History**.
The navigation badge counts open alerts from the current report.

| Rule | Trigger and behavior |
| --- | --- |
| Conflicting receipt | A verified reference already belongs to another posting from the same issuer. The second record stays pending and the alert links both records. |
| Repeated n8n intake | Three or more exact duplicate deliveries for one application in a 15-minute UTC bucket. JobFit continues to return the existing record. |
| USCIS coverage | After any year is imported, show the missing complete releases in the current three-year window. The alert resolves when coverage is complete or the source is cleared. |
| Daily OpenAI call limit | Warn at 80% of `JOBFIT_OPENAI_DAILY_CALL_LIMIT` (default 100 attempts per UTC day). At the cap, uncached provider calls return HTTP 429 until midnight UTC. Cache hits and local Quick Fit continue. |
| Authentication and provider failures | Warn after five invalid n8n credentials or three OpenAI failures in a 15-minute UTC bucket. After 20 invalid n8n attempts in the bucket, invalid requests return 429. Correctly authenticated requests remain available. |

The limit counts attempted calls, including provider failures. It measures call volume. Dollar costs
depend on the provider and token usage. A complete analysis can use more than one call. Settings changes
take effect after restarting the backend.

Data Health stores local timestamps, counts, rule IDs, relevant Tracker UUIDs, and feedback. Alert
records omit tokens, IP addresses, prompts, resumes, email contents and receipt references. The
backend prunes inactive records older than 30 days on startup and report refresh. The same alert
episode retains user feedback. An escalation to critical or a new episode appears for review.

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
PYTHONPATH=backend backend/.venv/bin/python evaluation/run_screening_benchmark.py
cd extension
npx playwright install chromium --no-shell
npm run build
npm test
```

Playwright runs a separate API on port 8765 with a temporary Demo Mode database. The browser test builds an MV3 test bundle pointed at that API, loads the bundle in isolated Chromium, and injects into a synthetic job tab. The installed Chrome toolbar gesture and optional ATS permission prompt remain manual checks.
The [synthetic screening benchmark](evaluation/screening_cases.json) matched 26 of 26 hand-labeled
quote and requirement-type pairs with no extra pairs. All 26 assessments passed the quotation and
evidence ID integrity check. Eligibility, sponsorship, score and recommendation matched the labels in
all 13 cases. Each case produced the same result on repeat. These measurements describe the local
rules on this small synthetic corpus. [Calibration roadmap](ROADMAP.md#conversion-intelligence-and-experimentation)

## Recruiting analytics and workforce planning

Open the [standalone dashboard](evaluation/reports/workforce_planning.html) in a browser. It is an
offline employer-side case study with synthetic data for four job-family and level combinations in
the United States and Hong Kong. Use the market filter and staffing controls to compare 16 recruiter
hour and interview slot scenarios over the same 13-week hiring plan.

- **Demand forecast.** Compare seasonal naïve forecasting with recent seasonal drift. Five rolling
  13-week replays within the 130-week history use three folds for model selection and two later
  folds for held-out MAE and a residual-based range. The summed range is a planning envelope across
  segments.
- **Forecast audit.** Switch markets and windows to inspect weekly observed openings, forecast
  errors, bias and replay-range coverage. On 26 held-out synthetic weeks, the selected models
  averaged 1.59 openings of absolute error per week against 1.88 for last year's same-week
  baseline. The all-market replay range covered 16 of 26 weeks, with every miss above the range.
  [Rolling forecasting origin reference](https://otexts.com/fpptr/tscv.html)
- **Capacity.** Advance expected volume through screening, interview, offer and start with weekly
  stage lags, available resources and an open-headcount cap. The baseline has no in-flight pipeline.
  Under the canonical seed, 137.6 hires are needed, including backlog. Baseline expected starts are
  56.9. With 50% more interview slots, they reach 65.3. Raising recruiter hours and interview slots
  by 50% reaches 71.1.
- **Staffing allocation.** Set limits for extra recruiter hours and interview slots per week.
  The planner searches baseline, +25% and +50% staffing options independently by segment and
  compares the highest-start plan with the best uniform percentage increase under the same limits.
  With limits of eight additional hours and eight slots, the synthetic plan projects 71.1 starts
  versus 64.0 for uniform staffing. The targeted plan uses 1.75 extra recruiter hours and 2.5 extra
  interview slot equivalents per week. Resource quantities are weekly averages.
- **Staffing stress test.** Compare the fixed plans in 300 paired replays per supply condition.
  Each replay uses signed residual blocks from held-out demand folds, resamples qualified weekly
  counts, and draws stage conversion rates using Beta distributions from mature cohorts. The
  reference case shows a median gain of 6.8 starts for targeted staffing versus uniform staffing.
  Reducing qualified arrivals by 25% lowers the median gain to 4.3 starts under the same 8-hour
  and 8-slot ceiling. P10–P90 describe simulated draws under these assumptions.
- **Hiring target feasibility.** Convert a target share of planned hires into a whole-person
  target. Enumerate staffing plans within the weekly caps and choose the smallest allocation that
  reaches the required hit rate on 150 selection draws. A separate 150-draw holdout checks the
  chosen plan. If the threshold cannot be met, the dashboard shows the best available plan.
  For a target of 62 hires and an 80% attainment threshold, the example plan reaches 82.7% on
  holdout with reference supply. In the 25% supply downside, the highest selection attainment
  under the same caps is 77.3%.
- **Talent supply.** Match fictional candidates against each market, job family, level and complete
  skill bundle. Report the projected timely supply, candidates needed at mature funnel yields, the
  gap and the most common missing skill in the projected pool.
- **Funnel.** Use a 42-day application cohort window for stage counts, transition conversion and
  median time from the previous stage. Recent cohorts are excluded. Closures and unresolved
  outcomes are reported separately. Stage-time medians use applications that reached the stage
  within the window.
- **Time to stage.** Switch between first interview and hire to inspect 42-day cumulative incidence,
  closure before the milestone, and the daily risk set. The analysis incorporates partially
  observed applications via right censoring. Pointwise 90% intervals use 200 application-week
  bootstrap resamples. The example estimates 39.3% first-interview incidence and 14.7% hiring
  incidence among 2,267 synthetic applicants. [Competing-risks method reference](https://www.bmj.com/content/378/bmj-2022-071349.full)

Reproduce the dashboard and its numeric [JSON report](evaluation/reports/workforce_planning.json)
from the repository root. The generator reads no database, API or candidate files.

```sh
PYTHONPATH=backend backend/.venv/bin/python -m evaluation.run_workforce_planning
PYTHONPATH=backend backend/.venv/bin/python -m pytest -q evaluation/test_workforce_planning.py evaluation/test_workforce_forecast.py evaluation/test_workforce_allocation.py evaluation/test_workforce_uncertainty.py evaluation/test_workforce_targets.py evaluation/test_workforce_pipeline.py
```

## Resume strategy experiment

1. In **Tracker**, open a saved posting you are eligible for and intend to apply to. In **Resume A/B experiment**, confirm eligibility and use **Randomly assign resume strategy** before submitting. Each eligible posting gets one independent 50/50 assignment.
2. Download the generic Word file or use Workspace to review and export a tailored resume. Submit one application through the employer and record it in Tracker.
3. In the posting's experiment panel, record the actual variant and select the saved Word version if known. You can report a different variant, an external version, or an unknown variant. Assignment remains fixed.
4. Open **Resume A/B results** to see interview invitations by assigned group. The denominator includes every assignment whose 30-day follow-up ended, including opportunities that were never submitted. The panel shows pending follow-up, actual submission counts and an absolute difference with a 95% interval when both groups have completed windows. The market filter uses the market at assignment.

The experiment runs locally. Deleting an application deletes its experiment records. Estimates are pilot results for the enrolled workload. Small samples, repeated employers and unrecorded interview invitations can limit interpretation.

The [synthetic experiment report](evaluation/reports/resume_experiment.html) validates the same 30-day estimator against a known effect. It also demonstrates offline CUPED on a simulated pre-assignment risk variable. Regenerate it with `PYTHONPATH=backend backend/.venv/bin/python evaluation/run_resume_experiment.py`.

## Job families in Tracker

Tracker shows a standardized job family alongside each saved posting. The local English taxonomy
covers Data Analytics, Business Intelligence, Analytics Engineering, Data Engineering, Data Science,
Product Analytics, Machine Learning and Business Analysis. For example, `BI Analyst` and `Business
Intelligence Analyst` share a family. The original title and requisition stay on their own records.

The classifier checks title aliases first. An ambiguous title such as `Business Analyst` can use
two distinct duties from the posting when they support one family. Open the record to see the title
or the exact description quotes. Unrecognized or conflicting cases stay Unknown. In application
details, use **Job family override** to choose a family, set Unknown, or restore automatic classification.

The **Job family filter** applies to application history and CSV export, alongside the market filter.
Application snapshots record the family and taxonomy version at submission. Older records can show a
current classification when opened. Earlier application snapshots retain their original data.

Run the 36-case synthetic taxonomy replay with
`PYTHONPATH=backend backend/.venv/bin/python evaluation/run_job_family_benchmark.py`.

## Offline job title alias discovery

The [clustering report](evaluation/reports/job_title_clusters.html) compares the current taxonomy,
character TF-IDF, title-only MiniLM, and MiniLM with the posting's duties. Complete-linkage clustering
uses cosine distance. Each method's cut is selected on 23 development titles by pairwise F0.5 and
then evaluated on 42 distinct held-out titles.

The MiniLM title-plus-duties method grouped 52 of 60 same-family pairs with no false groupings in the
clean synthetic test. Adding shared recruiting boilerplate at the same cut produced 20 incorrectly
grouped pairs and 73.7% precision. Cleaning the known boilerplate returned that condition to zero
incorrect groupings. Varied boilerplate produced eight incorrect groupings before cleanup and zero
afterward. Unrecognized wording stays in the text, and the unseen boilerplate control retained all
89 incorrect groupings. The separate 15-case span audit retained all
19 labeled role-content quotes and removed 13 of 14 labeled boilerplate sentences.

The report also shows 13 proposed alias keys with known title anchors and exact synthetic duties.
Broad titles such as `Business Analyst` are withheld from global alias
suggestions. Reviewers must approve any future taxonomy edit.

To replay, use the pinned MiniLM files and environment from **Job retrieval benchmark**. Add the
optional clustering dependencies from the evaluation setup and run

```sh
.venv/job-retrieval/bin/python -m pip install -r evaluation/requirements-calibration.txt
PYTHONPATH=backend .venv/job-retrieval/bin/python -m evaluation.run_job_title_clustering --model-dir .venv/job-retrieval/model
```

## Job levels in Tracker

Job level is a separate local classification with Junior, Mid-level, Senior, Staff, Principal and
Unknown. It uses explicit title wording or a job description that declares the role's level. When
evidence conflicts, the result remains Unknown. A title like `Analyst II` or a years-of-experience
requirement alone leaves level Unknown.

For technical leads, explicit individual-contributor evidence and two corroborating scope statements
can support Staff or Principal. People management is shown as a distinct track when stated in the
posting. Those classifications use the visible job text and do not identify the employer's internal
level bands. Open **Job level evidence** to see the original wording. Use **Job level override** to
correct a result or restore automatic classification.

Tracker history and CSV support combining job level, job family and market filters. New submission
snapshots store the level, management track, evidence and rule version for historical analysis.
Run `PYTHONPATH=backend backend/.venv/bin/python evaluation/run_job_level_benchmark.py` for the
36-case synthetic replay.

## Job retrieval benchmark

The [HTML report](evaluation/reports/job_retrieval.html) and [machine-readable results](evaluation/reports/job_retrieval.json)
compare Tracker rules, rules plus BM25, MiniLM cosine, and rules plus MiniLM. The fictional benchmark
uses 30 archived postings, 3 development queries, and 16 test queries. Labels distinguish the same
requisition, a related role, and an unrelated posting. On the test queries, NDCG@3 was 0.5592 for
Tracker rules and 0.9855 for both hybrid rankers. Both hybrid rankers retrieved all 9 exact jobs
within the first three results. The MiniLM hybrid sent 8 of those 9 to an exact match or manual review,
compared with 6 for BM25. Its additional semantic review rule also flagged two related but distinct
postings. The extra flags reflect the review policy.

This prototype evaluates ranking and duplicate review offline. Tracker continues to use its existing
local rules. The corpus uses English fictional postings and curated scenario labels. Real-world
performance, deployed probability calibration, and independent reviewer agreement are future evaluations.

To reproduce, create a separate Python 3.12 environment and download the pinned model files once.
The benchmark verifies both file hashes and performs inference locally.

```sh
python3.12 -m venv .venv/job-retrieval
.venv/job-retrieval/bin/python -m pip install -r backend/requirements.txt -r evaluation/requirements-retrieval.txt
mkdir -p .venv/job-retrieval/model
model_dir=.venv/job-retrieval/model
model_url=https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/e9a7bebe3474e74e8193da1a05abb5b5291dcb6a
curl -fL "$model_url/tokenizer.json" -o "$model_dir/tokenizer.json"
curl -fL "$model_url/onnx/model.onnx" -o "$model_dir/model.onnx"
PYTHONPATH=backend .venv/job-retrieval/bin/python -m evaluation.run_job_retrieval --model-dir "$model_dir"
PYTHONPATH=backend backend/.venv/bin/python -m pytest -q evaluation/test_job_retrieval.py
```

## Duplicate confidence calibration

The [offline calibration report](evaluation/reports/duplicate_calibration.html) uses a seeded
simulation of title overlap, cosine-like scores and same-requisition labels. It compares a
class-weighted logistic base, sigmoid and isotonic calibration, and a training-prevalence baseline.
Whole query groups are held together across the training, calibration and test splits. The report
shows reliability curves, bin counts, Brier loss, ROC AUC, and paired group-bootstrap intervals.

On the same-distribution test, Brier loss fell from 0.141 to 0.083 with sigmoid calibration. In a
separate shifted cohort with rarer duplicates and more lookalikes, the prevalence baseline had
the lowest Brier loss. These are synthetic results. Tracker has no calibrated duplicate probability.
Real deployment requires representative reviewed pairs and separate validation by query group.

```sh
python3.12 -m venv .venv/job-calibration
.venv/job-calibration/bin/python -m pip install -r evaluation/requirements-calibration.txt
.venv/job-calibration/bin/python -m evaluation.run_duplicate_calibration
```

## Human evaluation for job retrieval

1. In **Tracker → Job retrieval review lab → New review batch**, choose a saved query or paste a
   posting and select three to ten saved references. Pasting a cross-platform copy lets you evaluate
   a known duplicate without creating a second application record. Include hard negatives and
   unrelated roles in each shortlist when available.
2. Have two people label the same pairs in the **Reviewer A** and **Reviewer B** slots. Use
   **Unable to verify** when the posting identity cannot be established. Finalizing locks that
   reviewer's labels. Use **Adjudicator** after both slots finalize to resolve disagreements or
   unknowns. The slots are on the same device and provide workflow blinding without separate accounts.
3. Use **Human evaluation results** for agreement, Cohen's kappa, ranking metrics and duplicate
   review errors. Output is scoped to the selected query market and the chosen shortlists. Only
   fully judged shortlists contribute to ranking metrics. Counts and agreement remain visible for
   unresolved batches. Without representative sampling, these metrics describe the selected workload.

The workbench keeps job text and labels in SQLite and minimizes snapshots to posting fields.
It does not read candidate notes or resume evidence. Deleting a batch removes its labels and
snapshots. Removing a referenced application removes the affected batch so its shortlist stays intact.
See the [synthetic walkthrough report](evaluation/reports/human_retrieval_demo.html) for the report format.
Its labels are scripted examples.

The in-app report compares Tracker rules and rules plus BM25. A separate read-only report command can
add MiniLM using the pinned weights from the previous section. The export contains aggregate metrics
and sample sizes. Use an ignored local folder for reports based on real data.

```sh
PYTHONPATH=backend .venv/job-retrieval/bin/python -m evaluation.run_review_lab \
  --demo --model-dir .venv/job-retrieval/model

PYTHONPATH=backend .venv/job-retrieval/bin/python -m evaluation.run_review_lab \
  --db data/jobfit.sqlite3 --model-dir .venv/job-retrieval/model --output data/local-review-report.html
```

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

The API is designed for a single local user and binds to loopback. SQLite stores confirmed facts, postings, application activity, snapshots, market settings and saved exports. Unsaved edits live in memory. Use **Delete profile**, application deletion, or **Delete workspace data** to manage local data. Workspace deletion also disconnects Gmail and clears imported activity. Existing downloads and external backups require separate deletion.

## Prepare for an interview

1. In **Tracker**, select **View application → Interview preparation → Add round**.
   Enter the stage and format. If you know the time, enter it in the invitation's IANA
   time zone (for example, `America/New_York` or `Asia/Hong_Kong`). A skipped or repeated
   daylight-saving time can be entered as its equivalent UTC time.
2. Enter a preparation budget and choose **Generate practice pack**. The pack uses a current
   saved screening or recalculates it locally. It includes role-based technical exercises,
   a STAR prompt grounded in confirmed experience when available, a business case and, when
   known, format-specific rehearsal. Without a confirmed profile, practice is generic.
3. Search the questions and check off what you practiced. Edit the round to save notes, change
   its status or update logistics. Regeneration keeps progress on unchanged questions.
   A posting, profile, format or resume reference change requires regeneration before export.
4. **Export HTML** saves a standalone report with the study plan, progress snapshot, saved
   posting, relevant confirmed profile excerpts, instructions and notes. Treat it as private.
   Recruiter and interviewer contact details and the meeting URL stay out of the export.

The practice generator works in Demo and OpenAI modes without making a provider call. All
prompts are generated exercises. This version uses confirmed profile facts, tracks a saved
resume reference when available. Full comparison with a submitted Word file is planned. Round status is separate from Tracker application outcomes.
The opt-in Gmail agent continues recording invitation activity. Add structured rounds manually.
Deleting a round or its parent application removes the linked preparation data.

### Research public interview reports and run a mock

Open **Interview research & mock** inside a saved round. **Start mock interview** runs in Demo
Mode with the JD and format. Each turn accepts a local draft and can reveal a checklist. Draft
answers are held only for the current practice session.

For live research, follow [OpenAI mode setup](#openai-mode-and-data) and choose **Search public interview reports**.
JobFit calls the OpenAI Responses web search tool and restricts retrieval to Reddit, Glassdoor
and 1Point3Acres. It gives the provider the company, job title, standardized round type, format
and a short list of detected JD skill labels. Full JD text, resume, profile, free-form round
name, calendar details, contacts and notes stay local. The same API key and request budget apply.
Set `JOBFIT_INTERVIEW_RESEARCH_MODEL` only when you want to override the backend model with one
that supports both Responses web search and Structured Outputs.

Research prioritizes reports from the same employer and role and labels related roles separately.
It stores brief paraphrases and source links returned by web search along with retrieval time and
the reported date when supplied. JobFit does not log into source sites or retrieve restricted
content. If an indexed page has no usable public account, the mock remains JD-based. Themes from
reported experiences can add generated practice questions. The original account remains linked,
and the report date and employer's actual questions may be unknown.

Results are reused per round until the relevant inputs change or you choose **Refresh public
research**. **Delete saved research** removes the saved summary. The existing practice-pack HTML
export remains available from the round. Web research and mock-session drafts are separate from
that export.

### Record and score a mock answer

With the backend in [OpenAI mode](#openai-mode-and-data), start a mock and use
**Microphone setup → Allow microphone** on first use. Close the setup tab and choose
**Record answer**. The clip stops after two minutes or when you choose **Stop recording**.
You can preview or discard the clip before using **Send for transcription**. Transcription uses
`gpt-transcribe` by default and appends the result to the editable answer. Set
`JOBFIT_TRANSCRIPTION_MODEL` in the backend environment to override it with a compatible file
transcription model.

After reviewing the transcript, choose **Score answer**. Written answers use the same scoring
flow. Four equally weighted dimensions review relevance, structure, specificity and reasoning.
Each dimension uses a 0–5 rubric. Their sum is scaled to 100. Feedback can cite only exact
phrases from your answer, and the session summary averages only scored answers whose text is
still current. Scores are formative practice feedback. Delivery, speaking rate, accent and hiring
probability are outside this rubric.

Recording, transcription and scoring are separate user actions. Audio is sent to OpenAI only on
transcription. The scoring request sends the answer text, mock prompt, rubric and applicable JD
quote. Audio, transcripts and scores are held in the active session, with no local database records.
The backend applies the existing OpenAI request budget. Demo Mode supports typed practice and
the answer checklist. If Chrome denies microphone access, reopen the setup tab and check
Chrome's site permissions for this extension.

## Connect the Gmail Email Agent

1. In a Google Cloud project, [enable Gmail API](https://console.cloud.google.com/apis/library/gmail.googleapis.com)
   and [configure Google OAuth consent](https://developers.google.com/workspace/guides/configure-oauth-consent).
   For personal testing, add your Gmail address as a test user and enable the `gmail.readonly` scope.
2. Create a [Desktop app OAuth client](https://developers.google.com/identity/protocols/oauth2/native-app)
   and copy its client ID and client secret into `.env` in the repository root:

   ```dotenv
   JOBFIT_GMAIL_CLIENT_ID=
   JOBFIT_GMAIL_CLIENT_SECRET=
   ```

3. Restart the local backend on `127.0.0.1:8000`, reload the extension in `chrome://extensions`,
   then open **Email Agent → Connect Gmail → Continue on Google**. Approve only the account you want to monitor.
   An OpenAI key is unnecessary for this feature. Gmail works in Demo Mode.
4. Keep the backend running. It checks Gmail about every two minutes, even with Chrome closed.
   You can also choose **Check now**. Mark applications as applied in Tracker so the agent can link
   an invitation to a unique already-applied job. Invitations with uncertain links appear in **Needs review**.

Tracking starts at consent. The agent searches for likely invitations and reads only subjects,
received dates and snippets from matching messages. It sends no email content to OpenAI. It keeps
the Gmail refresh token, a hashed account identifier, an opaque message hash, and invitation subjects,
timestamps and links to local application records in SQLite. Use **Disconnect & delete imported data**
to remove the connector and its activity and revoke the grant. If revocation fails, remove authorization
in [Google Account connections](https://myaccount.google.com/connections).

Google OAuth projects with **External / Testing** status can issue Gmail refresh tokens that expire
after seven days. Use **Reconnect Gmail** to renew access for the same account without deleting
previous imports. Wider distribution requires a separate review of Google's restricted-scope rules.
[Google OAuth token guidance](https://developers.google.com/identity/protocols/oauth2#expiration)

## Automate job intake with n8n

The optional [local n8n workflow](docs/N8N.md) runs the same job analysis used in the side panel.
It supports Demo Mode and sends newly discovered jobs to the Tracker review queue.

## Prepare and record an application

1. Save and analyze a posting, or send it through the n8n workflow. An A/S result with an Apply or
   Strong Apply recommendation, confirmed evidence and no unresolved hard requirement gets a Word draft. In **Tracker → Application prep**,
   open the record and choose **Download prepared resume**. To tailor it further, review the
   evidence in Workspace and export your edited selection. After review changes, the Tracker shows
   **Draft needs update** until a new Word file is exported from the current review. Changes to the
   profile, screening policy or market settings require fresh analysis before an unapproved draft
   can be downloaded or approved.
2. After reviewing the file, check the review box and choose **Approve draft for application**.
   The posting stays unsubmitted while you open the employer’s form. On a recognized form within
   the HTTPS posting path, **Fill confirmed contact fields on this tab** can fill empty email or
   phone fields from your confirmed profile. Review the values, attach the document and submit
   through the employer's site. Other questions and declarations stay manual.
3. On the employer's confirmation page, open JobFit from the Chrome toolbar and select
   **Verify active receipt** in the Tracker record. JobFit matches visible confirmation text to the
   posting and records the verified time, approved resume version and reference if shown. If
   JobFit cannot tie the receipt to that posting, it stays pending. Use **Mark as Applied** only
   after observing success yourself, or **I did not submit** to reset an unused draft.

The receipt reader uses temporary active-tab access, needs no new host permissions, and keeps the
raw confirmation text out of storage. Cross-site application forms and generic receipts may need
manual handling.

## Scope and limitations

- PDF extraction requires selectable text. Legacy Word `.doc`, scanned PDFs and OCR are outside the MVP. Review multi-column layouts and split lines after import.
- Coverage scores and priorities are heuristics. Verify incomplete hard requirements, unknown visa status and market eligibility before applying.
- Quick Fit uses rules for common wording. Unfamiliar licenses, language names, ambiguous compound requirements and unparsed dates can need manual review. Eligibility describes the clauses JobFit identified and your confirmed declarations. Recruiter and employer decisions remain separate evidence.
- The legacy skill coverage and A/B/C/S priority remain available in deep analysis and the Tracker. Quick Fit uses a distinct 1–5 rubric and cannot be compared numerically with legacy coverage, conversion statistics, or an interview probability.
- Duplicate detection uses normalized company and requisition ID, canonical URL, role and location, and description hash. Weak matches need user review and confirmation before merging.
- Market inference uses the posting's location and configured aliases. Edit ambiguous assignments. Salary comparisons require the same currency and period. Dashboard conversions are descriptive across available history and may include pending cohorts.
- The extension reads visible job posting text. It does not crawl job boards or submit applications automatically.
- Gmail detection is conservative and currently handles recognizable English or Chinese interview invitations for one connected account. It may miss scheduling details or invitations that do not appear in the subject or snippet. Other recruitment email types and calendar integration are on the roadmap.

See [Architecture and data design](docs/ARCHITECTURE.md), [API reference](docs/API.md), [Roadmap](ROADMAP.md), and [Changelog](CHANGELOG.md).
