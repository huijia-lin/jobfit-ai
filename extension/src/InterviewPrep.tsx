import { useState, type FormEvent } from "react";
import { api } from "./api";
import { InterviewMock } from "./InterviewMock";
import type { InterviewFormat, InterviewQuestion, InterviewRoundInput, InterviewRoundView } from "./types";

const formats: Record<InterviewFormat, string> = {
  unknown: "Unknown", phone: "Phone", video: "Video", onsite: "On-site", take_home: "Take-home",
};
const statuses: Record<InterviewRoundInput["status"], string> = {
  scheduled: "Planned", completed: "Completed", cancelled: "Cancelled",
};
const categories: Record<InterviewQuestion["category"], string> = {
  technical: "Technical", behavioral: "Behavioral · STAR", case: "Business case", format: "Format rehearsal",
};

function draftFrom(round?: InterviewRoundInput): InterviewRoundInput {
  return {
    stage: round?.stage ?? "", status: round?.status ?? "scheduled",
    starts_at_local: round?.starts_at_local ?? null, time_zone: round?.time_zone ?? null,
    format: round?.format ?? "unknown", duration_minutes: round?.duration_minutes ?? null,
    recruiter: round?.recruiter ?? "", interviewer: round?.interviewer ?? "",
    meeting_url: round?.meeting_url ?? null, instructions: round?.instructions ?? "", notes: round?.notes ?? "",
  };
}

function RoundForm({ initial, busy, onSave, onCancel }: {
  initial?: InterviewRoundInput; busy: boolean;
  onSave: (body: InterviewRoundInput) => void; onCancel: () => void;
}) {
  const [draft, setDraft] = useState(() => draftFrom(initial));
  const timeZone = Intl.DateTimeFormat().resolvedOptions().timeZone;

  function change<Key extends keyof InterviewRoundInput>(field: Key, value: InterviewRoundInput[Key]) {
    setDraft((current) => ({ ...current, [field]: value }));
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    onSave({ ...draft, time_zone: draft.time_zone?.trim() || null });
  }

  return <form onSubmit={submit}>
    <fieldset className="prep-fields" disabled={busy}>
      <legend>{initial ? "Edit interview round" : "New interview round"}</legend>
      <label className="field">Round name
        <input required maxLength={120} placeholder="e.g. Technical interview" value={draft.stage}
          onChange={(event) => change("stage", event.target.value)} />
      </label>
      <div className="prep-pair">
        <label className="field">Interview format<select value={draft.format}
          onChange={(event) => change("format", event.target.value as InterviewFormat)}>
          {Object.entries(formats).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></label>
        <label className="field">Round status<select value={draft.status}
          onChange={(event) => change("status", event.target.value as InterviewRoundInput["status"])}>
          {Object.entries(statuses).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></label>
      </div>
      <label className="field">Interview date and time
        <input type="datetime-local" value={draft.starts_at_local?.slice(0, 16) ?? ""}
          onChange={(event) => change("starts_at_local", event.target.value || null)} />
      </label>
      <label className="field">Interview time zone
        <input required={Boolean(draft.starts_at_local)} maxLength={240} placeholder={timeZone} value={draft.time_zone ?? ""}
          onChange={(event) => change("time_zone", event.target.value || null)} />
        <small>Use the time zone on the invitation, e.g. America/New_York or Asia/Hong_Kong.</small>
      </label>
      <details className="prep-extra">
        <summary>Duration, contacts and meeting link</summary>
        <label className="field">Duration (minutes)
          <input type="number" min={1} max={1440} value={draft.duration_minutes ?? ""}
            onChange={(event) => change("duration_minutes", event.target.value ? Number(event.target.value) : null)} />
        </label>
        <label className="field">Recruiter
          <input maxLength={240} value={draft.recruiter} onChange={(event) => change("recruiter", event.target.value)} />
        </label>
        <label className="field">Interviewer
          <input maxLength={240} value={draft.interviewer} onChange={(event) => change("interviewer", event.target.value)} />
        </label>
        <label className="field">Meeting link
          <input type="url" value={draft.meeting_url ?? ""} onChange={(event) => change("meeting_url", event.target.value || null)} />
        </label>
      </details>
      <label className="field">Preparation instructions
        <textarea rows={2} maxLength={8000} value={draft.instructions} onChange={(event) => change("instructions", event.target.value)} />
      </label>
      <label className="field">Personal notes
        <textarea rows={3} maxLength={8000} value={draft.notes} onChange={(event) => change("notes", event.target.value)} />
      </label>
      <div className="actions">
        <button type="button" onClick={onCancel}>Cancel</button>
        <button className="primary" type="submit">Save round</button>
      </div>
    </fieldset>
  </form>;
}

function QuestionList({ view, busy, onProgress }: {
  view: InterviewRoundView; busy: boolean; onProgress: (id: string, completed: boolean) => void;
}) {
  const [search, setSearch] = useState("");
  const pack = view.preparation;
  if (!pack || view.preparation_needs_update) return null;
  const evidence = new Map(view.evidence.map((fact) => [fact.id, fact.text]));
  const query = search.toLowerCase().trim();
  const questions = pack.questions.filter((item) =>
    [categories[item.category], item.prompt, item.source_quote].some((part) => part?.toLowerCase().includes(query)),
  );

  return <>
    <h3>Study plan</h3>
    <ol className="prep-plan">{pack.study_plan.map((block) =>
      <li key={block.task}><strong>{block.minutes} min</strong> · {block.task}</li>)}
    </ol>
    <h3>Practice questions</h3>
    <p className="hint">Generated practice · {pack.completed.length} of {pack.questions.length} complete</p>
    <label className="field">Search practice questions
      <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} />
    </label>
    {questions.length === 0 && <p className="empty">No questions match your search.</p>}
    {questions.map((question) => <article className="prep-question" key={question.id}>
      <span className="hint">{categories[question.category]}</span>
      <p>{question.prompt}</p>
      {question.source_quote && <blockquote>{question.source_quote}</blockquote>}
      {question.evidence_ids.some((id) => evidence.has(id)) && <details>
        <summary>Confirmed profile evidence</summary>
        {question.evidence_ids.map((id) => evidence.has(id) && <blockquote key={id}>{evidence.get(id)}</blockquote>)}
      </details>}
      <label className="prep-check">
        <input type="checkbox" disabled={busy} checked={pack.completed.includes(question.id)}
          onChange={(event) => onProgress(question.id, event.target.checked)} /> Practiced
      </label>
    </article>)}
  </>;
}

export function InterviewPrep({ applicationId }: { applicationId: string }) {
  const [visible, setVisible] = useState(false);
  const [rounds, setRounds] = useState<InterviewRoundView[]>();
  const [selectedId, setSelectedId] = useState("");
  const [editing, setEditing] = useState<"new" | "edit" | null>(null);
  const [minutes, setMinutes] = useState(60);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const selected = rounds?.find((item) => item.round.id === selectedId) ?? rounds?.[0];

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The interview request failed.");
    } finally {
      setBusy(false);
    }
  }

  function update(view: InterviewRoundView) {
    setRounds((items) => [...(items ?? []).filter((item) => item.round.id !== view.round.id), view]
      .sort((a, b) => (a.starts_at ?? "Z").localeCompare(b.starts_at ?? "Z") || a.round.created_at.localeCompare(b.round.created_at)));
    setSelectedId(view.round.id);
  }

  const refresh = () => void run(async () => setRounds(await api.interviews(applicationId)));

  return <details className="activity interview-prep" onToggle={(event) => {
    setVisible(event.currentTarget.open);
    if (event.currentTarget.open && rounds === undefined && !busy && !error) refresh();
  }}>
    <summary>Interview preparation</summary>
    {busy && <p role="status">Updating interview preparation…</p>}
    {error && <p role="alert" className="error">{error}</p>}
    {rounds === undefined && error && <button onClick={refresh} disabled={busy}>Retry</button>}
    {rounds && <>
      <p className="hint">Plan interview rounds and practice with the saved job and your confirmed profile.</p>
      {rounds.length === 0 && !editing && <p>No interview rounds saved.</p>}
      {rounds.length > 0 && <label className="field">Interview round
        <select value={selected?.round.id} disabled={busy || Boolean(editing)} onChange={(event) => setSelectedId(event.target.value)}>
          {rounds.map(({ round }) => <option key={round.id} value={round.id}>{round.stage} · {statuses[round.status]}</option>)}
        </select>
      </label>}
      {editing ? <RoundForm key={editing === "edit" ? selected?.round.id : "new"} busy={busy}
        initial={editing === "edit" ? selected?.round : undefined}
        onCancel={() => { setEditing(null); setError(""); }}
        onSave={(body) => void run(async () => {
          const view = editing === "edit" && selected
            ? await api.updateInterview(applicationId, selected.round.id, body)
            : await api.addInterview(applicationId, body);
          update(view);
          setEditing(null);
        })} /> : <>
        <div className="actions">
          <button disabled={busy} onClick={() => setEditing("new")}>Add round</button>
          {selected && <button disabled={busy} onClick={() => setEditing("edit")}>Edit round</button>}
        </div>
        {selected && <>
          <p>{selected.round.starts_at_local
            ? <time dateTime={selected.starts_at ?? undefined}>{selected.round.starts_at_local.slice(0, 16).replace("T", " ")} · {selected.round.time_zone}</time>
            : "Interview time unknown"}
            {" · "}{formats[selected.round.format]}
            {selected.round.duration_minutes && " · " + selected.round.duration_minutes + " min"}
          </p>
          {selected.round.meeting_url && <p><a href={selected.round.meeting_url} target="_blank" rel="noreferrer">Open meeting link</a></p>}
          {selected.round.instructions && <details><summary>Preparation instructions</summary><blockquote>{selected.round.instructions}</blockquote></details>}
          {selected.round.notes && <details><summary>Personal notes</summary><blockquote>{selected.round.notes}</blockquote></details>}
          {visible && <InterviewMock key={selected.round.id + selected.round.updated_at}
            applicationId={applicationId} roundId={selected.round.id} />}
          <form className="prep-generation" onSubmit={(event) => {
            event.preventDefault();
            void run(async () => update(await api.generateInterviewPrep(applicationId, selected.round.id, minutes)));
          }}>
            <label className="field">Preparation time (minutes)
              <input type="number" required min={15} max={480} value={minutes || ""}
                onChange={(event) => setMinutes(Number(event.target.value))} />
            </label>
            <div className="actions">
              <button type="submit" className="primary" disabled={busy}>{selected.preparation ? "Regenerate practice pack" : "Generate practice pack"}</button>
              {selected.preparation && !selected.preparation_needs_update && <button type="button" disabled={busy}
                onClick={() => void run(() => api.downloadInterviewReport(applicationId, selected.round.id))}>Export HTML</button>}
            </div>
          </form>
          {selected.preparation_needs_update && <p className="hint">The posting, profile, resume reference or format changed. Regenerate the pack to continue.</p>}
          {selected.preparation?.resume_id && !selected.preparation_needs_update &&
            <p className="hint">Saved resume reference · {selected.preparation.resume_id.slice(0, 8)}</p>}
          <QuestionList key={selected.round.id} view={selected} busy={busy}
            onProgress={(question, completed) => void run(async () =>
              update(await api.interviewProgress(applicationId, selected.round.id, question, completed)))} />
          <div className="actions"><button type="button" disabled={busy} onClick={() => {
            if (window.confirm("Delete this interview round, notes, and practice pack?")) {
              void run(async () => {
                await api.deleteInterview(applicationId, selected.round.id);
                setRounds((items) => items?.filter((item) => item.round.id !== selected.round.id));
                setSelectedId("");
              });
            }
          }}>Delete round</button></div>
        </>}
      </>}
    </>}
  </details>;
}
