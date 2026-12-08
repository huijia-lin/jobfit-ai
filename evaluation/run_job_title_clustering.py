"""Discover candidate aliases using an offline synthetic job-title benchmark."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
from json import dumps, loads
from pathlib import Path

from jobfit.job_families import AMBIGUOUS_TITLES, TAXONOMY_VERSION, classify_family, title_key

from .job_title_cluster_report import render_report
from .run_job_retrieval import MINILM, REVISION, load_embeddings

ROOT = Path(__file__).resolve().parent
DISTANCE_GRID = (0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.60, 0.70, 0.80)
BOILERPLATE = (
    "Join a collaborative team that values clear communication and continuous improvement. "
    "You will partner with stakeholders, contribute to cross-functional initiatives, and share progress on key priorities. "
    "We offer professional development opportunities, regular feedback, and a supportive working environment. "
    "The successful candidate will organize competing priorities and build strong working relationships."
)


@dataclass(frozen=True)
class Example:
    id: str
    title: str
    context: str
    family: str


def load_examples() -> tuple[list[Example], list[Example]]:
    corpus = loads((ROOT / "job_title_cluster_cases.json").read_text(encoding="utf-8"))
    if corpus["version"] != 1:
        raise ValueError("Unsupported job-title fixture version.")
    development, test = ([Example(**item) for item in corpus[name]] for name in ("development", "test"))
    if len({item.id for item in development + test}) != len(development) + len(test):
        raise ValueError("Job title example IDs must be unique.")
    if {title_key(item.title) for item in development} & {title_key(item.title) for item in test}:
        raise ValueError("Development and test titles must be disjoint after title normalization.")
    return development, test


def pairwise(expected: list[str], predicted: list[str | int]) -> dict:
    pairs = list(zip(expected, predicted, strict=True))
    true_positive = false_positive = false_negative = 0
    for (actual_a, clustered_a), (actual_b, clustered_b) in combinations(pairs, 2):
        actual_same, clustered_same = actual_a == actual_b, clustered_a == clustered_b
        true_positive += actual_same and clustered_same
        false_positive += clustered_same and not actual_same
        false_negative += actual_same and not clustered_same
    predicted_pairs, relevant_pairs = true_positive + false_positive, true_positive + false_negative
    precision = true_positive / predicted_pairs if predicted_pairs else 0.0
    recall = true_positive / relevant_pairs if relevant_pairs else 0.0
    denominator = 0.25 * precision + recall
    return {"precision": precision, "recall": recall, "f05": 1.25 * precision * recall / denominator if denominator else 0.0,
            "correct_pairs": true_positive, "false_pairs": false_positive, "missed_pairs": false_negative,
            "groups": len(set(predicted))}


def cluster(distances, limit: float) -> list[int]:
    from sklearn.cluster import AgglomerativeClustering

    return AgglomerativeClustering(n_clusters=None, metric="precomputed", linkage="complete",
                                   distance_threshold=limit).fit_predict(distances).tolist()


def select_distance(distances, development: list[Example]) -> float:
    expected = [item.family for item in development]

    def objective(limit):
        result = pairwise(expected, cluster(distances, limit))
        return result["f05"], result["precision"], -limit

    return max(DISTANCE_GRID, key=objective)


def title_anchor(example: Example) -> str | None:
    known = classify_family(example.title, "")
    return known.id.value if known.source == "title" else None


def false_examples(examples: list[Example], labels: list[int]) -> list[dict]:
    mistakes = [(a, b) for (a, first), (b, second) in combinations(zip(examples, labels, strict=True), 2)
                if first == second and a.family != b.family]
    mistakes.sort(key=lambda pair: (title_key(pair[0].title) != title_key(pair[1].title), pair[0].id, pair[1].id))
    return [{"left_title": a.title, "left_family": a.family, "right_title": b.title, "right_family": b.family}
            for a, b in mistakes[:5]]


def group_aliases(labels: list[int], examples: list[Example], distances) -> tuple[list[dict], list[dict]]:
    groups = defaultdict(list)
    titles = defaultdict(list)
    for index, (label, example) in enumerate(zip(labels, examples, strict=True)):
        groups[label].append(index)
        titles[title_key(example.title)].append(index)

    proposals, withheld = [], []
    for key, occurrences in sorted(titles.items()):
        if title_anchor(examples[occurrences[0]]) is not None:
            continue
        example_titles = sorted({examples[index].title for index in occurrences})
        clusters = {labels[index] for index in occurrences}
        if key in AMBIGUOUS_TITLES:
            withheld.append({"titles": example_titles, "reason": "ambiguous_title"})
            continue
        if len(clusters) != 1:
            withheld.append({"titles": example_titles, "reason": "split_contexts"})
            continue

        members = groups[next(iter(clusters))]
        anchors = [(index, family) for index in members if (family := title_anchor(examples[index])) is not None]
        families = {family for _, family in anchors}
        if len(families) != 1:
            reason = "conflicting_anchors" if families else "no_anchor"
            withheld.append({"titles": example_titles, "reason": reason})
            continue
        family = next(iter(families))
        evidence = [{"title": examples[index].title, "context": examples[index].context} for index in occurrences]
        proposals.append({
            "key": key, "titles": example_titles, "family": family, "evidence": evidence,
            "anchors": sorted({examples[index].title for index, _ in anchors}),
            "minimum_anchor_cosine": round(min(1 - float(distances[left][right])
                                                for left in occurrences for right, _ in anchors), 5),
            "review_status": "needs_review",
        })
    return proposals, withheld


def distance_matrices(development: list[Example], test: list[Example], model_dir: Path) -> tuple:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_distances

    all_examples = development + test
    cutoff = len(development)
    train_titles = [" ".join(item.title.split()) for item in development]
    titles = [" ".join(item.title.split()) for item in all_examples]
    contexts = [f"{item.title}\n{item.context}" for item in all_examples]
    lexical = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True).fit(train_titles)
    matrices = {}
    vectors = (("title_tfidf", lexical.transform(titles)),
               ("minilm_title", load_embeddings(model_dir, titles)),
               ("minilm_context", load_embeddings(model_dir, contexts)))
    for method, values in vectors:
        matrices[method] = tuple(cosine_distances(block).round(7) for block in (values[:cutoff], values[cutoff:]))
    stress_texts = [f"{item.title}\n{item.context}\n{BOILERPLATE}" for item in test]
    stress = cosine_distances(load_embeddings(model_dir, stress_texts)).round(7)
    return matrices, stress


def evaluate(development: list[Example], test: list[Example], matrices: dict, stress) -> dict:
    expected = [item.family for item in test]
    baseline = []
    for sample in test:
        family = classify_family(sample.title, sample.context)
        baseline.append(family.id.value if family.id.value != "unknown" else f"singleton-{sample.id}")
    metrics = {"taxonomy": {"distance_limit": None, **pairwise(expected, baseline)}}
    assignments = {}
    for method, (training, held_out) in matrices.items():
        limit = select_distance(training, development)
        labels = cluster(held_out, limit)
        assignments[method] = labels
        metrics[method] = {"distance_limit": limit, **pairwise(expected, labels)}

    encoded = assignments["minilm_context"]
    proposals, withheld = group_aliases(encoded, test, matrices["minilm_context"][1])
    reference = defaultdict(set)
    grouped = defaultdict(list)
    for example, label in zip(test, encoded, strict=True):
        reference[title_key(example.title)].add(example.family)
        grouped[label].append(example)
    for item in proposals:
        item["matches_synthetic_label"] = reference[item["key"]] == {item["family"]}
    groups = [[{"title": item.title, "context": item.context, "family": item.family} for item in items]
              for items in grouped.values()]
    fixed_limit = metrics["minilm_context"]["distance_limit"]
    stressed = pairwise(expected, cluster(stress, fixed_limit))
    return {
        "version": 1, "taxonomy_version": TAXONOMY_VERSION, "model": MINILM, "revision": REVISION,
        "development_examples": len(development), "test_examples": len(test),
        "test_families": len(set(expected)), "metrics": metrics, "proposals": proposals, "withheld": withheld,
        "context_clusters": groups,
        "false_grouping_examples": {method: false_examples(test, labels) for method, labels in assignments.items()},
        "boilerplate_stress": {"distance_limit": fixed_limit, **stressed},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "reports")
    args = parser.parse_args()
    development, test = load_examples()
    matrices, stress = distance_matrices(development, test, args.model_dir)
    report = evaluate(development, test, matrices, stress)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "job_title_clusters.json").write_text(dumps(report, indent=2) + "\n", encoding="utf-8")
    (args.output_dir / "job_title_clusters.html").write_text(render_report(report), encoding="utf-8")
    print(dumps({"metrics": report["metrics"], "proposals": len(report["proposals"]),
                 "withheld": len(report["withheld"])}, indent=2))


if __name__ == "__main__":
    main()
