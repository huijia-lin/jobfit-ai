"""Agreement and top-three retrieval metrics for completely judged shortlists."""

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from statistics import mean
from typing import Literal
from uuid import UUID

from .models import Job, Model, SavedJob, Stage
from .retrieval import LexicalIndex, action, compare, embedding_text, ranking_metrics, ranks
from .tracking import canonical_url

ReviewLabel = Literal["same", "related", "unrelated", "unknown"]
ReviewRole = Literal["a", "b", "adjudicator"]
GRADES = {"same": 2, "related": 1, "unrelated": 0}
K = 3
SEMANTIC_THRESHOLD = 0.60
FIXTURE_DATE = datetime(2026, 1, 1, tzinfo=UTC)


@dataclass(frozen=True)
class ReviewPair:
    id: UUID
    posting: Job
    labels: dict[ReviewRole, ReviewLabel]

    def resolved(self) -> ReviewLabel | None:
        left, right = self.labels.get("a"), self.labels.get("b")
        if left is None or right is None:
            return None
        if left == right and left != "unknown":
            return left
        return self.labels.get("adjudicator", left if left == right else None)


@dataclass(frozen=True)
class ReviewData:
    id: UUID
    query: Job
    pairs: list[ReviewPair]
    sealed_roles: frozenset[str]


class RetrievalMetrics(Model):
    precision: float | None = None
    recall: float | None = None
    ndcg: float | None = None
    exact_total: int = 0
    exact_recovered: int = 0
    false_definite: int = 0
    review_flags: int = 0
    wrong_review_flags: int = 0
    reviews_per_correct_review: float | None = None


class ReviewError(Model):
    batch_id: UUID
    pair_id: UUID
    method: str
    kind: Literal["missed_duplicate", "false_definite", "nonduplicate_review"]


class HumanReviewReport(Model):
    cutoff: int = K
    total_batches: int
    total_pairs: int
    double_reviewed_pairs: int
    pending_adjudication: int
    unknown_pairs: int
    resolved_pairs: int
    scored_batches: int
    agreement: float | None
    cohen_kappa: float | None
    methods: dict[str, RetrievalMetrics]
    examples: list[ReviewError]


def agreement(labels: list[tuple[ReviewLabel, ReviewLabel]]) -> tuple[float | None, float | None]:
    count = len(labels)
    if not count:
        return None, None
    left = Counter(a for a, _ in labels)
    right = Counter(b for _, b in labels)
    observed = sum(a == b for a, b in labels) / count
    chance = sum(n * right[label] for label, n in left.items()) / count**2
    return observed, (observed - chance) / (1 - chance) if chance < 1 else None


def mean_known(values):
    known = [value for value in values if value is not None]
    return mean(known) if known else None


def saved_reference(pair: ReviewPair) -> SavedJob:
    job = pair.posting
    return SavedJob(**job.model_dump(), id=pair.id, stage=Stage.SAVED, discovered_at=FIXTURE_DATE,
                    updated_at=FIXTURE_DATE, canonical_url=canonical_url(str(job.url)) if job.url else None)


def summarize_review(batches: list[ReviewData], cosines: dict[UUID, list[float]] | None = None) -> HumanReviewReport:
    judged = [pair for batch in batches if batch.sealed_roles == {"a", "b"} for pair in batch.pairs]
    paired_ratings = [(pair.labels["a"], pair.labels["b"]) for pair in judged]
    raw, kappa = agreement(paired_ratings)
    complete = [batch for batch in batches if batch.sealed_roles == {"a", "b"}
                and len(batch.pairs) >= K and all(pair.resolved() in GRADES for pair in batch.pairs)]
    methods = ["rules", "lexical"] if cosines is None else ["rules", "lexical", "embeddings", "hybrid"]
    per_method = {name: [] for name in methods}
    audits: dict[str, Counter] = {name: Counter() for name in methods}
    examples = []
    for batch in complete:
        archive = {str(pair.id): saved_reference(pair) for pair in batch.pairs}
        grades = {str(pair.id): GRADES[pair.resolved()] for pair in batch.pairs if pair.resolved() != "unrelated"}
        lexical = LexicalIndex([embedding_text(job) for job in archive.values()]).score(embedding_text(batch.query))
        cosine = cosines[batch.id] if cosines is not None else [None] * len(archive)
        ranked = ranks(compare(batch.query, archive, grades, cosine, lexical))
        exact = {key for key, grade in grades.items() if grade == 2}
        for method, candidates in ranked.items():
            per_method[method].append(ranking_metrics(candidates, grades, K))
            counts = audits[method]
            recovered = set()
            for item in candidates[:K]:
                status = action(item, method, SEMANTIC_THRESHOLD)
                if status in {"review", "deterministic_match"} and item.grade == 2:
                    recovered.add(item.id)
                if status == "review":
                    counts["review_flags"] += 1
                    if item.grade == 2:
                        counts["correct_reviews"] += 1
                    else:
                        counts["wrong_review_flags"] += 1
                        examples.append(ReviewError(batch_id=batch.id, pair_id=item.id, method=method, kind="nonduplicate_review"))
                if status == "deterministic_match" and item.grade != 2:
                    counts["false_definite"] += 1
                    examples.append(ReviewError(batch_id=batch.id, pair_id=item.id, method=method, kind="false_definite"))
            for item_id in sorted(exact - recovered):
                examples.append(ReviewError(batch_id=batch.id, pair_id=item_id, method=method, kind="missed_duplicate"))
            counts["exact_total"] += len(exact)
            counts["exact_recovered"] += len(recovered)

    metrics = {}
    for method, rows in per_method.items():
        counts = audits[method]
        metrics[method] = RetrievalMetrics(
            **{key: mean_known([row[key] for row in rows]) for key in ("precision", "recall", "ndcg")},
            **{key: counts[key] for key in ("exact_total", "exact_recovered", "false_definite",
                                           "review_flags", "wrong_review_flags")},
            reviews_per_correct_review=counts["review_flags"] / counts["correct_reviews"] if counts["correct_reviews"] else None,
        )
    return HumanReviewReport(
        total_batches=len(batches), total_pairs=sum(len(batch.pairs) for batch in batches),
        double_reviewed_pairs=len(judged), pending_adjudication=sum(pair.resolved() is None for pair in judged),
        unknown_pairs=sum(pair.resolved() == "unknown" for pair in judged),
        resolved_pairs=sum(pair.resolved() in GRADES for pair in judged),
        scored_batches=len(complete), agreement=raw, cohen_kappa=kappa,
        methods=metrics, examples=examples[:32],
    )
