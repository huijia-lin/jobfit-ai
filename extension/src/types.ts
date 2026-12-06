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
export type ApplicationInput = Job & { notes: string };
export type ApplicationPacket = {
  state: "draft_ready" | "awaiting_confirmation" | "confirmed";
  resume_id: string;
  profile_revision: string;
  started_at: string | null;
  confirmation_reference: string | null;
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
};
export const milestoneLabels = {
  recruiter_response_received: "Recruiter response received",
  interview_invited: "Interview invitation received",
  interview_completed: "Interview completed",
  rejection_received: "Rejection received",
  offer_received: "Offer received",
};
export type Milestone = keyof typeof milestoneLabels;
export type TrackerEvent = { id: string; kind: string; occurred_at: string; source: string };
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
  authorization: "authorized" | "not_authorized" | "unknown";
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
};
