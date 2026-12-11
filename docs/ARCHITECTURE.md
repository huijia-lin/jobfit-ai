# Architecture and data design

## Runtime boundaries

- The React and TypeScript side panel contains the profile editor, job workspace, duplicate alert,
  dashboard and market settings. Its Manifest V3 worker observes supported ATS job pages only
  after an explicit host grant. Automatic checks send visible posting fields to the loopback API
  for deterministic detection. They make no OpenAI requests and create no application records.
- FastAPI uses Pydantic contracts. The backend provider interface supports deterministic Demo Mode
  and OpenAI Structured Outputs. The resume classifier can assign sections to source line indices.
  The OpenAI pipeline extracts sourced requirements, then links them to indexed confirmed profile
  evidence. It excludes contact entries and checks the returned source excerpts verbatim. Demo Mode
  uses lexical matching. The user can review each requirement, select confirmed evidence, confirm a new fact, or
  skip the requirement. DOCX generation copies confirmed text and applies these export selections.
  Skipping a finding leaves confirmed resume entries intact. The preview controls explicit per-file
  omissions. Tracked jobs retain review decisions and restore the original validated analysis locally.
- Quick Fit calls the same local requirement and evidence validators before the candidate chooses
  deep analysis. Both passes project validated findings through one screening rubric. The provider
  suggests evidence links. The backend resolves quotations and evidence indices, rates the
  applicable dimensions, and applies independent hard eligibility gates. Market declarations and
  configurable scoring policy are resolved locally.
- The SQLite store uses immediate transactions for check-and-save, timestamps, snapshot creation,
  merge and deletion. Foreign keys own linked records. Loopback networking and origin and host
  validation establish the local boundary. Newly created databases have owner-only permissions.

## Persistent records

| Table | Role |
| --- | --- |
| `profile` | Confirmed profile facts, evidence IDs and profile revision. |
| `interview_research` | One current research summary per interview round with a content signature, source URLs and model. Deleting the round cascades. |
| `interview_rounds` | Manual rounds with independent UUIDs, local logistics, and an optional practice pack bound to current preparation inputs. Foreign key to the parent application. |
| `applications` | Current editable application record keyed by UUID, including posting, market, salary, status and dates. |
| `markets` | Configured market identities and preferences keyed by stable slug. Starter markets are US and Hong Kong. |
| `h1b_datasets` | Local USCIS CSV import metadata keyed by federal fiscal year, with an explicit full-year flag. |
| `h1b_employers` | Annual USCIS decision counts indexed by normalized petitioner name and tax suffix when available. Owned by the imported fiscal year. |
| `health_counters` | Atomic counts by rule and fixed UTC interval. Only duplicate intake counters include a Tracker UUID. |
| `health_alerts` | One alert per rule and episode. Contains severity, timestamps, count, review state, and optional linked records or missing fiscal years. |
| `health_feedback` | Append-only user decisions attached to each alert. |
| `resumes` | Generated Word versions keyed by UUID and associated with an application. The current record holds the latest reference. |
| `resume_reviews` | Versioned review for a tracked job, with emphasis decisions and explicit Word omissions by evidence ID. |
| `analysis_cache` | Versioned result cache. Reviews pin a validated analysis so it can reopen locally beyond the seven-day cache window. |
| `requirements_cache` | Reuses JD requirement extraction for the same description and provider versions after candidate or market changes. |
| `application_scoring` | Attached scoring context with version identifiers and required and optional skill coverage. |
| `application_events` | Timestamped local events with provenance, indexed by application UUID and time. |
| `application_snapshots` | Application-time feature payloads, including the original application ID. |
| `resume_experiment_assignments` | One opt-in, pre-submission assignment per posting, with unique hashes of strong identifiers, frozen market and category, baseline match score and a generic Word reference. |
| `resume_experiment_submissions` | Append-only user attestations of the variant actually submitted and the stored Word version when known. |
| `retrieval_review_batches`, `retrieval_review_pairs` | Frozen query and reference posting fields for a manually selected shortlist. Deleting a reference removes the entire affected batch. |
| `retrieval_review_labels`, `retrieval_review_seals` | Labels scoped to two local reviewer slots and an adjudicator. Each slot's seal locks edits. Agreement uses original finalized labels. |
| `screening_policy` | Singleton with the current weight vector and decision thresholds. |
| `screening_snapshots` | Append-only evaluations for saved applications. Contains posting, SHA-256 of the exact JD, profile revision, rubric/provider/prompt versions, policy, market preferences, requirement evidence IDs, dimension ratings and eligibility result. |
| `screening_decisions` | Append-only choices attached to the assessment the user saw. An identical immediate retry returns the existing decision. |
| `duplicate_checks` | Daily distinct observations by hashed posting identity, retaining latest result and market at check time. |
| `gmail_connection` | Optional local OAuth refresh token, hashed Gmail account identity and synchronization checkpoint. |
| `gmail_invitations` | Deduplicated interview inbox with subject, receipt time and a linked application when confirmed. |

The first explicit submission action writes the application timestamp, snapshot and event together.
Profile, posting, market or scoring edits preserve historical snapshots. A merge reassigns ownership
of snapshots while preserving captured payloads and the original ID. Legacy saved rows can migrate at
startup. Application dates that were never recorded remain unknown.

Tracked checks record view and duplicate events. Generated resumes and analyses record events even
before a posting is saved. Outcomes come from user-entered milestones or status transitions, with
distinct provenance. Application deletion removes linked history and generated documents. Workspace
deletion also removes unlinked activity and observation counts.

### Job family normalization

Taxonomy `job-family-v1` classifies saved records locally. Alias lookup normalizes case, width and
punctuation and accepts common rank modifiers on a known base title. A closed list of ambiguous titles
may fall back to two distinct, quoted duties in one family. Unrecognized or conflicting evidence
returns Unknown. Rank modifiers support alias lookup. The taxonomy does not infer a job level.

The current result is derived when a record is read. Only an optional override lives in the mutable
application payload. The first submission snapshot preserves the derived family, source, evidence and
taxonomy version. Older snapshots remain readable with a null family. Duplicate identity, screening,
and resume preparation use their original fields. Family filters use the current result, while
longitudinal analysis can choose the frozen snapshot.

Offline alias discovery compares the current taxonomy with complete-linkage clustering over
title TF-IDF, title embeddings, and title-plus-duty embeddings. Development examples select
cosine cuts by pairwise F0.5. Test examples and a boilerplate perturbation use those fixed cuts.
An unlisted title key enters the review queue only when its cluster contains known title anchors
for one family. Ambiguous, split, unanchored, and conflicting cases are withheld. The evaluator
writes synthetic reports and Tracker retains its versioned taxonomy.

The offline cleanup ablation removes recognized, standalone promotional or application sentences
while protecting job requirements, authorization, pay, clearance and tool signals. Every deletion
records its original quote, offsets and reason. Clean, shared, varied and unseen boilerplate cases
use the same embedding model, held-out roles and development-selected distance cut. A separate
synthetic span audit measures false removal, missed noise and exact quote retention. This stage is
applied to the offline comparison. Original postings and production screening retain source text.

### Job level classification

Policy `job-level-v1` uses independent signals from title wording, declared level and technical
scope. It keeps the original title and employer seniority field. Conflicting or ranged signals leave
level unresolved with the original statements attached. Scope-based Staff or Principal requires
explicit individual-contributor evidence and distinct statements about technical direction and standards.
Clear people-management duties produce a track outcome with its own evidence.

Current level is derived when a saved job is read. The optional manual override is persisted,
and the first-submission snapshot stores the current result with its policy version. Older snapshots
keep a null level. Matching, sponsorship, duplicate detection and resume preparation consume their
existing inputs.

### Resume strategy experiment

Enrollment checks for an existing assignment, a prior application and stable posting identifiers.
The independent 50/50 draw and generic Word version are written in one transaction. The existing
tailored Word workflow stays available in both arms. The first submission snapshot captures the
assigned arm. Receipt verification and document generation cannot infer what file was attached.
Users report their actual variant after applying, and corrections append attestations. Duplicate
merges must be completed before enrollment. Application deletion cascades to experiment data.
Profile deletion removes stored Word documents and clears document references on experiment records.
The manual submission path retains an enrolled posting's prepared version for later attestation.

The primary outcome is the first recorded interview invitation during the 30 days after assignment
and on or after recorded submission. Mature assignments remain in their assigned arm after
non-submission or crossover. The report uses the frozen assignment market and combines Wilson
score bounds using Newcombe's interval for the difference in proportions. These intervals assume
independent opportunities. The synthetic replay demonstrates the estimator and an offline CUPED
adjustment with a baseline feature generated before assignment.

### Offline job retrieval

The benchmark calls the existing Tracker matcher pairwise, then uses its rule precedence with
fixture IDs to break ties. The lexical and dense hybrids preserve definite matches at the top. BM25
and MiniLM score the same title-and-description text. MiniLM runs with pinned CPU ONNX weights,
means over non-padding tokens, and compares unit-normalized vectors. The optional prototype review
threshold is selected on development queries. Conflicting known IDs remain related suggestions, and
a semantic-only review requires the same normalized employer. Scores do not mutate Tracker.

Precision@K counts missing ranks as misses. Recall@K and NDCG@K omit queries without labeled
relevant jobs. Graded relevance and actual duplicate-review routing have separate metrics. The
synthetic corpus validates behavior on designed scenarios. It has no market-level or real-world estimate.

### Local reviewer workflow

Review batches use selected saved references and either a saved or pasted query. The read endpoints
expose one role's labels until the adjudication view is unlocked by both seals. The workspace is
single-user and the roles are review slots. Reports require determinate labels for every candidate
in a shortlist before scoring it. Agreement includes finalized unknown labels and predates adjudication.
The query's market is captured when the batch is created. Creating the same batch again returns
the stored version. Deleting a source application or a batch removes dependent ratings and snapshots.
Workspace deletion also removes batches whose queries were pasted.

Tracker reports rules and BM25 without model dependencies. The read-only offline exporter can
add MiniLM at the review threshold fixed in the synthetic benchmark. Aggregate exports omit posting
text and record identifiers. The in-app error list stays within the local API and opens the original
review pair. The scorer measures ranking over the chosen shortlist.

### Offline duplicate confidence calibration

The calibration study uses simulated pair signals with a binary same-requisition target. A
class-weighted base model fits one set of query groups. Sigmoid and isotonic mappings fit separate
groups. The held-out and shifted cohorts are reserved for assessment. Paired bootstrap intervals
resample query groups to preserve their shared observations. Reliability curves retain bin counts
and Brier loss is reported alongside ROC AUC and a prevalence-only comparator. This evaluation
adds no model dependencies or probability fields to Tracker.

### Screening migration and temporal integrity

Startup adds the review table with foreign keys to the job and analysis. Review writes check the
profile revision, analysis key, review version and confirmed evidence IDs. Replacing the posting or
profile discards the affected review. Adding a confirmed fact retains existing evidence IDs and review
choices. Deleting tracked data removes its review links. Unlinked analyses use the regular cache lifetime.

Prepared files carry their analysis key, profile revision and review version. A review edit makes an
unapproved file stale. Export rechecks the review and selections in the same transaction that stores the
new file. The approval endpoint checks freshness again. An approved file remains pinned while waiting
for a receipt. Reanalysis preserves explicit omissions for the same posting and carries choices forward
only when the exact requirement label and quote still match.

Startup adds the three screening tables and their indexes with `CREATE IF NOT EXISTS`. Existing
profile, application and resume records remain readable. Legacy application snapshots and draft
packets default to having no screening reference. Historical evaluations are created on the first
new screening of a saved application. A local preview can run before saving the posting.
Quick Fit and deep analysis can update derived metadata on the same Tracker entry when its saved
content normalizes to the same posting. The update and new screening snapshot share a transaction.
Previous screening and application-time snapshots retain the original data.

Non-identical scoring runs append snapshots. Exact retries of the latest run reuse its snapshot.
Recorded skips and overrides append decisions to the applicable evaluation. Applying pins a
screening visible at that time and the latest prior decision for the same posting and profile.
Assisted submission prefers the version attached to the approved document. Changes to profile,
policy or market preferences make an unapproved draft stale in Tracker, download and approval.
Those paths share the same freshness checks. Later
recruiter responses, interview progression, rejections and offers append UTC outcome events
independently. Analytics should use observation windows anchored to the application timestamp.

Screening history stores fact IDs and ratings. Candidate text is resolved from the confirmed profile
when viewed. Profile deletion removes the screening snapshots and choices and clears their links
from application-time snapshots. Workspace deletion also resets weights. Application deletion
cascades to its screening records. Merges preserve every screening's original application UUID in
the JSON payload while reassigning storage ownership.

### USCIS employer history

Startup creates the two USCIS import tables. Reimport replaces one validated fiscal year atomically.
Lookups resolve the posting's market and query the current three-year window in one local read transaction.
Name variants differing only by legal suffix are surfaced for review. Multiple identities stay separate.
A negative lookup requires all three complete-year exports. Coverage and labels are derived from the
currently imported releases. No job or candidate data is saved by the lookup or transmitted externally.
The current posting's sponsorship label, eligibility, scoring and application-time snapshots remain
independent of USCIS data. Deleting a fiscal year or the workspace removes the related USCIS counts.

### Data Health

Startup adds the three Data Health tables and an index over verified receipt event timestamps.
Receipt checks use the original posting saved at submission time and scope references to an issuer
and tenant. A conflict commits the alert and leaves the later application pending. UUID-linked
alerts and their feedback cascade when a tracked record is deleted. Workspace deletion clears all
monitoring state. Health records contain only local rule metadata and no request bodies.

The OpenAI limiter reserves a slot in an immediate SQLite transaction before a provider call.
Its day resets at UTC midnight. Local matching, cached results and Demo Mode bypass the meter.
The invalid-credential cap is scoped to invalid n8n responses, leaving authenticated work available.
Fixed windows group events without relying on sparse historical baselines or treating volume changes
as proof of abuse. Report refresh has local persistence effects for retention and coverage state.

## Decisions and trade-offs

1. **Local-first SQLite.** One database supports a simple portfolio demo. Its API trusts the local
   machine and has no account system. A public hosting design requires authentication and isolation.
2. **Deterministic duplicate checks.** Company and requisition, or canonical URL, can confirm identity.
   Location and title, description hash, or conflicting IDs produce possible duplicates. Merge takes
   explicit confirmation. A future opt-in similarity provider can propose weak candidates.
3. **Evidence-backed analysis.** OpenAI can link different wording to the same competency. Known
   tools need explicit evidence, mandatory conditions still need human review, and skills are
   coverage heuristics. Word export preserves confirmed facts, values, and order. Salaries retain
   decimal values and units. Unknown currencies and materially different periods are never converted silently.
4. **Mutable records with immutable snapshots.** JSON payloads allow local schema evolution. A future
   analytics store can project snapshots and events into typed fact tables without rewriting history.
5. **Market-aware local checks.** A market is identified by country or region and configurable aliases.
   Ambiguous postings remain unassigned. Users can override detection in the workspace or records.
   Local matching uses sponsorship, authorization, language and comparable salary preferences.
6. **Email is an opt-in source with reversible effects.** A local agent polls Gmail after PKCE consent,
   requests a narrow candidate set, and uses subjects and snippets in memory for matching. Unambiguous
   interviews for applied jobs create a sourced event. Other candidates go through user review.
   The Tracker computes Gmail interview projections from linked invitations, so deleting the import
   removes its effect without changing manually recorded statuses. Application merges and deletes
   update these references transactionally. Broader email classification, research, report generation,
   experiments and predictive models are tracked in the
   [roadmap](../ROADMAP.md).
7. **Optional local n8n intake.** n8n authenticates the webhook and passes only the posted job fields
   to FastAPI. The API runs duplicate checks before analysis and again in the write transaction,
   then persists evidence-backed scoring and the review marker together. The Tracker uses the same
   analysis cache to reopen evidence. Review never changes the application's submission status.
8. **Assisted application.** A/S analysis can attach a locally generated Word draft without changing
   the application stage. Explicit review pins the exact document. A user-triggered visible receipt
   check verifies the origin, success wording and posting identity, then writes the timestamp, event
   and snapshot in one transaction. The browser never triggers submission. Receipt text stays out of
   the database, and uncertain or cross-site cases remain pending for manual confirmation.

## Interview preparation data flow

Tracker round IDs remain stable through application merges, which reparent records in the existing
write transaction. SQLite cascades deletion when an application or workspace is removed. Round
metadata stores the entered wall time and zone and validates conversion to UTC. Round edits do
not create Tracker activity events or alter application stage. Gmail invitation ingestion remains
independent until structured linking has a confirmation and provenance flow.

Generation first reuses a currently valid stored screening, then falls back to the same local
Quick Fit rules without writing another assessment. Its versioned context includes the posting,
profile revision, saved resume reference and interview format. The Word version is tracked as a
reference without reparsing it. Generated STAR stories are prompts to choose verifiable facts.
SQLite stores exact role quotes and evidence identifiers. The returned pack resolves only current,
non-contact facts. Stable question IDs retain completions for identical prompts during regeneration.
Export escapes all content, uses a script-free CSP, and excludes meeting and contact fields.
The local pack is a starting point for adding research sources and provenance without mixing
reported interview questions with generated exercises.

Interview research runs on an explicit request through a limited OpenAI Responses web search.
Its serialized input contains only role metadata, a standard round category and matched skill
labels from the JD. The provider uses `store=False`, a domain filter and the existing backend
request budget. The backend accepts HTTPS source links from the intended hosts only when observed
in the tool response. It normalizes tracking variants and retains candidate reports as attributed
paraphrases. Source availability and the agent's interpretation can vary.

SQLite keeps one research result per round, keyed to the posting description and search context.
An in-process lock prevents duplicate concurrent research calls in the local single-user server.
The external request runs outside the SQLite write transaction. Revalidation before saving keeps a
running search from attaching to an edited or deleted round. The mock builder combines JD-based
practice with at most three distinct reported themes. It displays an answer checklist and stores
typed answers in React session state only.

The mock voice feature requests microphone access only on a user gesture. A normal extension
tab handles the first Chrome permission prompt. The side panel records Opus/WebM for up to two
minutes and holds the clip in memory until it is discarded or explicitly sent for transcription.
Stopping, changing questions or closing the mock releases microphone tracks. No Manifest V3
permission changes are required. The server streams a size-bounded WebM body into memory and
meters one provider call per transcription or score.

Scoring resolves the current question by content ID and uses Structured Outputs. The backend
adds the four 0–5 dimension scores and scales the total to 100. It removes any proposed quote
that is absent from the submitted answer. The request carries the practice prompt and any relevant
JD quote, without querying saved profile facts or interview notes. UI feedback is keyed to the
answer text so editing the transcript invalidates the displayed score. There is no durable audio,
transcript, answer or feedback store.

## Product website

The static `website/` directory is independent of the Chrome extension and loopback API.
It uses synthetic product examples and has no runtime dependencies. The subscription preview
uses `localStorage` for a plan identifier and billing interval. It sends no account or payment
information and grants no entitlements. A production checkout would require a separate hosted
account and payment service.

GitHub Pages uses the workflow in `.github/workflows/deploy-website.yml`. On a relevant push
to `main` or a manual run on `main`, it packages the tracked website directory as the root
of the Pages artifact. The deployment needs no application API, billing credentials or database.

## Offline workforce planning

The case study uses JobFit job-family and level identifiers for synthetic planning segments. The
Python generator builds reproducible histories, milestone cohorts, skill bundles and headcount
scenarios. Its data never enters the single-user Tracker. The JSON report carries model metadata,
weekly demand estimates, yield inputs and precomputed scenario outputs. The standalone HTML
applies market filters and selects the calculated scenario without any runtime network calls.

At each backtest origin, forecasts use only weeks already observed. Model selection uses the first
three origins, and two later origins estimate absolute errors and an empirical forecast radius.
For aggregated views, ranges sum segment bounds as a scenario envelope. Each segment's allocated
hours and slots are independent. The expected-flow simulation advances one week per stage, starts
from an empty pipeline, caps starts by open roles and lets excess projected starts expire that week.
The reported bottleneck identifies the tightest individual resource in steady state. Changes
to opening timing can also affect realized throughput in the simulated horizon.

The forecast audit scores the same two held-out 13-week windows against a seasonal naïve baseline.
Model selection stays fixed after the first three windows. Each held-out forecast uses only the
history available at its origin. Within each scope, actuals and both forecasts sum by calendar week
before error calculation, so segment misses can offset. The replay range clips its lower bound at
zero and uses the empirical 80th percentile of the 39 earlier absolute scope errors. Those weeks
also supported model selection. Coverage counts inclusive bounds on the later windows, and bias
means forecast minus actual. The audit range differs from the upcoming planning envelope, whose
segment radii use the later residuals. The small synthetic sample supports a method check.
[Rolling forecasting origin reference](https://otexts.com/fpptr/tscv.html)

The staffing allocator takes the already projected segment scenarios and enumerates their
nonnegative combinations. A plan must satisfy both weekly resource limits. Ranking first maximizes
expected starts, then minimizes additional hours, then minimizes additional slots. Decimal arithmetic
keeps boundary comparisons exact relative to the recorded inputs. The uniform comparator is drawn
from plans that apply identical percentage changes to each segment. Both share the same ceilings.
The allocations compare a discrete grid on synthetic estimates, and the model permits using only
part of each budget. The report precomputes results for each scope and supports interactive
comparison without a service or external data.

The stress test freezes the deterministic staffing choices before sampling. For each of 300 draws,
it applies common time-aligned three-week blocks of centered signed demand residuals, bootstraps
each synthetic qualified supply profile, and samples downstream rates with a Beta(successes + 0.5,
failures + 0.5) posterior. Transitions with no mature denominator use zero modeled throughput.
The 25% supply contraction reuses the same demand and yield draws and rounds the reduced weekly
supply counts. The simulator runs each fixed plan on the same inputs. It takes percentiles of
paired differences directly, and keeps ties separate from wins and losses. The residual blocks
come from two held-out folds, so range and win frequency are conditional on a limited synthetic
model and do not estimate real-world coverage.

Target feasibility rounds the chosen share of total modeled openings up to an integer hiring goal.
It generates all staffing plans within the largest weekly caps. To keep the dashboard offline, the
generator retains the nondominated frontier for each target, segment scope and supply condition.
Dominance compares recruiter hours, interview slots and the ordered pair of selection hits and
median starts. This preserves the least-hours then least-slots plan that meets a requested threshold
and the best-effort plan if none meets it. Staffing costs are not inferred.

The first 150 simulator draws produce the frontier and rank eligible staffing plans. The last 150
draws independently evaluate attainment under the same synthetic model. The browser checks the
requested budget and threshold against selection results, then displays held-out performance.
Holdout rates have no role in choosing the plan. Both partitions share synthetic model inputs.
Their separation measures simulation selection optimism and does not validate the model against
observed employers.

The time-to-stage view reuses the synthetic application journeys used by the mature funnel.
For each endpoint, the first milestone or earlier terminal closure ends follow-up. Applications
without either event before the reporting cutoff or day 42 are right-censored. The Aalen–Johansen
recurrence adds each day's event-specific contribution while both events deplete the shared
event-free mass. Same-day events use the pre-removal risk set. The report suppresses a later
point after observable follow-up ends unless all remaining event-free mass has been resolved.

The generator resamples whole application weeks 200 times and reports pointwise 90% percentile
intervals from supported estimates. This shows sampling variation in the synthetic data under
its censoring assumptions. The view also shows the mature-only rate as a separate descriptive
reference. See the [competing-risks method reference](https://www.bmj.com/content/378/bmj-2022-071349.full).
