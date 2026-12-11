"""Budget-constrained allocation across the workforce case study's staffing options."""
from dataclasses import dataclass
from decimal import Decimal
from itertools import product

HOUR_BUDGETS = (0, 2, 4, 8, 12)
SLOT_BUDGETS = (0, 2, 4, 8, 12)


@dataclass(frozen=True)
class StaffingChoice:
    key: str
    hours: Decimal
    slots: Decimal
    starts: Decimal


@dataclass(frozen=True)
class Allocation:
    choices: tuple[str, ...]
    hours: Decimal
    slots: Decimal
    starts: Decimal

    def rank(self):
        return -self.starts, self.hours, self.slots, self.choices

    def fits(self, hours: int, slots: int) -> bool:
        return self.hours <= hours and self.slots <= slots

    def result(self, segment_ids: list[str]) -> dict:
        return {
            "scenarios": dict(zip(segment_ids, self.choices, strict=True)),
            "extra_hours": float(self.hours),
            "extra_slots": float(self.slots),
            "starts": float(self.starts),
        }


def choices_for_segment(segment: dict) -> list[StaffingChoice]:
    choices = []
    hours = Decimal(str(segment["recruiter_hours"]))
    slots = Decimal(str(segment["interview_slots"]))
    for key, model in segment["scenarios"].items():
        hour_pct, slot_pct = map(int, key.split(":"))
        if min(hour_pct, slot_pct) < 0:
            continue
        choices.append(StaffingChoice(
            key, hours * hour_pct / 100, slots * slot_pct / 100, Decimal(str(model["starts"])),
        ))
    return choices


def staffing_plans(segments: list[dict]) -> list[Allocation]:
    """Enumerate staffing plans within the largest modeled budget."""
    choices = [choices_for_segment(row) for row in segments]
    plans = []
    for combination in product(*choices):
        hours = sum((choice.hours for choice in combination), Decimal(0))
        slots = sum((choice.slots for choice in combination), Decimal(0))
        if hours > HOUR_BUDGETS[-1] or slots > SLOT_BUDGETS[-1]:
            continue
        plans.append(Allocation(tuple(choice.key for choice in combination), hours, slots,
                                sum((choice.starts for choice in combination), Decimal(0))))
    return plans


def allocation_matrix(segments: list[dict]) -> dict:
    """Find best targeted and uniform plans for each pair of weekly resource limits."""
    segment_ids = [row["id"] for row in segments]
    ranked = sorted(staffing_plans(segments), key=Allocation.rank)
    uniform = [plan for plan in ranked if len(set(plan.choices)) <= 1]
    results = {}
    for hours, slots in product(HOUR_BUDGETS, SLOT_BUDGETS):
        targeted = next(plan for plan in ranked if plan.fits(hours, slots))
        comparison = next(plan for plan in uniform if plan.fits(hours, slots))
        results[f"{hours}:{slots}"] = {
            "targeted": targeted.result(segment_ids), "uniform": comparison.result(segment_ids),
        }
    return results


def staffing_scopes(segments: list[dict]) -> dict[str, list[dict]]:
    scopes = {"all": segments}
    for segment in segments:
        scopes.setdefault(segment["market"], []).append(segment)
        scopes[segment["id"]] = [segment]
    return scopes


def allocations_by_scope(segments: list[dict]) -> dict:
    return {
        "hour_budgets": list(HOUR_BUDGETS),
        "slot_budgets": list(SLOT_BUDGETS),
        "scopes": {key: allocation_matrix(rows) for key, rows in staffing_scopes(segments).items()},
    }
