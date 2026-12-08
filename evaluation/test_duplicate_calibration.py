from collections import Counter

import pytest

from evaluation.run_duplicate_calibration import (
    PAIRS_PER_GROUP, Pair, brier, group_brier_delta, reliability_bins, split_by_query, synthetic_pairs,
)


def test_group_split_keeps_all_variants_in_only_one_partition():
    pairs = synthetic_pairs(seed=17, groups=40, cohort="standard")
    train, calibration, test = split_by_query(pairs, seed=18)
    partitions = [{pair.query_group for pair in rows} for rows in (train, calibration, test)]
    assert [len(keys) for keys in partitions] == [20, 10, 10]
    assert all(not left & right for index, left in enumerate(partitions) for right in partitions[index + 1:])
    assert len(train) + len(calibration) + len(test) == len(pairs)
    assert set(Counter(pair.query_group for pair in pairs).values()) == {PAIRS_PER_GROUP}
    assert synthetic_pairs(seed=17, groups=40, cohort="shift")[0].query_group not in set.union(*partitions)


def test_brier_score_is_mean_squared_probability_error():
    assert brier([0.2, 0.8], [0, 1]) == pytest.approx(0.04)
    assert brier([0.5, 0.5], [0, 1]) == pytest.approx(0.25)


def test_bins_keep_counts_mark_empty_bins_and_include_score_one():
    bins = reliability_bins([0.0, 0.2, 0.31, 1.0], [0, 1, 0, 1], count=5)
    assert [item["count"] for item in bins] == [1, 2, 0, 0, 1]
    assert bins[1]["mean_score"] == pytest.approx(0.255)
    assert bins[1]["observed_rate"] == 0.5
    assert bins[2]["mean_score"] is None and bins[2]["observed_rate"] is None
    assert bins[-1]["mean_score"] == bins[-1]["observed_rate"] == 1
    with pytest.raises(ValueError):
        reliability_bins([float("nan")], [0])


def test_paired_group_bootstrap_preserves_sign_and_query_grouping():
    pairs = [Pair("a", 0.4, 0.5, 0), Pair("a", 0.8, 0.7, 1),
             Pair("b", 0.9, 0.8, 1), Pair("b", 0.7, 0.4, 0)]
    base = [0.5] * len(pairs)
    candidate = [0, 1, 1, 0]
    assert group_brier_delta(base, candidate, pairs, seed=33) == [-0.25, -0.25]
    assert group_brier_delta(base, base, pairs, seed=33) == [0, 0]
