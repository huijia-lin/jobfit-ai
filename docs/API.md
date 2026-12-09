# Local API

Base address `http://127.0.0.1:8000/api`. The running API serves interactive OpenAPI at
`http://127.0.0.1:8000/docs`. Optional metadata can be null or omitted on requests. Timestamps
are UTC and the API serializes amounts as decimal strings.

| Method and path | Request or behavior |
| --- | --- |
| `GET /health` | Reports status, provider mode, and configured model in OpenAI mode. |
| `GET /data-health` | Returns up to 100 local alerts and optional UTC-day OpenAI usage and reset time. Refresh evaluates USCIS coverage and prunes old alert metadata. |
| `PATCH /data-health/alerts/{id}` | Accepts a `state` of `open`, `confirmed`, `dismissed`, or `false_positive`. Appends feedback when it changes. |
| `POST /resumes/import` | Multipart field `file`; returns an unsaved list of facts. |
| `GET, PUT, DELETE /profile` | Reads, confirms or deletes the saved profile. PUT requires `confirmed: true`, sponsorship preference and facts. |
| `POST /profile/evidence` | Appends one fact to the current profile using `profile_revision`, `confirmed: true` and `fact`. Returns the profile and the confirmed entry. Existing evidence IDs remain valid with the new revision. |
| `POST /analysis?application_id=UUID` | Analyzes a Job payload and optionally attaches it to a matching saved posting. Includes the screening result alongside legacy findings and coverage. |
| `POST /screening?application_id=UUID` | Runs local Quick Fit on a Job. Returns `{result, snapshot_id, decision}`. The optional ID attaches an immutable evaluation to an exact saved posting. Unlinked screening creates no record. |
| `GET, PUT /screening/policy` | Reads or replaces the six weights and four decision thresholds. Weights total 100 and decision bands must increase. |
| `GET /jobs/{id}/screenings` | Returns screening snapshots and the decisions for each, newest first. Add `?latest=true` for the latest snapshot. |
| `POST /jobs/{id}/screening-decisions` | Records `screening_id`, `decision` (`skip`, `override_apply` or `override_skip`) and optional `reason` against the latest current screening. Scores and submission status are unchanged. |
| `POST /resumes/export` | Takes profile revision, emphasis and omission IDs, and optional application ID. For a changed saved review, pass `review` with the current `analysis_key` and `version` and matching selections. Returns DOCX. |
| `GET, PUT /jobs/{id}/resume-review` | Reads the pinned analysis and review, or updates requirement decisions and explicit export omissions. Writes require the current analysis key, profile revision and review version. |
| `GET, POST /jobs` | Lists or creates records with current `job_family` and `job_level` results. POST accepts `?discovered=true` for discovery status. |
| `GET /job-families` | Lists supported family IDs and labels, including Unknown. |
| `GET /job-levels` | Lists supported individual-contributor level IDs and labels, including Unknown. |
| `POST /automation/intake` | Requires `X-JobFit-Token` and a Job body. Returns 201 for a new posting or 200 with a duplicate result. The summary omits profile evidence and job text. |
| `PUT, PATCH, DELETE /jobs/{id}` | Replaces editable fields, updates `stage`, or deletes the record. PUT can independently set `job_family_override` or `job_level_override` to a supported ID, `unknown`, or null to restore automatic classification. Omitting an override preserves its current value. |
| `GET, POST /h1b/datasets` | Reads the fiscal-year window and import coverage, or accepts a multipart CSV `file` and optional `complete_year` boolean. A partial file cannot replace a complete release. |
| `DELETE /h1b/datasets/{year}` | Removes an imported fiscal year and its employer rows. |
| `POST /h1b/lookup` | Takes a Job, resolves its market, and looks up the employer locally. Returns null outside the U.S. Returns coverage, identity confidence via the status, and any reported annual counts. |
| `POST /jobs/{id}/review-intake` | Marks an automation-created record reviewed without marking it applied. |
| `GET /jobs/{id}/application-draft` | Downloads the prepared or pinned Word draft. An unapproved draft uses the same freshness checks as approval and returns 409 when stale. |
| `POST /jobs/{id}/start-application` | Requires `confirmed: true` and the reviewed `resume_id`. Checks duplicates and records a pending submission. |
| `POST /jobs/{id}/confirm-receipt` | Checks visible confirmation `url` and `text` against the pending posting, then records a single submission event. |
| `POST /jobs/{id}/cancel-application` | Requires `confirmed_not_submitted: true` to reopen a draft. |
| `POST /jobs/{id}/applied` | Records submission. Repeats preserve the original timestamp. |
| `GET, POST /jobs/{id}/resume-experiment` | Returns the assignment or null. POST requires `confirmed_eligible_and_intend_to_apply: true`, a pre-submission record with a stable identifier, and a confirmed profile. Retrying returns the same assignment. |
| `GET /jobs/{id}/resume-experiment/generic-resume` | Downloads the generic DOCX generated from confirmed facts at enrollment. |
| `POST /jobs/{id}/resume-experiment/submission` | After submission is recorded, takes `variant` (`generic`, `tailored`, `other`, or `unknown`) and optional `resume_id`. The ID must identify a stored version of that variant for the posting. Identical retries reuse the latest confirmation. |
| `GET /experiments/resume-strategy?market_id=...` | Returns 30-day results by assigned arm, including immature counts and, when both arms are mature, interview rate difference and Newcombe 95% interval. The optional filter uses the market captured at assignment. |
| `GET, POST /retrieval-reviews` | Lists batches, optionally by query `market_id`. POST takes a `query_job_id` or inline `query` and three to ten distinct saved `candidate_job_ids`. It freezes posting fields and returns Reviewer A's view. |
| `GET /retrieval-reviews/{id}?role=...` | Returns one role's posting pairs and labels. The adjudicator can see both reviewers' ratings after both finalize. |
| `PUT /retrieval-reviews/{id}/pairs/{pair_id}?role=...` | Writes `label` as `same`, `related`, `unrelated` or `unknown`. Finalized first-pass slots are read-only. Adjudication requires finalized first passes and an unresolved or disputed pair. |
| `POST /retrieval-reviews/{id}/finalize?role=...` | Locks slot `a` or `b` after every pair has a label. The operation is idempotent. |
| `GET /retrieval-reviews/report?market_id=...` | Returns pre-adjudication reviewer agreement, determinate coverage and top-three metrics for rules and BM25. Includes local pair references for error review. |
| `DELETE /retrieval-reviews/{id}` | Removes the batch, snapshots and labels. |
| `POST /jobs/duplicates` | Takes `{ job, track }` and returns outcome, method and any matched application. `track` defaults to false. |
| `GET /jobs/duplicate-stats?market_id=...` | Returns detection counts, optionally scoped to a market. |
| `POST /jobs/{id}/merge` | Takes `duplicate_id` and `confirmed: true`. The path identifies the surviving record. |
| `GET /jobs/{id}/resume` | Downloads the current stored Word version. |
| `GET, POST /jobs/{id}/events` | Reads recent activity or records a user-confirmed milestone. |
| `GET /jobs/{id}/snapshots` | Reads preserved application-time snapshots. |
| `GET /jobs/export.csv` | Optional `market_id`, `job_family` and `job_level` filters. Returns family and level IDs, labels, sources and versions, plus the level track. Text and date filters apply only in the UI. |
| `GET /markets`, `PUT /markets/{id}` | Lists markets or updates a market and its separate preferences. |
| `GET /gmail` | Returns connector status, up to 100 pending invitations and the last 10 linked invitations. Tokens are never returned. |
| `POST /gmail/connect` | Requires `confirmed: true` and returns a Google consent URL. Desktop OAuth returns to a loopback callback. |
| `POST /gmail/sync` | Queues a Gmail check when connected. |
| `POST /gmail/review/{id}` | Links a pending invitation using `application_id`, or dismisses it with null. |
| `DELETE /gmail` | Removes the connection, imported invitations and Gmail events. Returns whether Google revocation succeeded. |
| `DELETE /data` | Clears workspace data and resets starter markets. |

A Job requires a title and at least 30 characters of description. Company and structured metadata
may remain unknown. A strong duplicate on creation returns 409 with a duplicate payload. Missing
or stale profiles return 409 where required. Invalid drafts return 422 without echoing inputs.
Provider failures return 502 with a configuration-safe message. Word export requires at least one
included confirmed entry beyond contact details.
Both analysis endpoints return 404 for a missing linked application and 409 for edits that must be
saved first. Omitted optional Job fields inherit saved values. Current market detection can enrich
an older record in the same transaction that attaches the assessment.
When the daily OpenAI budget is exhausted, new provider calls return 429 with `Retry-After` and
`resets_at`. Repeated invalid n8n credentials can also return 429 with `Retry-After`.

Screening returns eligibility as `eligible`, `ineligible` or `requires_verification` and recommendations
as `strong_apply`, `apply`, `consider`, `skip` and `verify_first`. Unknown ratings serialize as null.
`possible_score` holds the lower and upper fit bounds when calculable. Requirement IDs are scoped to
the quoted clause, dimension and type. Current and historical evidence IDs identify confirmed facts.
Applying records an optional `screening_id` and `screening_decision` in the application-time snapshot.

## Interview preparation

Paths below are under `/api/jobs/{application_id}/interviews`.

| Method and path | Behavior |
| --- | --- |
| `GET /` | Lists rounds ordered by UTC start with undated rounds last. Supplies the current pack and resolvable confirmed evidence. |
| `POST /` | Creates a round. Requires `stage`. Accepts `status`, `format`, `starts_at_local`, `time_zone`, `duration_minutes`, `recruiter`, `interviewer`, `meeting_url`, `instructions` and `notes`. |
| `PUT /{round_id}` | Replaces editable round fields. Retains the round UUID and creation time. |
| `DELETE /{round_id}` | Deletes the round and its preparation. Returns 204. |
| `POST /{round_id}/preparation` | Generates or regenerates using `minutes` (15 to 480). Keeps completed IDs for unchanged prompts. |
| `PUT /{round_id}/preparation/{question_id}` | Sets one question's `completed` flag. |
| `GET /{round_id}/report.html` | Downloads a private, static HTML snapshot. Includes instructions and notes. Excludes contact fields and the meeting URL. |

Collection paths have no trailing slash. Round status is `scheduled`, `completed` or
`cancelled`. Format is `unknown`, `phone`, `video`, `onsite` or `take_home`.
Provide a local timestamp without an offset together with an IANA time zone if scheduled time is
known. Nonexistent or ambiguous local times return 422. Responses include the derived UTC
`starts_at` and original wall time. A round from a different application returns 404.
Progress changes and export return 409 for missing or stale packs.

### Research and mock

Under the same interview prefix, `GET /{round_id}/mock` returns generated practice questions,
answer rubrics, exact JD quotes when available, and any current saved research. It never makes
a provider call. A question may link to a reported theme, while its wording remains generated.

`POST /{round_id}/mock/research` requires `confirmed_public_search: true` and OpenAI mode.
The optional `refresh: true` requests a new search instead of reusing a compatible result.
Results contain retrieval time, model, source links, paraphrases, inferred role relevance and any
reported dates. Source URLs are limited to the configured domains and must occur in the search
tool output. The route may return 409 for conflicts or unavailable live search, 429 for the
daily model request limit, or 502 for provider errors. The base mock remains available.

`DELETE /{round_id}/mock/research` removes the stored research and returns 204.

### Mock voice and answer feedback

`GET /{round_id}/mock` also returns `feedback_available` and a stable ID for each current question.

- `POST /{round_id}/mock/transcribe` requires an `audio/webm` request body up to 3 MiB and
  `X-JobFit-Audio-Consent: yes`. It returns `text`. Unsupported formats return 415. Empty or
  unrecognized recordings return 422. Raw audio is handled in memory.
- `POST /{round_id}/mock/questions/{question_id}/score` requires `answer` and `confirmed_send: true`.
  It resolves the current question, rubric and optional JD quote on the server. It returns four
  dimension scores on a 0–5 scale, evidence excerpts when verified, a next step, and a rubric
  version. `score` and `dimensions` are null for unassessable answers. An obsolete question
  returns 409 before any provider call.

Both endpoints require OpenAI mode and share the model request budget. They store usage counts
without storing the recording, transcript, answers or score.
