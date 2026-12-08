import { useState } from "react";
import { api } from "./api";
import type { ReviewBatch, ReviewLabel, ReviewPosting, ReviewReport, ReviewRole, ReviewSetup, ReviewSummary, SavedJob } from "./types";

const labels = {
  same: "Same requisition",
  related: "Related but different",
  unrelated: "Unrelated",
  unknown: "Unable to verify",
} satisfies Record<ReviewLabel, string>;
const roles = { a: "Reviewer A", b: "Reviewer B", adjudicator: "Adjudicator" } satisfies Record<ReviewRole, string>;
const methods: Record<string, string> = { rules: "Tracker rules", lexical: "Rules + BM25", embeddings: "MiniLM cosine", hybrid: "Rules + MiniLM" };
const errors = {
  missed_duplicate: "Missed exact job", false_definite: "Incorrect definite match", nonduplicate_review: "Non-duplicate sent to review",
};
const blank: ReviewPosting = { title: "", company: "", description: "", location: null, requisition_id: null, url: null };

function SetupForm({ records, onCreate }: { records: SavedJob[]; onCreate: (setup: ReviewSetup) => void }) {
  const [source, setSource] = useState<"paste" | "saved">("paste");
  const [query, setQuery] = useState<ReviewPosting>(blank);
  const [queryId, setQueryId] = useState("");
  const [candidates, setCandidates] = useState<string[]>([]);
  const [search, setSearch] = useState("");
  const references = records.filter((item) => source !== "saved" || item.id !== queryId);
  const selected = candidates.filter((id) => references.some((item) => item.id === id));
  const matching = references.filter((item) => [item.title, item.company, item.requisition_id]
    .join(" ").toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()));
  const ready = selected.length >= 3 && (source === "saved" ? queryId : query.title.trim() && query.description.trim().length >= 30);
  const roleFields = { title: "Query title", company: "Query company", location: "Query location",
    requisition_id: "Query requisition ID", url: "Query source URL" } as const;

  return <details className="activity">
    <summary>New review batch</summary>
    <p>Choose one query and three to ten saved reference postings. Paste a repost as the query if Tracker already recognizes it as a duplicate.</p>
    <label className="field">Query source<select value={source} onChange={(event) => setSource(event.target.value as "paste" | "saved")}>
      <option value="paste">Paste a posting</option><option value="saved">Use a saved posting</option>
    </select></label>
    {source === "saved" ? <label className="field">Saved query posting<select value={queryId}
      onChange={(event) => setQueryId(event.target.value)}>
      <option value="">Choose a posting</option>
      {records.map((item) => <option value={item.id} key={item.id}>{item.title} · {item.company || "Company unknown"}</option>)}
    </select></label> : <>
      {Object.entries(roleFields).map(([key, label]) => <label className="field" key={key}>{label}
        <input value={query[key as keyof typeof roleFields] ?? ""}
          onChange={(event) => setQuery({ ...query, [key]: event.target.value || (key === "title" || key === "company" ? "" : null) })} />
      </label>)}
      <label className="field">Query description<textarea rows={4} value={query.description}
        onChange={(event) => setQuery({ ...query, description: event.target.value })} /></label>
    </>}
    <label className="field">Find reference postings<input value={search} onChange={(event) => setSearch(event.target.value)} /></label>
    <p>{selected.length} selected</p>
    <div className="review-options">
      {matching.slice(0, 25).map((item) => <label key={item.id}>
        <input type="checkbox" checked={selected.includes(item.id)} disabled={selected.length >= 10 && !selected.includes(item.id)}
          onChange={(event) => setCandidates(event.target.checked ? [...selected, item.id] : selected.filter((id) => id !== item.id))} />
        {item.title}{item.company ? " · " + item.company : ""}{item.requisition_id ? " · " + item.requisition_id : ""}
      </label>)}
      {!matching.length && <p>No saved reference postings match your search.</p>}
    </div>
    {matching.length > 25 && <p className="hint">Search to find additional postings.</p>}
    <div className="actions">
      <button disabled={!ready} onClick={() => onCreate({
        ...(source === "saved" ? { query_job_id: queryId } : { query }), candidate_job_ids: selected,
      })}>Create review batch</button>
    </div>
  </details>;
}

function Posting({ heading, posting }: { heading: string; posting: ReviewPosting }) {
  return <article className="review-posting">
    <strong>{heading} · {posting.title}</strong>
    <p>{[posting.company, posting.location, posting.requisition_id].filter(Boolean).join(" · ") || "Posting metadata unknown"}</p>
    {posting.url && <p className="hint">{posting.url}</p>}
    <details open><summary>Job description</summary><p className="review-description">{posting.description}</p></details>
  </article>;
}

function showNumber(value: number | null, percent = false) {
  if (value === null) return "—";
  return percent ? (value * 100).toFixed(1) + "%" : value.toFixed(3);
}

function Results({ report, inspect }: { report: ReviewReport; inspect: (batch: string, pair: string) => void }) {
  return <details className="activity">
    <summary>Human evaluation results</summary>
    <p>{report.double_reviewed_pairs} of {report.total_pairs} pairs finalized by both reviewers.
      {" "}{report.pending_adjudication} disagreements pending · {report.unknown_pairs} unable to verify.</p>
    <p>Agreement {showNumber(report.agreement, true)} · Cohen’s κ {showNumber(report.cohen_kappa)}.</p>
    <p>{report.scored_batches} of {report.total_batches} batches with complete, determinate labels are scored within their selected shortlists.</p>
    {report.scored_batches > 0 && <>
      {Object.entries(report.methods).map(([name, row]) => <article className="review-posting" key={name}>
        <strong>{methods[name] ?? name}</strong>
        <p>Precision@{report.cutoff} {showNumber(row.precision, true)} · Recall {showNumber(row.recall, true)} · NDCG {showNumber(row.ndcg)}</p>
        <p>{row.exact_recovered} of {row.exact_total} exact jobs matched or flagged · {row.false_definite} incorrect definite matches</p>
        <p>{row.wrong_review_flags} of {row.review_flags} review flags were non-duplicates
          {" · "}{showNumber(row.reviews_per_correct_review)} reviews per duplicate flagged by the review queue</p>
      </article>)}
      {report.examples.length > 0 && <details className="review-posting">
        <summary>Inspect ranking errors</summary>
        {report.examples.map((item) => <p key={[item.batch_id, item.pair_id, item.method, item.kind].join("/")}>
          <button onClick={() => inspect(item.batch_id, item.pair_id)}>{errors[item.kind]} · {methods[item.method] ?? item.method}</button>
        </p>)}
      </details>}
    </>}
  </details>;
}

export function RetrievalReview({ records, market }: { records: SavedJob[]; market: string }) {
  const [batches, setBatches] = useState<ReviewSummary[]>();
  const [batch, setBatch] = useState<ReviewBatch>();
  const [role, setRole] = useState<ReviewRole>("a");
  const [pairId, setPairId] = useState("");
  const [report, setReport] = useState<ReviewReport>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pair = batch?.pairs.find((item) => item.id === pairId);
  const bothFinal = batch?.sealed_reviewers.length === 2;
  const locked = batch?.sealed_reviewers.includes(role);
  const mayAdjudicate = bothFinal && pair && (pair.reviewer_a !== pair.reviewer_b || pair.reviewer_a === "unknown");
  const mayRate = role === "adjudicator" ? mayAdjudicate : !locked;

  async function refresh() {
    const [list, result] = await Promise.all([api.retrievalReviews(market), api.retrievalReport(market)]);
    setBatches(list);
    setReport(result);
  }

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The review request failed.");
    } finally {
      setBusy(false);
    }
  }

  function present(view: ReviewBatch, focus?: string) {
    setBatch(view);
    setPairId(focus ?? view.pairs.find((item) => item.label === null)?.id ?? view.pairs[0]?.id ?? "");
  }

  async function load(id: string, reviewer: ReviewRole, focus?: string) {
    const view = await api.retrievalReview(id, reviewer);
    setRole(reviewer);
    present(view, focus);
  }

  return <details className="activity" onToggle={(event) => {
    if (event.currentTarget.open && !batches && !busy) void run(refresh);
  }}>
    <summary>Job retrieval review lab</summary>
    <p>Reviewers use separate slots on this device. Each slot sees its own labels. The adjudicator sees both after both reviewers finalize.</p>
    {market && <p className="hint">The current market filters saved references and reports. Use All Markets to see unclassified queries.</p>}
    {busy && <p role="status">Updating review lab…</p>}
    {error && <p className="error" role="alert">{error}</p>}
    <fieldset disabled={busy}>
      <SetupForm records={records} onCreate={(setup) => void run(async () => {
        const view = await api.createRetrievalReview(setup);
        setRole("a");
        present(view);
        await refresh();
      })} />
      <div className="actions"><button onClick={() => void run(refresh)}>Refresh review lab</button></div>
      {!!batches?.length && <label className="field">Review batch<select value={batch?.id ?? ""} onChange={(event) => {
        const id = event.target.value;
        if (id) void run(() => load(id, role));
        else setBatch(undefined);
      }}>
        <option value="">Choose a review batch</option>
        {batch && !batches.some((item) => item.id === batch.id) && <option value={batch.id}>{batch.query.title}</option>}
        {batches.map((item) => <option key={item.id} value={item.id}>
          {item.title} · {item.pair_count} pairs · {item.sealed_reviewers.length}/2 finalized
        </option>)}
      </select></label>}
      {batch && <section className="activity" aria-label="Pair review">
        <label className="field">Review role<select value={role}
          onChange={(event) => void run(() => load(batch.id, event.target.value as ReviewRole, pairId))}>
          {Object.entries(roles).map(([value, name]) => <option key={value} value={value}>{name}</option>)}
        </select></label>
        <label className="field">Review pair<select value={pairId} onChange={(event) => setPairId(event.target.value)}>
          {batch.pairs.map((item, index) => <option key={item.id} value={item.id}>{index + 1}. {item.posting.title}
            {item.label && role !== "adjudicator" ? " · labeled" : ""}
          </option>)}
        </select></label>
        {pair && <>
          <Posting heading="Query" posting={batch.query} />
          <Posting heading="Reference" posting={pair.posting} />
          {mayRate && <p className="hint">Compare employer, requisition ID and posting evidence. Choose Unable to verify when identity is unclear.</p>}
          {role === "adjudicator" && <p>{bothFinal
            ? `A · ${labels[pair.reviewer_a!]} · B · ${labels[pair.reviewer_b!]} · Final · ${pair.resolved ? labels[pair.resolved] : "Pending"}`
            : "Both reviewers must finalize before their labels can be compared."}</p>}
          {pair.label && role !== "adjudicator" && <p role="status">Your label · {labels[pair.label]}</p>}
          {mayRate && <div className="actions">
            {Object.entries(labels).map(([value, name]) => <button key={value} aria-pressed={pair.label === value}
              onClick={() => void run(async () => {
                const view = await api.rateRetrievalPair(batch.id, pair.id, role, value as ReviewLabel);
                present(view, pair.id);
                if (role === "adjudicator") await refresh();
              })}>{name}</button>)}
          </div>}
        </>}
        {role !== "adjudicator" && <>
          <p>{batch.pairs.filter((item) => item.label !== null).length} of {batch.pairs.length} labeled{locked ? " · Finalized" : ""}.</p>
          {!locked && <button disabled={batch.pairs.some((item) => item.label === null)} onClick={() => void run(async () => {
            present(await api.finalizeRetrievalReview(batch.id, role), pairId);
            await refresh();
          })}>Finalize {roles[role]}</button>}
        </>}
        <div className="actions"><button className="danger text-button" onClick={() => {
          if (window.confirm("Delete this review batch and its labels?")) void run(async () => {
            await api.deleteRetrievalReview(batch.id);
            setBatch(undefined);
            await refresh();
          });
        }}>Delete review batch</button></div>
      </section>}
      {report && <Results report={report} inspect={(id, focus) => void run(() => load(id, "adjudicator", focus))} />}
    </fieldset>
  </details>;
}
