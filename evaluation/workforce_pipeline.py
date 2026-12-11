"""Competing-risk time-to-stage analysis for fictional application cohorts."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from enum import IntEnum
from random import Random
from statistics import quantiles

from .workforce_allocation import staffing_scopes

ENDPOINTS = {"interview": 2, "hire": 4}
CHECKPOINTS = (7, 14, 28, 42)
BOOTSTRAP_REPLAYS = 200


class Outcome(IntEnum):
    REACHED = 0
    CLOSED = 1
    CENSORED = 2


@dataclass(frozen=True)
class Journey:
    # Day zero is the reporting date. Negative days precede the report.
    milestone_days: tuple[int, ...]
    closed_day: int | None = None


def observed_outcome(row: Journey, stage: int, as_of: int, horizon: int) -> tuple[int, Outcome] | None:
    applied = row.milestone_days[0]
    if applied > as_of:
        return None
    cutoff = min(as_of, applied + horizon)
    reached = row.milestone_days[stage] if len(row.milestone_days) > stage else None
    closure = row.closed_day
    if reached is not None and reached <= cutoff and (closure is None or reached <= closure):
        return reached - applied, Outcome.REACHED
    if closure is not None and closure <= cutoff:
        return closure - applied, Outcome.CLOSED
    return cutoff - applied, Outcome.CENSORED


def group_counts(rows: list[Journey], stage: int, as_of: int, horizon: int) -> dict[int, list[list[int]]]:
    counts = defaultdict(lambda: [[0, 0, 0] for _ in range(horizon + 1)])
    for row in rows:
        observed = observed_outcome(row, stage, as_of, horizon)
        if observed is not None:
            day, outcome = observed
            counts[row.milestone_days[0] // 7][day][outcome] += 1
    return dict(counts)


def combined_counts(cohorts: list[list[list[int]]], weights: dict[int, int], horizon: int) -> list[list[int]]:
    totals = [[0, 0, 0] for _ in range(horizon + 1)]
    for index, weight in weights.items():
        for total, (reached, closed, censored) in zip(totals, cohorts[index], strict=True):
            total[0] += weight * reached
            total[1] += weight * closed
            total[2] += weight * censored
    return totals


def incidence(counts: list[list[int]]) -> list[dict]:
    """Aalen–Johansen cumulative incidence with events processed before same-day censoring."""
    at_risk = sum(map(sum, counts))
    event_free = 1.0
    cumulative_reached = cumulative_closed = 0.0
    results = []
    for day, (reached, closed, censored) in enumerate(counts):
        supported = at_risk > 0 or event_free < 1e-12
        if at_risk:
            cumulative_reached += event_free * reached / at_risk
            cumulative_closed += event_free * closed / at_risk
            event_free *= 1 - (reached + closed) / at_risk
        results.append({
            "day": day, "at_risk": at_risk, "reached": reached, "closed": closed, "censored": censored,
            "incidence": round(cumulative_reached, 6) if supported else None,
            "closure_incidence": round(cumulative_closed, 6) if supported else None,
        })
        at_risk -= reached + closed + censored
    return results


def analyze_endpoint(rows: list[Journey], stage: int, horizon: int, seed: int, *, as_of: int = 0,
                     replays: int = BOOTSTRAP_REPLAYS) -> dict:
    by_week = group_counts(rows, stage, as_of, horizon)
    cohorts = [by_week[week] for week in sorted(by_week)]
    indexes = list(range(len(cohorts)))
    curve = incidence(combined_counts(cohorts, dict.fromkeys(indexes, 1), horizon))
    rng = Random(seed)
    replay_curves = [
        incidence(combined_counts(cohorts, Counter(rng.choices(indexes, k=len(indexes))), horizon))
        for _ in range(replays)
    ] if len(indexes) >= 2 else []

    for day, point in enumerate(curve):
        values = [item[day]["incidence"] for item in replay_curves if item[day]["incidence"] is not None]
        point.update({"lower": None, "upper": None, "supported_replays": len(values)})
        if point["incidence"] is not None and len(values) >= 2:
            bounds = quantiles(values, n=20, method="inclusive")
            point["lower"] = round(bounds[0], 6)
            point["upper"] = round(bounds[-1], 6)
    mature = [row for row in rows if row.milestone_days[0] + horizon <= as_of]
    return {
        "applicants": curve[0]["at_risk"],
        "cohort_weeks": len(cohorts),
        "total_events": {name: sum(row[name] for row in curve) for name in ("reached", "closed", "censored")},
        "mature_applicants": len(mature),
        "mature_outcomes": sum(observed_outcome(row, stage, as_of, horizon)[1] == Outcome.REACHED for row in mature),
        "curve": curve,
    }


def pipeline_by_scope(segments: list[dict], journeys: dict[str, list[Journey]], horizon: int, seed: int) -> dict:
    results = {}
    for scope, segment_rows in staffing_scopes(segments).items():
        rows = [journey for segment in segment_rows for journey in journeys[segment["id"]]]
        results[scope] = {
            endpoint: analyze_endpoint(rows, stage, horizon, seed)
            for endpoint, stage in ENDPOINTS.items()
        }
    return {
        "seed": seed, "replays": BOOTSTRAP_REPLAYS, "horizon_days": horizon,
        "checkpoints": list(CHECKPOINTS), "scopes": results,
    }
