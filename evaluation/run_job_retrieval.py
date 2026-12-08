"""Benchmark archived job retrieval and duplicate hint safety on synthetic English postings."""
import argparse
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import file_digest, sha256
from json import dumps, loads
from pathlib import Path
from statistics import mean
from uuid import NAMESPACE_URL, uuid5

from jobfit.models import Job, SavedJob, Stage
from jobfit.retrieval import Comparison, LexicalIndex, action, compare, embedding_text, ranking_metrics, ranks
from jobfit.tracking import canonical_url, enrich

from .retrieval_report import render_report

ROOT = Path(__file__).resolve().parent
MINILM = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "e9a7bebe3474e74e8193da1a05abb5b5291dcb6a"
MODEL_HASHES = {
    "model.onnx": "6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452",
    "tokenizer.json": "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
}
CUTOFFS = (1, 3, 5)
REVIEW_THRESHOLDS = (0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90)
EPOCH = datetime(2026, 1, 1, tzinfo=UTC)


@dataclass(frozen=True)
class Query:
    id: str
    split: str
    scenario: str
    job: Job
    grades: dict[str, int]


def load_corpus(blob: bytes) -> tuple[dict[str, SavedJob], list[Query]]:
    corpus = loads(blob)
    if corpus["version"] != 1:
        raise ValueError("Unsupported retrieval fixture version.")
    archive = {}
    for item in corpus["archive"]:
        key = item["id"]
        job = enrich(Job.model_validate(item["job"]))
        if key in archive:
            raise ValueError(f"Duplicate archive ID {key}.")
        archive[key] = SavedJob(**job.model_dump(), id=uuid5(NAMESPACE_URL, key), stage=Stage.SAVED,
                                discovered_at=EPOCH, updated_at=EPOCH,
                                canonical_url=canonical_url(str(job.url)) if job.url else None)
    queries = []
    seen = set()
    for item in corpus["queries"]:
        key, split = item["id"], item["split"]
        same, related = set(item["same"]), set(item["related"])
        if key in seen or key in archive or split not in {"development", "test"}:
            raise ValueError(f"Invalid query ID or split {key}.")
        if same & related or (same | related) - archive.keys():
            raise ValueError(f"Overlapping or unknown relevance labels for {key}.")
        seen.add(key)
        grades = {**dict.fromkeys(same, 2), **dict.fromkeys(related, 1)}
        queries.append(Query(key, split, item["scenario"], enrich(Job.model_validate(item["job"])), grades))
    if {item.split for item in queries} != {"development", "test"} or len(archive) < max(CUTOFFS):
        raise ValueError("The archive and both query splits are required.")
    return archive, queries


def load_embeddings(model_dir: Path, texts: list[str]):
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    for name, expected in MODEL_HASHES.items():
        with (model_dir / name).open("rb") as handle:
            if file_digest(handle, "sha256").hexdigest() != expected:
                raise ValueError(f"{name} does not match the pinned MiniLM checkpoint.")
    tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=256)
    tokenizer.enable_padding()
    encoded = tokenizer.encode_batch(texts)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    model = ort.InferenceSession(str(model_dir / "model.onnx"), sess_options=options,
                                 providers=["CPUExecutionProvider"])
    batch = {name: np.asarray([getattr(item, attribute) for item in encoded], dtype=np.int64)
             for name, attribute in (("input_ids", "ids"), ("attention_mask", "attention_mask"),
                                     ("token_type_ids", "type_ids"))}
    hidden, = model.run(["last_hidden_state"], {item.name: batch[item.name] for item in model.get_inputs()})
    mask = batch["attention_mask"][:, :, None].astype(hidden.dtype)
    pooled = (hidden * mask).sum(axis=1) / mask.sum(axis=1)
    normalized = pooled / np.linalg.norm(pooled, axis=1, keepdims=True).clip(min=1e-12)
    if normalized.shape != (len(texts), 384) or not np.isfinite(normalized).all():
        raise ValueError("The model returned invalid embeddings.")
    return normalized


def pick_threshold(development: list[list[Comparison]]) -> float:
    # Fit a review heuristic on development queries only. Similarity is not a calibrated probability.
    candidates = [item for row in development for item in row if not item.method
                  and item.same_company and not item.conflicting_requisitions]

    def objective(threshold):
        true = sum(item.grade == 2 and item.cosine >= threshold for item in candidates)
        flags = sum(item.cosine >= threshold for item in candidates)
        positives = sum(item.grade == 2 for item in candidates)
        return (2 * true / (flags + positives) if flags + positives else 0, threshold)

    return max(REVIEW_THRESHOLDS, key=objective)


def evaluate(archive, queries, vectors, corpus_sha):
    split_at = len(archive)
    lexical = LexicalIndex([embedding_text(job) for job in archive.values()])
    comparisons = {query.id: compare(query.job, archive, query.grades, row @ vectors[:split_at].T,
                                     lexical.score(embedding_text(query.job)))
                   for query, row in zip(queries, vectors[split_at:], strict=True)}
    development = [comparisons[query.id] for query in queries if query.split == "development"]
    test = [query for query in queries if query.split == "test"]
    threshold = pick_threshold(development)
    rankings = {query.id: ranks(comparisons[query.id]) for query in test}
    metrics, safety, examples = {}, {}, []
    for method in rankings[test[0].id]:
        metrics[method] = {}
        for k in CUTOFFS:
            rows = [ranking_metrics(rankings[query.id][method], query.grades, k) for query in test]
            metrics[method][str(k)] = {
                metric: round(mean(value for row in rows if (value := row[metric]) is not None), 4)
                for metric in ("precision", "recall", "ndcg")
            }
        top = [item for query in test for item in rankings[query.id][method][:3]]
        statuses = [(item, action(item, method, threshold)) for item in top]
        safety[method] = {
            "same_requisition_retrieved": sum(item.grade == 2 for item in top),
            "same_requisition_flagged": sum(item.grade == 2 and status in {"deterministic_match", "review"}
                                            for item, status in statuses),
            "false_definite_matches": sum(item.grade != 2 and status == "deterministic_match" for item, status in statuses),
            "duplicate_review_flags": sum(status == "review" for _, status in statuses),
            "review_flags_not_same": sum(status == "review" and item.grade != 2 for item, status in statuses),
            "review_flags_on_known_conflicts": sum(status == "review" and item.conflicting_requisitions
                                                   for item, status in statuses),
            "known_conflicts_retrieved": sum(item.conflicting_requisitions for item in top),
        }
    for query in test:
        row = {"query": query.id, "scenario": query.scenario, "title": query.job.title}
        for method, ranking in rankings[query.id].items():
            row[method] = [{"id": item.id, "title": archive[item.id].title, "grade": item.grade,
                            "cosine": round(item.cosine, 4), "bm25": round(item.bm25, 4),
                            "action": action(item, method, threshold)}
                           for item in ranking[:3]]
        examples.append(row)
    return {
        "model": MINILM, "model_revision": REVISION, "corpus_sha256": corpus_sha,
        "archive_size": len(archive), "development_queries": len(development), "test_queries": len(test),
        "queries_with_relevant_jobs": sum(bool(query.grades) for query in test),
        "same_requisition_labels": sum(sum(grade == 2 for grade in query.grades.values()) for query in test),
        "semantic_review_threshold": threshold, "metrics": metrics, "safety_at_3": safety,
        "examples": examples,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", required=True, type=Path, help="Contains the pinned model.onnx and tokenizer.json.")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "reports")
    args = parser.parse_args()
    blob = (ROOT / "job_retrieval_cases.json").read_bytes()
    archive, queries = load_corpus(blob)
    texts = [embedding_text(job) for job in archive.values()] + [embedding_text(query.job) for query in queries]
    results = evaluate(archive, queries, load_embeddings(args.model_dir, texts), sha256(blob).hexdigest())
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "job_retrieval.json").write_text(dumps(results, indent=2) + "\n", encoding="utf-8")
    (args.output_dir / "job_retrieval.html").write_text(render_report(results), encoding="utf-8")
    print(dumps({key: results[key] for key in ("metrics", "safety_at_3")}, indent=2))


if __name__ == "__main__":
    main()
