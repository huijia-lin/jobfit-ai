"""Local opt-in experiment for the generic versus tailored resume strategy."""
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from math import sqrt
from secrets import randbelow
from typing import TYPE_CHECKING, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Response

from .assistance import ApplicationConflict
from .models import Model, SavedJob, Section, Stage
from .resumes import render_resume
from .tracking import normalized_company, normalized_req

if TYPE_CHECKING:
    from .store import Store

EXPERIMENT = "generic-vs-tailored-v1"
WINDOW_DAYS = 30
ResumeArm = Literal["generic", "tailored"]
SubmittedVariant = Literal["generic", "tailored", "other", "unknown"]
ARMS: tuple[ResumeArm, ResumeArm] = ("generic", "tailored")
DOCX_MEDIA = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

SCHEMA = """
CREATE TABLE IF NOT EXISTS resume_experiment_assignments (
    application_id TEXT PRIMARY KEY REFERENCES applications(id) ON DELETE CASCADE,
    requisition_key TEXT UNIQUE,
    url_key TEXT UNIQUE,
    assigned_at TEXT NOT NULL,
    arm TEXT NOT NULL CHECK (arm IN ('generic', 'tailored')),
    market_id TEXT,
    category TEXT,
    baseline_match_score INTEGER,
    generic_resume_id TEXT REFERENCES resumes(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS resume_experiment_submissions (
    sequence INTEGER PRIMARY KEY,
    application_id TEXT NOT NULL REFERENCES resume_experiment_assignments(application_id) ON DELETE CASCADE,
    recorded_at TEXT NOT NULL,
    variant TEXT NOT NULL CHECK (variant IN ('generic', 'tailored', 'other', 'unknown')),
    resume_id TEXT REFERENCES resumes(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS resume_experiment_submission_history
    ON resume_experiment_submissions (application_id, sequence DESC);
"""


class EnrollExperiment(Model):
    confirmed_eligible_and_intend_to_apply: Literal[True]


class ExperimentSubmission(Model):
    variant: SubmittedVariant
    resume_id: UUID | None = None


class RecordedSubmission(ExperimentSubmission):
    recorded_at: datetime


class ResumeVersion(Model):
    id: UUID
    variant: ResumeArm
    generated_at: datetime | None = None


class ExperimentAssignment(Model):
    experiment: Literal["generic-vs-tailored-v1"] = EXPERIMENT
    assigned_at: datetime
    arm: ResumeArm
    market_id: str | None
    category: str | None
    baseline_match_score: int | None
    generic_resume_id: UUID | None
    submission: RecordedSubmission | None
    versions: list[ResumeVersion]


class ArmResults(Model):
    arm: ResumeArm
    enrolled: int
    pending: int
    matured: int
    submitted: int
    interviews: int
    followed_assignment: int
    unknown_submitted_variant: int
    interview_rate: float | None


class ExperimentReport(Model):
    experiment: Literal["generic-vs-tailored-v1"] = EXPERIMENT
    observation_days: int = WINDOW_DAYS
    arms: list[ArmResults]
    lift: float | None
    confidence_interval: tuple[float, float] | None


@dataclass(frozen=True)
class Observation:
    arm: ResumeArm
    assigned_at: datetime
    submitted_at: datetime | None
    first_interview_at: datetime | None
    recorded_variant: SubmittedVariant | None = None


def wilson_interval(successes: int, total: int) -> tuple[float, float]:
    z = 1.959963984540054
    rate = successes / total
    denominator = 1 + z**2 / total
    center = (rate + z**2 / (2 * total)) / denominator
    margin = z * sqrt((rate * (1 - rate) + z**2 / (4 * total)) / total) / denominator
    return max(0.0, center - margin), min(1.0, center + margin)


def summarize(observations: list[Observation], as_of: datetime) -> ExperimentReport:
    arms = []
    for arm in ARMS:
        cohort = [item for item in observations if item.arm == arm]
        matured = [item for item in cohort if item.assigned_at + timedelta(days=WINDOW_DAYS) <= as_of]
        submitted = [item for item in matured if item.submitted_at is not None
                     and item.assigned_at <= item.submitted_at <= item.assigned_at + timedelta(days=WINDOW_DAYS)]
        interviews = sum(item.first_interview_at is not None
                         and item.submitted_at <= item.first_interview_at <= item.assigned_at + timedelta(days=WINDOW_DAYS)
                         for item in submitted)
        arms.append(ArmResults(
            arm=arm, enrolled=len(cohort), pending=len(cohort) - len(matured), matured=len(matured),
            submitted=len(submitted), interviews=interviews,
            followed_assignment=sum(item.recorded_variant == arm for item in submitted),
            unknown_submitted_variant=sum(item.recorded_variant in {None, "unknown"} for item in submitted),
            interview_rate=interviews / len(matured) if matured else None,
        ))
    control, treatment = arms
    lift, interval = None, None
    if control.interview_rate is not None and treatment.interview_rate is not None:
        p0, p1 = control.interview_rate, treatment.interview_rate
        low0, high0 = wilson_interval(control.interviews, control.matured)
        low1, high1 = wilson_interval(treatment.interviews, treatment.matured)
        lift = p1 - p0
        # Newcombe's interval combines the two Wilson score intervals without a pooled variance.
        interval = (max(-1.0, lift - sqrt((p1 - low1)**2 + (high0 - p0)**2)),
                    min(1.0, lift + sqrt((high1 - p1)**2 + (p0 - low0)**2)))
    return ExperimentReport(arms=arms, lift=lift, confidence_interval=interval)


def posting_keys(record: SavedJob) -> tuple[str | None, str | None]:
    company, requisition = normalized_company(record.company), normalized_req(record.requisition_id)
    req_key = sha256((company + "\0" + requisition).encode()).hexdigest() if company and requisition else None
    url_key = sha256(record.canonical_url.encode()).hexdigest() if record.canonical_url else None
    return req_key, url_key


def assigned_arm(connection, identifier: UUID) -> ResumeArm | None:
    row = connection.execute("SELECT arm FROM resume_experiment_assignments WHERE application_id = ?",
                             (str(identifier),)).fetchone()
    return row[0] if row else None


def check_posting_identity(connection, current: SavedJob, revised: SavedJob):
    if posting_keys(current) != posting_keys(revised) and assigned_arm(connection, current.id):
        raise ApplicationConflict("This application is enrolled in the resume experiment. Its posting identifiers are fixed.")


def latest_submission(connection, identifier: UUID) -> RecordedSubmission | None:
    row = connection.execute(
        "SELECT variant, resume_id, recorded_at FROM resume_experiment_submissions WHERE application_id = ? "
        "ORDER BY sequence DESC LIMIT 1", (str(identifier),),
    ).fetchone()
    return RecordedSubmission(variant=row[0], resume_id=row[1], recorded_at=row[2]) if row else None


def resume_versions(connection, identifier: UUID, generic_id: str | None) -> list[ResumeVersion]:
    rows = connection.execute("""
        SELECT r.id, MAX(e.occurred_at)
        FROM resumes AS r
        LEFT JOIN application_events AS e ON e.application_id = r.application_id
            AND e.kind = 'resume_generated' AND json_extract(e.details, '$.resume_id') = r.id
        WHERE r.application_id = ?
        GROUP BY r.id
        ORDER BY MAX(e.occurred_at) DESC, r.id
    """, (str(identifier),))
    return [ResumeVersion(id=key, variant="generic" if key == generic_id else "tailored", generated_at=timestamp)
            for key, timestamp in rows]


def read_assignment(connection, identifier: UUID) -> ExperimentAssignment | None:
    row = connection.execute("""
        SELECT assigned_at, arm, market_id, category, baseline_match_score, generic_resume_id
        FROM resume_experiment_assignments WHERE application_id = ?
    """, (str(identifier),)).fetchone()
    if row is None:
        return None
    return ExperimentAssignment(
        assigned_at=row[0], arm=row[1], market_id=row[2], category=row[3], baseline_match_score=row[4],
        generic_resume_id=row[5], submission=latest_submission(connection, identifier),
        versions=resume_versions(connection, identifier, row[5]),
    )


def enrollment_conflict(connection, record: SavedJob, keys: tuple[str | None, str | None]) -> bool:
    req_key, url_key = keys
    existing = connection.execute("""
        SELECT 1 FROM resume_experiment_assignments WHERE requisition_key = ? OR url_key = ?
    """, (req_key, url_key)).fetchone()
    if existing:
        return True
    # A manually recorded application may not have been enrolled in this experiment.
    for payload, in connection.execute("""
        SELECT payload FROM applications WHERE id != ? AND json_extract(payload, '$.applied_at') IS NOT NULL
    """, (str(record.id),)):
        other_req, other_url = posting_keys(SavedJob.model_validate_json(payload))
        if (req_key and req_key == other_req) or (url_key and url_key == other_url):
            return True
    return False


def experiment_router(store: "Store") -> APIRouter:
    router = APIRouter(prefix="/api")

    def application(connection, identifier):
        record = store.get_application(connection, identifier)
        if not record:
            raise HTTPException(404, "Application not found.")
        return record

    def require_assignment(connection, identifier):
        assignment = read_assignment(connection, identifier)
        if not assignment:
            raise HTTPException(404, "This posting is not enrolled in the resume experiment.")
        return assignment

    @router.get("/jobs/{identifier}/resume-experiment")
    def get_assignment(identifier: UUID) -> ExperimentAssignment | None:
        with store.connect() as connection:
            connection.execute("BEGIN")
            application(connection, identifier)
            return read_assignment(connection, identifier)

    @router.post("/jobs/{identifier}/resume-experiment")
    def enroll(identifier: UUID, _consent: EnrollExperiment) -> ExperimentAssignment:
        with store.connect(write=True) as connection:
            record = application(connection, identifier)
            existing = read_assignment(connection, identifier)
            if existing:
                return existing
            if record.applied_at or record.stage not in {Stage.DISCOVERED, Stage.SAVED, Stage.RESUME_GENERATED} or (
                record.application_packet and record.application_packet.state == "awaiting_confirmation"
            ):
                raise ApplicationConflict("Enroll a job you intend to apply to before approving a submission or applying.")
            keys = posting_keys(record)
            if not any(keys):
                raise ApplicationConflict("Save a posting URL or a company and requisition ID before enrolling.")
            if enrollment_conflict(connection, record, keys):
                raise ApplicationConflict("This requisition is already enrolled or recorded as applied.")
            profile = store.read_profile(connection)
            if not profile or not any(fact.section != Section.CONTACT for fact in profile.facts):
                raise ApplicationConflict("Confirm a profile with resume evidence before enrolling.")
            now, resume_id = datetime.now(UTC), uuid4()
            arm = ARMS[randbelow(len(ARMS))]
            generic = render_resume(profile, set()).getvalue()
            connection.execute("INSERT INTO resumes VALUES (?, ?, ?)", (str(resume_id), str(identifier), generic))
            connection.execute("""
                INSERT INTO resume_experiment_assignments
                (application_id, requisition_key, url_key, assigned_at, arm, market_id, category, baseline_match_score,
                 generic_resume_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (str(identifier), *keys, now.isoformat(), arm, record.market_id, record.category, record.score, str(resume_id)))
            store.append_event(connection, identifier, "resume_generated", now, "system",
                               {"resume_id": str(resume_id), "trigger": "resume_experiment_generic"})
            return require_assignment(connection, identifier)

    @router.get("/jobs/{identifier}/resume-experiment/generic-resume")
    def generic_resume(identifier: UUID):
        with store.connect() as connection:
            row = connection.execute("""
                SELECT document FROM resume_experiment_assignments AS a
                JOIN resumes AS r ON r.id = a.generic_resume_id WHERE a.application_id = ?
            """, (str(identifier),)).fetchone()
            if not row:
                raise HTTPException(404, "No generic Word resume is available for this experiment assignment.")
            return Response(row[0], media_type=DOCX_MEDIA,
                            headers={"Content-Disposition": 'attachment; filename="jobfit-generic-resume.docx"'})

    @router.post("/jobs/{identifier}/resume-experiment/submission")
    def record_submission(identifier: UUID, recorded: ExperimentSubmission) -> ExperimentAssignment:
        with store.connect(write=True) as connection:
            record = application(connection, identifier)
            assignment = require_assignment(connection, identifier)
            if not record.applied_at:
                raise ApplicationConflict("Mark the application as applied after submitting it, then confirm the resume used.")
            if recorded.resume_id and not any(item.id == recorded.resume_id and item.variant == recorded.variant
                                              for item in assignment.versions):
                raise ApplicationConflict("Select a saved resume version that matches the reported variant.")
            prior = assignment.submission
            if prior and (prior.variant, prior.resume_id) == (recorded.variant, recorded.resume_id):
                return assignment
            connection.execute("""
                INSERT INTO resume_experiment_submissions (application_id, recorded_at, variant, resume_id)
                VALUES (?, ?, ?, ?)
            """, (str(identifier), datetime.now(UTC).isoformat(), recorded.variant,
                  str(recorded.resume_id) if recorded.resume_id else None))
            return require_assignment(connection, identifier)

    @router.get("/experiments/resume-strategy")
    def report(market_id: str | None = Query(default=None, max_length=40)) -> ExperimentReport:
        with store.connect() as connection:
            rows = connection.execute("""
                SELECT a.arm, a.assigned_at, json_extract(j.payload, '$.applied_at'), (
                    SELECT MIN(e.occurred_at) FROM application_events AS e
                    WHERE e.application_id = a.application_id AND e.kind = 'interview_invited'
                    AND julianday(e.occurred_at) >= julianday(json_extract(j.payload, '$.applied_at'))
                ), (
                    SELECT s.variant FROM resume_experiment_submissions AS s
                    WHERE s.application_id = a.application_id ORDER BY s.sequence DESC LIMIT 1
                )
                FROM resume_experiment_assignments AS a JOIN applications AS j ON j.id = a.application_id
                WHERE ? IS NULL OR a.market_id = ?
            """, (market_id, market_id))
            observations = [Observation(arm, datetime.fromisoformat(assigned),
                                        datetime.fromisoformat(applied) if applied else None,
                                        datetime.fromisoformat(interview) if interview else None, variant)
                            for arm, assigned, applied, interview, variant in rows]
        return summarize(observations, datetime.now(UTC))

    return router
