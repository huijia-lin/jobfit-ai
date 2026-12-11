"""Rolling seasonal demand forecasts and chronological audit on fictional openings."""
from datetime import date, timedelta
from math import ceil
from statistics import mean

from .workforce_allocation import staffing_scopes

HISTORY = 130
HORIZON = 13
SEASON = 52
MODELS = ("seasonal_naive", "seasonal_drift")
SELECTION_ORIGINS = (65, 78, 91)
HOLDOUT_ORIGINS = (104, 117)
RANGE_QUANTILE = 0.8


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


def residual_radius(errors: list[float]) -> float:
    ordered = sorted(abs(value) for value in errors)
    return ordered[ceil(RANGE_QUANTILE * len(ordered)) - 1]


def forecast(history: list[int]) -> dict:
    if len(history) != HISTORY:
        raise ValueError(f"The benchmark expects {HISTORY} weekly observations.")
    selection_mae = {model: mean_absolute_error(replay_residuals(history, SELECTION_ORIGINS, model)) for model in MODELS}
    chosen = min(MODELS, key=selection_mae.__getitem__)
    validation = {model: replay_residuals(history, HOLDOUT_ORIGINS, model) for model in MODELS}
    errors = [value for fold in validation[chosen] for value in fold]
    radius = residual_radius(errors)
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


def replay_weeks(history: list[int], model: str, origin: int) -> list[tuple[int, float, float]]:
    training = history[:origin]
    return list(zip(history[origin:origin + HORIZON], predict(training, model),
                    predict(training, "seasonal_naive"), strict=True))


def aggregate_weeks(segments: list[list[tuple[int, float, float]]]) -> list[tuple[int, float, float]]:
    totals = []
    for week in zip(*segments, strict=True):
        actual, selected, baseline = zip(*week, strict=True)
        totals.append((sum(actual), round(sum(selected), 2), round(sum(baseline), 2)))
    return totals


def summarize_weeks(weeks: list[dict]) -> dict:
    errors = [row["error"] for row in weeks]
    mae = mean(map(abs, errors))
    baseline_mae = mean(abs(row["baseline"] - row["actual"]) for row in weeks)
    covered = sum(row["coverage"] == "covered" for row in weeks)
    return {
        "weeks": len(weeks), "actual_total": sum(row["actual"] for row in weeks),
        "mae": round(mae, 4), "baseline_mae": round(baseline_mae, 4),
        "mean_bias": round(mean(errors), 4), "covered": covered,
        "coverage": round(covered / len(weeks), 4),
        "actual_above": sum(row["coverage"] == "above" for row in weeks),
        "actual_below": sum(row["coverage"] == "below" for row in weeks),
        "mean_range_width": round(mean(row["upper"] - row["lower"] for row in weeks), 4),
    }


def audit_by_scope(segments: list[dict], histories: dict[str, list[int]], as_of: date) -> dict:
    replays = {
        (segment["id"], origin): replay_weeks(histories[segment["id"]], segment["forecast"]["model"], origin)
        for origin in SELECTION_ORIGINS + HOLDOUT_ORIGINS for segment in segments
    }
    scopes = {}
    for scope, segment_rows in staffing_scopes(segments).items():
        aligned = {origin: aggregate_weeks([replays[row["id"], origin] for row in segment_rows])
                   for origin in SELECTION_ORIGINS + HOLDOUT_ORIGINS}
        earlier_errors = [round(selected - actual, 2) for origin in SELECTION_ORIGINS
                          for actual, selected, _ in aligned[origin]]
        radius = residual_radius(earlier_errors)
        windows = {}
        for origin in HOLDOUT_ORIGINS:
            weeks = []
            for index, (actual, selected, baseline) in enumerate(aligned[origin]):
                lower = round(max(0, selected - radius), 2)
                upper = round(selected + radius, 2)
                weeks.append({
                    "week": (as_of + timedelta(weeks=origin + index - HISTORY)).isoformat(),
                    "actual": actual, "selected": selected, "baseline": baseline,
                    "error": round(selected - actual, 2), "lower": lower, "upper": upper,
                    "coverage": "above" if actual > upper else "below" if actual < lower else "covered",
                })
            windows[weeks[0]["week"]] = {"weeks": weeks, "metrics": summarize_weeks(weeks)}
        combined = [week for window in windows.values() for week in window["weeks"]]
        scopes[scope] = {"radius": radius, "windows": windows, "metrics": summarize_weeks(combined)}
    return {
        "range_quantile": RANGE_QUANTILE, "calibration_weeks": len(SELECTION_ORIGINS) * HORIZON,
        "weeks_per_window": HORIZON, "scopes": scopes,
    }
