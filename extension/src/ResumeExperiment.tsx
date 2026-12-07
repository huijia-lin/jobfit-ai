import { useState } from "react";
import { api } from "./api";
import type { ExperimentAssignment, ExperimentReport, SavedJob, SubmittedVariant } from "./types";

const variants = {
  generic: "Generic resume",
  tailored: "Tailored resume",
  other: "Other resume",
  unknown: "Unknown variant",
} satisfies Record<SubmittedVariant, string>;

function errorText(error: unknown) {
  return error instanceof Error ? error.message : "The resume experiment request failed.";
}

export function ResumeExperiment({ record }: { record: SavedJob }) {
  const [assignment, setAssignment] = useState<ExperimentAssignment | null>();
  const [consent, setConsent] = useState(false);
  const [variant, setVariant] = useState<SubmittedVariant | "">("");
  const [version, setVersion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const canEnroll = !record.applied_at && ["discovered", "saved", "resume_generated"].includes(record.stage)
    && record.application_packet?.state !== "awaiting_confirmation";
  const versions = assignment?.versions.filter((item) => item.variant === variant) ?? [];

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  function show(result: ExperimentAssignment | null) {
    setAssignment(result);
    setVariant(result?.submission?.variant ?? "");
    setVersion(result?.submission?.resume_id ?? "");
  }

  const refresh = () => void run(async () => show(await api.experimentAssignment(record.id)));
  return <details className="activity" onToggle={(event) => {
    if (event.currentTarget.open && assignment === undefined && !busy) refresh();
  }}>
    <summary>Resume A/B experiment</summary>
    {busy && <p role="status">Updating experiment…</p>}
    {error && <p role="alert" className="error">{error}</p>}
    {assignment === undefined && error && <button onClick={refresh} disabled={busy}>Retry</button>}
    {assignment === null && (canEnroll ? <>
      <p>Randomly assign this posting a generic or tailored resume. Submit only once and confirm which file you used.</p>
      <label><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} />
        I meet the eligibility requirements and intend to apply to this posting.
      </label>
      <div className="actions"><button disabled={!consent || busy} onClick={() => void run(async () => {
        show(await api.enrollExperiment(record.id));
      })}>Randomly assign resume strategy</button></div>
    </> : <p>This application was not enrolled before submission.</p>)}
    {assignment && <>
      <p><strong>Assigned strategy</strong> · {variants[assignment.arm]}</p>
      {!record.applied_at && <div className="actions">
        {assignment.generic_resume_id && <button disabled={busy}
          onClick={() => void run(() => api.downloadGenericResume(record.id))}>Download generic Word resume</button>}
        {assignment.arm === "tailored" && <span className="hint">Use Workspace to review evidence and export your tailored resume.</span>}
      </div>}
      {record.applied_at && <>
        <p>Confirm what you actually submitted. Choose a saved file version if you can verify it.</p>
        <label className="field">Submitted resume variant<select value={variant} disabled={busy} onChange={(event) => {
          setVariant(event.target.value as SubmittedVariant | "");
          setVersion("");
        }}>
          <option value="">Choose a variant</option>
          {Object.entries(variants).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></label>
        {versions.length > 0 && <label className="field">Submitted resume version<select value={version}
          disabled={busy} onChange={(event) => setVersion(event.target.value)}>
          <option value="">Unknown or external file</option>
          {versions.map((item) => <option key={item.id} value={item.id}>
            {item.generated_at ? new Date(item.generated_at).toLocaleString() + " · " : ""}{item.id.slice(0, 8)}
          </option>)}
        </select></label>}
        <div className="actions">
          <button disabled={!variant || busy} onClick={() => {
            if (variant) void run(async () => show(await api.recordExperimentSubmission(record.id, {
              variant, resume_id: version || null,
            })));
          }}>Save submitted resume</button>
          {assignment.submission && <span role="status">Recorded · {variants[assignment.submission.variant]}
            {assignment.submission.resume_id && " · " + assignment.submission.resume_id.slice(0, 8)}
          </span>}
        </div>
      </>}
    </>}
  </details>;
}

function percent(value: number) {
  return (value * 100).toFixed(1) + "%";
}

function points(value: number) {
  return (value * 100).toFixed(1) + " pp";
}

export function ResumeExperimentResults({ marketId }: { marketId: string }) {
  const [report, setReport] = useState<ExperimentReport>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function refresh() {
    setBusy(true);
    setError("");
    try {
      setReport(await api.experimentReport(marketId));
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  return <details className="activity" onToggle={(event) => {
    if (event.currentTarget.open && !report && !busy) void refresh();
  }}>
    <summary>Resume A/B results</summary>
    {busy && <p role="status">Loading experiment results…</p>}
    {error && <p role="alert" className="error">{error}</p>}
    <div className="actions"><button disabled={busy} onClick={() => void refresh()}>Refresh experiment results</button></div>
    {report && <>
      <p>Interview invitations within {report.observation_days} days of assignment. Rates include all assignments with a completed observation window.</p>
      {report.arms.map((arm) => <div className="experiment-arm" key={arm.arm}>
        <strong>{variants[arm.arm]} · {arm.interview_rate === null ? "Waiting for data" : percent(arm.interview_rate)}</strong>
        {arm.interview_rate !== null && <meter aria-label={variants[arm.arm] + " interview rate"}
          min={0} max={1} value={arm.interview_rate} />}
        <p>{arm.interviews} interviews / {arm.matured} completed windows · {arm.pending} still observing</p>
        <p>{arm.submitted} applied · {arm.followed_assignment} used assigned variant · {arm.unknown_submitted_variant} variant unknown</p>
      </div>)}
      {report.lift !== null && report.confidence_interval && <p><strong>Tailored minus generic · {points(report.lift)}</strong>
        {" · 95% interval " + points(report.confidence_interval[0]) + " to " + points(report.confidence_interval[1])}</p>}
    </>}
  </details>;
}
