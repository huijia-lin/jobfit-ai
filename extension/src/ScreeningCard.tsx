import { useRef, useState } from "react";
import { H1BHistory } from "./H1B";
import { scoringDimensions, type Job, type Profile, type ScreenRequirement, type ScreeningChoice, type ScreeningView } from "./types";

export const recommendations = {
  strong_apply: "Strong Apply", apply: "Apply", consider: "Consider", skip: "Skip", verify_first: "Verify First",
};
const eligibility = { eligible: "No eligibility blocker found", ineligible: "Ineligible", requires_verification: "Requires Verification" };
const sponsorship = { supported: "Explicitly supported", not_supported: "Explicitly excluded", unknown: "Unknown" };
const statuses = { matched: "Matched", partial: "Partial match", missing: "Confirmed gap", unknown: "Unknown" };
export const screeningChoices = { skip: "Skipped", override_apply: "Override · Apply", override_skip: "Override · Skip" };

function EvidenceDetails({ item, profile }: { item: ScreenRequirement; profile: Profile }) {
  const facts = profile.facts.filter((fact) => item.evidence_ids.includes(fact.id));
  return <details className="screen-evidence">
    <summary><span>{item.label}</span><span className="tag">{statuses[item.status]}</span></summary>
    <p className="hint">{item.importance[0].toUpperCase() + item.importance.slice(1)} · {item.confidence} confidence
      {item.score !== null && " · " + item.score + "/5"}</p>
    <blockquote>{item.quote}</blockquote>
    <p>{item.explanation}</p>
    {facts.length > 0 && <ul>{facts.map((fact) => <li key={fact.id}>{fact.text}</li>)}</ul>}
    {item.evidence_ids.length > facts.length && <p className="hint">Some cited entries are from an earlier profile version.</p>}
  </details>;
}

type Props = {
  screening: ScreeningView;
  profile: Profile;
  job: Job;
  saved: boolean;
  applied: boolean;
  stale: boolean;
  marketName?: string;
  hasSavedReview: boolean;
  onChooseMarket: () => void;
  onQuick: () => void;
  onAnalyze: () => void;
  onTailor: () => void;
  onSave: () => void;
  onApplied: () => void;
  onDecision: (decision: ScreeningChoice, reason: string) => void;
};

export function ScreeningCard({ screening, profile, job, saved, applied, stale, marketName, hasSavedReview, onChooseMarket,
  onQuick, onAnalyze, onTailor, onSave, onApplied, onDecision }: Props) {
  const { result, decision } = screening;
  const [override, setOverride] = useState(false);
  const [choice, setChoice] = useState<"override_apply" | "override_skip">("override_apply");
  const [reason, setReason] = useState("");
  const detail = useRef<HTMLDetailsElement>(null);
  const strengths = result.requirements.filter((item) => item.status === "matched" && item.evidence_ids.length > 0);
  const gaps = result.requirements.filter((item) => item.status !== "matched" && item.dimension !== "sponsorship");
  const important = [...gaps].sort((left, right) => Number(right.importance === "mandatory") - Number(left.importance === "mandatory"));
  const tone = result.recommendation === "skip" ? "negative"
    : result.recommendation === "apply" || result.recommendation === "strong_apply" ? "positive" : "review";
  const resumeLabel = hasSavedReview ? "Resume review" : "Generate Tailored Resume";
  const primary = stale ? { label: "Refresh Quick Fit", action: onQuick }
    : result.recommendation === "skip" ? { label: "Skip", action: () => onDecision("skip", "") }
    : result.recommendation === "verify_first" ? { label: "Review what to verify", action: () => {
      if (detail.current) {
        detail.current.open = true;
        detail.current.querySelector("summary")?.focus();
      }
    } }
    : result.recommendation === "consider" ? { label: saved ? "Analyze in Depth" : "Save Job", action: saved ? onAnalyze : onSave }
    : { label: resumeLabel, action: onTailor };
  return <section className="card screening" aria-labelledby="quick-fit-heading">
    <div className="section-heading">
      <div><div className="screen-kicker" id="quick-fit-heading">{result.model === "local" ? "Quick Fit" : "Fit decision"}</div>
        <h2>{job.title}</h2><p>{job.company || "Company unknown"}{job.location && " · " + job.location}</p></div>
      <span className={"tag " + tone}>{recommendations[result.recommendation]}</span>
    </div>
    <p className="screen-market">{marketName ? <>{job.market_confirmed ? "Selected market" : "Detected market"} · {marketName}</>
      : <>Market unknown · <button className="text-button" onClick={onChooseMarket}>Choose market</button></>}</p>
    <div className="screen-eligibility">
      <span className={"tag " + (result.eligibility === "ineligible" ? "negative" : result.eligibility === "eligible" ? "positive" : "review")}>
        {eligibility[result.eligibility]}
      </span>
      <span>Sponsorship · {sponsorship[result.sponsorship]}</span>
    </div>
    {result.checks.filter((check) => check.state !== "eligible").slice(0, 2).map((check) => {
      const requirement = result.requirements.find(({ id }) => id === check.requirement_id);
      return <div className={check.state === "ineligible" ? "screen-blocker" : "screen-summary"} key={check.kind + (check.requirement_id ?? "")}>
        <strong>{requirement?.label ?? "Sponsorship"}</strong> {check.explanation}
        {requirement && <blockquote>{requirement.quote}</blockquote>}
      </div>;
    })}
    {strengths.length > 0 && <p className="screen-summary"><strong>Top matches</strong> {strengths.slice(0, 3).map(({ label }) => label).join(", ")}</p>}
    {important.length > 0 && <p className="screen-summary"><strong>Gaps and unknowns</strong> {important.slice(0, 3).map(({ label }) => label).join(", ")}</p>}
    {result.questions.length > 0 && <div className="screen-questions">
      <h3>Verify before applying</h3><ol>{result.questions.map((question) => <li key={question}>{question}</li>)}</ol>
    </div>}
    <div className="actions screen-actions">
      <button className="primary" onClick={primary.action}>{primary.label}</button>
      {!saved && primary.label !== "Save Job" && <button onClick={onSave}>Save Job</button>}
      {saved && <span className="tag positive">Saved to Tracker</span>}
    </div>
    <details className="screen-details" ref={detail}>
      <summary>Scores, evidence and employer history</summary>
      <div className="screen-metrics">
        <div className="metric"><span>Fit score</span><strong>{result.score === null ? "Unknown" : result.score.toFixed(2) + "/5"}</strong>
          {result.score === null && result.possible_score && <span>Possible {result.possible_score.map((value) => value.toFixed(2)).join("–")} / 5</span>}</div>
        <div className="metric"><span>Evidence coverage</span><strong>{result.evidence_coverage}%</strong></div>
      </div>
      <H1BHistory job={job} />
      <dl className="screen-dimensions">{result.dimensions.map((dimension) => <div key={dimension.dimension}>
        <dt>{dimension.dimension === "sponsorship" ? "Sponsorship eligibility" : scoringDimensions[dimension.dimension]}</dt>
        <dd>{dimension.score === null ? dimension.applicable ? "Unknown" : result.requirements.some((item) =>
          item.dimension === dimension.dimension && result.checks.some((check) => check.requirement_id === item.id))
          ? "Eligibility gate" : "No weighted requirement stated" : dimension.score.toFixed(2) + "/5"}
          {dimension.applicable && dimension.evidence_coverage < 100 && " · " + dimension.evidence_coverage + "% coverage"}</dd>
      </div>)}</dl>
      {result.requirements.map((item) => <EvidenceDetails key={item.id} item={item} profile={profile} />)}
      <p className="hint">Fit summarizes evidence against this posting. Interview probability requires separate outcome validation.</p>
    </details>
    {decision && <p className="hint">Your decision · {screeningChoices[decision.decision]}{decision.reason && " · " + decision.reason}</p>}
    {stale && <p className="hint">Screening inputs changed. Run Quick Fit again before recording a decision.</p>}
    <details className="screen-details">
      <summary>More actions</summary>
      <div className="actions screen-actions">
        {primary.label !== "Analyze in Depth" && <button onClick={onAnalyze}>Analyze in Depth</button>}
        {primary.label !== resumeLabel && <button onClick={onTailor}>{resumeLabel}</button>}
        {!applied && <button onClick={onApplied}>Mark as Applied</button>}
        {primary.label !== "Skip" && <button disabled={stale} onClick={() => onDecision("skip", "")}>Skip</button>}
        <button disabled={stale} aria-expanded={override} onClick={() => setOverride(!override)}>Override Recommendation</button>
      </div>
    {override && <div className="screen-override">
      <label className="field">Your decision<select value={choice} onChange={(event) => setChoice(event.target.value as typeof choice)}>
        <option value="override_apply">Apply anyway</option><option value="override_skip">Skip this opportunity</option>
      </select></label>
      <label className="field">Reason <small>optional</small><input maxLength={240} value={reason} onChange={(event) => setReason(event.target.value)} /></label>
      <button className="primary" disabled={stale} onClick={() => { onDecision(choice, reason); setOverride(false); }}>Record decision</button>
    </div>}
    </details>
  </section>;
}
