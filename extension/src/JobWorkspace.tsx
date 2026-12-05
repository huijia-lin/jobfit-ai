import type { Analysis, Fact, Job, Market, Profile } from "./types";
import { MarketChoice } from "./Markets";
import { RequirementReview, type ReviewDecision, type ReviewDecisions } from "./RequirementReview";

const visaLabels = {
  supported: "Explicitly supported",
  not_supported: "Explicitly not supported",
  unknown: "Unknown — verify with employer",
} as const;

type Props = {
  job: Job;
  result: Analysis | null;
  analysisRun: number;
  profile: Profile | null;
  mode?: "demo" | "openai";
  model: string | null;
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
  reviews: ReviewDecisions;
  onReview: (index: number, decision: ReviewDecision) => void;
  onSkipRemaining: () => void;
  onConfirmEvidence: (index: number, fact: Fact, onSaved: () => void) => void;
  onExport: () => void;
};

export function JobWorkspace({ job, result, analysisRun, profile, mode, model, isSaved, canUpdate, markets, onJob, onCapture,
  onAnalyze, onCheck, onSave, onDiscover, onApplied, reviews, onReview, onSkipRemaining, onConfirmEvidence, onExport }: Props) {
  const ready = Boolean(job.title.trim()) && job.description.trim().length >= 30;
  const remaining = result?.findings.filter((_finding, index) => !reviews[index]).length ?? 0;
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
      {!profile && <p className="hint">Confirm a candidate profile to unlock analysis.</p>}
      {mode === "demo" && <p className="hint">Demo Mode uses keyword rules. Enable OpenAI on the backend for evidence matching across different wording.</p>}
      {mode === "openai" && <p className="hint">Analysis sends the job description and relevant confirmed profile entries to OpenAI{model ? " (" + model + ")" : ""}. Contact entries are excluded.</p>}
      <div className="actions">
        <button disabled={!ready} onClick={onCheck}>Check duplicates</button>
        {!isSaved && !canUpdate && <button disabled={!ready} onClick={onDiscover}>Record discovery</button>}
        <button disabled={!ready || isSaved} onClick={onSave}>{isSaved ? "Saved to tracker" : canUpdate ? "Update saved job" : "Save job"}</button>
        {onApplied && <button onClick={onApplied}>Mark as Applied</button>}
        <button className="primary" disabled={!ready || !profile} onClick={onAnalyze}>Analyze fit</button>
      </div>
    </section>
    {result && profile && <>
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
        {profile.revision !== result.profile_revision && <p className="hint">
          Evidence added during review is included in export. Analyze again to refresh the score and start a new review.
        </p>}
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
        {result.findings.length > 0 && <p className="hint">Choose supporting experience or skip each requirement. Skipped evidence is left out of this export unless selected for another requirement.</p>}
        {result.findings.map((finding, index) => <RequirementReview key={analysisRun + ":" + index}
          finding={finding} profile={profile} decision={reviews[index]}
          onDecision={(decision) => onReview(index, decision)}
          onConfirm={(fact, onSaved) => onConfirmEvidence(index, fact, onSaved)} />)}
        <div className="actions">
          {remaining > 0 && <button onClick={onSkipRemaining}>Skip remaining ({remaining})</button>}
          <button className="primary" disabled={remaining > 0} onClick={onExport}>Download tailored Word resume</button>
        </div>
      </section>
    </>}
  </>;
}
