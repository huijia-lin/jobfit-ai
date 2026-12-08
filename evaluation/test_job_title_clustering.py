from pytest import approx, importorskip

from evaluation import run_job_title_clustering as clustering
from evaluation.run_job_title_clustering import Example, group_aliases, load_examples, pairwise, select_distance
from jobfit.job_families import title_key


def sample(title, number, family="data_science"):
    return Example(str(number), title, f"Synthetic duty example {number}.", family)


def distances(size):
    return [[0 if row == column else 0.18 for column in range(size)] for row in range(size)]


def test_pairwise_metrics_distinguish_false_groupings_and_missed_pairs():
    result = pairwise(["a", "a", "b", "b"], [1, 1, 1, 2])
    assert result["precision"] == approx(1 / 3)
    assert result["recall"] == 0.5
    assert (result["correct_pairs"], result["false_pairs"], result["missed_pairs"]) == (1, 2, 1)


def test_development_threshold_prefers_tighter_ties(monkeypatch):
    examples = [sample("Example A", 1), sample("Example B", 2), sample("Example C", 3, "business_intelligence")]

    def simulated_clusters(_, threshold):
        if threshold < 0.30:
            return [0, 1, 2]
        if threshold <= 0.45:
            return [0, 0, 1]
        return [0, 0, 0]

    monkeypatch.setattr(clustering, "cluster", simulated_clusters)
    assert select_distance(None, examples) == 0.30


def test_proposal_uses_confirmed_title_anchor_instead_of_fixture_family():
    examples = [sample("BI Analyst", 1), sample("BI Reporting Analyst", 2), sample("Business Analyst", 3)]
    proposals, withheld = group_aliases([0] * len(examples), examples, distances(len(examples)))
    proposal, = proposals
    assert proposal["family"] == "business_intelligence"
    assert proposal["review_status"] == "needs_review"
    assert proposal["anchors"] == ["BI Analyst"]
    assert proposal["minimum_anchor_cosine"] == approx(0.82)
    assert proposal["evidence"][0]["context"] == examples[1].context
    assert withheld == [{"titles": ["Business Analyst"], "reason": "ambiguous_title"}]


def test_conflicting_anchors_missing_anchors_and_split_contexts_withhold_candidates():
    examples = [sample("BI Analyst", 1), sample("Data Engineer", 2), sample("Data Solutions Specialist", 3),
                sample("Data Operations Specialist", 4), sample("Data Scientist", 5),
                sample("Senior Data Operations Specialist", 6), sample("Revenue Controller", 7)]
    proposals, withheld = group_aliases([0, 0, 0, 1, 1, 2, 2], examples, distances(len(examples)))
    assert proposals == []
    assert {row["reason"] for row in withheld} == {"conflicting_anchors", "no_anchor", "split_contexts"}


def test_curated_partitions_do_not_reuse_normalized_titles():
    dev, test = load_examples()
    assert not {title_key(row.title) for row in dev} & {title_key(row.title) for row in test}
    ambiguous = {row.family for row in test if row.title == "Business Analyst"}
    assert len(ambiguous) == 3


def test_complete_linkage_does_not_connect_distant_titles_through_a_bridge():
    importorskip("sklearn")
    np = importorskip("numpy")
    matrix = np.array([[0.0, 0.18, 0.72], [0.18, 0.0, 0.21], [0.72, 0.21, 0.0]])
    labels = clustering.cluster(matrix, 0.4)
    assert labels[0] == labels[1] and labels[2] != labels[0]
