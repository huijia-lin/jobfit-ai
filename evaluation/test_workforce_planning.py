import json
from math import isclose

from evaluation.run_workforce_planning import generate
from evaluation.workforce_forecast import forecast, predict
from evaluation.workforce_planning import (
    ADJUSTMENTS, HISTORY, HORIZON, Journey, funnel, funnel_rates,
    make_case, match_skill_bundle, project,
)


def test_seasonal_forecast_uses_only_past_year_and_recent_drift():
    history = [2] * 52 + [4] * 13
    assert predict(history, "seasonal_naive") == [2] * HORIZON
    assert predict(history, "seasonal_drift") == [4] * HORIZON
    assert predict([4] * 52 + [0] * 13, "seasonal_drift") == [0] * HORIZON


def test_backtests_and_range_are_calculated_for_every_week():
    trend = [1 + week // 52 for week in range(HISTORY)]
    result = forecast(trend)
    assert result["model"] == "seasonal_drift"
    assert result["calibration_errors"] == 26
    assert len(result["point"]) == HORIZON
    assert all(0 <= low <= point <= high for low, point, high in
               zip(result["lower"], result["point"], result["upper"], strict=True))


def test_funnel_excludes_recent_applicants_and_counts_only_in_window_events():
    rows = [
        Journey((-50, -48, -43, -32, -19)),
        Journey((-50, -45, -40), closed_day=-36),
        Journey((-50, -45, -40, -4)),
        Journey((-50, -46), closed_day=-5),
        Journey((-12, -10, -6)),
        Journey((1,)),
    ]
    result = funnel(rows)
    assert result["counts"] == [4, 4, 3, 1, 1]
    assert result["waits"][1] == [2, 5, 5, 4]
    assert result["waits"][3] == [11]
    assert (result["recent"], result["closed"], result["pending"]) == (1, 1, 2)
    assert funnel_rates([0, 0, 0, 0, 0]) == (0.0, 0.0, 0.0)


def test_talent_matching_requires_the_full_bundle():
    total, missing = match_skill_bundle([{"SQL", "Python"}, {"SQL"}, {"R"}], ("SQL", "Python"))
    assert total == 1
    assert missing == {"SQL": 1, "Python": 2}


def test_capacity_applies_stage_lags_limits_and_demand_cap():
    future = [0] * 6
    supply = [10] + [0] * 5
    slow = project(future, supply, 20, 3, 2, (1.0, 1.0, 1.0))
    assert slow["weekly_starts"] == [0, 0, 0, 2, 2, 2]
    assert slow["open_roles"] == 14
    faster = project(future, supply, 20, 3, 4, (1.0, 1.0, 1.0))
    assert faster["weekly_starts"] == [0, 0, 0, 4, 4, 2]
    capped = project(future, supply, 3, 3, 4, (1.0, 1.0, 1.0))
    assert capped["starts"] == 3
    assert capped["open_roles"] == 0


def test_synthetic_case_and_dashboard_reproduce(tmp_path):
    case = make_case()
    assert case == make_case()
    assert case["source"] == "synthetic"
    assert len(case["week_labels"]) == 20 + HORIZON
    assert len({row["id"] for row in case["segments"]}) == len(case["segments"])
    for row in case["segments"]:
        assert row["qualified_in_time"] <= row["qualified"] <= row["pool"]
        assert row["supply_shortfall"] == max(0, row["required_qualified"] - row["qualified_in_time"])
        counts = row["funnel"]["counts"]
        assert counts == sorted(counts, reverse=True)
        assert counts[0] == counts[-1] + row["funnel"]["closed"] + row["funnel"]["pending"]
        assert len(row["scenarios"]) == len(ADJUSTMENTS) ** 2
        for scenario in row["scenarios"].values():
            assert isclose(scenario["starts"] + scenario["open_roles"], row["planning_demand"], abs_tol=0.0002)
    generate(tmp_path)
    report = (tmp_path / "workforce_planning.html").read_text()
    machine_readable = json.loads((tmp_path / "workforce_planning.json").read_text())
    assert machine_readable == case
    assert "__WORKFORCE_CASE_DATA__" not in report
    assert "Synthetic data case study" in report
