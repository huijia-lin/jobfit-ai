from decimal import Decimal

from evaluation.workforce_allocation import allocation_matrix
from evaluation.workforce_planning import make_case


def segment(identifier, scenarios):
    return {"id": identifier, "recruiter_hours": 4, "interview_slots": 4,
            "scenarios": {key: {"starts": starts} for key, starts in scenarios.items()}}


def test_targeted_allocation_beats_uniform_under_two_constraints():
    rows = [
        segment("a", {"0:0": 5, "0:50": 8, "50:0": 5, "50:50": 8, "-25:0": 100}),
        segment("b", {"0:0": 2, "0:50": 2, "50:0": 7, "50:50": 7, "-25:0": 100}),
    ]
    result = allocation_matrix(rows)["2:2"]
    assert result["targeted"] == {
        "scenarios": {"a": "0:50", "b": "50:0"}, "extra_hours": 2, "extra_slots": 2, "starts": 15,
    }
    assert result["uniform"] == {
        "scenarios": {"a": "0:0", "b": "0:0"}, "extra_hours": 0, "extra_slots": 0, "starts": 7,
    }


def test_equal_outcomes_leave_extra_staffing_unspent():
    rows = [segment("a", {"0:0": 3, "25:0": 3, "0:25": 3, "25:25": 3})]
    result = allocation_matrix(rows)["12:12"]
    assert result["targeted"] == result["uniform"]
    assert result["targeted"]["scenarios"] == {"a": "0:0"}
    assert allocation_matrix([])["0:0"]["targeted"]["starts"] == 0


def test_all_recommendations_consume_only_available_budget_and_keep_scope():
    case = make_case()
    rows = {row["id"]: row for row in case["segments"]}
    assert case["version"] == 2
    for scope, outcomes in case["allocations"]["scopes"].items():
        scoped = {key for key, row in rows.items() if scope in ("all", row["market"], key)}
        for budget, result in outcomes.items():
            max_hours, max_slots = map(int, budget.split(":"))
            assert result["targeted"]["starts"] >= result["uniform"]["starts"]
            assert len(set(result["uniform"]["scenarios"].values())) == 1
            for plan in result.values():
                assert plan["scenarios"].keys() == scoped
                consumed_hours = consumed_slots = starts = Decimal(0)
                for identifier, choice in plan["scenarios"].items():
                    row = rows[identifier]
                    hours_pct, slots_pct = map(int, choice.split(":"))
                    consumed_hours += Decimal(str(row["recruiter_hours"])) * hours_pct / 100
                    consumed_slots += Decimal(str(row["interview_slots"])) * slots_pct / 100
                    starts += Decimal(str(row["scenarios"][choice]["starts"]))
                assert consumed_hours == Decimal(str(plan["extra_hours"])) <= max_hours
                assert consumed_slots == Decimal(str(plan["extra_slots"])) <= max_slots
                assert starts == Decimal(str(plan["starts"]))
