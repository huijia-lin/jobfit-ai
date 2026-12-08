"""Regression tests for metric denominators, rank rules, and duplicate hints."""
from math import log2

from pytest import approx, fixture

from jobfit.retrieval import Comparison, LexicalIndex, action, compare, ranking_metrics, ranks

from evaluation.run_job_retrieval import ROOT, load_corpus, pick_threshold


@fixture
def corpus():
    archive, queries = load_corpus((ROOT / "job_retrieval_cases.json").read_bytes())
    return archive, {query.id: query for query in queries}


def test_rule_priority_and_conflicting_requisition_remains_related(corpus):
    archive, queries = corpus
    cosine = [1.0 if key == "bi-01" else 0.9 if key == "bi-02" else 0.0 for key in archive]
    query = queries["test-bi-url-conflict"]
    ranked = ranks(compare(query.job, archive, query.grades, cosine, cosine))
    assert ranked["embeddings"][0].id == "bi-01"
    assert ranked["hybrid"][0].id == ranked["lexical"][0].id == "bi-02"
    assert action(ranked["hybrid"][0], "hybrid", 0.7) == "deterministic_match"
    conflict = ranked["embeddings"][0]
    assert conflict.conflicting_requisitions and conflict.method == "url"
    assert action(conflict, "rules", 0.7) == "review"
    assert action(conflict, "hybrid", 0.7) == action(conflict, "lexical", 0.7) == "related_only"


def test_ambiguous_identical_descriptions_never_produce_definite_matches(corpus):
    archive, queries = corpus
    scores = [1.0 if key in {"bi-01", "bi-02"} else 0.0 for key in archive]
    query = queries["test-bi-missing"]
    ranked = ranks(compare(query.job, archive, query.grades, scores, scores))
    top = ranked["hybrid"][:2]
    assert {item.id for item in top} == {"bi-01", "bi-02"}
    assert all(action(item, "hybrid", 0.7) == "review" for item in top)


def test_paraphrases_need_same_company_and_threshold_for_manual_review(corpus):
    archive, queries = corpus
    scores = [0.86 if key in {"de-01", "de-02"} else 0.0 for key in archive]
    query = queries["test-de-repost"]
    matches = {item.id: item for item in compare(query.job, archive, query.grades, scores, scores)}
    assert matches["de-01"].method is None
    assert action(matches["de-01"], "hybrid", 0.7) == "review"
    assert action(matches["de-01"], "hybrid", 0.9) == "related_only"
    assert action(matches["de-01"], "embeddings", 0.7) == "related_only"
    assert action(matches["de-02"], "hybrid", 0.7) == "related_only"


def test_metric_denominators_and_graded_order():
    related = Comparison("related", 0.8, 1, None, "new_opportunity", False, False, 1)
    exact = Comparison("exact", 0.7, 1, "requisition", "previously_saved", True, False, 2)
    result = ranking_metrics([related, exact], {"exact": 2, "related": 1}, 3)
    assert result == {"precision": approx(2 / 3), "recall": 1, "ndcg": approx((1 + 3/log2(3)) / (3 + 1/log2(3)))}
    assert ranking_metrics([], {}, 3) == {"precision": 0, "recall": None, "ndcg": None}
    assert ranking_metrics([], {"exact": 2}, 3) == {"precision": 0, "recall": 0, "ndcg": 0}


def test_threshold_selection_only_scores_eligible_semantic_review_pairs():
    examples = [
        Comparison("positive", 0.79, 0, None, "new_opportunity", True, False, 2),
        Comparison("negative", 0.66, 0, None, "new_opportunity", True, False, 0),
        Comparison("different-org", 0.99, 0, None, "new_opportunity", False, False, 0),
        Comparison("conflicting-req", 0.99, 0, None, "new_opportunity", True, True, 1),
    ]
    assert pick_threshold([examples]) == 0.75


def test_lexical_comparator_ranks_term_matches():
    index = LexicalIndex(["Plan distribution with forecasts and safety stock.",
                          "Plan staff sessions and coordinate office activities."])
    scores = index.score("Plan safety stock and regional forecasts.")
    assert scores[0] > scores[1] > 0
    assert index.score("Kafka") == [0, 0]
