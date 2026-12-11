# Changelog

## Unreleased

- Added a held-out demand forecast audit with a last-year baseline, signed bias and empirical
  range coverage by market, segment and evaluation window.
  Verification passed 161 Python tests, 3 extension browser tests and the production build.
  The audit passed market, window, chart and mobile checks. Both report artifacts reproduced exactly.

- Added recruiting time-to-stage curves for first interviews and hires with competing closure,
  administrative right censoring and application-week bootstrap intervals.
  Verification passed 157 Python tests, 3 extension browser tests and the production build.
  The dashboard passed stage, market and mobile checks. Both report artifacts reproduced byte for byte.

- Added hiring target feasibility with a budget-constrained staffing frontier and separate
  simulation draws for plan selection and validation.
  Verification passed 152 Python tests, 3 extension browser tests and the production build.
  The target view passed budget, scenario, holdout and mobile checks. Both report artifacts reproduced exactly.

- Added paired workforce stress replays for staffing plans with demand, stage-conversion and
  qualified-supply uncertainty, including a supply contraction and percentile comparisons.
  Verification passed 149 Python tests, 3 extension browser tests and the production build.
  The stress view passed scenario, budget, regional and mobile checks. Both artifacts reproduced exactly.

- Added budget-constrained staffing allocation to the synthetic workforce planning dashboard,
  with targeted and uniform comparisons under matching recruiter-hour and interview-slot limits.
  Verification passed 146 Python tests, 3 extension browser tests and the production build.
  The staffing view passed budget, market and mobile checks, and both report artifacts reproduced exactly.

- Added an offline recruiting analytics and workforce planning dashboard with 13-week demand,
  capacity scenarios, skill-bundle supply gaps and mature recruiting funnel metrics.
  Verification passed 143 Python tests, 3 extension browser tests and the production build.
  The dashboard passed scenario, market and mobile layout checks, and both artifacts reproduced byte for byte.

- Added GitHub Pages deployment for the tracked product website directory.

- Added a standalone product website with an interactive screening and mock interview demo,
  proposed subscription tiers, and a browser-local plan selection preview.

- Added opt-in microphone recording, local clip preview, editable transcription and answer
  scoring in mock interviews. Audio, answers and feedback stay out of Tracker storage.

- Added opt-in per-round research of public Reddit, Glassdoor and 1Point3Acres interview accounts
  via OpenAI web search, with attributed summaries and reuse of compatible results.
- Added a turn-by-turn mock that combines JD-grounded practice and reported themes, with private
  answer drafts and checklists.

- Added private, editable interview rounds to each Tracker application, with time zones and
  logistics. Round status stays separate from application milestones.
- Added local evidence-grounded practice packs, searchable questions, STAR and case exercises,
  a timed study plan, progress tracking and a self-contained HTML export.

- Added an offline boilerplate cleanup ablation with fixed clustering thresholds, exact removal
  spans, protected qualification text and an unseen-noise control.
- Added an offline title-clustering benchmark with lexical and MiniLM comparisons, a boilerplate
  stress test, and reviewable alias suggestions tied to known taxonomy anchors.
- Added a reproducible duplicate-confidence calibration study with grouped data splits, sigmoid
  and isotonic mappings, reliability curves and Brier loss on original and shifted workloads.
- Added an independent, versioned job level classification with exact evidence, an optional
  user correction, and a people-management track when supported. Tracker and CSV can combine
  level and job-family filters. New submission snapshots retain the level at submission.
- Added a 36-case synthetic level replay covering explicit ranks, technical scope, ambiguity and management.
- Added versioned job title normalization for eight analytics and business job families. Tracker
  shows the original wording or description evidence and supports corrections, filtering and CSV.
- First-submission snapshots preserve the family at application time. Assessment and Tracker identity
  continue to use their own inputs. Added a 36-case synthetic benchmark for aliases and ambiguity.
- Added a local Tracker review lab with sealed independent ratings, adjudication and shortlist-level
  retrieval reports. Added a read-only aggregate report command and a scripted demo.
- Added an offline job retrieval benchmark comparing Tracker rules, BM25 and MiniLM. Reports include
  graded relevance at K=1, 3 and 5, requisition-conflict checks, and per-query examples.
- Added an opt-in resume strategy experiment with stable random assignment, generic DOCX download,
  separately confirmed submitted versions, market filtering and a 30-day intention-to-treat report.
- Added a seeded synthetic experiment case study with effect intervals and a CUPED replay.
- Refreshed market detection and screening on older Tracker entries while preserving their history.
- Used the same draft freshness rules in Tracker, Word download and approval after profile, review,
  screening policy or market changes. Approved Word files remain pinned while awaiting confirmation.
- Resolved definite duplicates to their saved record and resume review on capture. Added visible market
  labels and detection of explicit country codes in remote postings.

- Added a Word preview and explicit removal controls. Skipping requirements preserves confirmed
  resume facts, and tracked reviews resume with the original analysis and saved choices.
- Added active security clearance checks, a single primary Quick Fit action, capture confirmation
  for unstructured pages, and resume onboarding that returns to the captured posting.

- Added Data Health alerts, reviewed alert history and feedback, scoped receipt-conflict checks,
  USCIS coverage checks, n8n duplicate and authentication alerts, and a configurable OpenAI call limit.

- Added U.S. employer H-1B history from local USCIS CSV imports, with a rolling three-year window,
  per-year petition counts, coverage indicators and ambiguous employer matching.

- Added local Quick Fit and a shared decision rubric with weighted dimensions, evidence coverage,
  explicit unknowns, market eligibility gates and focused verification questions.
- Added configurable screening policy, accepted JD quotations and confirmed evidence references,
  and integrated the recommendation into assisted Word draft preparation.
- Added versioned screening snapshots, separate Skip and Override decisions, and application-time
  links that preserve what was known before recruiter responses and interview outcomes.
- Added a reproducible 13-case synthetic screening benchmark and screenshots of the MV3 side panel.

- Added requirement-by-requirement review with confirmed resume evidence, new profile entries,
  skip decisions, and tailored Word export.
- Classified common preferred-skill phrases separately from hard requirements and excluded
  application instructions from match findings.
- Exposed the configured backend model in OpenAI Mode and clarified that Demo Mode runs locally.
- Added OpenAI evidence matching with verbatim citation checks and explicit proof for known tools.
- Filtered non-requirement sections and kept uncertain eligibility conditions available for manual review.
- Added an opt-in read-only Gmail agent that records clear interview invitations in Tracker, queues
  ambiguous matches, and supports reconnection and removal of Gmail-derived history.
- Added an importable local n8n workflow for authenticated job intake, duplicate checks before
  analysis, and evidence review in Tracker.
- Added reviewed A/S application drafts, optional email and phone prefill, and receipt-based Tracker
  updates that preserve the approved resume version and submission provenance.

Verification passed 89 Pytest cases, 3 Playwright cases, the production extension build, and an
isolated n8n webhook smoke test. The local benchmark reproduced the expected decision and score
in all 13 synthetic cases. The resume experiment report reproduced exactly across builds. All tests
use synthetic data.

Retrieval verification passed 6 offline tests in addition to the 89 backend tests, 3 Playwright
tests and production build. The pinned model reproduced both evaluation reports byte for byte.
Review-lab verification passed 92 backend and 6 offline tests, the production extension build and
3 Playwright cases, including blinded review and adjudication.
Job-family verification passed 95 backend and 6 offline tests, 3 Playwright cases, the production
build, the 36-case taxonomy replay, and the previous-version SQLite upgrade check.
Job-level verification passed 98 backend and 6 offline tests, 3 Playwright cases, the production
build, the 36-case level replay, and the previous-version SQLite upgrade check.
Calibration verification passed 108 Python tests and 3 Playwright cases. Both generated reports
reproduced byte for byte in the pinned local environment.
Alias-clustering verification passed 114 Python tests and 3 Playwright cases. Both generated
clustering reports reproduced byte for byte in the pinned local environment.
Cleanup verification passed 119 Python tests and 3 Playwright cases, with identical regenerated
reports and an exact-span retention audit.
Interview preparation verification passed 130 Python tests, 3 Playwright cases and the production
extension build. The browser workflow saves a round, generates a pack, preserves progress after
regeneration and downloads a private HTML report.
Research and mock verification passed 133 Python tests, 3 Playwright cases and the production
extension build. Search integration used synthetic Responses payloads and made no live API calls.
Voice feedback verification passed 137 Python tests, 3 Playwright cases and the production build.
The browser test encoded a synthetic audio stream and checked that closing the mock released its
tracks. Model calls and the browser permission prompt were exercised with fixtures.
Website verification covered desktop and mobile layouts, keyboard-accessible demo tabs, plan
selection, Escape dismissal, local persistence and direct-file use. The regression run passed
137 Python tests, 3 Playwright cases and the production extension build.

## 0.1.0

- Added the Chrome MV3 side panel, FastAPI backend, Demo Mode, editable candidate profile, PDF and
  DOCX import, evidence-backed fit analysis, sponsorship screening and factual DOCX export.
- Added the Smart Job Tracker with explicit application timestamps, local duplicate alerts,
  confirmed merges, resume downloads, dashboard filtering and CSV export.
- Added activity events and application-time feature snapshots for future cohort analysis.
- Added configurable hiring markets, pay and sponsorship preferences, local eligibility checks,
  and market-scoped analytics.
- Added a synthetic evaluation corpus and automated backend and isolated Chromium checks.

Verification passed 20 Pytest cases, 3 Playwright cases including the isolated MV3 workflow,
and the production TypeScript and Vite build. See the [README](README.md) for limitations and
reproducible test commands.
