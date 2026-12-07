import { useState } from "react";
import type { AlertRule, AlertState, DataHealthReport, HealthAlert } from "./types";

const rules: Record<AlertRule, { title: string; evidence: (alert: HealthAlert) => string; action: string }> = {
  receipt_conflict: {
    title: "Submission receipt conflict",
    evidence: (alert) => `${alert.count} verification attempt${alert.count === 1 ? "" : "s"}. The same issuer reference is linked to another posting.`,
    action: "Compare both Tracker records and find the correct employer confirmation before recording the submission.",
  },
  automation_duplicates: {
    title: "Repeated n8n intake",
    evidence: (alert) => `${alert.count} exact duplicate intake requests for one posting in one 15-minute window.`,
    action: "Check retry and trigger settings in n8n. JobFit reused the existing record.",
  },
  h1b_coverage: {
    title: "Incomplete USCIS fiscal-year coverage",
    evidence: (alert) => `Complete exports missing for ${alert.missing_years.map((year) => "FY " + year).join(", ")}.`,
    action: "Import complete exports before relying on the absence of an employer match.",
  },
  openai_budget: {
    title: "Daily OpenAI call limit",
    evidence: (alert) => `${alert.count} attempted OpenAI calls in one UTC day.`,
    action: "Use Quick Fit while waiting for the reset. Set JOBFIT_OPENAI_DAILY_CALL_LIMIT in the backend environment to change the cap.",
  },
  automation_auth_failures: {
    title: "Repeated n8n authentication failures",
    evidence: (alert) => `${alert.count} requests with missing or invalid credentials in one 15-minute window.`,
    action: "Verify the workflow’s local credentials and review unexpected runs. Correctly authenticated requests keep working.",
  },
  openai_failures: {
    title: "Repeated OpenAI errors",
    evidence: (alert) => `${alert.count} provider failures in one 15-minute window.`,
    action: "Check the backend API key, billing, model access and connectivity before retrying analysis.",
  },
};
const severities = {
  info: { text: "Info", tone: "neutral" },
  warning: { text: "Warning", tone: "review" },
  critical: { text: "Action required", tone: "negative" },
};
const states: Record<AlertState, string> = {
  open: "Needs review", confirmed: "Confirmed", dismissed: "Dismissed", false_positive: "False positive",
};
const time = (date: string) => new Date(date).toLocaleString();

export function needsAlertReview(alert: HealthAlert) {
  return alert.state === "open" && alert.resolved_at === null;
}

type Props = {
  report: DataHealthReport | undefined;
  onRefresh: () => void;
  onFeedback: (id: string, state: AlertState) => void;
  onOpenJob: (id: string) => void;
  onDatasets: () => void;
};

export function DataHealth({ report, onRefresh, onFeedback, onOpenJob, onDatasets }: Props) {
  const [showHistory, setShowHistory] = useState(false);
  const open = report?.alerts.filter(needsAlertReview).length ?? 0;
  const alerts = report?.alerts.filter((alert) => showHistory !== needsAlertReview(alert)) ?? [];
  const usage = report?.openai_usage;
  return <>
    <section className="card">
      <div className="section-heading">
        <div><h1>Data Health</h1><p>Review data quality, automation activity and usage.</p></div>
        <button onClick={onRefresh}>Refresh</button>
      </div>
      {usage && <div className="metric health-usage">
        <span>OpenAI calls today</span><strong>{usage.attempts} / {usage.limit}</strong>
        <progress value={Math.min(usage.attempts, usage.limit)} max={usage.limit} aria-label="Daily OpenAI call budget" />
        <span>{usage.failures} failed · Resets {time(usage.resets_at)}</span>
      </div>}
      <div className="pill-list">
        <button aria-pressed={!showHistory} onClick={() => setShowHistory(false)}>Needs review ({open})</button>
        <button aria-pressed={showHistory} onClick={() => setShowHistory(true)}>History ({(report?.alerts.length ?? 0) - open})</button>
      </div>
    </section>
    {!report && <p role="status" className="hint">Refresh to load alerts.</p>}
    {report && !alerts.length && <p className="card">{showHistory ? "No reviewed or resolved alerts." : "No alerts need review."}</p>}
    {alerts.map((alert) => {
      const rule = rules[alert.rule];
      const severity = severities[alert.severity];
      const { application_id: applicationId, related_application_id: relatedId } = alert;
      return <article className="card health-alert" key={alert.id}>
        <div className="section-heading">
          <div><h2>{rule.title}</h2><p className="hint">{time(alert.first_seen)}{alert.last_seen !== alert.first_seen && " → " + time(alert.last_seen)}</p></div>
          <span className={"tag " + severity.tone}>{severity.text}</span>
        </div>
        {showHistory && <p className="hint">{alert.resolved_at ? "Resolved · " + time(alert.resolved_at) : states[alert.state]}</p>}
        <p>{rule.evidence(alert)}</p>
        {!alert.resolved_at && <p className="hint">{rule.action}</p>}
        {!alert.resolved_at && <div className="actions health-actions">
          {applicationId && <button onClick={() => onOpenJob(applicationId)}>View application</button>}
          {relatedId && <button onClick={() => onOpenJob(relatedId)}>View earlier receipt</button>}
          {alert.rule === "h1b_coverage" && <button onClick={onDatasets}>Manage datasets</button>}
          {needsAlertReview(alert) ? <>
            <button onClick={() => onFeedback(alert.id, "confirmed")}>Confirm issue</button>
            <button onClick={() => onFeedback(alert.id, "dismissed")}>Dismiss</button>
            <button onClick={() => onFeedback(alert.id, "false_positive")}>False positive</button>
          </> : <button onClick={() => onFeedback(alert.id, "open")}>Reopen</button>}
        </div>}
      </article>;
    })}
  </>;
}
