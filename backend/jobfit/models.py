from enum import StrEnum
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, computed_field, field_validator, model_validator

from .job_families import FamilyClassification, JobFamily, classify_family
from .job_levels import JobLevel, LevelClassification, classify_level

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4_000)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=240)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Section(StrEnum):
    CONTACT = "contact"
    SUMMARY = "summary"
    EXPERIENCE = "experience"
    PROJECT = "project"
    EDUCATION = "education"
    SKILL = "skill"
    OTHER = "other"


class Fact(Model):
    section: Section
    text: Text

    @field_validator("text")
    @classmethod
    def valid_document_text(cls, value: str) -> str:
        if any(ord(char) < 32 and char not in "\t\n\r" for char in value):
            raise ValueError("Remove control characters from the entry.")
        if any(ord(char) in (0xFFFE, 0xFFFF) or 0xD800 <= ord(char) <= 0xDFFF for char in value):
            raise ValueError("The entry contains unsupported Unicode characters.")
        return value


class ConfirmProfile(Model):
    confirmed: Literal[True]
    needs_sponsorship: Literal["yes", "no", "unsure"]
    facts: list[Fact] = Field(min_length=1, max_length=300)


class Evidence(Fact):
    id: UUID


class ConfirmEvidence(Model):
    profile_revision: UUID
    confirmed: Literal[True]
    fact: Fact


class Profile(Model):
    revision: UUID
    needs_sponsorship: Literal["yes", "no", "unsure"]
    facts: list[Evidence]


class AddedEvidence(Model):
    profile: Profile
    evidence: Evidence


Salary = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2, allow_inf_nan=False)]
Currency = Annotated[str, StringConstraints(to_upper=True, strip_whitespace=True, pattern=r"^[A-Za-z]{3}$")]
VisaStatus = Literal["supported", "not_supported", "unknown"]


class Job(Model):
    title: Short
    company: Short = ""
    url: HttpUrl | None = None
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=30, max_length=30_000)]
    requisition_id: Short | None = None
    location: Short | None = None
    employment_type: Literal["full_time", "part_time", "contract", "internship", "temporary"] | None = None
    work_arrangement: Literal["onsite", "hybrid", "remote"] | None = None
    salary_min: Salary | None = None
    salary_max: Salary | None = None
    salary_currency: Currency | None = None
    salary_period: Literal["annual", "monthly", "hourly"] | None = None
    source: Short | None = None
    region: Literal["us", "international"] | None = None
    category: Short | None = None
    seniority: Short | None = None
    industry: Short | None = None
    application_channel: Literal["direct", "referral", "recruiter", "job_board", "other"] | None = None
    market_id: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")] | None = None
    country_code: Annotated[str, StringConstraints(to_upper=True, pattern=r"^[A-Za-z]{2}$")] | None = None
    admin_region: Short | None = None
    city: Short | None = None
    market_confirmed: bool = False
    work_authorization: Annotated[str, StringConstraints(max_length=3_100)] | None = None
    language_requirements: Annotated[str, StringConstraints(max_length=3_100)] | None = None

    @model_validator(mode="after")
    def salary_order(self):
        if self.salary_min is not None and self.salary_max is not None and self.salary_min > self.salary_max:
            raise ValueError("Maximum salary must be at least the minimum.")
        return self

    @field_validator("title")
    @classmethod
    def title_required(cls, value: str) -> str:
        if not value:
            raise ValueError("Enter a job title.")
        return value

    @field_validator("url")
    @classmethod
    def public_source_url(cls, value: HttpUrl | None) -> HttpUrl | None:
        if value and (value.username or value.password):
            raise ValueError("Remove credentials from the source URL.")
        return value


class Stage(StrEnum):
    DISCOVERED = "discovered"
    SAVED = "saved"
    RESUME_GENERATED = "resume_generated"
    APPLIED = "applied"
    RECRUITER_SCREEN = "recruiter_screen"
    INTERVIEWING = "interviewing"
    FINAL_INTERVIEW = "final_interview"
    OFFER = "offer"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


class ApplicationInput(Job):
    notes: Annotated[str, StringConstraints(max_length=10_000)] = ""
    job_family_override: JobFamily | None = None
    job_level_override: JobLevel | None = None


class ApplicationPacket(Model):
    state: Literal["draft_ready", "awaiting_confirmation", "confirmed"] = "draft_ready"
    resume_id: UUID
    profile_revision: UUID
    analysis_key: str
    started_at: datetime | None = None
    confirmation_reference: Short | None = None
    screening_id: UUID | None = None
    review_version: int | None = None


class SavedJob(ApplicationInput):
    id: UUID
    stage: Stage
    canonical_url: str | None
    sponsorship_status: VisaStatus = "unknown"
    score: int | None = None
    priority: Literal["S", "A", "B", "C"] | None = None
    discovered_at: datetime
    applied_at: datetime | None = None
    updated_at: datetime
    resume_id: UUID | None = None
    interviewed: bool = False
    first_response_at: datetime | None = None
    offered_at: datetime | None = None
    status_changed_at: datetime | None = None
    intake_review: Literal["pending", "reviewed"] | None = None
    application_packet: ApplicationPacket | None = None
    draft_needs_update: bool = False

    @computed_field
    @property
    def job_family(self) -> FamilyClassification:
        return classify_family(self.title, self.description, self.job_family_override)

    @computed_field
    @property
    def job_level(self) -> LevelClassification:
        return classify_level(self.title, self.description, self.job_level_override)


class StartApplication(Model):
    confirmed: Literal[True]
    resume_id: UUID


class ApplicationReceipt(Model):
    url: HttpUrl
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5_000)]


class CancelApplication(Model):
    confirmed_not_submitted: Literal[True]


class UpdateStage(Model):
    stage: Stage


class MergeApplication(Model):
    duplicate_id: UUID
    confirmed: Literal[True]


class Duplicate(Model):
    result: Literal["already_applied", "previously_saved", "possible_duplicate", "new_opportunity"]
    method: Literal["requisition", "url", "details", "description", "semantic"] | None
    application: SavedJob | None


class DuplicateCheck(Model):
    job: Job
    track: bool = False


ManualEvent = Literal[
    "recruiter_response_received", "interview_invited", "interview_completed", "rejection_received", "offer_received",
]


class LogEvent(Model):
    kind: ManualEvent


class ApplicationEvent(Model):
    id: UUID
    application_id: UUID | None
    kind: Literal[
        "job_viewed", "job_analyzed", "duplicate_detected", "resume_generated", "application_submitted",
        "recruiter_response_received", "interview_invited", "interview_completed", "rejection_received", "offer_received",
        "screening_decision", "interview_progressed",
    ]
    occurred_at: datetime
    source: Literal["system", "user", "user_status", "gmail", "browser_receipt"]
    details: dict[str, str | int | None]


class ScoreContext(Model):
    profile_revision: UUID
    algorithm_version: str
    model: str
    prompt_version: str
    required_skill_coverage: int | None
    optional_skill_coverage: int | None


WeightedDimension = Literal["skills", "experience", "seniority", "domain", "preferred", "location"]
Dimension = Literal["skills", "experience", "seniority", "domain", "preferred", "location", "sponsorship"]
Rating = Annotated[float, Field(ge=1, le=5, allow_inf_nan=False)]
Eligibility = Literal["eligible", "ineligible", "requires_verification"]
Recommendation = Literal["strong_apply", "apply", "consider", "skip", "verify_first"]


class ScreeningPolicy(Model):
    weights: dict[WeightedDimension, Annotated[int, Field(ge=0, le=100)]] = Field(default_factory=lambda: {
        "skills": 35, "experience": 20, "seniority": 15, "domain": 10, "preferred": 10, "location": 10,
    })
    strong_apply: Rating = 4.5
    apply: Rating = 4.0
    consider: Rating = 3.5
    minimum: Rating = 3.5

    @model_validator(mode="after")
    def valid_policy(self):
        if len(self.weights) != 6 or sum(self.weights.values()) != 100:
            raise ValueError("Set all six dimension weights and make them total 100%.")
        if not self.consider < self.apply < self.strong_apply:
            raise ValueError("Thresholds must increase from Consider to Apply to Strong Apply.")
        return self


class ScreenRequirement(Model):
    id: str
    label: str
    quote: str
    importance: Literal["mandatory", "preferred", "unclear"]
    dimension: Dimension
    evidence_ids: list[UUID]
    status: Literal["matched", "partial", "missing", "unknown"]
    score: Rating | None
    explanation: str
    confidence: Literal["high", "medium", "low"]


class DimensionScore(Model):
    dimension: Dimension
    score: Rating | None
    possible_score: tuple[Rating, Rating] | None = None
    applicable: bool
    evidence_coverage: int = Field(ge=0, le=100)


class EligibilityCheck(Model):
    kind: str
    state: Eligibility
    requirement_id: str | None = None
    explanation: str
    question: str | None = None


class ScreeningResult(Model):
    profile_revision: UUID
    rubric_version: str
    model: str
    prompt_version: str
    policy: ScreeningPolicy
    score: Rating | None
    possible_score: tuple[Rating, Rating] | None
    evidence_coverage: int = Field(ge=0, le=100)
    eligibility: Eligibility
    recommendation: Recommendation
    dimensions: list[DimensionScore]
    requirements: list[ScreenRequirement]
    checks: list[EligibilityCheck]
    questions: list[str]
    sponsorship: VisaStatus
    market_id: str | None = None


class ScreeningDecisionInput(Model):
    screening_id: UUID
    decision: Literal["skip", "override_apply", "override_skip"]
    reason: Short = ""


class ScreeningDecision(ScreeningDecisionInput):
    id: UUID
    decided_at: datetime


class ScreeningSnapshot(Model):
    id: UUID
    application_id: UUID
    captured_at: datetime
    posting: Job
    description_version: str
    market_preferences: dict | None
    result: ScreeningResult


class ScreeningView(Model):
    result: ScreeningResult
    snapshot_id: UUID | None = None
    decision: ScreeningDecision | None = None


class ScreeningHistoryEntry(Model):
    snapshot: ScreeningSnapshot
    decisions: list[ScreeningDecision]
    is_current: bool | None = None


class ApplicationSnapshot(Model):
    application_id: UUID
    captured_at: datetime
    posting: Job
    sponsorship_status: VisaStatus
    match_score: int | None
    priority: Literal["S", "A", "B", "C"] | None
    profile_revision: UUID | None
    scoring: ScoreContext | None
    resume_id: UUID | None
    experiment_group: str | None = None
    market_name: str | None = None
    market_preferences: dict | None = None
    screening_id: UUID | None = None
    screening_decision: ScreeningDecision | None = None
    job_family: FamilyClassification | None = None
    job_level: LevelClassification | None = None


class Requirement(Model):
    label: str
    quote: str
    kind: Literal["skill", "hard_condition"]
    importance: Literal["required", "preferred", "core", "unspecified"] = "unspecified"


class Requirements(Model):
    items: list[Requirement]


class LineSection(Model):
    index: int
    section: Section


class ResumeSections(Model):
    items: list[LineSection]


class Finding(Model):
    label: str
    job_quote: str
    status: Literal["matched", "gap", "review"]
    hard: bool
    evidence: list[Evidence]
    importance: Literal["mandatory", "preferred", "unclear"] = "unclear"


class EvidenceCitation(Model):
    evidence_index: int
    quote: str


class EvidenceMatch(Model):
    requirement_index: int
    citations: list[EvidenceCitation]


class EvidenceMatches(Model):
    items: list[EvidenceMatch]


class Sponsorship(Model):
    status: VisaStatus
    quotes: list[str]


class Analysis(Model):
    profile_revision: UUID
    score: int | None
    priority: Literal["S", "A", "B", "C"]
    reasons: list[str]
    sponsorship: Sponsorship
    findings: list[Finding]
    screening: ScreeningResult | None = None
    review_key: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")] | None = None


class ResumeReviewBinding(Model):
    analysis_key: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
    version: int = Field(ge=0)


class ResumeReviewDraft(ResumeReviewBinding):
    profile_revision: UUID
    decisions: dict[Annotated[int, Field(ge=0, lt=120)], UUID | None] = Field(default_factory=dict, max_length=120)
    omitted_evidence_ids: list[UUID] = Field(default_factory=list, max_length=300)


class ResumeReview(Model):
    analysis: Analysis
    draft: ResumeReviewDraft


@dataclass(frozen=True)
class AnalysisRun:
    job: Job
    result: Analysis
    scoring: ScoreContext
    cache_key: str
    cached: bool
    extracted: tuple[str, Requirements] | None
    market_preferences: dict | None = None


class ExportSelection(Model):
    profile_revision: UUID
    evidence_ids: list[UUID] = Field(max_length=300)
    omitted_evidence_ids: list[UUID] = Field(default_factory=list, max_length=300)
    application_id: UUID | None = None
    review: ResumeReviewBinding | None = None
