from datetime import date

from evaluation.workforce_forecast import (
    HISTORY, HOLDOUT_ORIGINS, HORIZON, aggregate_weeks, audit_by_scope, forecast, summarize_weeks,
)
from evaluation.workforce_planning import make_case


def test_holdout_outcomes_cannot_change_model_choice_or_replay_range():
    history = [week // 52 for week in range(HISTORY)]
    changed = history[:HOLDOUT_ORIGINS[0]] + [100] * (2 * HORIZON)

    def segment(observations):
        return {"id": "analytics", "market": "east", "forecast": forecast(observations)}

    def audit(observations):
        return audit_by_scope([segment(observations)], {"analytics": observations}, date(2026, 12, 7))

    assert segment(history)["forecast"]["model"] == segment(changed)["forecast"]["model"]
    before, after = (result["scopes"]["all"] for result in (audit(history), audit(changed)))
    assert before["radius"] == after["radius"]
    prior, shocked = (next(iter(result["windows"].values())) for result in (before, after))
    for left, right in zip(prior["weeks"], shocked["weeks"], strict=True):
        for field in ("week", "selected", "baseline", "lower", "upper"):
            assert left[field] == right[field]
        assert right["coverage"] == "above"
    assert shocked["metrics"]["mae"] > prior["metrics"]["mae"]


def test_scoped_replays_sum_volumes_before_scoring_aligned_weeks():
    # Errors in different segments cancel for a capacity plan that spans both.
    weeks = aggregate_weeks([[(10, 8, 7), (1, 2, 1)], [(0, 2, 1), (6, 7, 6)]])
    assert weeks == [(10, 10, 8), (7, 9, 7)]


def test_replay_range_covers_exact_boundaries_and_can_be_zero_at_zero_volume():
    flat = [0] * HISTORY
    segment = {"id": "flat", "market": "east", "forecast": forecast(flat)}
    scope = audit_by_scope([segment], {"flat": flat}, date(2026, 12, 7))["scopes"]["east"]
    assert scope["radius"] == 0
    assert scope["metrics"] == {
        "weeks": 26, "actual_total": 0, "mae": 0, "baseline_mae": 0, "mean_bias": 0,
        "covered": 26, "coverage": 1, "actual_above": 0, "actual_below": 0, "mean_range_width": 0,
    }
    summary = summarize_weeks([
        {"actual": 0, "baseline": 4, "error": 1, "lower": 0.5, "upper": 1.5, "coverage": "below"},
        {"actual": 5, "baseline": 2, "error": -3, "lower": 1, "upper": 3, "coverage": "above"},
    ])
    assert (summary["mae"], summary["baseline_mae"], summary["mean_bias"]) == (2, 3.5, -1)
    assert (summary["covered"], summary["actual_above"], summary["actual_below"]) == (0, 1, 1)


def test_synthetic_audit_covers_both_windows_and_respects_market_scope():
    case = make_case()
    assert case["version"] == 6
    audit = case["forecast_audit"]
    assert audit["calibration_weeks"] == 39
    assert set(audit["scopes"]) == {"all", *case["markets"], *(row["id"] for row in case["segments"])}
    all_markets = audit["scopes"]["all"]
    assert list(all_markets["windows"]) == ["2026-06-08", "2026-09-07"]
    for start, window in all_markets["windows"].items():
        assert len(window["weeks"]) == HORIZON
        assert window["weeks"][0]["week"] == start
        for index, week in enumerate(window["weeks"]):
            market_weeks = [audit["scopes"][market]["windows"][start]["weeks"][index] for market in case["markets"]]
            for field in ("actual", "selected", "baseline"):
                assert week[field] == round(sum(row[field] for row in market_weeks), 2)
    for scope in audit["scopes"].values():
        metrics = scope["metrics"]
        assert metrics["weeks"] == metrics["actual_above"] + metrics["actual_below"] + metrics["covered"] == 26
