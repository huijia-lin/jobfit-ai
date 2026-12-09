"""Local, metadata-only rules for data health, usage limits and review."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from json import dumps, loads
from sqlite3 import Connection
from typing import TYPE_CHECKING, Literal
from urllib.parse import urlsplit
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException

from .h1b import fiscal_window
from .llm import LLM, ProviderError
from .models import Evidence, Finding, Job, Model
from .tracking import canonical_url, normalized_company

if TYPE_CHECKING:
    from .store import Store

DAY = 86_400
QUARTER_HOUR = 900
RETENTION_DAYS = 30
N8N_DUPLICATE_THRESHOLD = 3
N8N_AUTH_WARNING = 5
N8N_AUTH_LIMIT = 20
PROVIDER_ERROR_THRESHOLD = 3
US_EASTERN = ZoneInfo("America/New_York")

Rule = Literal["receipt_conflict", "automation_duplicates", "h1b_coverage", "openai_budget",
               "automation_auth_failures", "openai_failures"]
Feedback = Literal["open", "confirmed", "dismissed", "false_positive"]
Severity = Literal["info", "warning", "critical"]


class Alert(Model):
    id: str
    rule: Rule
    severity: Severity
    state: Feedback
    first_seen: datetime
    last_seen: datetime
    resolved_at: datetime | None
    count: int
    application_id: UUID | None
    related_application_id: UUID | None
    missing_years: list[int]


class AlertFeedback(Model):
    state: Feedback


class Usage(Model):
    attempts: int
    failures: int
    limit: int
    resets_at: datetime


class HealthReport(Model):
    alerts: list[Alert]
    openai_usage: Usage | None


class UsageBudgetExceeded(Exception):
    def __init__(self, resets_at: datetime):
        self.resets_at = resets_at


def bucket(now: datetime, seconds: int) -> int:
    value = int(now.timestamp())
    return value - value % seconds


def timestamp(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


def increment(connection: Connection, signal: str, subject: str, start: int) -> int:
    count, = connection.execute(
        """INSERT INTO health_counters (signal, subject, bucket_start, count)
        VALUES (?, ?, ?, 1) ON CONFLICT(signal, subject, bucket_start)
        DO UPDATE SET count = count + 1 RETURNING count""",
        (signal, subject, start),
    ).fetchone()
    return count


def count_at(connection: Connection, signal: str, subject: str, start: int) -> int:
    row = connection.execute("SELECT count FROM health_counters WHERE signal = ? AND subject = ? AND bucket_start = ?",
                             (signal, subject, start)).fetchone()
    return row[0] if row else 0


def alert_id(rule: Rule, subject: str) -> str:
    return sha256(f"{rule}:{subject}".encode()).hexdigest()[:32]


def record_alert(connection: Connection, rule: Rule, subject: str, now: datetime, severity: Severity, *,
                 count: int = 1, application_id: UUID | None = None, related_id: UUID | None = None,
                 missing_years: list[int] | None = None):
    clock = now.isoformat()
    connection.execute(
        """INSERT INTO health_alerts (id, rule, severity, state, first_seen, last_seen, count, application_id,
                                     related_application_id, missing_years)
        VALUES (?, ?, ?, 'open', ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET severity = excluded.severity, last_seen = excluded.last_seen,
            count = excluded.count, missing_years = excluded.missing_years,
            state = CASE WHEN resolved_at IS NOT NULL OR (excluded.severity = 'critical' AND severity != 'critical')
                         THEN 'open' ELSE state END, resolved_at = NULL""",
        (alert_id(rule, subject), rule, severity, clock, clock, count, str(application_id) if application_id else None,
         str(related_id) if related_id else None, dumps(missing_years or [])),
    )


def receipt_scope(posting: Job) -> tuple[str, int, str] | None:
    canonical = canonical_url(str(posting.url)) if posting.url else None
    if not canonical:
        return None
    url = urlsplit(canonical)
    host = url.hostname
    if not host:
        return None
    if host in {"job-boards.greenhouse.io", "jobs.lever.co", "jobs.ashbyhq.com"}:
        tenant = url.path.strip("/").split("/", 1)[0].casefold()
    else:
        tenant = normalized_company(posting.company)
    return (host, url.port or 443, tenant) if tenant else None


def conflicting_receipt(connection: Connection, identifier: UUID, posting: Job, reference: str) -> UUID | None:
    scope = receipt_scope(posting)
    if not scope:
        return None
    # Match against the original posting at receipt time. Current job URLs and company names are editable.
    rows = connection.execute("""
        SELECT e.application_id, json_extract(s.payload, '$.posting')
        FROM application_events AS e
        JOIN application_snapshots AS s ON s.application_id = e.application_id AND s.captured_at = e.occurred_at
        WHERE e.kind = 'application_submitted' AND e.source = 'browser_receipt'
          AND lower(json_extract(e.details, '$.confirmation_reference')) = lower(?) AND e.application_id != ?
        ORDER BY e.occurred_at, e.application_id
    """, (reference, str(identifier)))
    return next((UUID(other) for other, payload in rows if payload and receipt_scope(Job.model_validate_json(payload)) == scope), None)


def receipt_warning(connection: Connection, identifier: UUID, previous: UUID, now: datetime):
    subject = ":".join(sorted((str(identifier), str(previous))))
    alert = alert_id("receipt_conflict", subject)
    row = connection.execute("SELECT count FROM health_alerts WHERE id = ?", (alert,)).fetchone()
    record_alert(connection, "receipt_conflict", subject, now, "critical", count=row[0] + 1 if row else 1,
                 application_id=identifier, related_id=previous)


ALERT_COLUMNS = ("id, rule, severity, state, first_seen, last_seen, resolved_at, count, "
                 "application_id, related_application_id, missing_years")


def to_alert(row) -> Alert:
    return Alert(**dict(zip(ALERT_COLUMNS.split(", "), (*row[:-1], loads(row[-1])), strict=True)))


class DataHealth:
    def __init__(self, store: "Store", daily_limit: int | None, clock: Callable[[], datetime] | None = None):
        self.store = store
        self.daily_limit = daily_limit
        self.clock = clock or (lambda: datetime.now(UTC))

    def prune(self, connection: Connection, now: datetime):
        cutoff = now - timedelta(days=RETENTION_DAYS)
        connection.execute("DELETE FROM health_counters WHERE bucket_start < ?", (int(cutoff.timestamp()),))
        connection.execute("DELETE FROM health_alerts WHERE coalesce(resolved_at, last_seen) < ? "
                           "AND (rule != 'h1b_coverage' OR resolved_at IS NOT NULL)", (cutoff.isoformat(),))

    def call[Result](self, operation: Callable[[], Result]) -> Result:
        start = self.reserve_call()
        try:
            return operation()
        except ProviderError:
            self.failed_call(start)
            raise

    def housekeeping(self):
        with self.store.connect(write=True) as connection:
            self.prune(connection, self.clock())

    def automation_duplicate(self, identifier: UUID):
        now = self.clock()
        start = bucket(now, QUARTER_HOUR)
        with self.store.connect(write=True) as connection:
            if not self.store.get_application(connection, identifier):
                return
            count = increment(connection, "automation_duplicate", str(identifier), start)
            if count >= N8N_DUPLICATE_THRESHOLD:
                record_alert(connection, "automation_duplicates", f"{identifier}:{start}", now, "warning",
                             count=count, application_id=identifier)

    def automation_auth_failed(self) -> int | None:
        now = self.clock()
        start = bucket(now, QUARTER_HOUR)
        with self.store.connect(write=True) as connection:
            count = increment(connection, "automation_auth_failed", "", start)
            if count >= N8N_AUTH_WARNING:
                record_alert(connection, "automation_auth_failures", str(start), now,
                             "critical" if count >= N8N_AUTH_LIMIT else "warning", count=count)
        return start + QUARTER_HOUR - int(now.timestamp()) if count >= N8N_AUTH_LIMIT else None

    def reserve_call(self) -> int:
        now = self.clock()
        start = bucket(now, DAY)
        if self.daily_limit is None:
            raise RuntimeError("A daily limit is required for metered OpenAI usage.")
        with self.store.connect(write=True) as connection:
            used = count_at(connection, "openai_call", "", start)
            if used < self.daily_limit:
                count = increment(connection, "openai_call", "", start)
                if count * 5 >= self.daily_limit * 4:
                    record_alert(connection, "openai_budget", str(start), now,
                                 "critical" if count == self.daily_limit else "warning", count=count)
                return start
            record_alert(connection, "openai_budget", str(start), now, "critical", count=used)
        raise UsageBudgetExceeded(timestamp(start + DAY))

    def failed_call(self, started: int):
        now = self.clock()
        start = bucket(now, QUARTER_HOUR)
        with self.store.connect(write=True) as connection:
            # Match provider usage to the day the request was reserved while alerting by failure time.
            if count_at(connection, "openai_call", "", started):
                increment(connection, "openai_failure", "", started)
                recent = increment(connection, "openai_failure_recent", "", start)
                if recent >= PROVIDER_ERROR_THRESHOLD:
                    record_alert(connection, "openai_failures", str(start), now, "warning", count=recent)

    def update_coverage(self, connection: Connection, now: datetime):
        years = fiscal_window(now.astimezone(US_EASTERN).date())
        datasets = connection.execute("SELECT fiscal_year, complete_year FROM h1b_datasets").fetchall()
        missing = [year for year in years if (year, 1) not in datasets]
        identifier = alert_id("h1b_coverage", str(years[-1]))
        active = bool(datasets and missing)
        connection.execute(
            "UPDATE health_alerts SET resolved_at = ? WHERE rule = 'h1b_coverage' AND resolved_at IS NULL "
            "AND (id != ? OR ? = 0)", (now.isoformat(), identifier, active),
        )
        if not active:
            return
        prior = connection.execute("SELECT missing_years, resolved_at FROM health_alerts WHERE id = ?", (identifier,)).fetchone()
        if not prior or prior[0] != dumps(missing) or prior[1]:
            record_alert(connection, "h1b_coverage", str(years[-1]), now, "info", count=len(missing), missing_years=missing)

    def report(self) -> HealthReport:
        now = self.clock()
        start = bucket(now, DAY)
        with self.store.connect(write=True) as connection:
            self.prune(connection, now)
            self.update_coverage(connection, now)
            rows = connection.execute(f"SELECT {ALERT_COLUMNS} FROM health_alerts ORDER BY "
                                      "(state = 'open' AND resolved_at IS NULL) DESC, (severity = 'critical') DESC, "
                                      "last_seen DESC, id LIMIT 100")
            alerts = [to_alert(row) for row in rows]
            usage = Usage(attempts=count_at(connection, "openai_call", "", start),
                          failures=count_at(connection, "openai_failure", "", start),
                          limit=self.daily_limit, resets_at=timestamp(start + DAY)) if self.daily_limit is not None else None
        return HealthReport(alerts=alerts, openai_usage=usage)

    def feedback(self, identifier: str, state: Feedback) -> Alert | None:
        with self.store.connect(write=True) as connection:
            row = connection.execute(f"SELECT {ALERT_COLUMNS} FROM health_alerts WHERE id = ?", (identifier,)).fetchone()
            if row is None:
                return None
            current = to_alert(row)
            if current.state != state:
                connection.execute("UPDATE health_alerts SET state = ? WHERE id = ?", (state, identifier))
                connection.execute("INSERT INTO health_feedback (alert_id, state, recorded_at) VALUES (?, ?, ?)",
                                   (identifier, state, self.clock().isoformat()))
                current.state = state
            return current


class MeteredLLM:
    def __init__(self, provider: LLM, health: DataHealth):
        self.provider = provider
        self.health = health

    def sections(self, lines: list[str]):
        return self.health.call(lambda: self.provider.sections(lines))

    def requirements(self, description: str):
        return self.health.call(lambda: self.provider.requirements(description))

    def match_evidence(self, findings: list[Finding], evidence: list[Evidence]):
        return self.health.call(lambda: self.provider.match_evidence(findings, evidence))


def data_health_router(health: DataHealth) -> APIRouter:
    router = APIRouter(prefix="/api/data-health", tags=["Data Health"])

    @router.get("")
    def report() -> HealthReport:
        return health.report()

    @router.patch("/alerts/{identifier}")
    def feedback(identifier: str, request: AlertFeedback) -> Alert:
        result = health.feedback(identifier, request.state)
        if result is None:
            raise HTTPException(404, "Alert not found.")
        return result

    return router
