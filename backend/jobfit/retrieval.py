"""Shared retrieval rankers and metrics for offline and locally reviewed job pairs."""
import re
from collections import Counter
from dataclasses import dataclass
from math import log1p, log2
from statistics import mean

from .models import Job, SavedJob
from .tracking import METHODS, duplicate, normalized_company, normalized_req

WORDS = re.compile(r"\b\w{2,}\b")


@dataclass(frozen=True)
class Comparison:
    id: str
    cosine: float | None
    bm25: float
    method: str | None
    decision: str
    same_company: bool
    conflicting_requisitions: bool
    grade: int

    @property
    def definite(self) -> bool:
        return self.decision in {"previously_saved", "already_applied"}


def embedding_text(job: Job) -> str:
    return f"{job.title}\n{job.description}"


class LexicalIndex:
    """BM25 over the same title and description given to the encoder."""

    def __init__(self, texts: list[str]):
        self.documents = [Counter(WORDS.findall(text.casefold())) for text in texts]
        self.lengths = [sum(doc.values()) for doc in self.documents]
        self.average_length = mean(self.lengths)
        frequencies = Counter(term for document in self.documents for term in document)
        self.idf = {term: log1p((len(texts) - count + 0.5) / (count + 0.5))
                    for term, count in frequencies.items()}

    def score(self, text: str) -> list[float]:
        terms = set(WORDS.findall(text.casefold()))
        k1, b = 1.2, 0.75
        scores = []
        for document, length in zip(self.documents, self.lengths, strict=True):
            normalization = k1 * (1 - b + b * length / self.average_length)
            scores.append(sum(self.idf[term] * document[term] * (k1 + 1) / (document[term] + normalization)
                              for term in sorted(terms & document.keys())))
        return scores


def compare(query: Job, archive: dict[str, SavedJob], grades: dict[str, int],
            cosine_scores, lexical_scores) -> list[Comparison]:
    candidates = []
    company = normalized_company(query.company)
    query_req = normalized_req(query.requisition_id)
    for (key, record), cosine, bm25 in zip(archive.items(), cosine_scores, lexical_scores, strict=True):
        match = duplicate(query, [record])
        archive_req = normalized_req(record.requisition_id)
        candidates.append(Comparison(key, float(cosine) if cosine is not None else None, bm25, match.method, match.result,
                                     bool(company and company == normalized_company(record.company)),
                                     bool(query_req and archive_req and query_req != archive_req),
                                     grades.get(key, 0)))
    return candidates


def ranks(candidates: list[Comparison]) -> dict[str, list[Comparison]]:
    rules = sorted((item for item in candidates if item.method),
                   key=lambda item: (not item.definite, METHODS.index(item.method), item.id))
    definite = [item for item in rules if item.definite]
    lexical = sorted((item for item in candidates if not item.definite and item.bm25 > 0),
                     key=lambda item: (-item.bm25, item.id))
    rankings = {"rules": rules, "lexical": definite + lexical}
    if candidates and all(item.cosine is not None for item in candidates):
        embeddings = sorted(candidates, key=lambda item: (-round(item.cosine, 6), item.id))
        rankings["embeddings"] = embeddings
        rankings["hybrid"] = definite + [item for item in embeddings if not item.definite]
    return rankings


def action(item: Comparison, method: str, threshold: float) -> str:
    if method == "embeddings":
        return "related_only"
    if item.definite and not item.conflicting_requisitions:
        return "deterministic_match"
    if method == "rules":
        return "review" if item.method else "related_only"
    if item.conflicting_requisitions:
        return "related_only"
    semantic_review = (method == "hybrid" and item.same_company and item.cosine is not None
                       and item.cosine >= threshold)
    if item.method or semantic_review:
        return "review"
    return "related_only"


def ranking_metrics(ranking: list[Comparison], grades: dict[str, int], k: int) -> dict[str, float | None]:
    def dcg(values):
        return sum((2**grade - 1) / log2(rank + 2) for rank, grade in enumerate(values))

    observed = [item.grade for item in ranking[:k]]
    relevant = sum(grade > 0 for grade in observed)
    ideal = dcg(sorted(grades.values(), reverse=True)[:k])
    return {"precision": relevant / k, "recall": relevant / len(grades) if grades else None,
            "ndcg": dcg(observed) / ideal if ideal else None}
