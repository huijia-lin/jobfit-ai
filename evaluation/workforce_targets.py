"""Determine modeled hiring target feasibility with held-out synthetic replays."""
from bisect import bisect_left
from dataclasses import dataclass
from decimal import Decimal
from math import ceil
from statistics import median

from .workforce_allocation import Allocation, staffing_plans, staffing_scopes

TARGET_PERCENTAGES = (35, 40, 45, 50, 60, 75, 90, 100)
MINIMUM_HIT_PERCENTAGES = (50, 80, 90)


def total_starts(ids: list[str], plan: Allocation, values: dict, first: int, last: int) -> list[float]:
    cohorts = [values[identifier][key][first:last] for identifier, key in zip(ids, plan.choices, strict=True)]
    return [round(sum(replay), 4) for replay in zip(*cohorts, strict=True)]


@dataclass(frozen=True)
class GoalOption:
    plan: Allocation
    hits: int
    median_starts: float

    def rank(self):
        return self.plan.hours, self.plan.slots, -self.hits, -self.median_starts, self.plan.choices

    def performance(self):
        return self.hits, self.median_starts


def nondominated_plans(options: list[GoalOption]) -> list[GoalOption]:
    """Keep the exact budget frontier in resource and selection-performance space."""
    ranked = sorted(options, key=GoalOption.rank)
    frontier = []
    for option in ranked:
        if not any(other.plan.slots <= option.plan.slots and other.performance() >= option.performance()
                   for other in frontier):
            frontier.append(option)
    return frontier


def goal_frontiers(segments: list[dict], volumes: dict, replays: int) -> dict:
    if replays < 2:
        raise ValueError("Target evaluation requires selection and holdout replays.")
    selection = replays // 2
    results = {supply: {} for supply in volumes}
    for scope, rows in staffing_scopes(segments).items():
        ids = [row["id"] for row in rows]
        planned = sum(Decimal(str(row["planning_demand"])) for row in rows)
        goals = {str(percent): ceil(planned * percent / 100) for percent in TARGET_PERCENTAGES}
        plans = staffing_plans(rows)
        for supply, values in volumes.items():
            candidates: dict[int, list[GoalOption]] = {goal: [] for goal in set(goals.values())}
            for plan in plans:
                observed = sorted(total_starts(ids, plan, values, 0, selection))
                center = round(median(observed), 4)
                for goal, options in candidates.items():
                    options.append(GoalOption(plan, selection - bisect_left(observed, goal), center))
            frontiers = {}
            for goal, options in sorted(candidates.items()):
                entries = []
                for option in nondominated_plans(options):
                    held_out = total_starts(ids, option.plan, values, selection, replays)
                    entries.append({
                        **option.plan.result(ids),
                        "selection_hits": option.hits,
                        "selection_median": option.median_starts,
                        "holdout_hits": sum(starts >= goal for starts in held_out),
                        "holdout_median": round(median(held_out), 4),
                    })
                frontiers[str(goal)] = entries
            results[supply][scope] = {"goals": goals, "frontiers": frontiers}
    return {
        "selection_replays": selection,
        "holdout_replays": replays - selection,
        "percentages": list(TARGET_PERCENTAGES),
        "minimum_hit_percentages": list(MINIMUM_HIT_PERCENTAGES),
        "scopes": results,
    }
