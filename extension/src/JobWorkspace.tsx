import { useRef } from "react";
import { sections, type Analysis, type Fact, type Job, type Market, type Profile, type ScreeningChoice, type ScreeningView } from "./types";
import { MarketChoice } from "./Markets";
import { RequirementReview, resumeSelections, type ReviewDecision, type ReviewDecisions } from "./RequirementReview";
import { ScreeningCard } from "./ScreeningCard";

const visaLabels = {
  supported: "Explicitly supported",
  not_supported: "Explicitly not supported",
  unknown: "Unknown — verify with employer",
} as const;

type Props = {
  job: Job;
  result: Analysis | null;
  screening: ScreeningView | null;
  analysisRun: number;
  profile: Profile | null;
  mode?: "demo" | "openai";
  model: string | null;
  isSaved: boolean;
  canUpdate: boolean;
  captureNeedsReview: boolean;
  onConfirmCapture: () => void;
  onDiscardCapture: () => void;
  onStartProfile: (file?: File) => void;
  markets: Market[];
  onJob: (job: Job) => void;
  onCapture: () => void;
  onQuick: () => void;
  onAnalyze: () => void;
  onTailor: () => void;
  onCheck: () => void;
  onSave: () => void;
  onDiscover: () => void;
  onApplied?: () => void;
  onDecision: (decision: ScreeningChoice, reason: string) => void;
  reviews: ReviewDecisions;
  reviewStored: boolean;
  omitted: string[];
  onOmitEntry: (id: string) => void;
  onReview: (index: number, decision: ReviewDecision) => void;
  onSkipRemaining: () => void;
  onConfirmEvidence: (index: number, fact: Fact, onSaved: () => void) => void;
  onExport: () => void;
};

export function JobWorkspace({ job, result, screening, analysisRun, profile, mode, model, isSaved, canUpdate, captureNeedsReview,
  onConfirmCapture, onDiscardCapture, onStartProfile, markets, onJob, onCapture, onQuick, onAnalyze, onTailor, onCheck,
  onSave, onDiscover, onApplied, onDecision, reviews, reviewStored, omitted, onOmitEntry, onReview, onSkipRemaining, onConfirmEvidence, onExport }: Props) {
  const ready = Boolean(job.title.trim()) && job.description.trim().length >= 30;
  const remaining = result?.findings.filter((_finding, index) => reviews[index] === undefined).length ?? 0;
  const screened = Boolean(screening && profile);
  const postingDetails = useRef<HTMLDetailsElement>(null);
  const emphasized = new Set(resumeSelections(reviews));
  const hasResumeContent = Boolean(profile?.facts.some((fact) => fact.section !== "contact" && !omitted.includes(fact.id)));
  return <>
    {!profile && <section className="card">
      <div className="section-heading"><div><h2>Start with your resume</h2><p>Import and confirm your experience before checking fit.</p></div></div>
      <label className="upload"><span className="upload-icon" aria-hidden="true">↑</span> Import resume to start
        <input aria-label="Import resume to start" type="file" accept=".pdf,.docx" onChange={(event) => {
          const file = event.currentTarget.files?.[0];
          event.currentTarget.value = "";
          if (file) onStartProfile(file);
        }} />
      </label>
      <button className="text-button" onClick={() => onStartProfile()}>Enter profile manually</button>
    </section>}
    {screening && profile && <ScreeningCard key={screening.result.profile_revision + job.description} screening={screening}
      job={job} profile={profile} saved={isSaved} applied={!onApplied}
      marketName={markets.find((market) => market.id === screening.result.market_id)?.name}
      hasSavedReview={reviewStored}
      onChooseMarket={() => {
        if (postingDetails.current) {
          postingDetails.current.open = true;
          postingDetails.current.querySelector("select")?.focus();
        }
      }}
      stale={Boolean(screening.stale || screening.result.profile_revision !== profile.revision)}
      onQuick={onQuick} onAnalyze={onAnalyze} onTailor={onTailor} onSave={onSave} onApplied={onApplied ?? (() => {})} onDecision={onDecision} />}
    <section className="card">
      <div className="section-heading"><div><h1>Job workspace</h1>{!screened && <p>Capture a posting and check it against your profile.</p>}</div></div>
      <button className="capture" onClick={onCapture}><span aria-hidden="true">↳</span> Read active tab</button>
      {captureNeedsReview && <div className="capture-review" role="status">
        <strong>Check this capture before analyzing</strong>
        <p>JobFit found general page text. Confirm the title, company and description belong to a job posting.</p>
      </div>}
      <details className="posting-details" open={!screened} ref={postingDetails}>
      <summary>Posting details</summary>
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
      {mode === "demo" && <p className="hint">Demo Mode uses keyword rules. Enable OpenAI on the backend for evidence matching across different wording.</p>}
      {mode === "openai" && <p className="hint">Quick Fit runs locally. Deep analysis sends the posting and relevant confirmed experience to OpenAI{model ? " (" + model + ")" : ""}.</p>}
      <div className="actions">
        {captureNeedsReview ? <>
          <button onClick={onDiscardCapture}>Discard capture</button>
          <button className="primary" disabled={!ready} onClick={onConfirmCapture}>Confirm posting</button>
        </> : <>
        <button disabled={!ready} onClick={onCheck}>Check duplicates</button>
        {!isSaved && !canUpdate && <button disabled={!ready} onClick={onDiscover}>Record discovery</button>}
        {!screened && <button disabled={!ready || isSaved} onClick={onSave}>{isSaved ? "Saved to tracker" : canUpdate ? "Update saved job" : "Save job"}</button>}
        {!screened && isSaved && onApplied && <button onClick={onApplied}>Mark as Applied</button>}
        <button className="primary" disabled={!ready || !profile} onClick={onQuick}>Run Quick Fit</button>
        </>}
      </div>
      </details>
    </section>
    {result && profile && <>
      <details className="card posting-details">
        <summary>Deep analysis scores and sponsorship details</summary>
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
        <div className="screen-details">
        <div className="section-heading"><h2>Visa sponsorship</h2></div>
        <span className={"tag " + (result.sponsorship.status === "supported" ? "positive"
          : result.sponsorship.status === "not_supported" ? "negative" : "neutral")}>
          {visaLabels[result.sponsorship.status]}
        </span>
        {result.sponsorship.quotes.map((quote, index) => <blockquote key={index}>{quote}</blockquote>)}
        {!result.sponsorship.quotes.length && <p>No sponsorship statement found in the captured text.</p>}
        </div>
      </details>
      <section className="card" id="resume-review" tabIndex={-1}>
        <div className="section-heading"><h2>Requirements & evidence</h2></div>
        {!reviewStored && <p className="hint">Save this job to continue its resume review later from Tracker.</p>}
        {profile.revision !== result.profile_revision && <p className="hint">
          Your review uses the earlier analysis. Newly confirmed profile entries are available in the resume preview.
        </p>}
        {!result.findings.length && <p>No supported skill or hard requirement was extracted from this description.</p>}
        {result.findings.length > 0 && <p className="hint">Choose which confirmed experience to emphasize. Skipping a requirement keeps your resume entries.</p>}
        {result.findings.map((finding, index) => <RequirementReview key={analysisRun + ":" + index}
          finding={finding} profile={profile} decision={reviews[index]} omitted={omitted.some((id) => id === reviews[index])}
          onDecision={(decision) => onReview(index, decision)}
          onConfirm={(fact, onSaved) => onConfirmEvidence(index, fact, onSaved)} />)}
        {remaining > 0 && <div className="actions"><button onClick={onSkipRemaining}>Skip remaining ({remaining})</button></div>}
        {!remaining && <section className="resume-preview" aria-label="Word resume preview">
          <h2>Word resume preview</h2>
          <p className="hint">Only checked entries will appear in this Word file. Your saved profile stays intact.</p>
          <div className="resume-preview-entries">{profile.facts.map((fact) => <label className="resume-preview-entry" key={fact.id}>
            <input type="checkbox" aria-label={`Keep ${fact.text} in Word`} checked={!omitted.includes(fact.id)}
              onChange={() => onOmitEntry(fact.id)} />
            <span><small>{sections[fact.section]}{emphasized.has(fact.id) && !omitted.includes(fact.id) && " · Emphasized"}</small>{fact.text}</span>
          </label>)}</div>
          {!hasResumeContent && <p className="hint" role="alert">Keep at least one confirmed entry beyond contact details to download.</p>}
        </section>}
        <div className="actions"><button className="primary" disabled={remaining > 0 || !hasResumeContent} onClick={onExport}>Download tailored Word resume</button></div>
      </section>
    </>}
  </>;
}
