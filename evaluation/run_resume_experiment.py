"""Reproduce the synthetic resume experiment case study without private data or API calls."""
import argparse
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from random import Random
from statistics import mean, variance

from jobfit.experiments import Observation, ResumeArm, summarize

TRUE_LIFT = 0.04
SAMPLE_SIZE = 1_200
TRIALS = 200
FIRST_SEED = 1729


@dataclass(frozen=True)
class Trial:
    arm: ResumeArm
    baseline: int
    interviewed: int


def sample(seed: int) -> list[Trial]:
    rng = Random(seed)
    trials = []
    for _ in range(SAMPLE_SIZE):
        baseline = rng.randrange(2)
        arm = "tailored" if rng.randrange(2) else "generic"
        chance = 0.05 + 0.40 * baseline + TRUE_LIFT * (arm == "tailored")
        trials.append(Trial(arm, baseline, int(rng.random() < chance)))
    return trials


def cuped(trials: list[Trial]) -> float:
    """Estimate a common baseline coefficient within arms to adjust the difference in rates."""
    groups = [[row for row in trials if row.arm == arm] for arm in ("generic", "tailored")]
    covariates = [mean(row.baseline for row in group) for group in groups]
    outcomes = [mean(row.interviewed for row in group) for group in groups]
    centered = [(row.baseline - x, row.interviewed - y)
                for group, x, y in zip(groups, covariates, outcomes) for row in group]
    spread = sum(x**2 for x, _ in centered)
    theta = sum(x * y for x, y in centered) / spread if spread else 0
    return outcomes[1] - outcomes[0] - theta * (covariates[1] - covariates[0])


def replay(trials):
    assigned = datetime(2026, 1, 1, tzinfo=UTC)
    applied = assigned + timedelta(days=1)
    observations = [Observation(row.arm, assigned, applied, applied + timedelta(days=8) if row.interviewed else None,
                                row.arm) for row in trials]
    result = summarize(observations, assigned + timedelta(days=31))
    assert result.lift is not None and result.confidence_interval is not None
    return result


def points(rate):
    return f"{100 * rate:+.2f} pp"


def effect_plot(estimate, interval, adjusted):
    lower, upper = interval
    minimum, maximum = min(-0.01, lower), max(0.09, upper)
    offset, span = 195, 425

    def x(rate):
        return offset + span * (rate - minimum) / (maximum - minimum)

    ticks = "".join(f'<text x="{x(i / 100):.2f}" y="152" text-anchor="middle">{i:+d} pp</text>'
                    for i in (0, 2, 4, 6, 8) if minimum <= i / 100 <= maximum)
    return f"""
    <svg viewBox="0 0 650 166" role="img" aria-label="Tailored versus generic estimate and 95 percent interval, CUPED estimate, and true simulated effect">
      <path d="M{x(0):.2f} 26 V130" stroke="#cbd5e1" />
      <path d="M{x(TRUE_LIFT):.2f} 26 V130" stroke="#08776f" stroke-dasharray="4 3" />
      <text x="15" y="57">Unadjusted, 95% CI</text>
      <text x="15" y="102">CUPED point estimate</text>
      <path d="M{x(lower):.2f} 53 H{x(upper):.2f}" stroke="#265aaa" stroke-width="4" stroke-linecap="round" />
      <circle cx="{x(estimate):.2f}" cy="53" r="6" fill="#265aaa" />
      <circle cx="{x(adjusted):.2f}" cy="98" r="6" fill="#265aaa" />
      <path d="M{offset} 130 H{offset + span}" stroke="#cbd5e1" />
      {ticks}
    </svg>"""


def make_report():
    trials = sample(FIRST_SEED)
    result = replay(trials)
    adjusted = cuped(trials)
    replicates = [sample(seed) for seed in range(FIRST_SEED, FIRST_SEED + TRIALS)]
    raw = [replay(items) for items in replicates]
    adjusted_replicates = [cuped(items) for items in replicates]
    raw_lifts = [item.lift for item in raw]
    coverage = mean(item.confidence_interval[0] <= TRUE_LIFT <= item.confidence_interval[1] for item in raw)
    reduction = 1 - variance(adjusted_replicates) / variance(raw_lifts)
    assert abs(mean(raw_lifts) - TRUE_LIFT) < 0.01
    assert abs(mean(adjusted_replicates) - TRUE_LIFT) < 0.01
    assert reduction > 0 and 0.88 <= coverage <= 1
    rows = "".join(f"<tr><th>{arm.arm.title()}</th><td>{arm.matured:,}</td><td>{arm.interviews:,}</td>"
                   f"<td>{arm.interview_rate:.1%}</td></tr>" for arm in result.arms)
    lower, upper = result.confidence_interval

    return f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>JobFit AI | Resume experiment case study</title>
<style>
  body {{ max-width: 46rem; margin: 2rem auto; padding: 0 1rem; background: #fff; color: #182942;
          font: 16px/1.55 system-ui, sans-serif; }}
  h1, h2 {{ line-height: 1.2; }}
  h1 {{ margin: .3rem 0 .75rem; }}
  h2 {{ margin: 1.6rem 0 .6rem; font-size: 1.2rem; }}
  .source {{ color: #08776f; font-weight: 650; }}
  table {{ border-collapse: collapse; width: 100%; }}
  th, td {{ padding: .45rem; text-align: right; border-bottom: 1px solid #dbe4f0; }}
  th:first-child {{ text-align: left; }}
  figure {{ margin: 1rem 0; padding: .65rem; background: #f1f6ff; border-radius: .5rem; }}
  svg {{ width: 100%; display: block; fill: #253b5a; font-size: 13px; }}
  figcaption {{ font-size: .9rem; }}
  code {{ overflow-wrap: anywhere; }}
</style>
<main>
<p class="source">JobFit AI · Synthetic experiment</p>
<h1>Does a tailored resume change interview conversion?</h1>
<p>This simulation tests JobFit's 30-day intention-to-treat estimator against a known data-generating effect.
Each fictional requisition receives one randomized assignment. All simulated submissions use the assigned strategy.
Every opportunity in this case study has a complete observation window.</p>

<h2>One simulated trial</h2>
<table>
<thead><tr><th scope="col">Assigned arm</th><th scope="col">Opportunities</th><th scope="col">Invitations</th><th scope="col">Rate</th></tr></thead>
<tbody>{rows}</tbody>
</table>
<figure>
{effect_plot(result.lift, result.confidence_interval, adjusted)}
<figcaption>Unadjusted lift <strong>{points(result.lift)}</strong> (Newcombe 95% interval {points(lower)} to
{points(upper)}). CUPED using a simulated pre-assignment risk group gives <strong>{points(adjusted)}</strong>.
The dashed green line is the known simulated effect of {points(TRUE_LIFT)}.</figcaption>
</figure>

<h2>Repeated-trial validation</h2>
<p>Across {TRIALS} seeded trials of {SAMPLE_SIZE:,} opportunities, mean lift was {points(mean(raw_lifts))}
with the unadjusted estimator and {points(mean(adjusted_replicates))} with CUPED.
The unadjusted intervals contained the known effect in {coverage:.1%} of trials.
CUPED reduced estimated sampling variance by {reduction:.1%} in this simulation.</p>

<h2>Assumptions and reproduction</h2>
<p>The synthetic low- and high-risk groups start at 5% and 45% interview probability.
Treatment adds four percentage points to both groups. The risk group is available before assignment.
CUPED here is an offline validation example. Real-world adoption, interview uplift and the usefulness
of a real baseline covariate remain unmeasured.</p>
<p>Run <code>PYTHONPATH=backend backend/.venv/bin/python evaluation/run_resume_experiment.py</code>.
The first seed is {FIRST_SEED}.</p>
</main>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=Path(__file__).parent / "reports" / "resume_experiment.html", type=Path)
    args = parser.parse_args()
    args.output.write_text(make_report(), encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()
