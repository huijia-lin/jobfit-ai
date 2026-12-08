"""Fit and test duplicate probability calibration on grouped synthetic similarity signals."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
from json import dumps
from pathlib import Path
from random import Random
from statistics import mean

from .calibration_report import render_report

ROOT = Path(__file__).resolve().parent
SEED = 60211
QUERY_GROUPS = 720
SHIFT_GROUPS = 180
PAIRS_PER_GROUP = 6
BIN_COUNT = 10
BOOTSTRAP_REPLAYS = 600


@dataclass(frozen=True)
class Pair:
    query_group: str
    cosine_like: float
    title_overlap: float
    same_requisition: int


def bounded(score: float) -> float:
    return min(1.0, max(0.0, score))


def synthetic_pairs(seed: int, groups: int, cohort: str) -> list[Pair]:
    """Simulate retrieved pairs, including a harder low-prevalence test cohort."""
    rng = Random(seed)
    shifted = cohort == "shift"
    pairs = []
    for group in range(groups):
        duplicate = rng.randrange(PAIRS_PER_GROUP) if rng.random() < (0.32 if shifted else 0.83) else None
        rewritten = rng.random() < (0.58 if shifted else 0.32)
        query_effect = rng.gauss(0, 0.038)
        for candidate in range(PAIRS_PER_GROUP):
            exact = candidate == duplicate
            if exact:
                cosine, title = (0.72, 0.54) if rewritten else (0.87, 0.82)
            elif rng.random() < (0.67 if shifted else 0.33):
                cosine, title = 0.74, 0.70
            else:
                cosine, title = 0.49, 0.37
            pairs.append(Pair(f"{cohort}-{group:04d}", bounded(rng.gauss(cosine + query_effect, 0.080)),
                              bounded(rng.gauss(title + query_effect, 0.117)), int(exact)))
    return pairs


def split_by_query(pairs: list[Pair], seed: int) -> tuple[list[Pair], list[Pair], list[Pair]]:
    groups = sorted({pair.query_group for pair in pairs})
    if len(groups) < 4:
        raise ValueError("At least four query groups are required.")
    Random(seed).shuffle(groups)
    train = set(groups[:len(groups) // 2])
    calibration = set(groups[len(groups) // 2:3 * len(groups) // 4])
    return ([item for item in pairs if item.query_group in train],
            [item for item in pairs if item.query_group in calibration],
            [item for item in pairs if item.query_group not in train | calibration])


def brier(probabilities: list[float], outcomes: list[int]) -> float:
    return mean((p - y)**2 for p, y in zip(probabilities, outcomes, strict=True))


def reliability_bins(probabilities: list[float], outcomes: list[int], count: int = BIN_COUNT) -> list[dict]:
    bins = [[] for _ in range(count)]
    for probability, target in zip(probabilities, outcomes, strict=True):
        if not 0 <= probability <= 1 or target not in {0, 1}:
            raise ValueError("Reliability bins require finite probabilities and binary outcomes.")
        bins[min(count - 1, int(count * probability))].append((probability, target))
    return [{"lower": index / count, "upper": (index + 1) / count, "count": len(items),
             "mean_score": round(mean(p for p, _ in items), 6) if items else None,
             "observed_rate": round(mean(y for _, y in items), 6) if items else None}
            for index, items in enumerate(bins)]


def group_brier_delta(baseline: list[float], candidate: list[float], pairs: list[Pair], seed: int) -> list[float]:
    """Paired bootstrap. Positive values mean the candidate has higher Brier loss."""
    totals = defaultdict(lambda: [0.0, 0])
    for previous, current, pair in zip(baseline, candidate, pairs, strict=True):
        group = totals[pair.query_group]
        group[0] += (current - pair.same_requisition)**2 - (previous - pair.same_requisition)**2
        group[1] += 1
    groups = list(totals.values())
    rng = Random(seed)
    draws = []
    for _ in range(BOOTSTRAP_REPLAYS):
        resampled = rng.choices(groups, k=len(groups))
        draws.append(sum(error for error, _ in resampled) / sum(count for _, count in resampled))
    draws.sort()
    return [round(draws[int(fraction * (len(draws) - 1))], 6) for fraction in (0.025, 0.975)]


def features(pairs: list[Pair]) -> list[list[float]]:
    return [[pair.cosine_like, pair.title_overlap] for pair in pairs]


def outcomes(pairs: list[Pair]) -> list[int]:
    return [pair.same_requisition for pair in pairs]


def summary(pairs: list[Pair]) -> dict:
    return {"pairs": len(pairs), "query_groups": len({item.query_group for item in pairs}),
            "positives": sum(outcomes(pairs)), "prevalence": round(mean(outcomes(pairs)), 6)}


def evaluate() -> dict:
    from sklearn.isotonic import IsotonicRegression
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score

    train, calibration, test = split_by_query(synthetic_pairs(SEED, QUERY_GROUPS, "standard"), SEED + 1)
    shifted = synthetic_pairs(SEED + 2, SHIFT_GROUPS, "shift")
    base = LogisticRegression(class_weight="balanced", random_state=SEED, max_iter=1000)
    base.fit(features(train), outcomes(train))
    calibration_scores = base.decision_function(features(calibration))
    calibration_targets = outcomes(calibration)
    sigmoid = LogisticRegression(C=1e6, random_state=SEED, max_iter=1000)
    sigmoid.fit(calibration_scores.reshape(-1, 1), calibration_targets)
    isotonic = IsotonicRegression(out_of_bounds="clip").fit(calibration_scores, calibration_targets)
    prior = mean(outcomes(train))
    cohorts = {}
    for cohort, pairs in (("held_out", test), ("shifted", shifted)):
        scores = base.decision_function(features(pairs))
        targets = outcomes(pairs)
        estimates = {
            "prevalence": [prior] * len(pairs),
            "balanced": base.predict_proba(features(pairs))[:, 1].tolist(),
            "sigmoid": sigmoid.predict_proba(scores.reshape(-1, 1))[:, 1].tolist(),
            "isotonic": isotonic.predict(scores).tolist(),
        }
        baseline_loss = brier(estimates["balanced"], targets)
        cohorts[cohort] = {
            **summary(pairs),
            "methods": {
                name: {
                    "brier": round(brier(probabilities, targets), 6),
                    "auc": round(float(roc_auc_score(targets, probabilities)), 6),
                    "mean_score": round(mean(probabilities), 6),
                    "brier_delta": round(brier(probabilities, targets) - baseline_loss, 6),
                    "delta_ci": group_brier_delta(estimates["balanced"], probabilities, pairs, SEED + 3)
                    if name != "balanced" else None,
                    "bins": reliability_bins(probabilities, targets),
                } for name, probabilities in estimates.items()
            },
        }
    return {"study_version": 1, "seed": SEED,
            "split": {"model_fit": summary(train), "calibration_fit": summary(calibration)},
            "bootstrap_replays": BOOTSTRAP_REPLAYS, "pairs_per_query": PAIRS_PER_GROUP, "evaluation": cohorts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default=ROOT / "reports", type=Path)
    args = parser.parse_args()
    result = evaluate()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "duplicate_calibration.json").write_text(dumps(result, indent=2) + "\n", encoding="utf-8")
    (args.output_dir / "duplicate_calibration.html").write_text(render_report(result), encoding="utf-8")
    for name, cohort in result["evaluation"].items():
        print(name, {method: metrics["brier"] for method, metrics in cohort["methods"].items()})


if __name__ == "__main__":
    main()
