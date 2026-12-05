import { useId } from "react";
import { sections, type Fact, type NeedsSponsorship } from "./types";

type Props = {
  facts: Fact[];
  needs: NeedsSponsorship;
  mode?: "demo" | "openai";
  saved: boolean;
  onFacts: (facts: Fact[]) => void;
  onNeeds: (needs: NeedsSponsorship) => void;
  onImport: (file: File) => void;
  onSave: () => void;
  onDelete: () => void;
};

export function ProfileEditor({ facts, needs, mode, saved, onFacts, onNeeds, onImport, onSave, onDelete }: Props) {
  const uploadId = useId();
  function update(index: number, change: Partial<Fact>) {
    onFacts(facts.map((fact, position) => position === index ? { ...fact, ...change } : fact));
  }
  return <>
    <section className="card">
      <div className="section-heading">
        <div><h1>Candidate profile</h1><p>Build the source of truth for your applications.</p></div>
        {saved && <span className="tag positive">Confirmed</span>}
      </div>
      <label className="upload" htmlFor={uploadId}>
        <span className="upload-icon" aria-hidden="true">↑</span>
        <span><strong>Import a resume</strong><small>PDF or Word .docx · up to 8 MB</small></span>
        <input id={uploadId} aria-label="Import a resume" type="file" accept=".pdf,.docx" onChange={(event) => {
          const file = event.currentTarget.files?.[0];
          event.currentTarget.value = "";
          if (file) onImport(file);
        }} />
      </label>
      {mode === "openai" && <p className="hint">Import sends extracted resume text to OpenAI for classification.</p>}
      <label className="field">Do you need visa sponsorship?
        <select value={needs} onChange={(event) => onNeeds(event.target.value as NeedsSponsorship)}>
          <option value="unsure">Unsure</option><option value="yes">Yes</option><option value="no">No</option>
        </select>
      </label>
    </section>
    <section className="card">
      <div className="section-heading">
        <div><h2>Profile entries</h2><p>Review each entry. Saved entries are eligible for analysis and export.</p></div>
        <span className="count">{facts.length}</span>
      </div>
      {!facts.length && <p className="empty">Import a resume or add an entry to get started.</p>}
      <div className="entry-list">
        {facts.map((fact, index) => <div className="entry" key={index}>
          <div className="entry-meta">
            <select aria-label={"Section for entry " + (index + 1)} value={fact.section}
              onChange={(event) => update(index, { section: event.target.value as Fact["section"] })}>
              {Object.entries(sections).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
            <button className="text-button" aria-label={"Remove entry " + (index + 1)}
              onClick={() => onFacts(facts.filter((_fact, position) => position !== index))}>Remove</button>
          </div>
          <textarea aria-label={"Entry " + (index + 1)} rows={2} maxLength={4_000} value={fact.text}
            onChange={(event) => update(index, { text: event.target.value })} />
        </div>)}
      </div>
      <div className="actions">
        <button disabled={facts.length >= 300} onClick={() => onFacts([...facts, { section: "experience", text: "" }])}>+ Add entry</button>
        <button className="primary" disabled={!facts.length || facts.some((fact) => !fact.text.trim())}
          onClick={onSave}>Confirm & save</button>
      </div>
      {saved && <button className="danger text-button" onClick={onDelete}>Delete profile</button>}
    </section>
  </>;
}
