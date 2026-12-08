"""Render reliability curves and calibration metrics into a standalone HTML report."""

from io import StringIO

METHODS = {"prevalence": "Training prevalence", "balanced": "Class-weighted base",
           "sigmoid": "Sigmoid", "isotonic": "Isotonic"}
COLORS = {"balanced": "#b6440e", "sigmoid": "#1853ae", "isotonic": "#007266"}
COHORTS = {"held_out": "Held-out, same distribution", "shifted": "Held-out, shifted workload"}


def percentage(value: float) -> str:
    return f"{value:.1%}"


def reliability_figure(cohort: str, results: dict) -> str:
    from matplotlib import rc_context
    from matplotlib.figure import Figure
    from matplotlib.ticker import PercentFormatter

    with rc_context({"svg.hashsalt": f"jobfit-duplicate-calibration-v1-{cohort}", "svg.fonttype": "none",
                     "font.family": "DejaVu Sans", "font.size": 9}):
        fig = Figure(figsize=(4.55, 4.2), facecolor="white")
        ax = fig.subplots()
        ax.plot([0, 1], [0, 1], color="#64748b", linestyle="--", linewidth=1, label="Ideal")
        for method, color in COLORS.items():
            occupied = [item for item in results["methods"][method]["bins"] if item["count"]]
            x, y = [item["mean_score"] for item in occupied], [item["observed_rate"] for item in occupied]
            ax.plot(x, y, color=color, linewidth=1.5, label=METHODS[method])
            ax.scatter(x, y, s=[min(46, 12 + item["count"] / 20) for item in occupied], color=color, zorder=3)
        ax.set_title(COHORTS[cohort], fontsize=11, weight="bold", pad=12)
        ax.set(xlim=(0, 1), ylim=(0, 1), xlabel="Mean predicted duplicate probability",
               ylabel="Observed duplicate rate", aspect="equal")
        ax.set_xticks([0, .2, .4, .6, .8, 1])
        ax.set_yticks([0, .2, .4, .6, .8, 1])
        ax.xaxis.set_major_formatter(PercentFormatter(xmax=1, decimals=0))
        ax.yaxis.set_major_formatter(PercentFormatter(xmax=1, decimals=0))
        ax.grid(color="#d8e3f2", linewidth=0.7)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
        fig.subplots_adjust(left=.13, right=.95, bottom=.24, top=.90)
        handles, labels = ax.get_legend_handles_labels()
        fig.legend(handles, labels, loc="lower center", ncol=2, frameon=False, bbox_to_anchor=(.5, .01))
        buffer = StringIO()
        fig.savefig(buffer, format="svg", metadata={"Date": None})
        svg = buffer.getvalue()
        return "\n".join(line.rstrip() for line in svg[svg.index("<svg "):].splitlines())


def cohort_table(name: str, cohort: dict) -> str:
    rows = []
    for method, item in cohort["methods"].items():
        ci = item["delta_ci"]
        interval = "—" if ci is None else f'[{ci[0]:+.3f}, {ci[1]:+.3f}]'
        rows.append(f"<tr><th scope='row'>{METHODS[method]}</th><td>{item['brier']:.3f}</td>"
                    f"<td>{item['auc']:.3f}</td><td>{percentage(item['mean_score'])}</td>"
                    f"<td>{item['brier_delta']:+.3f} {interval}</td></tr>")
    return f"""<section>
<h2>{COHORTS[name]}</h2>
<p>{cohort["query_groups"]} query groups · {cohort["pairs"]:,} pairs ·
{cohort["positives"]} duplicates ({percentage(cohort["prevalence"])})</p>
<div class="scroll"><table>
<thead><tr><th scope="col">Method</th><th scope="col">Brier ↓</th><th scope="col">ROC AUC</th>
<th scope="col">Mean prediction</th><th scope="col">Brier change vs. base and 95% interval</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>
</section>"""


def bin_tables(evaluation: dict) -> str:
    content = []
    for cohort, result in evaluation.items():
        methods = []
        for method, item in result["methods"].items():
            rows = []
            for bucket in item["bins"]:
                if not bucket["count"]:
                    continue
                rows.append(f"<tr><th scope='row'>{bucket['lower']:.1f}–{bucket['upper']:.1f}</th>"
                            f"<td>{bucket['count']}</td><td>{percentage(bucket['mean_score'])}</td>"
                            f"<td>{percentage(bucket['observed_rate'])}</td></tr>")
            methods.append(f"""<details><summary>{METHODS[method]}</summary><div class="scroll"><table>
<thead><tr><th scope="col">Probability bin</th><th scope="col">Pairs</th><th scope="col">Mean prediction</th>
<th scope="col">Observed rate</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div></details>""")
        content.append(f"<h3>{COHORTS[cohort]}</h3>{''.join(methods)}")
    return "".join(content)


def render_report(result: dict) -> str:
    evaluation = result["evaluation"]
    tables = "".join(cohort_table(name, cohort) for name, cohort in evaluation.items())
    plots = "".join(f'<figure role="img" aria-label="Reliability curves: {COHORTS[name]}">'
                    f'{reliability_figure(name, cohort)}</figure>' for name, cohort in evaluation.items())
    held = evaluation["held_out"]["methods"]
    best = min(held, key=lambda method: held[method]["brier"])
    shifted = evaluation["shifted"]
    shifted_best = min(shifted["methods"], key=lambda method: shifted["methods"][method]["brier"])
    train, calibration = result["split"]["model_fit"], result["split"]["calibration_fit"]
    return f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>JobFit AI | Duplicate confidence calibration</title>
<style>
  body {{ max-width: 58rem; margin: 2rem auto; padding: 0 1rem; color: #152844; background: #fff;
          font: 16px/1.55 system-ui, sans-serif; }}
  h1, h2, h3 {{ line-height: 1.2; }}
  h1 {{ margin: .3rem 0 .65rem; }}
  h2 {{ margin-top: 1.55rem; font-size: 1.3rem; }}
  h3 {{ font-size: 1rem; }}
  .tag {{ color: #006259; font-weight: 680; }}
  .finding {{ padding: .75rem 1rem; background: #edf4fd; border-radius: .5rem; }}
  .charts {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 20rem), 1fr)); gap: .75rem; }}
  figure {{ margin: .35rem 0; }}
  svg {{ display: block; width: 100%; height: auto; }}
  svg text {{ font-family: "DejaVu Sans", system-ui, sans-serif !important; }}
  .caption {{ font-size: .95rem; }}
  .scroll {{ overflow-x: auto; }}
  table {{ width: 100%; border-collapse: collapse; }}
  th, td {{ padding: .42rem; border-bottom: 1px solid #dbe4f0; text-align: right; }}
  th:first-child {{ text-align: left; }}
  details {{ margin: .4rem 0; padding: .4rem 0; border-bottom: 1px solid #dbe4f0; }}
  summary {{ font-weight: 600; cursor: pointer; }}
  a {{ color: #164a90; }}
  code {{ overflow-wrap: anywhere; }}
</style>
<main>
<p class="tag">JobFit AI · Synthetic model evaluation</p>
<h1>Calibrating duplicate-job confidence</h1>
<p>The target is whether two postings represent the same requisition. This study simulates
title overlap and cosine-like scores for archived candidates. The signals and labels are synthetic.</p>
<p class="finding">The class-weighted base scored <strong>{held["balanced"]["brier"]:.3f}</strong>
on Brier loss in the same-distribution test. <strong>{METHODS[best]}</strong> had the lowest loss
at <strong>{held[best]["brier"]:.3f}</strong>. The shifted test models a lower duplicate rate
and more hard negatives. Its lowest Brier loss came from <strong>{METHODS[shifted_best]}</strong>
at <strong>{shifted["methods"][shifted_best]["brier"]:.3f}</strong>.</p>
<div class="charts">{plots}</div>
<p class="caption">Each point compares a bin's mean prediction with its observed duplicate rate. The diagonal is ideal.
Larger markers contain more pairs. Expand the bin tables below for exact counts.</p>
{tables}
<p>Lower Brier loss is better. The Brier interval resamples {result["bootstrap_replays"]} sets of query
groups and compares predictions on the same sampled pairs. It is conditional on the fitted models.
ROC AUC measures ranking, while Brier loss combines the quality of ranking and probability estimates.</p>
<p>On the shifted workload, observed duplicates fell to {percentage(shifted["prevalence"])}.
Sigmoid still predicted {percentage(shifted["methods"]["sigmoid"]["mean_score"])} on average.
The training-prevalence baseline provides a probability comparator with no ranking signal.</p>
<h2>Reliability bin counts</h2>
{bin_tables(evaluation)}
<h2>Design and limitations</h2>
<p>The class-weighted logistic base is fit on {train["query_groups"]} query groups
({train["pairs"]:,} pairs). Sigmoid and isotonic calibrators fit on {calibration["query_groups"]}
different groups ({calibration["pairs"]:,} pairs). Neither held-out cohort is used for training.
The fixed-prevalence comparator uses the model-training duplicate rate.
All results use seed {result["seed"]}.</p>
<p>This is an offline demonstration. It does not estimate performance on real postings. Using a
probability in Tracker would require representative reviewed pairs, grouped validation, and
monitoring across workloads.</p>
<p>Reproduce with <code>python -m evaluation.run_duplicate_calibration</code> after installing
<code>evaluation/requirements-calibration.txt</code>. See the
<a href="https://scikit-learn.org/stable/modules/calibration.html">calibration guide</a> and
<a href="https://doi.org/10.1145/1102351.1102430">sigmoid and isotonic comparison</a>.</p>
</main>
"""
