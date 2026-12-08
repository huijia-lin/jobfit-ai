"""Render a synthetic demo or a private aggregate report from a read-only Tracker database."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from jobfit.models import Job
from jobfit.retrieval import embedding_text
from jobfit.retrieval_review import report_batches
from jobfit.retrieval_review_report import HumanReviewReport, ReviewData, ReviewPair, summarize_review

from .retrieval_report import SYSTEMS
from .run_job_retrieval import MINILM, REVISION, ROOT, load_corpus, load_embeddings

DEMO_BATCHES = (
    ("test-bi-url-conflict", ("bi-01", "bi-02", "bi-03", "ed-01")),
    ("test-de-repost", ("de-01", "de-02", "de-03", "md-01")),
    ("test-hk-repost", ("hc-01", "hc-02", "hc-03", "ar-03")),
    ("test-generic-none", ("bi-03", "bi-05", "ed-01", "de-01")),
)


def demo_batches() -> list[ReviewData]:
    archive, all_queries = load_corpus((ROOT / "job_retrieval_cases.json").read_bytes())
    queries = {item.id: item for item in all_queries}
    labels = {0: "unrelated", 1: "related", 2: "same"}
    batches = []
    for query_id, shortlist in DEMO_BATCHES:
        query = queries[query_id]
        batch_id = uuid5(NAMESPACE_URL, f"review-lab/{query_id}")
        pairs = []
        for candidate in shortlist:
            label = labels[query.grades.get(candidate, 0)]
            ratings = {"a": label, "b": label}
            if query_id == "test-bi-url-conflict" and candidate == "bi-01":
                ratings.update(b="same", adjudicator="related")
            if query_id == "test-generic-none" and candidate == "bi-05":
                ratings.update(a="unknown", b="unknown")
            pair_id = uuid5(batch_id, candidate)
            posting = Job.model_validate(archive[candidate].model_dump(include=set(Job.model_fields)))
            pairs.append(ReviewPair(pair_id, posting, ratings))
        batches.append(ReviewData(batch_id, query.job, pairs, frozenset({"a", "b"})))
    return batches


def embedding_scores(batches: list[ReviewData], model_dir: Path) -> dict:
    texts = list(dict.fromkeys(embedding_text(job) for batch in batches
                              for job in (batch.query, *(pair.posting for pair in batch.pairs))))
    if not texts:
        return {}
    vectors = dict(zip(texts, load_embeddings(model_dir, texts), strict=True))
    return {batch.id: [float(vectors[embedding_text(batch.query)] @ vectors[embedding_text(pair.posting)])
                       for pair in batch.pairs] for batch in batches}


def render(report: HumanReviewReport, demo: bool, with_embeddings: bool) -> str:
    def number(value, percent=False):
        if value is None:
            return "—"
        return f"{value:.1%}" if percent else f"{value:.3f}"

    def cell(value):
        return f"<td>{value}</td>"

    rows = []
    for name, result in report.methods.items():
        columns = [
            number(result.precision, True), number(result.recall, True), number(result.ndcg),
            f"{result.exact_recovered} / {result.exact_total}", result.false_definite,
            f"{result.wrong_review_flags} / {result.review_flags}", number(result.reviews_per_correct_review),
        ]
        rows.append(f"<tr><th scope='row'>{SYSTEMS[name]}</th>{''.join(map(cell, columns))}</tr>")
    if demo:
        kind = "Synthetic demo"
        intro = ("These example ratings are scripted from the fictional benchmark. They show the workflow and report shape. "
                 "No human reviewers or real postings were used for this demo.")
    else:
        kind = "Local reviewer report"
        intro = ("This report aggregates labels from locally selected Tracker shortlists. "
                 "The export contains counts and scores only. Review the scope before sharing.")
    model_info = (f'Offline embeddings use <a href="https://huggingface.co/{MINILM}/tree/{REVISION}">{MINILM}</a>.'
                  if with_embeddings else "Rules and BM25 used the same posting snapshots.")
    return f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>JobFit AI | {kind}</title>
<style>
  body {{ max-width: 58rem; margin: 2rem auto; padding: 0 1rem; color: #162945; background: #fff; font: 16px/1.5 system-ui, sans-serif; }}
  h1, h2 {{ line-height: 1.2; }}
  h1 {{ margin: .4rem 0; }}
  .tag {{ color: #086862; font-weight: 700; }}
  .cards {{ display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%,12rem),1fr)); gap: .75rem; margin: 1rem 0; }}
  .card {{ padding: 1rem; background: #edf4fd; border-radius: .5rem; }}
  .card strong {{ display: block; font-size: 1.4rem; }}
  .scroll {{ overflow-x: auto; }}
  table {{ border-collapse: collapse; width: 100%; }}
  th, td {{ padding: .5rem; border-bottom: 1px solid #dbe4f0; text-align: right; }}
  th:first-child {{ text-align: left; }}
</style>
<main>
<p class="tag">JobFit AI · {kind}</p>
<h1>Job retrieval review</h1>
<p>{intro}</p>
<div class="cards">
  <div class="card"><strong>{report.double_reviewed_pairs} / {report.total_pairs}</strong>Pairs finalized by both slots</div>
  <div class="card"><strong>{number(report.agreement, True)}</strong>Raw agreement</div>
  <div class="card"><strong>{number(report.cohen_kappa)}</strong>Cohen’s kappa</div>
  <div class="card"><strong>{report.scored_batches} / {report.total_batches}</strong>Fully judged shortlists</div>
</div>
<p>{report.resolved_pairs} determinate final labels · {report.unknown_pairs} unable to verify ·
{report.pending_adjudication} pending adjudication.</p>
<h2>Ranking and duplicate hints at K={report.cutoff}</h2>
<div class="scroll">
<table>
<thead><tr><th scope="col">Ranker</th><th scope="col">Precision</th><th scope="col">Recall</th><th scope="col">NDCG</th>
<th scope="col">Exact hits acted on</th><th scope="col">Incorrect definite matches</th>
<th scope="col">Non-duplicate reviews / all reviews</th><th scope="col">Reviews per true review</th></tr></thead>
<tbody>{''.join(rows)}</tbody>
</table>
</div>
<h2>How to interpret the counts</h2>
<p>Agreement uses finalized labels before adjudication, including “unable to verify”. Rankings use
only shortlists with a determinate judgment for every pair. Recall and NDCG omit shortlists with
no relevant labels. Relevance includes both related roles and exact requisitions. Exact hits acted
on count only an explicit duplicate match or review flag. MiniLM cosine alone produces related
suggestions. Results describe the selected shortlists. {model_info}</p>
</main>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true")
    source.add_argument("--db", type=Path)
    parser.add_argument("--market")
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.db and not args.output:
        parser.error("--db requires an explicit --output path for the aggregate report.")
    if args.demo and args.market:
        parser.error("--market applies to a local database report.")
    output = args.output or ROOT / "reports" / "human_retrieval_demo.html"
    if args.demo:
        batches = demo_batches()
    else:
        with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
            connection.execute("BEGIN")
            batches = report_batches(connection, args.market)
    cosines = embedding_scores(batches, args.model_dir) if args.model_dir else None
    report = summarize_review(batches, cosines)
    # Exclusive creation avoids replacing a report or an unrelated local file.
    if args.db:
        with output.open("x", encoding="utf-8") as handle:
            handle.write(render(report, args.demo, args.model_dir is not None))
    else:
        output.write_text(render(report, args.demo, args.model_dir is not None), encoding="utf-8")
    print(f"Wrote {output} from {report.scored_batches} fully judged shortlists.")


if __name__ == "__main__":
    main()
