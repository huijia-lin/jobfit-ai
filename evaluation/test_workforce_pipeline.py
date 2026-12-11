from evaluation.workforce_pipeline import Journey, Outcome, analyze_endpoint, incidence, observed_outcome
from evaluation.workforce_planning import make_case


def test_endpoint_observation_distinguishes_closed_censored_and_later_events():
    assert observed_outcome(Journey((-30, -20, -14, -5, -1), -3), 2, 0, 42) == (16, Outcome.REACHED)
    assert observed_outcome(Journey((-30, -20, -14, -5, -1), -3), 4, 0, 42) == (27, Outcome.CLOSED)
    assert observed_outcome(Journey((-7, -5, 2)), 2, 0, 42) == (7, Outcome.CENSORED)
    assert observed_outcome(Journey((-50, -40, -7)), 2, 0, 42) == (42, Outcome.CENSORED)
    assert observed_outcome(Journey((-50, -40, -8), -8), 2, 0, 42) == (42, Outcome.REACHED)
    assert observed_outcome(Journey((1,)), 2, 0, 42) is None


def test_cumulative_incidence_counts_same_day_censoring_after_events():
    result = incidence([[0, 0, 1], [1, 1, 0], [1, 0, 1], [0, 0, 0]])
    assert [row["at_risk"] for row in result] == [5, 4, 2, 0]
    assert [row["incidence"] for row in result] == [0, 0.25, 0.5, None]
    assert [row["closure_incidence"] for row in result] == [0, 0.25, 0.25, None]


def test_complete_terminal_outcomes_keep_the_final_plateau():
    result = incidence([[1, 1, 0], [0, 0, 0]])
    assert result[1]["at_risk"] == 0
    assert result[1]["incidence"] == result[1]["closure_incidence"] == 0.5
    empty = incidence([[0, 0, 0]])[0]
    assert empty["incidence"] is None


def test_bootstrap_replays_are_grouped_by_application_week():
    rows = [
        Journey((-35, -33, -30)), Journey((-34,), -30),
        Journey((-21, -18, -14)), Journey((-20,), -18),
        Journey((-7, -5, -1)),
    ]
    endpoint = analyze_endpoint(rows, 2, 14, 112, replays=30)
    assert endpoint == analyze_endpoint(rows, 2, 14, 112, replays=30)
    assert endpoint["cohort_weeks"] == 3
    assert endpoint["applicants"] == 5
    assert endpoint["total_events"] == {"reached": 3, "closed": 2, "censored": 0}
    assert endpoint["curve"][-1]["supported_replays"] == 30
    assert endpoint["curve"][-1]["incidence"] == 0.6
    assert endpoint["curve"][-1]["lower"] <= 0.6 <= endpoint["curve"][-1]["upper"]


def test_pipeline_sample_and_mature_rates_match_the_existing_funnel():
    data = make_case()
    assert data["version"] == 5
    pipeline = data["pipeline"]
    for scope, endpoints in pipeline["scopes"].items():
        rows = [row for row in data["segments"] if scope in ("all", row["market"], row["id"])]
        mature = sum(row["funnel"]["counts"][0] for row in rows)
        recent = sum(row["funnel"]["recent"] for row in rows)
        for name, stage in (("interview", 2), ("hire", 4)):
            report = endpoints[name]
            assert report["applicants"] == mature + recent == sum(report["total_events"].values())
            assert report["mature_applicants"] == mature
            assert report["mature_outcomes"] == sum(row["funnel"]["counts"][stage] for row in rows)
            for key in ("incidence", "closure_incidence"):
                values = [row[key] for row in report["curve"] if row[key] is not None]
                assert values == sorted(values)
            assert all(row["incidence"] + row["closure_incidence"] <= 1.000001 for row in report["curve"]
                       if row["incidence"] is not None)
