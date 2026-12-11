from random import Random

from evaluation.workforce_planning import make_case
from evaluation.workforce_uncertainty import BLOCK_WEEKS, REPLAYS, residual_path, sample_rates, summarize


def test_demand_blocks_do_not_cross_fold_boundaries():
    horizon = 13
    path = residual_path(Random(123), 2, horizon, horizon)
    assert len(path) == horizon
    for start in range(0, horizon, BLOCK_WEEKS):
        block = path[start:start + BLOCK_WEEKS]
        fold, week = block[0]
        assert block == [(fold, week + i) for i in range(len(block))]
        assert 0 <= fold < 2 and block[-1][1] < horizon
    assert sample_rates(Random(77), [0, 0, 0, 0, 0]) == (0, 0, 0)


def test_gain_uses_paired_differences_and_distinguishes_ties():
    result = summarize(
        baseline=[5.0, 9.0, 1.0],
        uniform=[8.0, 10.0, 3.0],
        targeted=[9.0, 10.0, 2.0],
        demand=[12.0, 15.0, 5.0],
    )
    assert result["targeted_gain"] == {"p10": -0.8, "p50": 0.0, "p90": 0.8}
    assert result["targeted_unfilled"]["p50"] == 3
    assert (result["wins"], result["ties"], result["losses"]) == (1, 1, 1)


def test_same_staffing_plans_tie_on_every_replay_and_downside_changes_outcomes():
    case = make_case()
    assert case["version"] == 3
    uncertainty = case["uncertainty"]
    assert uncertainty["replays"] == REPLAYS
    for scopes in uncertainty["outcomes"].values():
        assert scopes.keys() == case["allocations"]["scopes"].keys()
        for scope, budgets in scopes.items():
            assert budgets.keys() == case["allocations"]["scopes"][scope].keys()
            zero = budgets["0:0"]
            assert zero["baseline"] == zero["uniform"] == zero["targeted"]
            assert (zero["wins"], zero["ties"], zero["losses"]) == (0, REPLAYS, 0)
            for row in budgets.values():
                assert sum(row[key] for key in ("wins", "ties", "losses")) == REPLAYS
                for band in ("targeted", "targeted_gain", "targeted_unfilled"):
                    values = row[band]
                    assert values["p10"] <= values["p50"] <= values["p90"]
    reference = uncertainty["outcomes"]["reference"]["all"]["8:8"]
    downside = uncertainty["outcomes"]["supply_downside"]["all"]["8:8"]
    assert downside["targeted"]["p50"] < reference["targeted"]["p50"]
    assert downside["targeted_gain"]["p50"] < reference["targeted_gain"]["p50"]
    assert case["allocations"]["scopes"]["all"]["8:8"]["targeted"]["starts"] == 71.1158
