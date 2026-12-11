"""Paired stress replays for the synthetic workforce case study."""
from collections.abc import Callable
from random import Random
from statistics import mean, quantiles

REPLAYS = 300
BLOCK_WEEKS = 3
SUPPLY_SCENARIOS = {"reference": 1.0, "supply_downside": 0.75}

Project = Callable[[list[float], list[int], int, float, float, tuple[float, float, float]], dict]


def residual_path(rng: Random, folds: int, fold_weeks: int, horizon: int) -> list[tuple[int, int]]:
    """Draw contiguous blocks from an observed fold without crossing its boundary."""
    indexes = []
    for _ in range(0, horizon, BLOCK_WEEKS):
        fold = rng.randrange(folds)
        start = rng.randrange(fold_weeks - BLOCK_WEEKS + 1)
        indexes.extend((fold, week) for week in range(start, start + BLOCK_WEEKS))
    return indexes[:horizon]


def sample_rates(rng: Random, counts: list[int]) -> tuple[float, float, float]:
    rates = []
    for before, after in zip(counts[1:-1], counts[2:], strict=True):
        # Do not project an unobserved stage from a prior alone.
        rates.append(rng.betavariate(after + 0.5, before - after + 0.5) if before else 0.0)
    return rates[0], rates[1], rates[2]


def percentiles(values: list[float]) -> dict[str, float]:
    deciles = quantiles(values, n=10, method="inclusive")
    return {name: round(deciles[index], 4) for name, index in (("p10", 0), ("p50", 4), ("p90", 8))}


def summarize(baseline: list[float], uniform: list[float], targeted: list[float], demand: list[float]) -> dict:
    gain = [round(t - u, 4) for t, u in zip(targeted, uniform, strict=True)]
    unfilled = [max(0, need - starts) for need, starts in zip(demand, targeted, strict=True)]
    return {
        "baseline": percentiles(baseline),
        "uniform": percentiles(uniform),
        "targeted": percentiles(targeted),
        "targeted_gain": percentiles(gain),
        "targeted_unfilled": percentiles(unfilled),
        "wins": sum(value > 0 for value in gain),
        "ties": sum(value == 0 for value in gain),
        "losses": sum(value < 0 for value in gain),
    }


def replay_uncertainty(segments: list[dict], allocations: dict, seed: int, project: Project,
                       replays: int = REPLAYS) -> dict:
    rng = Random(seed)
    sample = segments[0]["forecast"]
    horizon = len(sample["point"])
    fold_count = len(sample["held_out_residuals"])
    residuals = {}
    for row in segments:
        folds = row["forecast"]["held_out_residuals"]
        center = mean(value for fold in folds for value in fold)
        residuals[row["id"]] = [[value - center for value in fold] for fold in folds]

    plan_keys = {row["id"]: {"0:0"} for row in segments}
    for outcomes in allocations["scopes"].values():
        for comparison in outcomes.values():
            for plan in comparison.values():
                for identifier, key in plan["scenarios"].items():
                    plan_keys[identifier].add(key)
    # Use the same draw for every staffing choice and every supply stress.
    volumes = {
        scenario: {identifier: {key: [] for key in sorted(keys)} for identifier, keys in plan_keys.items()}
        for scenario in SUPPLY_SCENARIOS
    }
    demand = {row["id"]: [] for row in segments}
    for _ in range(replays):
        path = residual_path(rng, fold_count, len(sample["held_out_residuals"][0]), horizon)
        for row in segments:
            identifier = row["id"]
            openings = [max(0, estimate + residuals[identifier][fold][week])
                        for estimate, (fold, week) in zip(row["forecast"]["point"], path, strict=True)]
            demand[identifier].append(row["opening_backlog"] + sum(openings))
            supply = rng.choices(row["weekly_qualified"], k=horizon)
            rates = sample_rates(rng, row["funnel"]["counts"])
            for scenario, retained in SUPPLY_SCENARIOS.items():
                eligible = [round(value * retained) for value in supply]
                for key, starts in volumes[scenario][identifier].items():
                    hours_pct, slots_pct = map(int, key.split(":"))
                    result = project(openings, eligible, row["opening_backlog"],
                                     row["recruiter_hours"] * (1 + hours_pct / 100),
                                     row["interview_slots"] * (1 + slots_pct / 100), rates)
                    starts.append(result["starts"])

    outcomes = {}
    for scenario, values in volumes.items():
        scopes = {}
        for scope, choices in allocations["scopes"].items():
            budgets = {}
            for key, pair in choices.items():
                identifiers = pair["targeted"]["scenarios"]
                fixed_baseline = [values[identifier]["0:0"] for identifier in identifiers]
                fixed_uniform = [values[identifier][pair["uniform"]["scenarios"][identifier]] for identifier in identifiers]
                fixed_targeted = [values[identifier][pair["targeted"]["scenarios"][identifier]] for identifier in identifiers]
                budgets[key] = summarize(
                    [sum(draw) for draw in zip(*fixed_baseline, strict=True)],
                    [sum(draw) for draw in zip(*fixed_uniform, strict=True)],
                    [sum(draw) for draw in zip(*fixed_targeted, strict=True)],
                    [sum(draw) for draw in zip(*(demand[identifier] for identifier in identifiers), strict=True)],
                )
            scopes[scope] = budgets
        outcomes[scenario] = scopes
    return {
        "seed": seed,
        "replays": replays,
        "demand_block_weeks": BLOCK_WEEKS,
        "supply_factors": SUPPLY_SCENARIOS,
        "outcomes": outcomes,
    }
