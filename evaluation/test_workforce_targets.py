from decimal import Decimal
from itertools import product

from evaluation.workforce_allocation import Allocation
from evaluation.workforce_planning import make_case
from evaluation.workforce_targets import GoalOption, goal_frontiers, nondominated_plans


def option(key, hours, slots, hits, median):
    return GoalOption(Allocation((key,), Decimal(hours), Decimal(slots), Decimal(median)), hits, median)


def test_target_frontier_preserves_the_best_decision_for_each_budget():
    options = [
        option("base", 0, 0, 0, 1),
        option("slots", 0, 2, 3, 5),
        option("dominated", 1, 2, 3, 4),
        option("hours", 2, 0, 3, 6),
        option("full", 2, 2, 5, 7),
        option("improved-tie", 3, 2, 5, 8),
    ]
    frontier = nondominated_plans(options)
    assert {item.plan.choices[0] for item in frontier} == {"base", "slots", "hours", "full", "improved-tie"}
    for hours, slots, minimum in product(range(5), range(4), range(6)):
        take = lambda rows: next((item for item in sorted(rows, key=GoalOption.rank)
                                  if item.plan.fits(hours, slots) and item.hits >= minimum), None)
        assert take(options) == take(frontier)
        best = lambda rows: max((item for item in rows if item.plan.fits(hours, slots)),
                                key=GoalOption.performance).performance()
        assert best(options) == best(frontier)


def test_holdout_can_reject_the_plan_selected_without_seeing_holdout_draws():
    rows = [{"id": "sample", "market": "us", "planning_demand": 20,
             "recruiter_hours": 4, "interview_slots": 4,
             "scenarios": {"0:0": {"starts": 4}, "50:0": {"starts": 9}}}]
    case = goal_frontiers(rows, {"reference": {"sample": {"0:0": [4, 5, 14, 15], "50:0": [10, 11, 7, 8]}}}, 4)
    scope = case["scopes"]["reference"]["all"]
    assert scope["goals"]["50"] == 10
    first, second = scope["frontiers"]["10"]
    assert (first["selection_hits"], first["holdout_hits"]) == (0, 2)
    assert second["scenarios"] == {"sample": "50:0"}
    assert (second["selection_hits"], second["holdout_hits"], second["holdout_median"]) == (2, 0, 7.5)


def test_canonical_goal_options_keep_scopes_and_find_a_plan_or_report_a_gap():
    case = make_case()
    data = case["uncertainty"]["goal_feasibility"]
    assert case["version"] == 4
    assert data["selection_replays"] == data["holdout_replays"] == 150
    reference = data["scopes"]["reference"]["all"]
    downside = data["scopes"]["supply_downside"]["all"]
    assert reference["goals"]["45"] == 62
    assert reference["goals"]["60"] == 83

    def available(scope, percent):
        return [plan for plan in scope["frontiers"][str(scope["goals"][percent])]
                if plan["extra_hours"] <= 8 and plan["extra_slots"] <= 8]

    recommended = next(plan for plan in available(reference, "45") if plan["selection_hits"] >= 120)
    assert (recommended["extra_hours"], recommended["extra_slots"], recommended["holdout_hits"]) == (0.875, 2.5, 124)
    assert max(plan["selection_hits"] for plan in available(downside, "45")) == 116
    assert max(plan["selection_hits"] for plan in available(reference, "60")) == 0
    assert max(plan["selection_median"] for plan in available(reference, "60")) > 60

    for scopes in data["scopes"].values():
        for scope, definition in scopes.items():
            ids = {row["id"] for row in case["segments"] if scope in ("all", row["market"], row["id"])}
            for frontier in definition["frontiers"].values():
                assert any(row["extra_hours"] == row["extra_slots"] == 0 for row in frontier)
                assert all(row["scenarios"].keys() == ids for row in frontier)
                assert all(0 <= row["selection_hits"] <= 150 and 0 <= row["holdout_hits"] <= 150 for row in frontier)
