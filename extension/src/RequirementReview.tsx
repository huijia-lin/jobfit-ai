import { useState } from "react";
import { sections, type Evidence, type Fact, type Finding, type Profile } from "./types";

export type ReviewDecision = { included: string } | { omitted: string[] };
export type ReviewDecisions = Record<number, ReviewDecision | undefined>;

export function skipFinding(finding: Finding, prior?: ReviewDecision): ReviewDecision {
  return {
    omitted: [...new Set([
      ...finding.evidence.map(({ id }) => id),
      ...(prior ? "included" in prior ? [prior.included] : prior.omitted : []),
    ])],
  };
}

export function resumeSelections(reviews: ReviewDecisions) {
  const included = new Set<string>();
  const omitted = new Set<string>();
  for (const decision of Object.values(reviews)) {
    if (!decision) continue;
    if ("included" in decision) included.add(decision.included);
    else for (const id of decision.omitted) omitted.add(id);
  }
  return { selected: [...included], omitted: [...omitted].filter((id) => !included.has(id)) };
}

const findingLabels = { matched: "Evidence found", gap: "Evidence gap", review: "Needs review" };
const evidenceSections = ["experience", "project", "education", "skill", "summary", "other"] as const;

type Props = {
  finding: Finding;
  profile: Profile;
  decision?: ReviewDecision;
  onDecision: (decision: ReviewDecision) => void;
  onConfirm: (fact: Fact, onSaved: () => void) => void;
};

export function RequirementReview({ finding, profile, decision, onDecision, onConfirm }: Props) {
  const [picker, setPicker] = useState(false);
  const [entry, setEntry] = useState<Fact>({ section: "experience", text: "" });
  const activeEvidence = decision && "included" in decision
    ? profile.facts.find(({ id }) => id === decision.included)
    : undefined;
  const [selectedId, setSelectedId] = useState("");
  const suggested = new Set(finding.evidence.map(({ id }) => id));
  const options = profile.facts.filter(({ section }) => section !== "contact")
    .sort((first, second) => Number(suggested.has(second.id)) - Number(suggested.has(first.id)));

  function select(fact: Evidence) {
    onDecision({ included: fact.id });
    setPicker(false);
  }

  return <article className="finding">
    <div className="finding-heading">
      <strong>{finding.label}{finding.hard && " · Required"}</strong>
      <span className={"tag " + (finding.status === "matched" ? "positive" : "neutral")}>{findingLabels[finding.status]}</span>
    </div>
    <blockquote>{finding.job_quote}</blockquote>
    {finding.evidence.length > 0 && <ul className="evidence">
      {finding.evidence.map(({ id, text }) => <li key={id}>{text}</li>)}
    </ul>}
    {activeEvidence && <p className="review-status"><strong>Included:</strong> {activeEvidence.text}</p>}
    {decision && "omitted" in decision && <p className="review-status">Skipped for this resume.</p>}
    <div className="actions review-actions">
      <button aria-expanded={picker} onClick={() => {
        setSelectedId(activeEvidence?.id ?? "");
        setPicker(!picker);
      }}>{activeEvidence ? "Change evidence" : "I meet this · Add evidence"}</button>
      <button aria-pressed={Boolean(decision && "omitted" in decision)} onClick={() => {
        onDecision(skipFinding(finding, decision));
        setPicker(false);
      }}>Skip</button>
    </div>
    {picker && <div className="evidence-picker">
      {options.length > 0 && <>
        <label className="field">Confirmed profile entry
          <select value={selectedId} onChange={(event) => setSelectedId(event.target.value)}>
            <option value="">Choose a supporting entry</option>
            {options.map((fact) => <option key={fact.id} value={fact.id}>
              {sections[fact.section]} · {fact.text.length > 100 ? fact.text.slice(0, 100) + "…" : fact.text}
            </option>)}
          </select>
        </label>
        {selectedId && <p className="hint">{options.find(({ id }) => id === selectedId)?.text}</p>}
        <div className="actions">
          <button disabled={!selectedId} onClick={() => {
            const fact = options.find(({ id }) => id === selectedId);
            if (fact) select(fact);
          }}>Include selected entry</button>
        </div>
      </>}
      <label className="field">New evidence section
        <select value={entry.section} onChange={(event) => setEntry({ ...entry, section: event.target.value as Fact["section"] })}>
          {evidenceSections.map((section) => <option value={section} key={section}>{sections[section]}</option>)}
        </select>
      </label>
      <label className="field">Describe your actual experience
        <textarea rows={3} maxLength={4_000} value={entry.text}
          onChange={(event) => setEntry({ ...entry, text: event.target.value })} />
      </label>
      <p className="hint">Confirming saves this wording to your profile and includes it in this resume.</p>
      <div className="actions"><button disabled={!entry.text.trim()} onClick={() => onConfirm(entry, () => {
        setPicker(false);
        setEntry({ section: "experience", text: "" });
      })}>
        Confirm & add to resume
      </button></div>
    </div>}
  </article>;
}
