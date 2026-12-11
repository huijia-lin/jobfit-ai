# JobFit AI roadmap

## P0 · Local MVP

Ship the Chrome side panel with resume import, confirmed candidate facts, visible-tab JD capture,
sponsorship screening, evidence-backed analysis, factual Word export, and the Smart Job Tracker.
Use local Demo Mode for portfolio walkthroughs and synthetic fixtures for testing.

Capture timestamped job views, analysis, duplicate detection, resume generation, application submission,
recruiter response, interview invitation and completion, rejection, and offer. Preserve an immutable
application-time snapshot with the market, market preferences, job category, seniority, industry,
location, compensation, sponsorship, JD, profile revision, scoring components, algorithm and prompt
versions, resume version, application channel and any future experiment assignment.

Support configurable market identities and market-specific preferences, dashboard cohorts, currency
separation, and unknown eligibility. Keep job market independent of candidate residence.

Local Quick Fit is available with evidence-backed 1–5 ratings, configurable weights and thresholds,
market eligibility gates, prioritized verification questions and separate user decision history.
Expand natural-language eligibility coverage and build a larger independently labeled benchmark
for compound qualifications, industry transfer and market-specific phrasing.

U.S. Quick Fit can check three completed fiscal years of locally imported USCIS employer data.
Future updates may support a documented public USCIS data feed and confirmed legal-name aliases.

## P1 · Manual interviews

- Shipped multiple manual rounds per application with stable round UUIDs and source provenance.
  The round editor records stage, format, status, local time and IANA time zone, duration,
  recruiter, interviewer, meeting link, instructions and notes. Company, role and requisition
  come from the parent application. Confirmed merges move linked rounds in the same transaction.
  Application or workspace deletion clears them.
- Add a cross-application upcoming calendar, interview timeline and optional opaque email
  reference. Ask users to select the application for ambiguous imported rounds.

## P2 · Authorized recruitment email

- Shipped the local opt-in Gmail agent for interview invitations, including read-only OAuth, polling,
  deterministic application linking, an ambiguous-match review queue, and revocation and deletion.
- Classify authorized messages as application confirmations, recruiter screens, assessments,
  interview invitations, rejections, or offers. Extract P1 fields as structured candidates and
  preserve an opaque original-message reference plus evidence for candidate fields.
- Extend the same review and provenance model to the other recruitment email categories and link
  detected interview rounds to structured interview records.

## P3 · Interview research and preparation

- Shipped a local baseline with generated technical, behavioral, case and format exercises,
  exact posting quotes, confirmed profile evidence, a time-boxed study plan, search, completion
  and notes. The static HTML export is self-contained. Repeated generation preserves unchanged
  questions' progress.

- Shipped an opt-in research run per saved round using the OpenAI web search tool for publicly
  accessible Reddit, Glassdoor and 1Point3Acres reports. Store source-linked paraphrases and use
  them with JD exercises in a turn-by-turn mock. Keep the JD-only mock available without API access.
- Shipped optional recorded-answer transcription and transcript-based rubric scoring for mock
  practice. Keep speaking delivery assessment and longitudinal scoring reliability evaluation
  separate from practice feedback.
- Add official preparation guidance and additional authorized research providers. Expand team-level
  relevance evaluation and independent checks of source claims.
- Prefer recent, relevant, credible material. Store source URL, publication and retrieval dates,
  supporting evidence, and applicability to the role or team. Deduplicate reports and questions.
  Label questions as source-backed reports, inferred questions, or generated practice. Respect
  authentication, paywalls and other access restrictions.
- Use the saved JD, confirmed profile, tailored resume version, gaps, format, and available prep
  time to generate technical and behavioral exercises, evidence-linked STAR prompts, business
  cases, and a study plan. Preserve candidate facts when proposing stories.
- Save, update, regenerate and export a self-contained responsive HTML report. Include the
  interview overview and countdown, JD and key requirements, fit and gaps, historical reports,
  categorized searchable questions, prep exercises, study plan, progress, notes, and sources.
  Render external content as escaped text, validate URL schemes, and bundle only trusted scripts.
  Preserve notes and completion state when regenerating the report.

## P4 · Analytics and feedback

- Measure application-to-interview and interview-to-offer conversion, score versus interview
  outcomes, and resume-version performance. Capture research relevance, question coverage,
  preparation completion, research latency and API costs.
- Allow manual recording of actual questions and outcomes. Preserve their provenance and use
  consented feedback for evaluation, separate from generated practice data.
- Keep recruiter and interviewer details, meeting links, notes and reports private. Limit data
  retention, support deletion across linked records, and use synthetic examples in public artifacts.

## Conversion intelligence and experimentation

- Data Health has rule-based checks for data quality, usage budgets and unusual automation traffic.
  Use confirmed alerts and false-positive feedback to evaluate fixed rules on synthetic scenarios
  and measure reviewed alert precision and detection delay before introducing historical baselines.
  Once enough comparable activity is available, evaluate robust volume baselines by event source.

- Local n8n job intake is available. It processes authenticated postings and adds new roles to a
  review queue. Future integrations can consume intake outcomes while honoring explicit access and consent.
- A/S applications can use local resume preparation, narrow contact-field prefill and manual submission
  with browser receipt capture. Broader form support and confirmation sources remain future work.

- Build cohort analysis for category, industry, market, location, seniority, sponsorship, referral
  versus direct application, score range, and resume version. Measure time to response and API cost
  per application and interview. Keep pending records distinct from explicit rejections. Define
  comparable observation windows and document right censoring, missing values and denominators.
- The opt-in resume strategy experiment now assigns eligible postings to generic or tailored resumes
  before submission. It logs the actual version independently and reports 30-day outcomes by assigned
  arm. The public report uses synthetic data with a known effect and an offline CUPED demonstration.
- Extend experiments to summary strategies, technical versus business positioning, and versioned
  scoring algorithms or prompts. Add power planning, stratified randomization and prespecified
  subgroup estimates before using results to guide choices. Keep one submission per requisition.
- Evaluate CUPED with real pre-assignment covariates when their predictive relationship can be tested.
  For observational comparisons, consider propensity score matching with overlap and balance diagnostics.
  Use difference-in-differences for phased rollouts with a credible comparison cohort and enough pre-period data.
  Report heterogeneous treatment effects only where sample size and the design support them.
- Evaluate interview probability and calibration, Bayesian conversion estimates, feature importance,
  survival models, recommendations, and adaptive application strategy. Start with shared models and
  market features. Evaluate market-specific models when market-level validation data is adequate.
- Track sample sizes, uncertainty, data quality, selection bias, drift and out-of-sample performance.
  Fit scores remain evidence coverage heuristics until a separately validated outcome model exists.
- Use versioned screening and application-time snapshots as candidate features. Join only outcomes
  recorded after submission and within each observation window. Treat overrides as user choices,
  keep pending applications censored, and evaluate calibration per market and rubric version before
  exposing probability estimates. Separate synthetic rule evaluation from representative outcome validation.

## Recruiting analytics and workforce planning

- Added a standalone synthetic case study with a 13-week demand baseline, rolling backtest and
  residual range, stage-constrained capacity simulation, aggregate skill-bundle supply, and a
  mature-cohort recruiting funnel. The report supports market and segment filters.
- Added budget-constrained staffing allocation with a uniform-spend benchmark and weekly
  recruiter-hour and interview-slot limits. Extend the model to compare staffing costs and
  location-specific resource constraints before using it for live scheduling.
- Added paired staffing stress replays with demand residuals, uncertain stage yields, weekly
  supply variability and a 25% qualified-supply contraction. Report empirical outcome and gain
  ranges for fixed plans. Validate simulation assumptions and prediction coverage on representative data.
- Added configurable hiring target attainment with a staffing-plan frontier and separate
  selection and holdout simulation draws. Future live evaluation needs independent operational
  cohorts before using attainment estimates for workforce commitments.
- Added 42-day competing-risks estimates for first interview and hire, with application-week
  bootstrap intervals. Investigate calendar, channel and requisition effects when validating
  censoring and stage definitions on authorized data.
- Added a market-level demand forecast audit with a same-week baseline, signed bias and empirical
  coverage. Extend validation with more held-out windows and test whether market shifts require
  updating the residual ranges or adding forecast inputs.
- Future validation can use authorized employer requisition, stage event, start, sourcing and
  resource data. Evaluate cold-start forecasting, shared recruiting capacity, scheduling lags,
  scenario sensitivity and uncertainty on representative cohorts before operational use.

## Job understanding and retrieval evaluation

- The offline retrieval benchmark compares Tracker rules, BM25, and MiniLM cosine ranking on
  English synthetic postings. It reports Precision@K, Recall@K, NDCG@K, exact requisition retrieval,
  review flags and identifier conflicts. Validate any live integration on a larger representative cohort.
- Tracker now shows eight versioned job families, preserves original titles, and supports correction
  and evidence review. The offline semantic clustering study compares lexical and contextual
  representations and produces an alias review queue. Its fixed-cut stress test compares raw and
  cleaned text with shared, varied and unrecognized boilerplate. Review larger real-title samples
  before expanding the taxonomy or using cleanup in the application.
- Tracker now distinguishes Junior, Mid-level, Senior, Staff, Principal and Unknown, and can cite
  individual-contributor scope or people management. Evaluate coverage and employer-specific title
  variations on a broader reviewed set before expanding role and language support.
- The review lab records independent labels and adjudication, and reports sample size, raw agreement,
  Cohen's kappa and ranking errors. Collect a private pilot with real postings and two reviewers.
  Keep subsequent training and holdout examples disjoint by requisition.
- The offline synthetic study compares sigmoid and isotonic calibration with reliability curves and
  Brier loss, including a workload shift. Before exposing duplicate probabilities, collect representative
  reviewed pairs, split by query/requisition group, and check calibration stability across workloads.
  Keep eligibility decisions and interview outcomes separate.

## Public distribution

Prepare Chrome Web Store assets, privacy disclosures and an authenticated deployment design if hosting
is introduced. Review the staged files and full Git history for sensitive data before publication.

## Product website and subscriptions

- Added a static landing page with an interactive mock demo, proposed Free, Plus and Pro plans,
  and a browser-local plan preview.
- Define hosted account, entitlement and billing requirements before activating transactions.
  Keep website hosting separate from the local extension and FastAPI service.
