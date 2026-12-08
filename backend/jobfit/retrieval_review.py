"""Private review batches with blinded draft labels and a separate adjudication pass."""

from datetime import UTC, datetime
from hashlib import sha256
from json import dumps
from typing import TYPE_CHECKING, Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import Field, model_validator

from .assistance import ApplicationConflict
from .models import Job, Model
from .retrieval_review_report import HumanReviewReport, ReviewData, ReviewLabel, ReviewPair, ReviewRole, summarize_review

if TYPE_CHECKING:
    from .store import Store

REVIEW_FIELDS = {"title", "company", "description", "location", "requisition_id", "url", "market_id"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS retrieval_review_batches (
    id TEXT PRIMARY KEY,
    query_job_id TEXT REFERENCES applications(id) ON DELETE CASCADE,
    query_posting TEXT NOT NULL,
    market_id TEXT,
    created_at TEXT NOT NULL,
    batch_key TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS retrieval_review_pairs (
    id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL REFERENCES retrieval_review_batches(id) ON DELETE CASCADE,
    candidate_job_id TEXT NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    posting TEXT NOT NULL,
    UNIQUE(batch_id, candidate_job_id)
);
CREATE INDEX IF NOT EXISTS retrieval_review_pairs_by_job ON retrieval_review_pairs (candidate_job_id);
CREATE TABLE IF NOT EXISTS retrieval_review_labels (
    pair_id TEXT NOT NULL REFERENCES retrieval_review_pairs(id) ON DELETE CASCADE,
    reviewer TEXT NOT NULL CHECK (reviewer IN ('a', 'b', 'adjudicator')),
    label TEXT NOT NULL CHECK (label IN ('same', 'related', 'unrelated', 'unknown')),
    recorded_at TEXT NOT NULL,
    PRIMARY KEY (pair_id, reviewer)
);
CREATE TABLE IF NOT EXISTS retrieval_review_seals (
    batch_id TEXT NOT NULL REFERENCES retrieval_review_batches(id) ON DELETE CASCADE,
    reviewer TEXT NOT NULL CHECK (reviewer IN ('a', 'b')),
    sealed_at TEXT NOT NULL,
    PRIMARY KEY (batch_id, reviewer)
);
CREATE TRIGGER IF NOT EXISTS retrieval_review_remove_deleted_reference
BEFORE DELETE ON applications
BEGIN
    DELETE FROM retrieval_review_batches
    WHERE id IN (SELECT batch_id FROM retrieval_review_pairs WHERE candidate_job_id = OLD.id);
END;
"""


class CreateReview(Model):
    query_job_id: UUID | None = None
    query: Job | None = None
    candidate_job_ids: Annotated[list[UUID], Field(min_length=3, max_length=10)]

    @model_validator(mode="after")
    def valid_pool(self):
        if (self.query_job_id is None) == (self.query is None):
            raise ValueError("Choose one saved or pasted query posting.")
        ids = set(self.candidate_job_ids)
        if len(ids) != len(self.candidate_job_ids) or self.query_job_id in ids:
            raise ValueError("Use distinct reference postings and exclude the saved query itself.")
        return self


class RatePair(Model):
    label: ReviewLabel


class ReviewPosting(Model):
    title: str
    company: str
    description: str
    location: str | None
    requisition_id: str | None
    url: str | None


def display_posting(job: Job) -> ReviewPosting:
    return ReviewPosting.model_validate(job.model_dump(mode="json", include=REVIEW_FIELDS - {"market_id"}))


class BatchSummary(Model):
    id: UUID
    title: str
    market_id: str | None
    created_at: datetime
    pair_count: int
    sealed_reviewers: list[str]


class PairView(Model):
    id: UUID
    posting: ReviewPosting
    label: ReviewLabel | None = None
    reviewer_a: ReviewLabel | None = None
    reviewer_b: ReviewLabel | None = None
    resolved: ReviewLabel | None = None


class BatchView(Model):
    id: UUID
    query: ReviewPosting
    pairs: list[PairView]
    sealed_reviewers: list[str]


def seals(connection, identifier: str) -> frozenset[str]:
    return frozenset(row[0] for row in connection.execute(
        "SELECT reviewer FROM retrieval_review_seals WHERE batch_id = ?", (identifier,),
    ))


def read_batch(connection, identifier: UUID) -> ReviewData | None:
    key = str(identifier)
    row = connection.execute("SELECT query_posting FROM retrieval_review_batches WHERE id = ?", (key,)).fetchone()
    if row is None:
        return None
    labels = {}
    for pair_id, reviewer, label in connection.execute("""
        SELECT l.pair_id, l.reviewer, l.label
        FROM retrieval_review_labels AS l JOIN retrieval_review_pairs AS p ON p.id = l.pair_id
        WHERE p.batch_id = ?
    """, (key,)):
        labels.setdefault(pair_id, {})[reviewer] = label
    pairs = [ReviewPair(UUID(pair_id), Job.model_validate_json(posting), labels.get(pair_id, {}))
             for pair_id, posting in connection.execute(
                 "SELECT id, posting FROM retrieval_review_pairs WHERE batch_id = ? ORDER BY position", (key,),
             )]
    return ReviewData(identifier, Job.model_validate_json(row[0]), pairs, seals(connection, key))


def report_batches(connection, market_id: str | None = None) -> list[ReviewData]:
    identifiers = connection.execute("""
        SELECT id FROM retrieval_review_batches WHERE ? IS NULL OR market_id = ? ORDER BY created_at, id
    """, (market_id, market_id))
    return [batch for row in identifiers if (batch := read_batch(connection, UUID(row[0]))) is not None]


def masked_view(batch: ReviewData, role: ReviewRole) -> BatchView:
    show_both = role == "adjudicator" and batch.sealed_roles == {"a", "b"}
    pairs = [
        PairView(
            id=pair.id, posting=display_posting(pair.posting), label=pair.labels.get(role),
            reviewer_a=pair.labels.get("a") if show_both else None,
            reviewer_b=pair.labels.get("b") if show_both else None,
            resolved=pair.resolved() if show_both else None,
        ) for pair in batch.pairs
    ]
    return BatchView(id=batch.id, query=display_posting(batch.query), pairs=pairs, sealed_reviewers=sorted(batch.sealed_roles))


def review_router(store: "Store") -> APIRouter:
    router = APIRouter(prefix="/api/retrieval-reviews")

    def require_batch(connection, identifier: UUID) -> ReviewData:
        batch = read_batch(connection, identifier)
        if batch is None:
            raise HTTPException(404, "Review batch not found.")
        return batch

    @router.get("")
    def list_reviews(market_id: str | None = Query(default=None, max_length=40)) -> list[BatchSummary]:
        with store.connect() as connection:
            connection.execute("BEGIN")
            rows = connection.execute("""
                SELECT b.id, json_extract(b.query_posting, '$.title'), b.market_id, b.created_at, COUNT(p.id)
                FROM retrieval_review_batches AS b JOIN retrieval_review_pairs AS p ON p.batch_id = b.id
                WHERE ? IS NULL OR b.market_id = ?
                GROUP BY b.id ORDER BY b.created_at DESC, b.id
            """, (market_id, market_id))
            return [BatchSummary(id=key, title=title, market_id=market, created_at=created,
                                 pair_count=count, sealed_reviewers=sorted(seals(connection, key)))
                    for key, title, market, created, count in rows]

    @router.get("/report")
    def report(market_id: str | None = Query(default=None, max_length=40)) -> HumanReviewReport:
        with store.connect() as connection:
            connection.execute("BEGIN")
            batches = report_batches(connection, market_id)
        return summarize_review(batches)

    @router.post("", status_code=201)
    def create_review(request: CreateReview) -> BatchView:
        with store.connect(write=True) as connection:
            query = request.query
            if request.query_job_id is not None:
                record = store.get_application(connection, request.query_job_id)
                if record is None:
                    raise HTTPException(404, "The saved query posting was removed.")
                query = store.posting(record)
            if query is None:
                raise HTTPException(422, "Choose a query posting.")
            query = store.market_job(connection, query)
            references = []
            for key in request.candidate_job_ids:
                reference = store.get_application(connection, key)
                if reference is None:
                    raise HTTPException(404, "A selected reference posting was removed.")
                references.append((str(key), store.posting(reference).model_dump_json(include=REVIEW_FIELDS)))
            query_key = str(request.query_job_id) if request.query_job_id else None
            query_json = query.model_dump_json(include=REVIEW_FIELDS)
            fingerprint = sha256(dumps([query_key, query_json, sorted(references)]).encode()).hexdigest()
            existing = connection.execute("SELECT id FROM retrieval_review_batches WHERE batch_key = ?", (fingerprint,)).fetchone()
            if existing:
                return masked_view(require_batch(connection, UUID(existing[0])), "a")
            key = uuid4()
            connection.execute("INSERT INTO retrieval_review_batches VALUES (?, ?, ?, ?, ?, ?)", (
                str(key), query_key, query_json, query.market_id, datetime.now(UTC).isoformat(), fingerprint,
            ))
            connection.executemany("INSERT INTO retrieval_review_pairs VALUES (?, ?, ?, ?, ?)", (
                (str(uuid4()), str(key), job_id, position, posting)
                for position, (job_id, posting) in enumerate(references)
            ))
            return masked_view(require_batch(connection, key), "a")

    @router.get("/{identifier}")
    def get_review(identifier: UUID, role: ReviewRole) -> BatchView:
        with store.connect() as connection:
            connection.execute("BEGIN")
            return masked_view(require_batch(connection, identifier), role)

    @router.put("/{identifier}/pairs/{pair_id}")
    def rate_pair(identifier: UUID, pair_id: UUID, role: ReviewRole, rating: RatePair) -> BatchView:
        with store.connect(write=True) as connection:
            batch = require_batch(connection, identifier)
            pair = next((item for item in batch.pairs if item.id == pair_id), None)
            if pair is None:
                raise HTTPException(404, "Pair not found in this batch.")
            if role in batch.sealed_roles:
                raise ApplicationConflict("This reviewer has already finalized the batch.")
            if role == "adjudicator":
                if batch.sealed_roles != {"a", "b"}:
                    raise ApplicationConflict("Both reviewers must finalize before adjudication.")
                if pair.labels["a"] == pair.labels["b"] and pair.labels["a"] != "unknown":
                    raise ApplicationConflict("The reviewers agree on a determinate label.")
            connection.execute("""
                INSERT INTO retrieval_review_labels VALUES (?, ?, ?, ?)
                ON CONFLICT(pair_id, reviewer) DO UPDATE SET label = excluded.label, recorded_at = excluded.recorded_at
                WHERE label != excluded.label
            """, (str(pair_id), role, rating.label, datetime.now(UTC).isoformat()))
            return masked_view(require_batch(connection, identifier), role)

    @router.post("/{identifier}/finalize")
    def finalize(identifier: UUID, role: Literal["a", "b"]) -> BatchView:
        with store.connect(write=True) as connection:
            batch = require_batch(connection, identifier)
            if any(role not in pair.labels for pair in batch.pairs):
                raise ApplicationConflict("Label every pair in the batch before finalizing.")
            connection.execute("INSERT OR IGNORE INTO retrieval_review_seals VALUES (?, ?, ?)",
                               (str(identifier), role, datetime.now(UTC).isoformat()))
            return masked_view(require_batch(connection, identifier), role)

    @router.delete("/{identifier}", status_code=204)
    def delete_review(identifier: UUID):
        with store.connect(write=True) as connection:
            cursor = connection.execute("DELETE FROM retrieval_review_batches WHERE id = ?", (str(identifier),))
            if not cursor.rowcount:
                raise HTTPException(404, "Review batch not found.")
        return Response(status_code=204)

    return router
