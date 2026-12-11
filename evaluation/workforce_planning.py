"""Reproducible workforce planning on fictional requisitions and candidate cohorts."""
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import product
from math import ceil, cos, pi, prod, sin
from random import Random
from statistics import mean

from jobfit.job_families import LABELS as FAMILY_LABELS, TAXONOMY_VERSION, JobFamily
from jobfit.job_levels import LEVEL_LABELS, LEVEL_VERSION, JobLevel

from .workforce_allocation import allocations_by_scope
from .workforce_pipeline import Journey, pipeline_by_scope
from .workforce_uncertainty import replay_uncertainty

SEED = 12804
AS_OF = date(2026, 12, 7)
HISTORY = 130
HORIZON = 13
SEASON = 52
FOLLOW_UP = 42
SCREEN_HOURS = 0.5
LAG_WEEKS = 3
ADJUSTMENTS = (-25, 0, 25, 50)
STAGES = ("Applied", "Screened", "Interviewed", "Offer", "Hired")
MODELS = ("seasonal_naive", "seasonal_drift")
MARKETS = {"us": "United States", "hk": "Hong Kong"}


@dataclass(frozen=True)
class Segment:
    id: str
    market: str
    family: JobFamily
    level: JobLevel
    skill_bundle: tuple[str, ...]
    demand: float
    trend: float
    phase: int
    qualified_per_week: int
    skill_coverage: float
    recruiter_hours: float
    interview_slots: float
    opening_backlog: int
    stage_probabilities: tuple[float, float, float, float]


SEGMENTS = (
    Segment("us-analytics-senior", "us", JobFamily.DATA_ANALYTICS, JobLevel.SENIOR, ("SQL", "Python", "Tableau"),
            2.4, 0.96, 5, 17, 0.55, 9, 5, 5, (0.72, 0.55, 0.51, 0.76)),
    Segment("us-engineering-senior", "us", JobFamily.DATA_ENGINEERING, JobLevel.SENIOR, ("SQL", "Spark", "Airflow"),
            1.6, 0.11, 15, 6, 0.31, 8, 8, 3, (0.70, 0.40, 0.44, 0.71)),
    Segment("hk-bi-mid", "hk", JobFamily.BUSINESS_INTELLIGENCE, JobLevel.MID, ("SQL", "Power BI", "DAX"),
            1.5, 0.38, 24, 14, 0.48, 3.5, 10, 2, (0.74, 0.49, 0.50, 0.80)),
    Segment("hk-analytics-mid", "hk", JobFamily.DATA_ANALYTICS, JobLevel.MID, ("SQL", "Excel", "Tableau"),
            0.9, 0.05, 39, 19, 0.65, 9, 9, 1, (0.77, 0.54, 0.59, 0.82)),
)


def demand_history(segment: Segment, rng: Random) -> list[int]:
    observations = []
    for week in range(HISTORY):
        angle = 2 * pi * (week + segment.phase) / SEASON
        seasonal = 0.72 * sin(angle) + 0.48 * cos(2 * angle)
        location = segment.demand + segment.trend * week / SEASON
        observations.append(max(0, round(location + seasonal + rng.gauss(0, 0.48))))
    return observations


def predict(history: list[int], model: str, weeks: int = HORIZON) -> list[float]:
    if model not in MODELS or not 1 <= weeks <= SEASON or len(history) < SEASON:
        raise ValueError("A valid model, seasonal history, and a horizon of up to 52 weeks are required.")
    drift = 0.0
    if model == "seasonal_drift":
        pairs = min(26, len(history) - SEASON)
        if pairs:
            drift = mean(history[i] - history[i - SEASON] for i in range(len(history) - pairs, len(history)))
    return [max(0, round(history[len(history) - SEASON + i] + drift, 2)) for i in range(weeks)]


def replay_residuals(history: list[int], origins: tuple[int, ...], model: str) -> list[list[float]]:
    return [[round(actual - estimate, 2)
             for actual, estimate in zip(history[origin:origin + HORIZON], predict(history[:origin], model), strict=True)]
            for origin in origins]


def mean_absolute_error(folds: list[list[float]]) -> float:
    return mean(abs(value) for fold in folds for value in fold)


def forecast(history: list[int]) -> dict:
    if len(history) != HISTORY:
        raise ValueError(f"The benchmark expects {HISTORY} weekly observations.")
    selection = (65, 78, 91)
    held_out = (104, 117)
    selection_mae = {model: mean_absolute_error(replay_residuals(history, selection, model)) for model in MODELS}
    chosen = min(MODELS, key=selection_mae.__getitem__)
    validation = {model: replay_residuals(history, held_out, model) for model in MODELS}
    errors = sorted(abs(value) for fold in validation[chosen] for value in fold)
    radius = errors[ceil(0.8 * len(errors)) - 1]
    estimate = predict(history, chosen)
    return {
        "model": chosen,
        "selection_mae": {model: round(value, 3) for model, value in selection_mae.items()},
        "replay_mae": {model: round(mean_absolute_error(value), 3) for model, value in validation.items()},
        "calibration_errors": len(errors),
        "held_out_residuals": validation[chosen],
        "residual_radius": round(radius, 2),
        "history": history[-20:],
        "point": estimate,
        "lower": [round(max(0, item - radius), 2) for item in estimate],
        "upper": [round(item + radius, 2) for item in estimate],
    }


def simulate_journeys(segment: Segment, rng: Random) -> list[Journey]:
    journeys = []
    for week in range(30):
        week_start = (-30 + week) * 7
        applicants = max(1, round(rng.gauss(segment.qualified_per_week + 5, 3)))
        for _ in range(applicants):
            milestones = [week_start + rng.randint(0, 6)]
            closed_day = None
            for chance, lag in zip(segment.stage_probabilities, ((1, 6), (3, 10), (5, 16), (7, 19)), strict=True):
                day = milestones[-1] + rng.randint(*lag)
                if rng.random() >= chance:
                    if rng.random() < 0.82 and day <= 0:
                        closed_day = day
                    break
                if day > 0:
                    break
                milestones.append(day)
            journeys.append(Journey(tuple(milestones), closed_day))
    return journeys


def funnel(journeys: list[Journey], as_of: int = 0, follow_up: int = FOLLOW_UP) -> dict:
    observed = [row for row in journeys if row.milestone_days[0] <= as_of]
    matured = [row for row in observed if row.milestone_days[0] + follow_up <= as_of]
    counts = [0] * len(STAGES)
    waits = [[] for _ in STAGES]
    closed = 0
    for row in matured:
        cutoff = row.milestone_days[0] + follow_up
        stages = [day for day in row.milestone_days if day <= cutoff]
        for i, day in enumerate(stages):
            counts[i] += 1
            if i:
                waits[i].append(day - stages[i - 1])
        if len(stages) < len(STAGES) and row.closed_day is not None and row.closed_day <= cutoff:
            closed += 1
    return {
        "counts": counts, "waits": waits,
        "recent": len(observed) - len(matured),
        "closed": closed, "pending": len(matured) - counts[-1] - closed,
    }


def funnel_rates(counts: list[int]) -> tuple[float, float, float]:
    """The plan starts at screening, with a pre-screened market supply estimate."""
    return tuple(after / before if before else 0.0
                 for before, after in zip(counts[1:-1], counts[2:], strict=True))


def match_skill_bundle(candidate_skills: list[set[str]], required: tuple[str, ...]) -> tuple[int, dict[str, int]]:
    missing = dict.fromkeys(required, 0)
    qualified = 0
    for skills in candidate_skills:
        if all(skill in skills for skill in required):
            qualified += 1
        for skill in required:
            missing[skill] += skill not in skills
    return qualified, missing


def simulate_supply(segment: Segment, rng: Random) -> tuple[list[int], list[int], dict[str, int]]:
    eligible, pool = [], []
    total_missing = dict.fromkeys(segment.skill_bundle, 0)
    per_skill_probability = segment.skill_coverage ** (1 / len(segment.skill_bundle))
    for _ in range(HORIZON):
        total = max(0, round(rng.gauss(segment.qualified_per_week / segment.skill_coverage, 3)))
        candidates = [{skill for skill in segment.skill_bundle if rng.random() < per_skill_probability}
                      for _ in range(total)]
        qualified, missing = match_skill_bundle(candidates, segment.skill_bundle)
        for skill, count in missing.items():
            total_missing[skill] += count
        pool.append(total)
        eligible.append(qualified)
    return eligible, pool, total_missing


def project(openings: list[float], eligible: list[int], backlog: int, recruiter_hours: float,
            interview_slots: float, rates: tuple[float, float, float]) -> dict:
    """Advance expected volumes one week per transition with no starting pipeline."""
    to_interview, to_offer, to_hire = rates
    screen_limit = recruiter_hours / SCREEN_HOURS
    screen_queue = interview_queue = offer_queue = start_queue = 0.0
    open_roles = backlog
    started, screened, interviewed = [], [], []
    for demand, arrivals in zip(openings, eligible, strict=True):
        open_roles += demand
        starts = min(open_roles, start_queue)
        open_roles -= starts
        screens = min(screen_queue + arrivals, screen_limit)
        screen_queue += arrivals - screens
        interviews = min(interview_queue, interview_slots)
        interview_queue += screens * to_interview - interviews
        start_queue = offer_queue * to_hire
        offer_queue = interviews * to_offer
        started.append(starts)
        screened.append(screens)
        interviewed.append(interviews)
    # Compare each constraint independently in expected hires per steady-state week.
    upstream_yield = to_interview * to_offer * to_hire
    resources = {
        "Qualified supply": mean(eligible) * upstream_yield,
        "Recruiter screens": screen_limit * upstream_yield,
        "Interview slots": interview_slots * to_offer * to_hire,
    }
    return {
        "starts": round(sum(started), 4), "open_roles": round(open_roles, 4),
        "weekly_starts": [round(item, 4) for item in started],
        "screens": round(sum(screened), 4), "interviews": round(sum(interviewed), 4),
        "weekly_limits": {key: round(value, 4) for key, value in resources.items()},
        "bottleneck": min(resources, key=resources.__getitem__) if upstream_yield else "Insufficient funnel evidence",
    }


def make_case(seed: int = SEED) -> dict:
    segments = []
    journeys_by_segment = {}
    for index, segment in enumerate(SEGMENTS):
        rng = Random(seed + index)
        demand = forecast(demand_history(segment, rng))
        journeys = simulate_journeys(segment, rng)
        journeys_by_segment[segment.id] = journeys
        flow = funnel(journeys)
        qualified, pool, skill_gaps = simulate_supply(segment, rng)
        rates = funnel_rates(flow["counts"])
        headcount = round(segment.opening_backlog + sum(demand["point"]), 4)
        needed = ceil(headcount / prod(rates)) if all(rates) else None
        timely = sum(qualified[:-LAG_WEEKS])
        scenarios = {
            f"{hours}:{slots}": project(
                demand["point"], qualified, segment.opening_backlog, segment.recruiter_hours * (1 + hours / 100),
                segment.interview_slots * (1 + slots / 100), rates,
            )
            for hours, slots in product(ADJUSTMENTS, repeat=2)
        }
        segments.append({
            "id": segment.id, "market": segment.market, "family": FAMILY_LABELS[segment.family],
            "level": LEVEL_LABELS[segment.level], "skills": list(segment.skill_bundle), "forecast": demand,
            "funnel": {key: value for key, value in flow.items() if key != "waits"},
            "funnel_waits": flow["waits"],
            "planning_demand": headcount, "opening_backlog": segment.opening_backlog,
            "recruiter_hours": segment.recruiter_hours, "interview_slots": segment.interview_slots,
            "qualified": sum(qualified), "qualified_in_time": timely, "pool": sum(pool), "missing_skills": skill_gaps,
            "weekly_qualified": qualified,
            "required_qualified": needed, "supply_shortfall": max(0, needed - timely) if needed is not None else None,
            "scenarios": scenarios,
        })
    allocations = allocations_by_scope(segments)
    return {
        "version": 5, "source": "synthetic", "seed": seed, "as_of": AS_OF.isoformat(),
        "horizon": HORIZON, "history_weeks": HISTORY, "follow_up_days": FOLLOW_UP,
        "lag_weeks": LAG_WEEKS, "screen_hours": SCREEN_HOURS, "adjustments_pct": list(ADJUSTMENTS),
        "markets": MARKETS, "stages": list(STAGES),
        "taxonomy_versions": {"family": TAXONOMY_VERSION, "level": LEVEL_VERSION},
        "week_labels": [(AS_OF + timedelta(weeks=i)).isoformat() for i in range(-20, HORIZON)],
        "segments": segments, "allocations": allocations,
        "uncertainty": replay_uncertainty(segments, allocations, seed + 10_000, project),
        "pipeline": pipeline_by_scope(segments, journeys_by_segment, FOLLOW_UP, seed + 20_000),
    }
