# Local API

Base address `http://127.0.0.1:8000/api`. The running API serves interactive OpenAPI at
`http://127.0.0.1:8000/docs`. Optional metadata can be null or omitted on requests. Timestamps
are UTC and the API serializes amounts as decimal strings.

| Method and path | Request or behavior |
| --- | --- |
| `GET /health` | Reports status, provider mode, and configured model in OpenAI mode. |
| `POST /resumes/import` | Multipart field `file`; returns an unsaved list of facts. |
| `GET, PUT, DELETE /profile` | Reads, confirms or deletes the saved profile. PUT requires `confirmed: true`, sponsorship preference and facts. |
| `POST /profile/evidence` | Appends one fact to the current profile using `profile_revision`, `confirmed: true` and `fact`. Returns the profile and the confirmed entry. Existing evidence IDs remain valid with the new revision. |
| `POST /analysis?application_id=UUID` | Analyzes a Job payload and optionally attaches it to a matching saved posting. |
| `POST /resumes/export` | Takes profile revision, evidence IDs to emphasize, optional omitted evidence IDs and optional application ID. Returns DOCX. Omitted entries remain in the profile. |
| `GET, POST /jobs` | Lists or creates records. POST accepts `?discovered=true` for discovery status. |
| `PUT, PATCH, DELETE /jobs/{id}` | Replaces editable fields, updates `stage`, or deletes the record. |
| `POST /jobs/{id}/applied` | Records submission. Repeats preserve the original timestamp. |
| `POST /jobs/duplicates` | Takes `{ job, track }` and returns outcome, method and any matched application. `track` defaults to false. |
| `GET /jobs/duplicate-stats?market_id=...` | Returns detection counts, optionally scoped to a market. |
| `POST /jobs/{id}/merge` | Takes `duplicate_id` and `confirmed: true`. The path identifies the surviving record. |
| `GET /jobs/{id}/resume` | Downloads the current stored Word version. |
| `GET, POST /jobs/{id}/events` | Reads recent activity or records a user-confirmed milestone. |
| `GET /jobs/{id}/snapshots` | Reads preserved application-time snapshots. |
| `GET /jobs/export.csv?market_id=...` | Exports all records or the selected market. UI text and date filters do not change CSV scope. |
| `GET /markets`, `PUT /markets/{id}` | Lists markets or updates a market and its separate preferences. |
| `DELETE /data` | Clears workspace data and resets starter markets. |

A Job requires a title and at least 30 characters of description. Company and structured metadata
may remain unknown. A strong duplicate on creation returns 409 with a duplicate payload. Missing
or stale profiles return 409 where required. Invalid drafts return 422 without echoing inputs.
Provider failures return 502 with a configuration-safe message.
