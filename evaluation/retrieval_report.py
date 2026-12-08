"""Render the synthetic retrieval results as a self-contained HTML report."""
from html import escape

SYSTEMS = {"rules": "Tracker rules", "lexical": "Rules + BM25", "embeddings": "MiniLM cosine", "hybrid": "Rules + MiniLM"}
METRICS = {"precision": "Precision", "recall": "Recall", "ndcg": "NDCG"}
GRADES = {0: "Unrelated", 1: "Related role", 2: "Same requisition"}
ACTIONS = {"deterministic_match": "Deterministic match", "review": "Needs review", "related_only": "Related suggestions only"}


def render_report(results):
    charts = []
    for metric, label in METRICS.items():
        items = []
        for method, system in SYSTEMS.items():
            value = results["metrics"][method]["3"][metric]
            items.append(f'<div class="bar-row"><span>{system}</span><meter min="0" max="1" value="{value}"'
                         f' aria-label="{system} {label} at 3"></meter><strong>{value:.3f}</strong></div>')
        charts.append(f'<section class="metric"><h3>{label}@3</h3>{"".join(items)}</section>')

    metric_rows = []
    for method, system in SYSTEMS.items():
        for k, values in results["metrics"][method].items():
            cells = "".join(f"<td>{values[metric]:.3f}</td>" for metric in METRICS)
            metric_rows.append(f"<tr><th scope='row'>{system}, K={k}</th>{cells}</tr>")
    safety_rows = []
    for method, system in SYSTEMS.items():
        row = results["safety_at_3"][method]
        cells = "".join(f"<td>{row[key]}</td>" for key in ("same_requisition_retrieved", "same_requisition_flagged",
                         "false_definite_matches", "duplicate_review_flags", "review_flags_not_same",
                         "review_flags_on_known_conflicts"))
        safety_rows.append(f"<tr><th scope='row'>{system}</th>{cells}</tr>")

    examples = []
    for item in results["examples"]:
        rows = []
        for method, system in SYSTEMS.items():
            candidates = [f"<li>{escape(candidate['title'])} ({escape(candidate['id'])})"
                          f"<br><small>{GRADES[candidate['grade']]} · {ACTIONS[candidate['action']]}</small></li>"
                          for candidate in item[method]]
            output = f"<ol>{''.join(candidates)}</ol>" if candidates else "<p>No match returned.</p>"
            rows.append(f"<div><strong>{system}</strong>{output}</div>")
        examples.append(f'<details><summary>{escape(item["title"])} · {escape(item["scenario"])}</summary>'
                        f'<div class="examples">{"".join(rows)}</div></details>')

    model_url = f'https://huggingface.co/{results["model"]}/tree/{results["model_revision"]}'
    rules_ndcg = results["metrics"]["rules"]["3"]["ndcg"]
    lexical_ndcg = results["metrics"]["lexical"]["3"]["ndcg"]
    hybrid_ndcg = results["metrics"]["hybrid"]["3"]["ndcg"]
    return f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>JobFit AI | Job retrieval benchmark</title>
<style>
  body {{ max-width: 58rem; margin: 2rem auto; padding: 0 1rem; background: #fff;
          color: #182942; font: 16px/1.55 system-ui, sans-serif; }}
  h1, h2, h3 {{ line-height: 1.2; }}
  h1 {{ margin: .3rem 0 .75rem; }}
  h2 {{ margin: 1.9rem 0 .75rem; font-size: 1.25rem; }}
  h3 {{ font-size: .95rem; margin: 0 0 .7rem; }}
  .tag {{ color: #086862; font-weight: 700; }}
  .charts, .examples {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 225px), 1fr)); gap: .8rem; }}
  .metric {{ padding: .8rem; background: #edf4fd; border-radius: .5rem; }}
  .bar-row {{ display: grid; grid-template-columns: 6.6rem 1fr 3rem; align-items: center; gap: .3rem; font-size: .76rem; }}
  .bar-row meter {{ width: 100%; accent-color: #245ba6; }}
  .bar-row strong {{ text-align: right; }}
  .table-scroll {{ overflow-x: auto; }}
  table {{ width: 100%; border-collapse: collapse; }}
  th, td {{ padding: .42rem; text-align: right; border-bottom: 1px solid #dbe4f0; }}
  th:first-child {{ text-align: left; }}
  details {{ padding: .6rem 0; border-bottom: 1px solid #dbe4f0; }}
  summary {{ cursor: pointer; font-weight: 600; }}
  .examples {{ margin-top: .8rem; font-size: .9rem; }}
  ol {{ padding-left: 1.25rem; }}
  li {{ margin: .2rem 0; }}
  small {{ color: #425873; }}
  a {{ color: #164a90; }}
</style>
<main>
<p class="tag">JobFit AI · Offline synthetic evaluation</p>
<h1>Can an embedding recover a paraphrased job posting?</h1>
<p>This benchmark ranks {results["archive_size"]} fictional archived jobs for {results["test_queries"]} held-out
queries. A same-requisition posting receives grade 2. A related role with its own requisition receives grade 1.
Other jobs receive grade 0. Labels were curated for this fictional benchmark.</p>

<h2>Ranking quality on held-out queries</h2>
<p>At K=3, NDCG was <strong>{rules_ndcg:.3f}</strong> for Tracker rules,
<strong>{lexical_ndcg:.3f}</strong> for rules plus BM25, and <strong>{hybrid_ndcg:.3f}</strong> for rules plus MiniLM.</p>
<div class="charts">{"".join(charts)}</div>
<div class="table-scroll">
<table>
<thead><tr><th scope="col">System and cutoff</th><th scope="col">Precision</th><th scope="col">Recall</th><th scope="col">NDCG</th></tr></thead>
<tbody>{"".join(metric_rows)}</tbody>
</table>
</div>
<p>Precision divides by K, including empty ranks. Recall and NDCG omit queries with no labeled relevant
jobs ({results["queries_with_relevant_jobs"]} of {results["test_queries"]} queries contribute to those two metrics).
NDCG weights the exact requisition more heavily than a related role.</p>

<h2>Duplicate decision audit at K=3</h2>
<div class="table-scroll">
<table>
<thead><tr><th scope="col">System</th><th scope="col">Exact job retrieved</th><th scope="col">Exact job matched or flagged</th><th scope="col">False definite matches</th><th scope="col">Review flags</th><th scope="col">Non-duplicate review flags</th><th scope="col">Review despite different IDs</th></tr></thead>
<tbody>{"".join(safety_rows)}</tbody>
</table>
</div>
<p>The test set contains {results["same_requisition_labels"]} same-requisition labels. Rules and the hybrid
can mark an exact deterministic match. MiniLM ranks by title and description only.
For the hybrid, conflicting known requisition IDs stay in related suggestions.
An embedding-only duplicate review flag requires the same normalized employer and a cosine of at least
{results["semantic_review_threshold"]:.2f}, selected on {results["development_queries"]} development queries.
An exact job counts as flagged only if a deterministic match or explicit review was shown. A relevant
lookalike can still need review when the requisition ID is unknown. These are prototype decisions evaluated offline.</p>

<h2>Open a query to inspect the top results</h2>
{"".join(examples)}

<h2>Model and limits</h2>
<p>The benchmark uses <a href="{escape(model_url)}">a pinned all-MiniLM-L6-v2 checkpoint</a>
with ONNX Runtime CPU inference, attention-mask mean pooling, and cosine similarity.
The rules baseline reuses Tracker's pairwise matching and method order. Both hybrid rankers keep
confirmed deterministic matches first, then rank the other results by BM25 or cosine.
A small English-language synthetic set demonstrates the behavior. Performance on real postings,
reviewer agreement, and probability calibration remain unmeasured.</p>
<p>See the <a href="https://github.com/huijia-lin/jobfit-ai#job-retrieval-benchmark">repository</a>
for reproduction instructions. The JSON sibling contains metrics and per-query outcomes.</p>
</main>
"""
