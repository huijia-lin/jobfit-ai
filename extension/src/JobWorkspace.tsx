import type { Analysis, Job, Market } from "./types";
import { MarketChoice } from "./Markets";

const visaLabels = {
  supported: "Explicitly supported",
  not_supported: "Explicitly not supported",
  unknown: "Unknown — verify with employer",
} as const;

const findingLabels = { matched: "Evidence found", gap: "Evidence gap", review: "Needs review" };

type Props = {
  job: Job;
  result: Analysis | null;
  hasProfile: boolean;
  mode?: "demo" | "openai";
  isSaved: boolean;
  canUpdate: boolean;
  markets: Market[];
  onJob: (job: Job) => void;
  onCapture: () => void;
  onAnalyze: () => void;
  onCheck: () => void;
  onSave: () => void;
  onDiscover: () => void;
  onApplied?: () => void;
  onExport: () => void;
};

export function JobWorkspace({ job, result, hasProfile, mode, isSaved, canUpdate, markets, onJob, onCapture, onAnalyze, onCheck,
  onSave, onDiscover, onApplied, onExport }: Props) {
  const ready = Boolean(job.title.trim()) && job.description.trim().length >= 30;
  return <>
    <section className="card">
      <div className="section-heading"><div><h1>Job workspace</h1><p>Capture a posting and check it against your profile.</p></div></div>
      <button className="capture" onClick={onCapture}><span aria-hidden="true">↳</span> Read active tab</button>
      <div className="split-fields">
        <label className="field">Job title<input value={job.title} maxLength={240} placeholder="Data Analyst"
          onChange={(event) => onJob({ ...job, title: event.target.value })} /></label>
        <label className="field">Company <small>optional</small><input value={job.company} maxLength={240}
          onChange={(event) => onJob({ ...job, company: event.target.value })} /></label>
      </div>
      <MarketChoice markets={markets} job={job} onChange={onJob} />
      <label className="field">Job description<textarea rows={7} value={job.description} maxLength={30_000}
        placeholder="Paste the posting here or read the active tab."
        onChange={(event) => onJob({ ...job, description: event.target.value })} /></label>
      <label className="field">Source URL <small>optional</small><input type="url" value={job.url ?? ""}
        onChange={(event) => onJob({ ...job, url: event.target.value || null })} /></label>
      <div className="split-fields">
        <label className="field">Requisition ID<input value={job.requisition_id ?? ""} maxLength={240}
          onChange={(event) => onJob({ ...job, requisition_id: event.target.value || null })} /></label>
        <label className="field">Location<input value={job.location ?? ""} maxLength={240}
          onChange={(event) => onJob({ ...job, location: event.target.value || null })} /></label>
      </div>
      {!hasProfile && <p className="hint">Confirm a candidate profile to unlock analysis.</p>}
      {mode === "openai" && <p className="hint">Analysis sends the job description to OpenAI to identify requirements.</p>}
      <div className="actions">
        <button disabled={!ready} onClick={onCheck}>Check duplicates</button>
        {!isSaved && !canUpdate && <button disabled={!ready} onClick={onDiscover}>Record discovery</button>}
        <button disabled={!ready || isSaved} onClick={onSave}>{isSaved ? "Saved to tracker" : canUpdate ? "Update saved job" : "Save job"}</button>
        {onApplied && <button onClick={onApplied}>Mark as Applied</button>}
        <button className="primary" disabled={!ready || !hasProfile} onClick={onAnalyze}>Analyze fit</button>
      </div>
    </section>
    {result && <>
      <section className="card result">
        <div className="section-heading">
          <div><h2>Application priority</h2><p>Based on your confirmed profile</p></div>
          <div className={"priority grade-" + result.priority.toLowerCase()} aria-label={"Priority " + result.priority}>{result.priority}</div>
        </div>
        <div className="score">
          <strong>{result.score === null ? "Unscored" : result.score + "%"}</strong>
          <span>Skill coverage</span>
        </div>
        {result.score !== null && <progress aria-label="Skill coverage" value={result.score} max={100} />}
        <ul className="reasons">{result.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>
        <button className="primary" onClick={onExport}>Download tailored Word resume</button>
      </section>
      <section className="card">
        <div className="section-heading"><h2>Visa sponsorship</h2></div>
        <span className={"tag " + (result.sponsorship.status === "supported" ? "positive"
          : result.sponsorship.status === "not_supported" ? "negative" : "neutral")}>
          {visaLabels[result.sponsorship.status]}
        </span>
        {result.sponsorship.quotes.map((quote, index) => <blockquote key={index}>{quote}</blockquote>)}
        {!result.sponsorship.quotes.length && <p>No sponsorship statement found in the captured text.</p>}
      </section>
      <section className="card">
        <div className="section-heading"><h2>Requirements & evidence</h2></div>
        {!result.findings.length && <p>No supported skill or hard requirement was extracted from this description.</p>}
        {result.findings.map((finding, index) => <article className="finding" key={index}>
          <div className="finding-heading"><strong>{finding.label}{finding.hard && " · Required"}</strong>
            <span className={"tag " + (finding.status === "matched" ? "positive" : "neutral")}>{findingLabels[finding.status]}</span>
          </div>
          <blockquote>{finding.job_quote}</blockquote>
          {finding.evidence.length > 0 && <ul className="evidence">{finding.evidence.map(({ id, text }) => <li key={id}>{text}</li>)}</ul>}
        </article>)}
      </section>
    </>}
  </>;
}
