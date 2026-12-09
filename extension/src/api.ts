import type { AlertState, Analysis, AnswerFeedback, ApplicationInput, ApplicationReceipt, DataHealthReport, Duplicate, Evidence,
  ExperimentAssignment, ExperimentReport, ExperimentSubmission, Fact, H1BDataset, H1BHistory, H1BWindow, HealthAlert, Job, JobClassificationOption, MailStatus, Market, Milestone, NeedsSponsorship,
  InterviewRoundInput, InterviewRoundView, MockInterview, ReviewBatch, ReviewLabel, ReviewReport, ReviewRole, ReviewSetup, ReviewSummary,
  Profile, ResumeReview, ResumeReviewDraft, SavedJob, ScreeningChoice, ScreeningDecision, ScreeningHistoryEntry, ScreeningPolicy, ScreeningView, Stage, TrackerEvent } from "./types";

const port = import.meta.env.MODE === "test" ? import.meta.env.VITE_JOBFIT_TEST_API_PORT : "8000";
const local = "http://127.0.0.1:" + port + "/api";

async function request(path: string, options?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    const timeout = path.endsWith("/mock/research") ? 85_000
      : path.startsWith("/analysis") || path.endsWith("/mock/transcribe") ? 65_000 : 40_000;
    response = await fetch(local + path, { ...options, signal: AbortSignal.timeout(timeout) });
  } catch (error) {
    if (error instanceof DOMException && error.name === "TimeoutError") {
      throw new Error("The request timed out. Please try again.");
    }
    throw new Error("JobFit API is unreachable. Start it on 127.0.0.1:8000, then try again.");
  }
  if (!response.ok) {
    const { detail, duplicate } = await response.json().catch(() => ({}));
    const message = typeof detail === "string" ? detail : Array.isArray(detail)
      ? detail.map((item) => item.msg).join(" · ")
      : "JobFit could not complete the request.";
    throw Object.assign(new Error(message), { duplicate: duplicate as Duplicate | undefined });
  }
  return response;
}

async function json<Result>(path: string, options?: RequestInit): Promise<Result> {
  return (await request(path, options)).json() as Promise<Result>;
}

function payload(method: string, body: unknown): RequestInit {
  return { method, body: JSON.stringify(body), headers: { "Content-Type": "application/json" } };
}

async function download(response: Response, filename: string) {
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export const api = {
  health: () => json<{ status: string; mode: "demo" | "openai"; model: string | null }>("/health"),
  dataHealth: () => json<DataHealthReport>("/data-health"),
  alertFeedback: (id: string, state: AlertState) => json<HealthAlert>("/data-health/alerts/" + id, payload("PATCH", { state })),
  profile: () => json<Profile | null>("/profile"),
  importResume: (file: File) => {
    const data = new FormData();
    data.append("file", file);
    return json<Fact[]>("/resumes/import", { method: "POST", body: data });
  },
  saveProfile: (facts: Fact[], needs_sponsorship: NeedsSponsorship) =>
    json<Profile>("/profile", payload("PUT", { confirmed: true, facts, needs_sponsorship })),
  addEvidence: (profile_revision: string, fact: Fact) =>
    json<{ profile: Profile; evidence: Evidence }>("/profile/evidence", payload("POST", { profile_revision, confirmed: true, fact })),
  deleteProfile: () => request("/profile", { method: "DELETE" }),
  analyze: (job: Job, applicationId?: string) => json<Analysis>(
    "/analysis" + (applicationId ? "?application_id=" + applicationId : ""), payload("POST", job),
  ),
  resumeReview: (id: string) => json<ResumeReview | null>("/jobs/" + id + "/resume-review"),
  saveResumeReview: (id: string, draft: ResumeReviewDraft) =>
    json<ResumeReviewDraft>("/jobs/" + id + "/resume-review", payload("PUT", draft)),
  quickScreen: (job: Job, applicationId?: string) => json<ScreeningView>(
    "/screening" + (applicationId ? "?application_id=" + applicationId : ""), payload("POST", job),
  ),
  screeningPolicy: () => json<ScreeningPolicy>("/screening/policy"),
  h1bHistory: (job: Job) => json<H1BHistory | null>("/h1b/lookup", payload("POST", job)),
  h1bDatasets: () => json<H1BWindow>("/h1b/datasets"),
  importH1BDataset: (file: File, completeYear: boolean) => {
    const data = new FormData();
    data.append("file", file);
    data.append("complete_year", String(completeYear));
    return json<H1BDataset>("/h1b/datasets", { method: "POST", body: data });
  },
  deleteH1BDataset: (year: number) => request("/h1b/datasets/" + year, { method: "DELETE" }),
  saveScreeningPolicy: (policy: ScreeningPolicy) => json<ScreeningPolicy>("/screening/policy", payload("PUT", policy)),
  latestScreening: (id: string) => json<ScreeningHistoryEntry[]>("/jobs/" + id + "/screenings?latest=true"),
  screeningDecision: (id: string, screening_id: string, decision: ScreeningChoice, reason: string) =>
    json<ScreeningDecision>("/jobs/" + id + "/screening-decisions", payload("POST", { screening_id, decision, reason })),
  exportResume: async (profile_revision: string, evidence_ids: string[], omitted_evidence_ids: string[], application_id?: string,
    review?: Pick<ResumeReviewDraft, "analysis_key" | "version">) => {
    const response = await request("/resumes/export", payload("POST", {
      profile_revision,
      evidence_ids,
      omitted_evidence_ids,
      application_id,
      review,
    }));
    await download(response, "jobfit-resume.docx");
  },
  jobs: () => json<SavedJob[]>("/jobs"),
  jobFamilies: () => json<JobClassificationOption[]>("/job-families"),
  jobLevels: () => json<JobClassificationOption[]>("/job-levels"),
  saveJob: (job: Job, discovered = false) =>
    json<SavedJob>("/jobs" + (discovered ? "?discovered=true" : ""), payload("POST", job)),
  updateJob: (id: string, job: ApplicationInput) => json<SavedJob>("/jobs/" + id, payload("PUT", job)),
  setStage: (id: string, stage: Stage) => json<SavedJob>("/jobs/" + id, payload("PATCH", { stage })),
  markApplied: (id: string) => json<SavedJob>("/jobs/" + id + "/applied", { method: "POST" }),
  interviews: (id: string) => json<InterviewRoundView[]>("/jobs/" + id + "/interviews"),
  addInterview: (id: string, body: InterviewRoundInput) =>
    json<InterviewRoundView>("/jobs/" + id + "/interviews", payload("POST", body)),
  updateInterview: (id: string, roundId: string, body: InterviewRoundInput) =>
    json<InterviewRoundView>("/jobs/" + id + "/interviews/" + roundId, payload("PUT", body)),
  deleteInterview: (id: string, roundId: string) =>
    request("/jobs/" + id + "/interviews/" + roundId, { method: "DELETE" }),
  generateInterviewPrep: (id: string, roundId: string, minutes: number) =>
    json<InterviewRoundView>("/jobs/" + id + "/interviews/" + roundId + "/preparation", payload("POST", { minutes })),
  interviewProgress: (id: string, roundId: string, questionId: string, completed: boolean) =>
    json<InterviewRoundView>("/jobs/" + id + "/interviews/" + roundId + "/preparation/" + questionId,
      payload("PUT", { completed })),
  downloadInterviewReport: async (id: string, roundId: string) =>
    download(await request("/jobs/" + id + "/interviews/" + roundId + "/report.html"), "jobfit-interview-prep.html"),
  mockInterview: (id: string, roundId: string) =>
    json<MockInterview>("/jobs/" + id + "/interviews/" + roundId + "/mock"),
  transcribeMockAnswer: (id: string, roundId: string, audio: Blob) =>
    json<{ text: string }>("/jobs/" + id + "/interviews/" + roundId + "/mock/transcribe", {
      method: "POST", body: audio, headers: { "Content-Type": "audio/webm", "X-JobFit-Audio-Consent": "yes" },
    }),
  scoreMockAnswer: (id: string, roundId: string, questionId: string, answer: string) =>
    json<AnswerFeedback>("/jobs/" + id + "/interviews/" + roundId + "/mock/questions/" + questionId + "/score",
      payload("POST", { answer, confirmed_send: true })),
  researchInterview: (id: string, roundId: string, refresh: boolean) =>
    json<MockInterview>("/jobs/" + id + "/interviews/" + roundId + "/mock/research",
      payload("POST", { confirmed_public_search: true, refresh })),
  deleteInterviewResearch: (id: string, roundId: string) =>
    request("/jobs/" + id + "/interviews/" + roundId + "/mock/research", { method: "DELETE" }),
  experimentAssignment: (id: string) => json<ExperimentAssignment | null>("/jobs/" + id + "/resume-experiment"),
  enrollExperiment: (id: string) => json<ExperimentAssignment>("/jobs/" + id + "/resume-experiment",
    payload("POST", { confirmed_eligible_and_intend_to_apply: true })),
  recordExperimentSubmission: (id: string, submission: ExperimentSubmission) => json<ExperimentAssignment>(
    "/jobs/" + id + "/resume-experiment/submission", payload("POST", submission)),
  downloadGenericResume: async (id: string) => download(
    await request("/jobs/" + id + "/resume-experiment/generic-resume"), "jobfit-generic-resume.docx"),
  experimentReport: (marketId: string) => json<ExperimentReport>(
    "/experiments/resume-strategy" + (marketId ? "?market_id=" + encodeURIComponent(marketId) : "")),
  retrievalReviews: (marketId: string) => json<ReviewSummary[]>(
    "/retrieval-reviews" + (marketId ? "?market_id=" + encodeURIComponent(marketId) : "")),
  retrievalReview: (id: string, role: ReviewRole) => json<ReviewBatch>("/retrieval-reviews/" + id + "?role=" + role),
  createRetrievalReview: (setup: ReviewSetup) => json<ReviewBatch>("/retrieval-reviews", payload("POST", setup)),
  rateRetrievalPair: (id: string, pairId: string, role: ReviewRole, label: ReviewLabel) => json<ReviewBatch>(
    "/retrieval-reviews/" + id + "/pairs/" + pairId + "?role=" + role, payload("PUT", { label })),
  finalizeRetrievalReview: (id: string, role: "a" | "b") => json<ReviewBatch>(
    "/retrieval-reviews/" + id + "/finalize?role=" + role, { method: "POST" }),
  deleteRetrievalReview: (id: string) => request("/retrieval-reviews/" + id, { method: "DELETE" }),
  retrievalReport: (marketId: string) => json<ReviewReport>(
    "/retrieval-reviews/report" + (marketId ? "?market_id=" + encodeURIComponent(marketId) : "")),
  reviewIntake: (id: string) => json<SavedJob>("/jobs/" + id + "/review-intake", { method: "POST" }),
  downloadApplicationDraft: async (id: string) =>
    download(await request("/jobs/" + id + "/application-draft"), "jobfit-application-draft.docx"),
  startApplication: (id: string, resume_id: string) =>
    json<SavedJob>("/jobs/" + id + "/start-application", payload("POST", { confirmed: true, resume_id })),
  cancelApplication: (id: string) =>
    json<SavedJob>("/jobs/" + id + "/cancel-application", payload("POST", { confirmed_not_submitted: true })),
  confirmReceipt: (id: string, receipt: ApplicationReceipt) =>
    json<SavedJob>("/jobs/" + id + "/confirm-receipt", payload("POST", receipt)),
  merge: (keepId: string, duplicateId: string) =>
    json<SavedJob>("/jobs/" + keepId + "/merge", payload("POST", { confirmed: true, duplicate_id: duplicateId })),
  duplicate: (job: Job, track = false) => json<Duplicate>("/jobs/duplicates", payload("POST", { job, track })),
  duplicateStats: (market?: string) => json<Partial<Record<Duplicate["result"], number>>>(
    "/jobs/duplicate-stats" + (market ? "?market_id=" + encodeURIComponent(market) : ""),
  ),
  previousResume: async (id: string) => download(await request("/jobs/" + id + "/resume"), "jobfit-resume.docx"),
  exportCsv: async (market?: string, family?: string, level?: string) => {
    const parameters = new URLSearchParams();
    if (market) parameters.set("market_id", market);
    if (family) parameters.set("job_family", family);
    if (level) parameters.set("job_level", level);
    const query = parameters.toString();
    await download(await request("/jobs/export.csv" + (query ? "?" + query : "")), "jobfit-applications.csv");
  },
  events: (id: string) => json<TrackerEvent[]>("/jobs/" + id + "/events"),
  addEvent: (id: string, kind: Milestone) => json<SavedJob>("/jobs/" + id + "/events", payload("POST", { kind })),
  markets: () => json<Market[]>("/markets"),
  saveMarket: (market: Market) => json<Market>("/markets/" + market.id, payload("PUT", market)),
  deleteJob: (id: string) => request("/jobs/" + id, { method: "DELETE" }),
  deleteAll: () => request("/data", { method: "DELETE" }),
  mailStatus: () => json<MailStatus>("/gmail"),
  connectMail: () => json<{ authorization_url: string }>("/gmail/connect", payload("POST", { confirmed: true })),
  syncMail: () => request("/gmail/sync", { method: "POST" }),
  reviewMail: (id: string, application_id: string | null) =>
    request("/gmail/review/" + id, payload("POST", { application_id })),
  disconnectMail: () => json<{ revoked: boolean }>("/gmail", { method: "DELETE" }),
};
