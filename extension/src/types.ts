export const sections = {
  contact: "Contact",
  summary: "Summary",
  experience: "Experience",
  project: "Project",
  education: "Education",
  skill: "Skill",
  other: "Other",
} as const;

export const stages = {
  discovered: "Discovered",
  saved: "Saved",
  resume_generated: "Resume Generated",
  applied: "Applied",
  recruiter_screen: "Recruiter Screen",
  interviewing: "Interviewing",
  final_interview: "Final Interview",
  offer: "Offer",
  rejected: "Rejected",
  withdrawn: "Withdrawn",
} as const;

export type Section = keyof typeof sections;
export type Stage = keyof typeof stages;
export type NeedsSponsorship = "yes" | "no" | "unsure";
export type Fact = { section: Section; text: string };
export type Evidence = Fact & { id: string };
export type Profile = {
  revision: string;
  needs_sponsorship: NeedsSponsorship;
  facts: Evidence[];
};
export type Job = {
  title: string;
  company: string;
  url: string | null;
  description: string;
  requisition_id?: string | null;
  location?: string | null;
  employment_type?: "full_time" | "part_time" | "contract" | "internship" | "temporary" | null;
  work_arrangement?: "onsite" | "hybrid" | "remote" | null;
  salary_min?: string | null;
  salary_max?: string | null;
  salary_currency?: string | null;
  salary_period?: "annual" | "monthly" | "hourly" | null;
  source?: string | null;
  region?: "us" | "international" | null;
  category?: string | null;
  seniority?: string | null;
  industry?: string | null;
  application_channel?: "direct" | "referral" | "recruiter" | "job_board" | "other" | null;
  market_id?: string | null;
  country_code?: string | null;
  admin_region?: string | null;
  city?: string | null;
  market_confirmed?: boolean;
  work_authorization?: string | null;
  language_requirements?: string | null;
};
export type JobClassificationOption = { id: string; label: string };
export type JobFamilyClassification = JobClassificationOption & {
  source: "title" | "description" | "manual" | "unknown";
  taxonomy_version: string;
  evidence: string[];
};
export type JobLevelClassification = JobClassificationOption & {
  source: "title" | "description" | "scope" | "manual" | "unknown";
  version: string;
  evidence: string[];
  track: "individual_contributor" | "people_management" | "unknown";
  track_evidence: string[];
};
export type ApplicationInput = Job & { notes: string; job_family_override?: string | null; job_level_override?: string | null };
export type ApplicationPacket = {
  state: "draft_ready" | "awaiting_confirmation" | "confirmed";
  resume_id: string;
  profile_revision: string;
  started_at: string | null;
  confirmation_reference: string | null;
  review_version?: number | null;
};
export type ApplicationReceipt = { url: string; text: string };
export type SavedJob = ApplicationInput & {
  id: string;
  stage: Stage;
  canonical_url: string | null;
  sponsorship_status: Analysis["sponsorship"]["status"];
  score: number | null;
  priority: Analysis["priority"] | null;
  discovered_at: string;
  applied_at: string | null;
  updated_at: string;
  resume_id: string | null;
  interviewed: boolean;
  first_response_at: string | null;
  offered_at: string | null;
  intake_review?: "pending" | "reviewed" | null;
  application_packet?: ApplicationPacket | null;
  draft_needs_update?: boolean;
  job_family?: JobFamilyClassification;
  job_level?: JobLevelClassification;
};
export const milestoneLabels = {
  recruiter_response_received: "Recruiter response received",
  interview_invited: "Interview invitation received",
  interview_completed: "Interview completed",
  rejection_received: "Rejection received",
  offer_received: "Offer received",
};
export type Milestone = keyof typeof milestoneLabels;
export type TrackerEvent = { id: string; kind: string; occurred_at: string; source: string; details: Record<string, string | number | null> };
export type ResumeArm = "generic" | "tailored";
export type SubmittedVariant = ResumeArm | "other" | "unknown";
export type ExperimentSubmission = { variant: SubmittedVariant; resume_id: string | null };
export type ExperimentAssignment = {
  assigned_at: string;
  arm: ResumeArm;
  generic_resume_id: string | null;
  submission: (ExperimentSubmission & { recorded_at: string }) | null;
  versions: { id: string; variant: ResumeArm; generated_at: string | null }[];
};
export type ExperimentReport = {
  observation_days: number;
  arms: { arm: ResumeArm; enrolled: number; pending: number; matured: number; submitted: number;
    interviews: number; followed_assignment: number; unknown_submitted_variant: number; interview_rate: number | null }[];
  lift: number | null;
  confidence_interval: [number, number] | null;
};
export type ReviewLabel = "same" | "related" | "unrelated" | "unknown";
export type ReviewRole = "a" | "b" | "adjudicator";
export type ReviewPosting = Pick<Job, "title" | "company" | "description" | "location" | "requisition_id" | "url">;
export type ReviewSetup = { query_job_id?: string; query?: ReviewPosting; candidate_job_ids: string[] };
export type ReviewSummary = { id: string; title: string; pair_count: number; sealed_reviewers: string[] };
export type ReviewBatch = {
  id: string;
  query: ReviewPosting;
  sealed_reviewers: string[];
  pairs: { id: string; posting: ReviewPosting; label: ReviewLabel | null; reviewer_a: ReviewLabel | null;
    reviewer_b: ReviewLabel | null; resolved: ReviewLabel | null }[];
};
export type ReviewReport = {
  cutoff: number; total_batches: number; total_pairs: number; double_reviewed_pairs: number; pending_adjudication: number;
  unknown_pairs: number; resolved_pairs: number; scored_batches: number; agreement: number | null; cohen_kappa: number | null;
  methods: Record<string, { precision: number | null; recall: number | null; ndcg: number | null;
    exact_total: number; exact_recovered: number; false_definite: number; review_flags: number; wrong_review_flags: number;
    reviews_per_correct_review: number | null }>;
  examples: { batch_id: string; pair_id: string; method: string; kind: "missed_duplicate" | "false_definite" | "nonduplicate_review" }[];
};
export type MailInvitation = { id: string; subject: string; received_at: string };
export type MailStatus = {
  configured: boolean;
  connected: boolean;
  last_checked_at: string | null;
  error: string | null;
  imported: number;
  pending: MailInvitation[];
  recent: (MailInvitation & { application_id: string })[];
  poll_seconds: number;
};
export type MarketPreferences = {
  categories: string[];
  expected_salary: string | null;
  salary_currency: string | null;
  salary_period: Job["salary_period"];
  authorization: "authorized" | "approved_pending" | "future" | "not_authorized" | "unknown";
  authorization_note?: string | null;
  citizenship?: "yes" | "no" | "unknown";
  permanent_residency?: "yes" | "no" | "unknown";
  local_presence?: "yes" | "no" | "unknown";
  can_work_onsite?: "yes" | "no" | "unknown";
  security_clearance?: "unknown" | "none" | "confidential" | "secret" | "top_secret" | "other_active";
  licenses?: string[];
  missing_licenses?: string[];
  fluent_languages?: string[];
  unavailable_languages?: string[];
  sponsorship: NeedsSponsorship | null;
  preferred_locations: string[];
  languages: string[];
  availability: string | null;
  daily_target: number | null;
  resume_emphasis: "balanced" | "experience" | "project" | "skill";
};
export type Market = { id: string; name: string; country_code: string; aliases: string[]; preferences: MarketPreferences };
export type Duplicate = {
  result: "already_applied" | "previously_saved" | "possible_duplicate" | "new_opportunity";
  method: "requisition" | "url" | "details" | "description" | "semantic" | null;
  application: SavedJob | null;
};
export type Finding = {
  label: string;
  job_quote: string;
  status: "matched" | "gap" | "review";
  hard: boolean;
  evidence: Evidence[];
};
export type Analysis = {
  profile_revision: string;
  score: number | null;
  priority: "S" | "A" | "B" | "C";
  reasons: string[];
  sponsorship: { status: "supported" | "not_supported" | "unknown"; quotes: string[] };
  findings: Finding[];
  screening: ScreeningResult | null;
  review_key: string | null;
};

export type ResumeReviewDraft = {
  analysis_key: string;
  profile_revision: string;
  version: number;
  decisions: Record<number, string | null | undefined>;
  omitted_evidence_ids: string[];
};
export type ResumeReview = { analysis: Analysis; draft: ResumeReviewDraft };

export const scoringDimensions = {
  skills: "Must-have skills", experience: "Relevant experience", seniority: "Seniority",
  domain: "Industry and domain", preferred: "Preferred qualifications", location: "Location and work authorization",
};
export type WeightedDimension = keyof typeof scoringDimensions;
export type Dimension = WeightedDimension | "sponsorship";
export type ScreeningPolicy = {
  weights: Record<WeightedDimension, number>;
  strong_apply: number;
  apply: number;
  consider: number;
  minimum: number;
};
export type Eligibility = "eligible" | "ineligible" | "requires_verification";
export type Recommendation = "strong_apply" | "apply" | "consider" | "skip" | "verify_first";
export type ScreenRequirement = {
  id: string;
  label: string;
  quote: string;
  importance: "mandatory" | "preferred" | "unclear";
  dimension: Dimension;
  evidence_ids: string[];
  status: "matched" | "partial" | "missing" | "unknown";
  score: number | null;
  explanation: string;
  confidence: "high" | "medium" | "low";
};
export type ScreeningResult = {
  profile_revision: string;
  rubric_version: string;
  model: string;
  prompt_version: string;
  policy: ScreeningPolicy;
  score: number | null;
  possible_score: [number, number] | null;
  evidence_coverage: number;
  eligibility: Eligibility;
  recommendation: Recommendation;
  dimensions: { dimension: Dimension; score: number | null; applicable: boolean; evidence_coverage: number }[];
  requirements: ScreenRequirement[];
  checks: { kind: string; state: Eligibility; requirement_id: string | null; explanation: string }[];
  questions: string[];
  sponsorship: "supported" | "not_supported" | "unknown";
  market_id: string | null;
};
export type ScreeningChoice = "skip" | "override_apply" | "override_skip";
export type ScreeningDecision = { id: string; screening_id: string; decision: ScreeningChoice; reason: string; decided_at: string };
export type ScreeningView = { result: ScreeningResult; snapshot_id: string | null; decision: ScreeningDecision | null; stale?: boolean };
export type ScreeningHistoryEntry = {
  snapshot: { id: string; captured_at: string; posting: Job; result: ScreeningResult };
  decisions: ScreeningDecision[];
  is_current: boolean | null;
};

export type H1BDataset = { fiscal_year: number; complete_year: boolean; imported_at: string; employer_rows: number };
export type H1BWindow = { fiscal_years: number[]; datasets: H1BDataset[]; source_url: string };
export type H1BEmployer = { name: string; states: string[]; tax_suffix: string | null };
export type H1BYear = {
  fiscal_year: number;
  initial_approval: number | null; initial_denial: number | null;
  continuing_approval: number | null; continuing_denial: number | null;
};
export type H1BHistory = H1BWindow & {
  status: "history_found" | "possible_match" | "ambiguous" | "no_match" | "insufficient_data" | "company_unknown" | "no_reported_decisions";
  employer: H1BEmployer | null;
  candidates: H1BEmployer[];
  counts: H1BYear[];
};

export type AlertRule = "receipt_conflict" | "automation_duplicates" | "h1b_coverage" | "openai_budget"
  | "automation_auth_failures" | "openai_failures";
export type AlertState = "open" | "confirmed" | "dismissed" | "false_positive";
export type HealthAlert = {
  id: string;
  rule: AlertRule;
  severity: "info" | "warning" | "critical";
  state: AlertState;
  first_seen: string;
  last_seen: string;
  resolved_at: string | null;
  count: number;
  application_id: string | null;
  related_application_id: string | null;
  missing_years: number[];
};
export type DataHealthReport = {
  alerts: HealthAlert[];
  openai_usage: { attempts: number; failures: number; limit: number; resets_at: string } | null;
};

export type InterviewFormat = "unknown" | "phone" | "video" | "onsite" | "take_home";
export type InterviewRoundInput = {
  stage: string;
  status: "scheduled" | "completed" | "cancelled";
  starts_at_local: string | null;
  time_zone: string | null;
  format: InterviewFormat;
  duration_minutes: number | null;
  recruiter: string;
  interviewer: string;
  meeting_url: string | null;
  instructions: string;
  notes: string;
};
export type InterviewQuestion = {
  id: string;
  category: "technical" | "behavioral" | "case" | "format";
  prompt: string;
  source_quote: string | null;
  evidence_ids: string[];
};
export type InterviewRoundView = {
  round: InterviewRoundInput & { id: string; source: "manual"; created_at: string; updated_at: string };
  starts_at: string | null;
  preparation: {
    generated_at: string;
    profile_revision: string | null;
    resume_id: string | null;
    questions: InterviewQuestion[];
    study_plan: { minutes: number; task: string }[];
    completed: string[];
  } | null;
  preparation_needs_update: boolean;
  evidence: Evidence[];
};

export type InterviewResearchReport = {
  title: string;
  url: string;
  topic: string;
  summary: string;
  relevance: "same_company_role" | "same_company_other_role" | "similar_role";
  category: InterviewQuestion["category"];
  reported_date: string | null;
};

export type MockInterview = {
  search_available: boolean;
  feedback_available: boolean;
  research: { retrieved_at: string; model: string; reports: InterviewResearchReport[] } | null;
  questions: {
    id: string;
    category: InterviewQuestion["category"];
    prompt: string;
    rubric: string;
    jd_quote: string | null;
    report_url: string | null;
  }[];
};

export type AnswerFeedback = {
  rubric_version: string;
  score: number | null;
  dimensions: Record<"relevance" | "structure" | "specificity" | "reasoning",
    { points: number; feedback: string; quote: string | null }> | null;
  next_step: string;
};
