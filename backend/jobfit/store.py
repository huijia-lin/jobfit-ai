import os
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from json import dumps, loads
from pathlib import Path
from uuid import UUID, uuid4

from .assistance import ApplicationConflict, ready_for_preparation, validate_receipt
from .data_health import conflicting_receipt, receipt_warning
from .experiments import SCHEMA as EXPERIMENT_SCHEMA, ResumeArm, assigned_arm, check_posting_identity
from .interview_prep import SCHEMA as INTERVIEW_SCHEMA
from .interview_research import SCHEMA as RESEARCH_SCHEMA
from .matching import sponsorship
from .markets import DEFAULT_MARKETS, Market, MarketPreferences, locate_market
from .models import (
    AddedEvidence, Analysis, AnalysisRun, ApplicationEvent, ApplicationInput, ApplicationSnapshot, ConfirmEvidence, ConfirmProfile, Duplicate, Evidence,
    ApplicationPacket, ApplicationReceipt, Job, ManualEvent, Profile, Requirements, SavedJob, ScoreContext, Stage, StartApplication,
    ExportSelection, ResumeReview, ResumeReviewDraft, ScreeningDecision, ScreeningDecisionInput, ScreeningHistoryEntry, ScreeningPolicy,
    ScreeningResult, ScreeningSnapshot, ScreeningView, Section,
)
from .resumes import render_resume
from .retrieval_review import SCHEMA as REVIEW_SCHEMA
from .screening import RUBRIC_VERSION
from .tracking import canonical_url, description_hash, duplicate, enrich

INTERVIEW_STAGES = {Stage.INTERVIEWING, Stage.FINAL_INTERVIEW}
STAGE_EVENTS = {
    Stage.RECRUITER_SCREEN: "recruiter_response_received",
    Stage.INTERVIEWING: "interview_invited",
    Stage.FINAL_INTERVIEW: "interview_progressed",
    Stage.REJECTED: "rejection_received",
    Stage.OFFER: "offer_received",
}


class DuplicateApplication(Exception):
    def __init__(self, result: Duplicate):
        self.result = result


class Store:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connect(self, *, write: bool = False):
        connection = sqlite3.connect(self.path)
        try:
            connection.execute("PRAGMA secure_delete = ON")
            connection.execute("PRAGMA foreign_keys = ON")
            with connection:
                if write:
                    connection.execute("BEGIN IMMEDIATE")
                yield connection
        finally:
            connection.close()

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.close(os.open(self.path, os.O_CREAT | os.O_RDONLY, 0o600))
        with self.connect() as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS profile (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS applications (
                    id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS resumes (
                    id TEXT PRIMARY KEY,
                    application_id TEXT NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
                    document BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS analysis_cache (
                    cache_key TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS resume_reviews (
                    application_id TEXT PRIMARY KEY REFERENCES applications(id) ON DELETE CASCADE,
                    analysis_key TEXT NOT NULL REFERENCES analysis_cache(cache_key) ON DELETE CASCADE,
                    payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS resume_reviews_by_analysis ON resume_reviews (analysis_key);
                CREATE TABLE IF NOT EXISTS requirements_cache (
                    cache_key TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS duplicate_checks (
                    day TEXT NOT NULL,
                    identity TEXT NOT NULL,
                    result TEXT NOT NULL,
                    PRIMARY KEY (day, identity)
                );
                CREATE TABLE IF NOT EXISTS application_events (
                    id TEXT PRIMARY KEY,
                    application_id TEXT REFERENCES applications(id) ON DELETE CASCADE,
                    kind TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    source TEXT NOT NULL,
                    details TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS events_by_application
                    ON application_events (application_id, occurred_at);
                CREATE INDEX IF NOT EXISTS verified_receipt_events
                    ON application_events (occurred_at, application_id)
                    WHERE kind = 'application_submitted' AND source = 'browser_receipt';
                CREATE TABLE IF NOT EXISTS health_counters (
                    signal TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    bucket_start INTEGER NOT NULL,
                    count INTEGER NOT NULL,
                    PRIMARY KEY (signal, subject, bucket_start)
                );
                CREATE TABLE IF NOT EXISTS health_alerts (
                    id TEXT PRIMARY KEY,
                    rule TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    state TEXT NOT NULL,
                    first_seen TEXT NOT NULL,
                    last_seen TEXT NOT NULL,
                    resolved_at TEXT,
                    count INTEGER NOT NULL,
                    application_id TEXT REFERENCES applications(id) ON DELETE CASCADE,
                    related_application_id TEXT REFERENCES applications(id) ON DELETE CASCADE,
                    missing_years TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS health_feedback (
                    sequence INTEGER PRIMARY KEY,
                    alert_id TEXT NOT NULL REFERENCES health_alerts(id) ON DELETE CASCADE,
                    state TEXT NOT NULL,
                    recorded_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS application_snapshots (
                    id TEXT PRIMARY KEY,
                    application_id TEXT NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
                    captured_at TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS snapshots_by_application
                    ON application_snapshots (application_id, captured_at);
                CREATE TABLE IF NOT EXISTS application_scoring (
                    application_id TEXT PRIMARY KEY REFERENCES applications(id) ON DELETE CASCADE,
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS screening_policy (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS screening_snapshots (
                    id TEXT PRIMARY KEY,
                    application_id TEXT NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
                    captured_at TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS screenings_by_application ON screening_snapshots (application_id, captured_at);
                CREATE TABLE IF NOT EXISTS screening_decisions (
                    id TEXT PRIMARY KEY,
                    screening_id TEXT NOT NULL REFERENCES screening_snapshots(id) ON DELETE CASCADE,
                    decided_at TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS decisions_by_screening ON screening_decisions (screening_id, decided_at);
                CREATE TABLE IF NOT EXISTS markets (
                    id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS h1b_datasets (
                    fiscal_year INTEGER PRIMARY KEY,
                    complete_year INTEGER NOT NULL,
                    imported_at TEXT NOT NULL,
                    employer_rows INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS h1b_employers (
                    fiscal_year INTEGER NOT NULL REFERENCES h1b_datasets(fiscal_year) ON DELETE CASCADE,
                    name_key TEXT NOT NULL,
                    base_key TEXT NOT NULL,
                    tax_suffix TEXT NOT NULL,
                    name TEXT NOT NULL,
                    states TEXT NOT NULL,
                    initial_approval INTEGER,
                    initial_denial INTEGER,
                    continuing_approval INTEGER,
                    continuing_denial INTEGER,
                    has_decisions INTEGER NOT NULL,
                    PRIMARY KEY (fiscal_year, name_key, tax_suffix)
                );
                CREATE INDEX IF NOT EXISTS h1b_employers_by_name ON h1b_employers (base_key, fiscal_year);
                CREATE TABLE IF NOT EXISTS gmail_connection (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    generation TEXT NOT NULL,
                    account_key TEXT NOT NULL,
                    refresh_token TEXT NOT NULL,
                    connected_at TEXT NOT NULL,
                    checked_at TEXT,
                    last_error TEXT
                );
                CREATE TABLE IF NOT EXISTS gmail_invitations (
                    id TEXT PRIMARY KEY,
                    message_key TEXT NOT NULL UNIQUE,
                    subject TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    state TEXT NOT NULL CHECK (state IN ('pending', 'linked', 'dismissed')),
                    application_id TEXT REFERENCES applications(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS gmail_invitations_by_application ON gmail_invitations (application_id);
            """)
            connection.executescript(EXPERIMENT_SCHEMA)
            connection.executescript(REVIEW_SCHEMA)
            connection.executescript(INTERVIEW_SCHEMA)
            connection.executescript(RESEARCH_SCHEMA)
        with self.connect(write=True) as connection:
            for market in DEFAULT_MARKETS:
                connection.execute("INSERT OR IGNORE INTO markets VALUES (?, ?)", (market.id, market.model_dump_json()))
            columns = {row[1] for row in connection.execute("PRAGMA table_info(duplicate_checks)")}
            if "market_id" not in columns:
                connection.execute("ALTER TABLE duplicate_checks ADD COLUMN market_id TEXT")
            legacy = connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'jobs' AND type = 'table'").fetchone()
            if legacy:
                for identifier, payload, stage, created in connection.execute("SELECT id, payload, stage, created_at FROM jobs"):
                    job = self.market_job(connection, ApplicationInput.model_validate_json(payload))
                    timestamp = datetime.fromisoformat(created)
                    updated_stage = {"interview": Stage.INTERVIEWING, "closed": Stage.WITHDRAWN}.get(stage, stage)
                    record = self.new_application(job, UUID(identifier), timestamp, Stage(updated_stage))
                    record.interviewed = stage == "interview"
                    self.write_application(connection, record)
                connection.execute("DROP TABLE jobs")

    def profile(self) -> Profile | None:
        with self.connect() as connection:
            return self.read_profile(connection)

    @staticmethod
    def read_profile(connection: sqlite3.Connection) -> Profile | None:
        row = connection.execute("SELECT payload FROM profile WHERE singleton = 1").fetchone()
        return Profile.model_validate_json(row[0]) if row else None

    @staticmethod
    def write_profile(connection: sqlite3.Connection, profile: Profile):
        connection.execute(
            "INSERT INTO profile VALUES (1, ?) ON CONFLICT(singleton) DO UPDATE SET payload = excluded.payload",
            (profile.model_dump_json(),),
        )
        connection.execute("DELETE FROM analysis_cache WHERE cache_key NOT IN (SELECT analysis_key FROM resume_reviews)")

    def save_profile(self, draft: ConfirmProfile) -> Profile:
        profile = Profile(
            revision=uuid4(),
            needs_sponsorship=draft.needs_sponsorship,
            facts=[Evidence(id=uuid4(), **fact.model_dump()) for fact in draft.facts],
        )
        with self.connect(write=True) as connection:
            connection.execute("DELETE FROM resume_reviews")
            self.write_profile(connection, profile)
        return profile

    def add_evidence(self, draft: ConfirmEvidence) -> AddedEvidence | None:
        with self.connect(write=True) as connection:
            profile = self.read_profile(connection)
            if profile is None or profile.revision != draft.profile_revision:
                return None
            existing = next((
                fact for fact in profile.facts
                if fact.section == draft.fact.section and fact.text == draft.fact.text
            ), None)
            if existing:
                return AddedEvidence(profile=profile, evidence=existing)
            if len(profile.facts) >= 300:
                raise ValueError("The profile has 300 entries. Remove an entry before adding another.")
            evidence = Evidence(id=uuid4(), **draft.fact.model_dump())
            profile = profile.model_copy(update={"revision": uuid4(), "facts": [*profile.facts, evidence]})
            self.write_profile(connection, profile)
            connection.execute("UPDATE resume_reviews SET payload = json_set(payload, '$.profile_revision', ?)",
                               (str(profile.revision),))
            return AddedEvidence(profile=profile, evidence=evidence)

    def delete_profile(self):
        with self.connect(write=True) as connection:
            connection.execute("DELETE FROM profile")
            connection.execute("DELETE FROM analysis_cache")
            connection.execute("DELETE FROM resumes")
            connection.execute("DELETE FROM application_scoring")
            connection.execute("DELETE FROM screening_snapshots")
            connection.execute("DELETE FROM application_events WHERE kind = 'screening_decision'")
            connection.execute("UPDATE application_snapshots SET payload = json_remove(payload, '$.screening_id', '$.screening_decision')")
            for market in self.market_records(connection):
                market.preferences = MarketPreferences()
                connection.execute("UPDATE markets SET payload = ? WHERE id = ?", (market.model_dump_json(), market.id))
            for record in self.records(connection):
                if record.resume_id or record.application_packet or record.score is not None or record.priority:
                    self.write_application(connection, record.model_copy(update={
                        "resume_id": None, "application_packet": None, "score": None, "priority": None,
                        "updated_at": datetime.now(UTC),
                    }))

    @staticmethod
    def records(connection: sqlite3.Connection) -> list[SavedJob]:
        return sorted(
            [SavedJob.model_validate_json(row[0]) for row in connection.execute("SELECT payload FROM applications")],
            key=lambda record: record.discovered_at, reverse=True,
        )

    @staticmethod
    def get_application(connection: sqlite3.Connection, identifier: UUID) -> SavedJob | None:
        row = connection.execute("SELECT payload FROM applications WHERE id = ?", (str(identifier),)).fetchone()
        return SavedJob.model_validate_json(row[0]) if row else None

    @staticmethod
    def write_application(connection: sqlite3.Connection, record: SavedJob):
        connection.execute(
            "INSERT INTO applications VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET payload = excluded.payload",
            (str(record.id), record.model_dump_json(exclude={"draft_needs_update", "job_family", "job_level"})),
        )

    @staticmethod
    def new_application(job: ApplicationInput, identifier: UUID, now: datetime, stage: Stage) -> SavedJob:
        return SavedJob(
            **job.model_dump(), id=identifier, stage=stage, discovered_at=now, updated_at=now,
            canonical_url=canonical_url(str(job.url)) if job.url else None,
            sponsorship_status=sponsorship(job.description).status,
        )

    def jobs(self) -> list[SavedJob]:
        with self.connect() as connection:
            connection.execute("BEGIN")
            invitations: dict[str, list[datetime]] = {}
            for application_id, received in connection.execute(
                "SELECT application_id, received_at FROM gmail_invitations WHERE state = 'linked' ORDER BY received_at"
            ):
                invitations.setdefault(application_id, []).append(datetime.fromisoformat(received))
            profile_revision = self.profile_revision(connection)
            return [self.with_draft_status(connection, self.with_interviews(record, invitations.get(str(record.id), [])),
                                           profile_revision) for record in self.records(connection)]

    def view_application(self, record: SavedJob) -> SavedJob:
        with self.connect() as connection:
            connection.execute("BEGIN")
            invites = connection.execute(
                "SELECT received_at FROM gmail_invitations WHERE application_id = ? AND state = 'linked' ORDER BY received_at",
                (str(record.id),),
            )
            record = self.with_interviews(record, [datetime.fromisoformat(row[0]) for row in invites])
            return self.with_draft_status(connection, record, self.profile_revision(connection))

    def with_draft_status(self, connection, record: SavedJob, profile_revision: UUID | None) -> SavedJob:
        record.draft_needs_update = self.draft_issue(connection, record, profile_revision) is not None
        return record

    def draft_issue(self, connection, record: SavedJob, profile_revision: UUID | None) -> str | None:
        packet = record.application_packet
        if not packet or packet.state != "draft_ready":
            return None
        if packet.profile_revision != profile_revision:
            return "Your profile changed. Analyze the posting again to refresh the draft."
        row = connection.execute("SELECT payload FROM screening_snapshots WHERE id = ? AND application_id = ?",
                                 (str(packet.screening_id), str(record.id))).fetchone() if packet.screening_id else None
        snapshot = ScreeningSnapshot.model_validate_json(row[0]) if row else None
        if (record.priority not in {"A", "S"} or not snapshot
                or not self.saved_screening_is_current(connection, record, snapshot, profile_revision)):
            return "Screening inputs changed. Analyze the posting again to refresh the prepared draft."
        if not self.matches_resume_review(connection, record.id, packet):
            return "The resume review changed. Export the latest reviewed Word file first."
        return None

    @staticmethod
    def with_interviews(record: SavedJob, received: list[datetime]) -> SavedJob:
        if not received:
            return record
        updates = {"interviewed": True}
        if (
            record.stage in {Stage.SAVED, Stage.DISCOVERED, Stage.RESUME_GENERATED, Stage.APPLIED, Stage.RECRUITER_SCREEN}
            and (record.status_changed_at is None or received[-1] >= record.status_changed_at)
        ):
            updates["stage"] = Stage.INTERVIEWING
        arrived = next((date for date in received if record.applied_at and date >= record.applied_at), None)
        if arrived and (
            not record.first_response_at or arrived < record.first_response_at
        ):
            updates["first_response_at"] = arrived
        return record.model_copy(update=updates)

    @staticmethod
    def market_records(connection) -> list[Market]:
        return [Market.model_validate_json(row[0]) for row in connection.execute("SELECT payload FROM markets ORDER BY id")]

    def markets(self) -> list[Market]:
        with self.connect() as connection:
            return self.market_records(connection)

    def save_market(self, market: Market) -> Market:
        with self.connect(write=True) as connection:
            existing = next((item for item in self.market_records(connection) if item.id == market.id), None)
            if existing and existing.country_code != market.country_code:
                raise ValueError("Choose a new market ID when changing the country code.")
            connection.execute(
                "INSERT INTO markets VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET payload = excluded.payload",
                (market.id, market.model_dump_json()),
            )
        return market

    def market_job[Input: Job](self, connection, job: Input) -> Input:
        return locate_market(enrich(job), self.market_records(connection))

    def job_context(self, job: Job) -> tuple[Job, Market | None]:
        markets = self.markets()
        job = locate_market(enrich(job), markets)
        return job, next((market for market in markets if market.id == job.market_id), None)

    def screening_input(self, job: Job, identifier: UUID) -> Job | None:
        with self.connect() as connection:
            connection.execute("BEGIN")
            record = self.get_application(connection, identifier)
            if record is None:
                return None
            stored = self.posting(record)
            # Older clients may omit tracking metadata from the analysis request.
            candidate = stored.model_copy(update=job.model_dump(include=job.model_fields_set))
            if self.market_job(connection, stored) != self.market_job(connection, candidate):
                raise ApplicationConflict("Save the updated posting before attaching a screening result.")
            return candidate

    def application_market(self, identifier: UUID) -> Market | None:
        with self.connect() as connection:
            record = self.get_application(connection, identifier)
            return next((item for item in self.market_records(connection) if record and item.id == record.market_id), None)

    def add_job(self, job: ApplicationInput, stage: Stage) -> SavedJob:
        with self.connect(write=True) as connection:
            job = self.market_job(connection, job)
            match = duplicate(job, self.records(connection))
            if match.result in {"already_applied", "previously_saved"}:
                raise DuplicateApplication(match)
            record = self.new_application(job, uuid4(), datetime.now(UTC), stage)
            self.write_application(connection, record)
        return record

    def update_job(self, identifier: UUID, job: ApplicationInput) -> SavedJob | None:
        with self.connect(write=True) as connection:
            current = self.get_application(connection, identifier)
            if current is None:
                return None
            overrides = {key: getattr(current, key) for key in ("job_family_override", "job_level_override")
                         if key not in job.model_fields_set}
            if overrides:
                job = job.model_copy(update=overrides)
            record = self.new_application(self.market_job(connection, job), identifier, current.discovered_at, current.stage)
            check_posting_identity(connection, current, record)
            changed = any(getattr(record, field) != getattr(current, field) for field in Job.model_fields)
            packet = current.application_packet
            if changed and packet and packet.state == "awaiting_confirmation":
                raise ApplicationConflict("Resolve the pending submission before editing the posting.")
            if changed and packet and packet.state == "draft_ready":
                self.remove_packet_draft(connection, current)
            if changed:
                connection.execute("DELETE FROM resume_reviews WHERE application_id = ?", (str(identifier),))
            record.application_packet = current.application_packet
            record.applied_at = current.applied_at
            record.updated_at = datetime.now(UTC)
            record.resume_id = current.resume_id
            record.interviewed = current.interviewed
            record.first_response_at = current.first_response_at
            record.offered_at = current.offered_at
            record.status_changed_at = current.status_changed_at
            record.intake_review = current.intake_review
            if record.description == current.description and record.market_id == current.market_id:
                record.score, record.priority = current.score, current.priority
            else:
                connection.execute("DELETE FROM application_scoring WHERE application_id = ?", (str(identifier),))
            self.write_application(connection, record)
            return record

    def set_stage(self, identifier: UUID, stage: Stage, *, explicit_applied: bool = False) -> SavedJob | None:
        with self.connect(write=True) as connection:
            record = self.get_application(connection, identifier)
            if record is None:
                return None
            now = datetime.now(UTC)
            previous_stage = record.stage
            if explicit_applied and record.applied_at is None:
                self.record_submission(connection, record, now)
            if not explicit_applied or record.stage in {Stage.DISCOVERED, Stage.SAVED, Stage.RESUME_GENERATED, Stage.APPLIED}:
                record.stage = stage
                record.status_changed_at = now
            if stage in INTERVIEW_STAGES:
                record.interviewed = True
            if previous_stage != record.stage and record.stage in STAGE_EVENTS:
                self.append_event(connection, identifier, STAGE_EVENTS[record.stage], now, "user_status",
                                  {"stage": record.stage})
                self.record_response(record, STAGE_EVENTS[record.stage], now)
            record.updated_at = now
            self.write_application(connection, record)
            return record

    def check_duplicate(self, job: Job, track: bool) -> Duplicate:
        with self.connect(write=track) as connection:
            job = self.market_job(connection, job)
            match = duplicate(job, self.records(connection))
            if track:
                url = canonical_url(str(job.url)) if job.url else None
                identity = sha256((url or description_hash(job.description)).encode()).hexdigest()
                now = datetime.now(UTC)
                today = now.date().isoformat()
                prior = connection.execute(
                    "SELECT result FROM duplicate_checks WHERE day = ? AND identity = ?", (today, identity),
                ).fetchone()
                matched = match.application.id if match.application else None
                market_id = job.market_id or (match.application.market_id if match.application else None)
                if prior is None:
                    self.append_event(connection, matched, "job_viewed", now, "system",
                                      {"posting_key": identity, "market_id": market_id})
                if match.application and (prior is None or prior[0] != match.result):
                    self.append_event(connection, matched, "duplicate_detected", now, "system",
                                      {"posting_key": identity, "result": match.result, "method": match.method, "market_id": market_id})
                connection.execute(
                    "INSERT INTO duplicate_checks (day, identity, result, market_id) VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(day, identity) DO UPDATE SET result = excluded.result, market_id = excluded.market_id",
                    (today, identity, match.result, market_id),
                )
            return match

    def duplicate_stats(self, market_id: str | None = None) -> dict[str, int]:
        with self.connect() as connection:
            return dict(connection.execute(
                "SELECT result, count(*) FROM duplicate_checks WHERE (? IS NULL OR market_id = ?) GROUP BY result",
                (market_id, market_id),
            ))

    def merge_jobs(self, keep_id: UUID, duplicate_id: UUID) -> SavedJob | None:
        with self.connect(write=True) as connection:
            keeper = self.get_application(connection, keep_id)
            merged = self.get_application(connection, duplicate_id)
            if keeper is None or merged is None:
                return None
            if assigned_arm(connection, keep_id) or assigned_arm(connection, duplicate_id):
                raise ApplicationConflict("Merge duplicates before enrolling them in the resume experiment.")
            original_posting = self.posting(keeper)
            if any(record.application_packet and record.application_packet.state == "awaiting_confirmation" for record in (keeper, merged)):
                raise ApplicationConflict("Resolve pending submissions before merging applications.")
            self.remove_packet_draft(connection, keeper)
            self.remove_packet_draft(connection, merged)
            for field in ApplicationInput.model_fields.keys() - {"notes", "description", "title"}:
                if getattr(keeper, field) in (None, "") and getattr(merged, field) not in (None, ""):
                    setattr(keeper, field, getattr(merged, field))
            keeper.notes = "\n\n".join(dict.fromkeys(filter(None, (keeper.notes, merged.notes))))
            if len(keeper.notes) > 10_000:
                raise ValueError("Combined notes exceed 10,000 characters. Shorten them before merging.")
            keeper.canonical_url = canonical_url(str(keeper.url)) if keeper.url else None
            keeper.discovered_at = min(keeper.discovered_at, merged.discovered_at)
            if merged.applied_at and not keeper.applied_at:
                keeper.stage = merged.stage
                keeper.status_changed_at = merged.status_changed_at
                keeper.application_packet = merged.application_packet
            dates = [date for date in (keeper.applied_at, merged.applied_at) if date]
            keeper.applied_at = min(dates, default=None)
            keeper.interviewed = keeper.interviewed or merged.interviewed
            if keeper.intake_review is None or merged.intake_review == "pending":
                keeper.intake_review = merged.intake_review
            for field in ("first_response_at", "offered_at"):
                setattr(keeper, field, min((value for value in (getattr(keeper, field), getattr(merged, field)) if value), default=None))
            keeper.resume_id = keeper.resume_id or merged.resume_id
            keeper.updated_at = datetime.now(UTC)
            if self.posting(keeper) != original_posting:
                connection.execute("DELETE FROM resume_reviews WHERE application_id = ?", (str(keep_id),))
            self.write_application(connection, keeper)
            connection.execute("UPDATE resumes SET application_id = ? WHERE application_id = ?", (str(keep_id), str(duplicate_id)))
            connection.execute("UPDATE application_events SET application_id = ? WHERE application_id = ?", (str(keep_id), str(duplicate_id)))
            connection.execute("UPDATE interview_rounds SET application_id = ? WHERE application_id = ?", (str(keep_id), str(duplicate_id)))
            connection.execute("UPDATE gmail_invitations SET application_id = ? WHERE application_id = ?", (str(keep_id), str(duplicate_id)))
            connection.execute("UPDATE application_snapshots SET application_id = ? WHERE application_id = ?", (str(keep_id), str(duplicate_id)))
            connection.execute("UPDATE screening_snapshots SET application_id = ? WHERE application_id = ?", (str(keep_id), str(duplicate_id)))
            connection.execute("DELETE FROM health_counters WHERE subject = ?", (str(duplicate_id),))
            connection.execute("DELETE FROM applications WHERE id = ?", (str(duplicate_id),))
            return keeper

    def get_cache(self, key: str) -> Analysis | None:
        floor = (datetime.now(UTC) - timedelta(days=7)).isoformat()
        with self.connect() as connection:
            row = connection.execute(
                "SELECT payload FROM analysis_cache WHERE cache_key = ? AND (created_at >= ? OR "
                "cache_key IN (SELECT analysis_key FROM resume_reviews))", (key, floor),
            ).fetchone()
        return Analysis.model_validate_json(row[0]) if row else None

    @staticmethod
    def read_resume_review(connection, identifier: UUID) -> ResumeReview | None:
        row = connection.execute(
            "SELECT c.payload, r.payload FROM resume_reviews AS r JOIN analysis_cache AS c ON r.analysis_key = c.cache_key "
            "WHERE r.application_id = ?", (str(identifier),),
        ).fetchone()
        if not row:
            return None
        return ResumeReview(analysis=Analysis.model_validate_json(row[0]), draft=ResumeReviewDraft.model_validate_json(row[1]))

    def resume_review(self, identifier: UUID) -> ResumeReview | None:
        with self.connect() as connection:
            return self.read_resume_review(connection, identifier)

    @staticmethod
    def current_resume_draft(connection, identifier: UUID) -> ResumeReviewDraft | None:
        row = connection.execute("SELECT payload FROM resume_reviews WHERE application_id = ?", (str(identifier),)).fetchone()
        return ResumeReviewDraft.model_validate_json(row[0]) if row else None

    @staticmethod
    def matches_resume_review(connection, identifier: UUID, packet: ApplicationPacket) -> bool:
        draft = Store.current_resume_draft(connection, identifier)
        if draft is None:
            return packet.review_version is None
        return packet.analysis_key == draft.analysis_key and (packet.review_version or 0) == draft.version

    def save_resume_review(self, identifier: UUID, draft: ResumeReviewDraft) -> ResumeReviewDraft:
        with self.connect(write=True) as connection:
            review = self.read_resume_review(connection, identifier)
            profile = self.read_profile(connection)
            if not review or not profile or profile.revision != draft.profile_revision or (
                draft.analysis_key != review.draft.analysis_key or draft.version != review.draft.version
            ):
                raise ApplicationConflict("This resume review changed. Reopen the saved posting before editing it.")
            selectable = {fact.id for fact in profile.facts if fact.section != Section.CONTACT}
            selected = {entry for entry in draft.decisions.values() if entry is not None}
            omitted = set(draft.omitted_evidence_ids)
            if any(index >= len(review.analysis.findings) for index in draft.decisions):
                raise ValueError("Review only requirements from the saved analysis.")
            if not selected.issubset(selectable) or not omitted.issubset({fact.id for fact in profile.facts}):
                raise ValueError("Select only confirmed profile entries for this review.")
            if draft.decisions == review.draft.decisions and omitted == set(review.draft.omitted_evidence_ids):
                return review.draft
            updated = draft.model_copy(update={"version": draft.version + 1})
            connection.execute("UPDATE resume_reviews SET payload = ? WHERE application_id = ?",
                               (updated.model_dump_json(), str(identifier)))
            return updated

    @staticmethod
    def read_screening_policy(connection) -> ScreeningPolicy:
        row = connection.execute("SELECT payload FROM screening_policy WHERE singleton = 1").fetchone()
        return ScreeningPolicy.model_validate_json(row[0]) if row else ScreeningPolicy()

    def screening_policy(self) -> ScreeningPolicy:
        with self.connect() as connection:
            return self.read_screening_policy(connection)

    def save_screening_policy(self, policy: ScreeningPolicy) -> ScreeningPolicy:
        with self.connect(write=True) as connection:
            connection.execute("INSERT INTO screening_policy VALUES (1, ?) ON CONFLICT(singleton) DO UPDATE SET payload = excluded.payload",
                               (policy.model_dump_json(),))
        return policy

    @staticmethod
    def posting(record: SavedJob) -> Job:
        return Job.model_validate({field: getattr(record, field) for field in Job.model_fields})

    @staticmethod
    def screening_rows(connection, identifier: UUID):
        return connection.execute("SELECT payload FROM screening_snapshots WHERE application_id = ? ORDER BY captured_at DESC",
                                  (str(identifier),))

    @staticmethod
    def decision_rows(connection, screening_id: UUID, as_of: datetime):
        return connection.execute("SELECT payload FROM screening_decisions WHERE screening_id = ? AND decided_at <= ? "
                                  "ORDER BY decided_at DESC", (str(screening_id), as_of.isoformat()))

    def persist_screening(self, connection, record: SavedJob, job: Job, result: ScreeningResult,
                          preferences: dict | None, now: datetime):
        row = self.screening_rows(connection, record.id).fetchone()
        if row:
            latest = ScreeningSnapshot.model_validate_json(row[0])
            if latest.posting == job and latest.result == result and latest.market_preferences == preferences:
                decision = self.decision_rows(connection, latest.id, now).fetchone()
                return ScreeningView(result=result, snapshot_id=latest.id,
                                     decision=ScreeningDecision.model_validate_json(decision[0]) if decision else None)
        snapshot = ScreeningSnapshot(id=uuid4(), application_id=record.id, captured_at=now, posting=job,
                                     description_version=sha256(job.description.encode()).hexdigest(),
                                     market_preferences=preferences, result=result)
        connection.execute("INSERT INTO screening_snapshots VALUES (?, ?, ?, ?)",
                           (str(snapshot.id), str(record.id), now.isoformat(), snapshot.model_dump_json()))
        return ScreeningView(result=result, snapshot_id=snapshot.id)

    def current_screening_inputs(self, connection, result: ScreeningResult, job: Job, preferences: dict | None) -> bool:
        return (self.profile_revision(connection) == result.profile_revision
                and self.screening_rules_match(connection, result, job, preferences))

    def screening_rules_match(self, connection, result: ScreeningResult, job: Job, preferences: dict | None) -> bool:
        market = next((item for item in self.market_records(connection) if item.id == job.market_id), None)
        current_preferences = market.preferences.model_dump(mode="json") if market else None
        return (result.rubric_version == RUBRIC_VERSION and self.read_screening_policy(connection) == result.policy
                and current_preferences == preferences)

    def saved_screening_is_current(self, connection, record: SavedJob, snapshot: ScreeningSnapshot,
                                   profile_revision: UUID | None) -> bool:
        posting = self.posting(record)
        return (snapshot.result.profile_revision == profile_revision and snapshot.posting == posting
                and self.market_job(connection, posting) == posting
                and self.screening_rules_match(connection, snapshot.result, posting, snapshot.market_preferences))

    def align_saved_posting(self, connection, record: SavedJob, job: Job, now: datetime) -> SavedJob:
        stored = self.posting(record)
        if stored == job:
            return record
        if self.market_job(connection, stored) != job:
            raise ApplicationConflict("Save the updated posting before attaching a screening result.")
        if record.application_packet and record.application_packet.state == "awaiting_confirmation":
            raise ApplicationConflict("Resolve the pending submission before refreshing the saved posting.")
        record = record.model_copy(update={**job.model_dump(), "score": None, "priority": None, "updated_at": now})
        connection.execute("DELETE FROM application_scoring WHERE application_id = ?", (str(record.id),))
        self.write_application(connection, record)
        return record

    def save_quick_screening(self, job: Job, result: ScreeningResult, preferences: dict | None, identifier: UUID | None):
        with self.connect(write=identifier is not None) as connection:
            if not self.current_screening_inputs(connection, result, job, preferences):
                raise ApplicationConflict("Screening inputs changed. Run Quick Fit again.")
            if identifier is None:
                return ScreeningView(result=result)
            record = self.get_application(connection, identifier)
            if record is None:
                return None
            now = datetime.now(UTC)
            record = self.align_saved_posting(connection, record, job, now)
            return self.persist_screening(connection, record, job, result, preferences, now)

    def screening_history(self, identifier: UUID, *, latest: bool = False):
        with self.connect() as connection:
            connection.execute("BEGIN")
            record = self.get_application(connection, identifier)
            if record is None:
                return None
            now = datetime.now(UTC)
            rows = self.screening_rows(connection, identifier)
            snapshots = [ScreeningSnapshot.model_validate_json(row[0]) for row in (rows.fetchmany(1) if latest else rows)]
            profile_revision = self.profile_revision(connection) if latest else None
            return [ScreeningHistoryEntry(snapshot=item, decisions=[ScreeningDecision.model_validate_json(row[0])
                     for row in self.decision_rows(connection, item.id, now)],
                     is_current=self.saved_screening_is_current(connection, record, item, profile_revision)
                     if latest else None) for item in snapshots]

    def record_screening_decision(self, identifier: UUID, request: ScreeningDecisionInput):
        with self.connect(write=True) as connection:
            record = self.get_application(connection, identifier)
            row = self.screening_rows(connection, identifier).fetchone() if record else None
            if record is None:
                return None
            snapshot = ScreeningSnapshot.model_validate_json(row[0]) if row else None
            if (not snapshot or snapshot.id != request.screening_id
                    or not self.saved_screening_is_current(connection, record, snapshot, self.profile_revision(connection))):
                raise ApplicationConflict("Run a fresh screening on this saved posting before recording a decision.")
            now = datetime.now(UTC)
            prior = self.decision_rows(connection, snapshot.id, now).fetchone()
            if prior:
                previous = ScreeningDecision.model_validate_json(prior[0])
                if previous.decision == request.decision and previous.reason == request.reason:
                    return previous
            decision = ScreeningDecision(id=uuid4(), decided_at=now, **request.model_dump())
            connection.execute("INSERT INTO screening_decisions VALUES (?, ?, ?, ?)",
                               (str(decision.id), str(snapshot.id), now.isoformat(), decision.model_dump_json()))
            self.append_event(connection, identifier, "screening_decision", now, "user",
                              {"decision": decision.decision, "recommendation": snapshot.result.recommendation})
            return decision

    def get_requirements(self, key: str) -> Requirements | None:
        floor = (datetime.now(UTC) - timedelta(days=7)).isoformat()
        with self.connect() as connection:
            row = connection.execute(
                "SELECT payload FROM requirements_cache WHERE cache_key = ? AND created_at >= ?", (key, floor),
            ).fetchone()
        return Requirements.model_validate_json(row[0]) if row else None

    @staticmethod
    def profile_revision(connection: sqlite3.Connection) -> UUID | None:
        profile = Store.read_profile(connection)
        return profile.revision if profile else None

    def save_analysis(self, run: AnalysisRun, identifier: UUID | None) -> bool | None:
        with self.connect(write=True) as connection:
            if self.profile_revision(connection) != run.result.profile_revision:
                return False
            if run.result.screening and not self.current_screening_inputs(connection, run.result.screening, run.job, run.market_preferences):
                raise ApplicationConflict("Screening preferences changed during analysis. Analyze again.")
            record = self.get_application(connection, identifier) if identifier else None
            if identifier and record is None:
                return None
            if record:
                record = self.align_saved_posting(connection, record, run.job, datetime.now(UTC))
            self.persist_analysis(connection, run, record)
            return True

    def save_automation_intake(self, run: AnalysisRun) -> SavedJob | None:
        with self.connect(write=True) as connection:
            job = ApplicationInput(**run.job.model_dump())
            match = duplicate(job, self.records(connection))
            if match.result != "new_opportunity":
                raise DuplicateApplication(match)
            if self.profile_revision(connection) != run.result.profile_revision:
                return None
            if run.result.screening and not self.current_screening_inputs(connection, run.result.screening, run.job, run.market_preferences):
                raise ApplicationConflict("Screening preferences changed during analysis. Retry the workflow.")
            record = self.new_application(job, uuid4(), datetime.now(UTC), Stage.DISCOVERED)
            record.intake_review = "pending"
            self.write_application(connection, record)
            self.persist_analysis(connection, run, record, trigger="n8n")
            return record

    def review_intake(self, identifier: UUID) -> SavedJob | None:
        with self.connect(write=True) as connection:
            record = self.get_application(connection, identifier)
            if not record or record.intake_review is None:
                return None
            if record.intake_review == "pending":
                record.intake_review = "reviewed"
                record.updated_at = datetime.now(UTC)
                self.write_application(connection, record)
            return record

    def persist_analysis(self, connection, run: AnalysisRun, record: SavedJob | None, *, trigger: str | None = None):
        now = datetime.now(UTC)
        cache_floor = (now - timedelta(days=7)).isoformat()
        connection.execute("DELETE FROM analysis_cache WHERE created_at < ? AND "
                           "cache_key NOT IN (SELECT analysis_key FROM resume_reviews)", (cache_floor,))
        if run.extracted:
            requirement_key, requirements = run.extracted
            connection.execute("DELETE FROM requirements_cache WHERE created_at < ?", (cache_floor,))
            connection.execute(
                "INSERT INTO requirements_cache VALUES (?, ?, ?) ON CONFLICT(cache_key) DO NOTHING",
                (requirement_key, requirements.model_dump_json(), now.isoformat()),
            )
        connection.execute(
            "INSERT INTO analysis_cache VALUES (?, ?, ?) ON CONFLICT(cache_key) DO NOTHING",
            (run.cache_key, run.result.model_dump_json(), now.isoformat()),
        )
        screening = (self.persist_screening(connection, record, run.job, run.result.screening, run.market_preferences, now)
                     if record and run.result.screening and self.posting(record) == run.job else None)
        if record and self.posting(record) == run.job:
            self.attach_resume_review(connection, run, record)
        if record and (
            not record.application_packet or record.application_packet.state != "awaiting_confirmation"
            or record.application_packet.analysis_key == run.cache_key
        ):
            record.score = run.result.score
            record.priority = run.result.priority
            record.sponsorship_status = run.result.sponsorship.status
            record.updated_at = now
            self.prepare_application_packet(connection, run, record, now, screening)
            self.write_application(connection, record)
            connection.execute(
                "INSERT INTO application_scoring VALUES (?, ?) ON CONFLICT(application_id) DO UPDATE SET payload = excluded.payload",
                (str(record.id), run.scoring.model_dump_json()),
            )
        details = {"cached": int(run.cached), "score": run.result.score, "algorithm": run.scoring.algorithm_version,
                   "market_id": run.job.market_id}
        if trigger:
            details["trigger"] = trigger
        self.append_event(connection, record.id if record else None, "job_analyzed", now, "system", details)

    def attach_resume_review(self, connection, run: AnalysisRun, record: SavedJob):
        existing = self.read_resume_review(connection, record.id)
        if existing and existing.draft.analysis_key == run.cache_key:
            return
        draft = ResumeReviewDraft(analysis_key=run.cache_key, profile_revision=run.result.profile_revision, version=0)
        if existing and existing.draft.version:
            choices = {(finding.label, finding.job_quote): existing.draft.decisions[index]
                       for index, finding in enumerate(existing.analysis.findings) if index in existing.draft.decisions}
            draft.decisions = {index: choices[(finding.label, finding.job_quote)] for index, finding in enumerate(run.result.findings)
                               if (finding.label, finding.job_quote) in choices}
            draft.omitted_evidence_ids = existing.draft.omitted_evidence_ids
            draft.version = existing.draft.version + 1
        connection.execute("INSERT INTO resume_reviews VALUES (?, ?, ?) ON CONFLICT(application_id) DO UPDATE "
                           "SET analysis_key = excluded.analysis_key, payload = excluded.payload",
                           (str(record.id), run.cache_key, draft.model_dump_json()))

    def save_resume(self, identifier: UUID, selection: ExportSelection, document: bytes) -> bool:
        with self.connect(write=True) as connection:
            record = self.get_application(connection, identifier)
            if record is None or self.profile_revision(connection) != selection.profile_revision:
                return False
            draft = self.current_resume_draft(connection, identifier)
            if selection.review or (draft and draft.version):
                if (not draft or not selection.review or (draft.analysis_key, draft.version) != (
                    selection.review.analysis_key, selection.review.version,
                )):
                    raise ApplicationConflict("The resume review changed. Reopen it before exporting the Word file.")
                omitted = set(draft.omitted_evidence_ids)
                selected = {entry for entry in draft.decisions.values() if entry is not None} - omitted
                if omitted != set(selection.omitted_evidence_ids) or selected != set(selection.evidence_ids):
                    raise ApplicationConflict("The Word export must match the saved review. Reopen the latest review to continue.")
            packet = record.application_packet
            if (packet and packet.state == "draft_ready" and packet.profile_revision == selection.profile_revision
                    and (draft is None or packet.analysis_key == draft.analysis_key)):
                self.remove_packet_draft(connection, record)
                record.resume_id = uuid4()
                record.application_packet = packet.model_copy(update={"resume_id": record.resume_id,
                                                                     "review_version": draft.version if draft else None})
            else:
                record.resume_id = uuid4()
            record.updated_at = datetime.now(UTC)
            if record.stage in {Stage.DISCOVERED, Stage.SAVED}:
                record.stage = Stage.RESUME_GENERATED
            connection.execute("INSERT INTO resumes VALUES (?, ?, ?)", (str(record.resume_id), str(identifier), document))
            self.write_application(connection, record)
            self.append_event(connection, identifier, "resume_generated", record.updated_at, "user", {"resume_id": str(record.resume_id)})
            return True

    @staticmethod
    def remove_packet_draft(connection, record: SavedJob, *, keep_document: bool = False):
        packet = record.application_packet
        if packet and packet.state == "draft_ready":
            if not keep_document and packet.resume_id != record.resume_id:
                connection.execute("DELETE FROM resumes WHERE id = ?", (str(packet.resume_id),))
            record.application_packet = None

    def prepare_application_packet(self, connection, run: AnalysisRun, record: SavedJob, now: datetime,
                                   screening: ScreeningView | None):
        packet = record.application_packet
        if record.applied_at or record.stage not in {Stage.DISCOVERED, Stage.SAVED, Stage.RESUME_GENERATED} or (
            packet and packet.state != "draft_ready"
        ):
            return
        if not ready_for_preparation(run.result) or (run.result.screening and screening is None):
            self.remove_packet_draft(connection, record)
            return
        if packet and packet.analysis_key == run.cache_key:
            return
        profile = self.read_profile(connection)
        if profile is None or profile.revision != run.result.profile_revision:
            return
        self.remove_packet_draft(connection, record)
        draft = self.current_resume_draft(connection, record.id)
        if draft and draft.version:
            omitted = set(draft.omitted_evidence_ids)
            profile.facts = [fact for fact in profile.facts if fact.id not in omitted]
            if not any(fact.section != Section.CONTACT for fact in profile.facts):
                return
            selected = {entry for entry in draft.decisions.values() if entry is not None} - omitted
        else:
            selected = {fact.id for finding in run.result.findings if finding.status == "matched" for fact in finding.evidence}
        resume_id = uuid4()
        emphasis = (run.market_preferences or {}).get("resume_emphasis", "balanced")
        document = render_resume(profile, selected, emphasis).getvalue()
        connection.execute("INSERT INTO resumes VALUES (?, ?, ?)", (str(resume_id), str(record.id), document))
        record.application_packet = ApplicationPacket(
            resume_id=resume_id, profile_revision=profile.revision, analysis_key=run.cache_key,
            screening_id=screening.snapshot_id if screening else None,
            review_version=draft.version if draft else None,
        )
        self.append_event(connection, record.id, "resume_generated", now, "system",
                          {"resume_id": str(resume_id), "trigger": "assisted_application"})

    def packet_document(self, identifier: UUID) -> bytes | None:
        with self.connect() as connection:
            connection.execute("BEGIN")
            record = self.get_application(connection, identifier)
            if record is None or record.application_packet is None:
                return None
            packet = record.application_packet
            issue = self.draft_issue(connection, record, self.profile_revision(connection))
            if issue:
                raise ApplicationConflict(issue)
            row = connection.execute("SELECT document FROM resumes WHERE id = ?", (str(packet.resume_id),)).fetchone()
            return row[0] if row else None

    def start_application(self, identifier: UUID, request: StartApplication) -> SavedJob | None:
        with self.connect(write=True) as connection:
            record = self.get_application(connection, identifier)
            if not record:
                return None
            packet = record.application_packet
            if record.applied_at or record.stage not in {Stage.DISCOVERED, Stage.SAVED, Stage.RESUME_GENERATED}:
                raise ApplicationConflict("The application is already submitted or closed.")
            if not packet or packet.state != "draft_ready" or packet.resume_id != request.resume_id:
                raise ApplicationConflict("Review the latest eligible draft before preparing the submission.")
            issue = self.draft_issue(connection, record, self.profile_revision(connection))
            if issue:
                raise ApplicationConflict(issue)
            if not record.url or record.url.scheme != "https":
                raise ApplicationConflict("Add the verified HTTPS posting URL and analyze the job again.")
            others = [
                previous for previous in self.records(connection) if previous.id != identifier and (
                    previous.applied_at or previous.application_packet
                    and previous.application_packet.state == "awaiting_confirmation"
                )
            ]
            if duplicate(record, others).result != "new_opportunity":
                raise ApplicationConflict("Check the other submitted or pending application before proceeding.")
            packet.state = "awaiting_confirmation"
            packet.started_at = record.updated_at = datetime.now(UTC)
            self.write_application(connection, record)
            return record

    def cancel_application(self, identifier: UUID) -> SavedJob | None:
        with self.connect(write=True) as connection:
            record = self.get_application(connection, identifier)
            if not record:
                return None
            packet = record.application_packet
            if record.applied_at or not packet or packet.state != "awaiting_confirmation":
                raise ApplicationConflict("There is no pending submission to reset.")
            packet.started_at = None
            packet.state = "draft_ready"
            record.updated_at = datetime.now(UTC)
            self.write_application(connection, record)
            return record

    def confirm_application(self, identifier: UUID, receipt: ApplicationReceipt) -> SavedJob | None:
        conflict = None
        with self.connect(write=True) as connection:
            record = self.get_application(connection, identifier)
            if not record or record.applied_at:
                return record
            packet = record.application_packet
            if not packet or packet.state != "awaiting_confirmation":
                raise ApplicationConflict("Approve a resume for this posting before recording a receipt.")
            reference = validate_receipt(record, receipt)
            now = datetime.now(UTC)
            conflict = conflicting_receipt(connection, identifier, self.posting(record), reference) if reference else None
            if conflict:
                receipt_warning(connection, identifier, conflict, now)
            else:
                self.record_submission(connection, record, now, source="browser_receipt", reference=reference)
                if record.stage in {Stage.DISCOVERED, Stage.SAVED, Stage.RESUME_GENERATED, Stage.APPLIED}:
                    record.stage = Stage.APPLIED
                    record.status_changed_at = now
                record.updated_at = now
                self.write_application(connection, record)
        if conflict:
            raise ApplicationConflict("This receipt reference is already linked to another posting from the same issuer. Review Data Health before recording this application.")
        return record

    def record_submission(self, connection, record: SavedJob, now: datetime, *, source: str = "user",
                          reference: str | None = None):
        record.applied_at = now
        experiment_group = assigned_arm(connection, record.id)
        packet = record.application_packet
        if packet and packet.state == "awaiting_confirmation":
            packet.state = "confirmed"
            packet.confirmation_reference = reference
            record.resume_id = packet.resume_id
        else:
            self.remove_packet_draft(connection, record, keep_document=experiment_group is not None)
        self.capture_snapshot(connection, record, now, experiment_group=experiment_group)
        details = {}
        if record.resume_id:
            details["resume_id"] = str(record.resume_id)
        if reference:
            details["confirmation_reference"] = reference
        self.append_event(connection, record.id, "application_submitted", now, source, details)

    def log_unlinked_resume(self, revision: UUID) -> bool:
        with self.connect(write=True) as connection:
            if self.profile_revision(connection) != revision:
                return False
            self.append_event(connection, None, "resume_generated", datetime.now(UTC), "user")
            return True

    @staticmethod
    def append_event(connection, identifier, kind, now, source, details=None, *, event_id: UUID | None = None):
        event = ApplicationEvent(
            id=event_id or uuid4(), application_id=identifier, kind=kind, occurred_at=now, source=source, details=details or {},
        )
        connection.execute(
            "INSERT INTO application_events VALUES (?, ?, ?, ?, ?, ?)",
            (str(event.id), str(identifier) if identifier else None, kind, now.isoformat(), source, dumps(event.details)),
        )

    def capture_snapshot(self, connection, record: SavedJob, now: datetime, *, experiment_group: ResumeArm | None):
        score_row = connection.execute("SELECT payload FROM application_scoring WHERE application_id = ?", (str(record.id),)).fetchone()
        market = next((item for item in self.market_records(connection) if item.id == record.market_id), None)
        posting = self.posting(record)
        revision = (record.application_packet.profile_revision if record.application_packet and record.application_packet.state == "confirmed"
                    else self.profile_revision(connection))
        packet = record.application_packet
        pinned = packet.screening_id if packet and packet.state == "confirmed" else None
        screening_id, screening_decision = None, None
        for payload, in self.screening_rows(connection, record.id):
            screening = ScreeningSnapshot.model_validate_json(payload)
            if screening.captured_at <= now and screening.posting == posting and screening.result.profile_revision == revision:
                if screening_id is None or screening.id == pinned:
                    screening_id = screening.id
                decision_row = self.decision_rows(connection, screening.id, now).fetchone()
                if decision_row:
                    decision = ScreeningDecision.model_validate_json(decision_row[0])
                    if screening_decision is None or screening_decision.decided_at < decision.decided_at:
                        screening_decision = decision
        snapshot = ApplicationSnapshot(
            application_id=record.id, captured_at=now,
            posting=posting, screening_id=screening_id, screening_decision=screening_decision,
            sponsorship_status=record.sponsorship_status, match_score=record.score, priority=record.priority,
            profile_revision=revision,
            scoring=ScoreContext.model_validate_json(score_row[0]) if score_row else None, resume_id=record.resume_id,
            experiment_group=experiment_group,
            market_name=market.name if market else None,
            market_preferences=market.preferences.model_dump(mode="json") if market else None,
            job_family=record.job_family,
            job_level=record.job_level,
        )
        connection.execute(
            "INSERT INTO application_snapshots VALUES (?, ?, ?, ?)",
            (str(uuid4()), str(record.id), now.isoformat(), snapshot.model_dump_json()),
        )

    def snapshots(self, identifier: UUID) -> list[ApplicationSnapshot] | None:
        with self.connect() as connection:
            if self.get_application(connection, identifier) is None:
                return None
            rows = connection.execute(
                "SELECT payload FROM application_snapshots WHERE application_id = ? ORDER BY captured_at",
                (str(identifier),),
            )
            return [ApplicationSnapshot.model_validate_json(row[0]) for row in rows]

    def log_milestone(self, identifier: UUID, kind: ManualEvent) -> SavedJob | None:
        with self.connect(write=True) as connection:
            record = self.get_application(connection, identifier)
            if record is None:
                return None
            now = datetime.now(UTC)
            self.append_event(connection, identifier, kind, now, "user")
            record.updated_at = now
            if kind in {"interview_invited", "interview_completed"}:
                record.interviewed = True
            self.record_response(record, kind, now)
            self.write_application(connection, record)
            return record

    @staticmethod
    def record_response(record: SavedJob, kind: str, now: datetime):
        if record.applied_at and record.first_response_at is None:
            record.first_response_at = now
        if kind == "offer_received" and record.offered_at is None:
            record.offered_at = now

    def events(self, identifier: UUID) -> list[ApplicationEvent] | None:
        with self.connect() as connection:
            if self.get_application(connection, identifier) is None:
                return None
            return [
                ApplicationEvent(id=event_id, application_id=identifier, kind=kind, occurred_at=timestamp,
                                 source=source, details=loads(details))
                for event_id, kind, timestamp, source, details in connection.execute(
                    "SELECT id, kind, occurred_at, source, details FROM application_events "
                    "WHERE application_id = ? ORDER BY occurred_at DESC LIMIT 50", (str(identifier),),
                )
            ]

    def previous_resume(self, application_id: UUID) -> bytes | None:
        with self.connect() as connection:
            record = self.get_application(connection, application_id)
            if record and record.resume_id:
                row = connection.execute("SELECT document FROM resumes WHERE id = ?", (str(record.resume_id),)).fetchone()
                return row[0] if row else None
            return None

    def delete_job(self, identifier: UUID) -> bool:
        with self.connect(write=True) as connection:
            connection.execute("DELETE FROM health_counters WHERE subject = ?", (str(identifier),))
            return bool(connection.execute("DELETE FROM applications WHERE id = ?", (str(identifier),)).rowcount)

    def delete_all(self):
        with self.connect(write=True) as connection:
            connection.execute("DELETE FROM profile")
            connection.execute("DELETE FROM retrieval_review_batches")
            connection.execute("DELETE FROM applications")
            connection.execute("DELETE FROM analysis_cache")
            connection.execute("DELETE FROM requirements_cache")
            connection.execute("DELETE FROM duplicate_checks")
            connection.execute("DELETE FROM application_events")
            connection.execute("DELETE FROM screening_policy")
            connection.execute("DELETE FROM h1b_datasets")
            connection.execute("DELETE FROM health_alerts")
            connection.execute("DELETE FROM health_counters")
            connection.execute("DELETE FROM gmail_connection")
            connection.execute("DELETE FROM gmail_invitations")
            connection.execute("DELETE FROM markets")
            for market in DEFAULT_MARKETS:
                connection.execute("INSERT INTO markets VALUES (?, ?)", (market.id, market.model_dump_json()))
