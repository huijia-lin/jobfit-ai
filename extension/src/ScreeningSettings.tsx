import { useState } from "react";
import { scoringDimensions, type ScreeningPolicy, type WeightedDimension } from "./types";

const thresholdLabels = { strong_apply: "Strong Apply", apply: "Apply", consider: "Consider", minimum: "Minimum score to consider applying" };

export function ScreeningSettings({ policy, onSave }: { policy: ScreeningPolicy; onSave: (policy: ScreeningPolicy) => void }) {
  const [draft, setDraft] = useState(policy);
  const total = Object.values(draft.weights).reduce((sum, weight) => sum + weight, 0);
  const valid = total === 100 && Object.values(draft.weights).every((weight) => Number.isInteger(weight) && weight >= 0 && weight <= 100)
    && draft.strong_apply > draft.apply && draft.apply > draft.consider
    && Object.keys(thresholdLabels).every((key) => draft[key as keyof typeof thresholdLabels] >= 1 && draft[key as keyof typeof thresholdLabels] <= 5);
  return <details className="card screen-settings">
    <summary>Screening weights and thresholds</summary>
    <p className="hint">Weights total {total}%. Eligibility gates apply independently. Set the minimum to 4 for a strict 4/5 cutoff.</p>
    <div className="split-fields">
      {(Object.entries(scoringDimensions) as [WeightedDimension, string][]).map(([key, label]) =>
        <label className="field" key={key}>{label} weight (%)<input type="number" min="0" max="100" value={draft.weights[key]}
          onChange={(event) => setDraft({ ...draft, weights: { ...draft.weights, [key]: Number(event.target.value) } })} /></label>)}
      {Object.entries(thresholdLabels).map(([key, label]) =>
        <label className="field" key={key}>{label}<input type="number" min="1" max="5" step="0.01"
          value={draft[key as keyof typeof thresholdLabels]} onChange={(event) => setDraft({ ...draft, [key]: Number(event.target.value) })} /></label>)}
    </div>
    <div className="actions"><button className="primary" disabled={!valid} onClick={() => onSave(draft)}>Save screening settings</button></div>
  </details>;
}
