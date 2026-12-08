"""Self-contained HTML for cluster evaluation and alias proposals."""

from collections import Counter
from html import escape

from jobfit.job_families import LABELS

METHODS = {"taxonomy": "Current taxonomy", "title_tfidf": "Title TF-IDF",
           "minilm_title": "MiniLM title only", "minilm_context": "MiniLM title + duties"}
REASONS = {"ambiguous_title": "Known ambiguous title", "split_contexts": "Title spans multiple clusters",
           "conflicting_anchors": "Conflicting known families", "no_anchor": "No known title anchor"}
NOISE_LABELS = {"clean": "Clean control", "shared": "Shared boilerplate", "varied": "Varied boilerplate",
                "unseen": "Unrecognized boilerplate"}


def family_label(value: str) -> str:
    return LABELS.get(value, value.replace("_", " ").title())


def render_report(result: dict) -> str:
    def percentage(value):
        return f"{value:.1%}"

    comparison = []
    for name, row in result["metrics"].items():
        limit = "—" if row["distance_limit"] is None else f"{row['distance_limit']:.2f}"
        scores = "".join(f"<td>{percentage(row[metric])}</td>" for metric in ("precision", "recall", "f05"))
        comparison.append(f"<tr><th scope='row'>{METHODS[name]}</th>{scores}<td>{row['false_pairs']}</td>"
                          f"<td>{row['missed_pairs']}</td><td>{limit}</td></tr>")

    charts = []
    for metric, name in (("precision", "Pair precision"), ("recall", "Pair recall")):
        bars = []
        for method, row in result["metrics"].items():
            label = METHODS[method]
            value = row[metric]
            bars.append(f'<div class="bar"><span>{label}</span><meter min="0" max="1" value="{value}"'
                        f' aria-label="{label} {name}"></meter><strong>{percentage(value)}</strong></div>')
        charts.append(f'<section class="chart"><h3>{name}</h3>{"".join(bars)}</section>')

    proposals = []
    for proposal in result["proposals"]:
        title = escape(" / ".join(proposal["titles"]))
        family = escape(family_label(proposal["family"]))
        anchors = escape(", ".join(proposal["anchors"]))
        contexts = "".join(f"<blockquote>{escape(item['context'])}</blockquote>" for item in proposal["evidence"])
        evaluation = ("Agrees with the synthetic label" if proposal["matches_synthetic_label"]
                      else "Conflicts with the synthetic label")
        proposals.append(f"""<details><summary>{title} → {family}</summary>
<p>Needs review · {evaluation}</p>
<p>Known titles in the cluster: {anchors}. Minimum cosine to a known title:
{proposal["minimum_anchor_cosine"]:.3f}.</p>{contexts}</details>""")
    proposed = len(proposals)
    matched = sum(item["matches_synthetic_label"] for item in result["proposals"])

    counts = Counter(item["reason"] for item in result["withheld"])
    withheld = []
    for reason, name in REASONS.items():
        names = sorted({title for item in result["withheld"] if item["reason"] == reason for title in item["titles"]})
        if names:
            items = "".join(f"<li>{escape(title)}</li>" for title in names)
            withheld.append(f"<details><summary>{name} · {counts[reason]}</summary><ul>{items}</ul></details>")

    clusters = []
    for index, items in enumerate(result["context_clusters"], start=1):
        if len(items) == 1:
            continue
        mixed = len({item["family"] for item in items}) > 1
        members = "".join(f"<li><strong>{escape(item['title'])}</strong> · {escape(family_label(item['family']))}"
                          f"<br>{escape(item['context'])}</li>" for item in items)
        label = " · Mixed reference labels" if mixed else ""
        clusters.append(f"<details><summary>Cluster {index} · {len(items)} titles{label}</summary><ul>{members}</ul></details>")

    model_link = f'https://huggingface.co/{result["model"]}/tree/{result["revision"]}'
    cleanup = result["boilerplate_cleanup"]
    cleanup_rows = []
    for name, cohort in cleanup["cohorts"].items():
        raw, cleaned = cohort["raw"], cohort["cleaned"]
        cleanup_rows.append(f"<tr><th scope='row'>{NOISE_LABELS[name]}</th>"
                            f"<td>{percentage(raw['precision'])} → {percentage(cleaned['precision'])}</td>"
                            f"<td>{percentage(raw['recall'])} → {percentage(cleaned['recall'])}</td>"
                            f"<td>{raw['false_pairs']} → {cleaned['false_pairs']}</td>"
                            f"<td>{cohort['bodies_preserved']} / {result['test_examples']}</td></tr>")
    audit = cleanup["audit"]
    removed = "".join(f"<li>{escape(item['quote'])} · {escape(item['reason'].replace('_', ' '))}</li>"
                      for item in cleanup["cohorts"]["shared"]["removed_examples"])
    missed = "".join(f"<li>{escape(quote)}</li>" for item in audit["examples"] for quote in item["missed_noise"])
    false_groups = []
    for method, rows in result["false_grouping_examples"].items():
        if not rows:
            continue
        pairs = "".join(f"<li>{escape(row['left_title'])} ({escape(family_label(row['left_family']))}) and "
                        f"{escape(row['right_title'])} ({escape(family_label(row['right_family']))})</li>" for row in rows)
        false_groups.append(f"<details><summary>{METHODS[method]}</summary><ul>{pairs}</ul></details>")
    return f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>JobFit AI | Job title clustering</title>
<style>
  body {{ max-width: 58rem; margin: 2rem auto; padding: 0 1rem; color: #152844; background: #fff;
          font: 16px/1.55 system-ui, sans-serif; }}
  h1, h2, h3 {{ line-height: 1.2; }}
  h1 {{ margin: .3rem 0 .65rem; }}
  h2 {{ margin-top: 1.65rem; font-size: 1.25rem; }}
  h3 {{ margin: 0 0 .7rem; font-size: 1rem; }}
  .tag {{ color: #086862; font-weight: 700; }}
  .charts {{ display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%,20rem),1fr)); gap: .8rem; }}
  .chart {{ background: #edf4fd; border-radius: .55rem; padding: .8rem; }}
  .bar {{ display: grid; grid-template-columns: minmax(7.5rem, 9rem) 1fr 3.5rem; align-items: center; gap: .5rem; font-size: .85rem; }}
  .bar meter {{ width: 100%; }}
  .bar strong {{ text-align: right; }}
  .scroll {{ overflow-x: auto; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: .8rem; }}
  th, td {{ padding: .4rem; text-align: right; border-bottom: 1px solid #dbe4f0; }}
  th:first-child {{ text-align: left; }}
  details {{ margin: .4rem 0; padding: .45rem 0; border-bottom: 1px solid #dbe4f0; }}
  summary {{ font-weight: 630; cursor: pointer; }}
  blockquote {{ border-left: .2rem solid #9db7d8; padding-left: .75rem; margin-left: .25rem; }}
  a {{ color: #164a90; }}
</style>
<main>
<p class="tag">JobFit AI · Synthetic alias discovery</p>
<h1>Which job titles belong to the same family?</h1>
<p>{result["development_examples"]} development and {result["test_examples"]} held-out English titles
cover {result["test_families"]} reference families in the test set. The synthetic examples include
similar-looking titles with different duties and titles outside the current taxonomy.</p>

<h2>Held-out grouping quality</h2>
<div class="charts">{''.join(charts)}</div>
<div class="scroll"><table>
<thead><tr><th scope="col">Method</th><th scope="col">Precision</th><th scope="col">Recall</th>
<th scope="col">F0.5</th><th scope="col">False groupings</th><th scope="col">Missed pairs</th>
<th scope="col">Cosine distance cut</th></tr></thead>
<tbody>{''.join(comparison)}</tbody></table></div>
<p>Each counted pair contains two titles. F0.5 gives more weight to grouping the correct titles together.
Distance cuts were selected on development examples before evaluating the held-out titles.</p>
<h3>Examples of incorrect groupings</h3>
{''.join(false_groups)}

<h2>Does boilerplate removal help?</h2>
<p>Every row uses the same held-out labels, MiniLM encoder and {cleanup["distance_limit"]:.2f} cosine distance
cut. The cleaner matches complete, known promotional or application sentences and preserves source spans.</p>
<div class="scroll"><table>
<thead><tr><th scope="col">Posting text</th><th scope="col">Precision before and after</th>
<th scope="col">Recall before and after</th><th scope="col">False pairs before and after</th>
<th scope="col">Original duties preserved</th></tr></thead><tbody>{''.join(cleanup_rows)}</tbody></table></div>
<p>In a separate synthetic span audit, the cleaner removed {audit["removed_noise"]} labeled boilerplate
sentences and left {audit["missed_noise"]}. It preserved {audit["kept_quotes"]} labeled role-content
quotes. Incorrectly removed spans: {audit["false_removals"]}.</p>
<details><summary>Inspect exact removed examples</summary><ul>{removed}</ul></details>
<details><summary>Inspect unknown wording that remained</summary><ul>{missed}</ul></details>

<h2>Alias proposals for human review</h2>
<p>The title-and-duties model proposed {proposed} unlisted title keys. {matched} agree with the
synthetic reference labels. Each proposal needs review before a taxonomy edit.</p>
{''.join(proposals) or '<p>No aliases met the proposal rules.</p>'}

<h2>Withheld title keys</h2>
<p>Broad titles, repeated titles split across clusters, and clusters with missing or conflicting
known anchors stay out of the proposal queue.</p>
{''.join(withheld)}

<h2>Inspect the title-and-duties clusters</h2>
<p>Expand a cluster to compare the titles, original synthetic duties, and reference labels.</p>
{''.join(clusters)}

<h2>Method and limits</h2>
<p>The current taxonomy groups recognized job families and leaves Unknown titles in their own
groups. Character TF-IDF fits on development titles. MiniLM embeddings use either the title alone
or the title followed by the provided duties. All three similarity variants use
<a href="https://scikit-learn.org/stable/modules/generated/sklearn.cluster.AgglomerativeClustering.html">complete-linkage clustering</a>
with cosine distance. MiniLM runs with the <a href="{escape(model_link)}">pinned model</a>.</p>
<p>Reference labels are authored for this exercise. Proposal quality on real titles and reviewer
agreement still need evaluation. Tracker continues to apply its versioned local taxonomy.</p>
</main>
"""
