import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { localDate } from "./Dashboard";
import type { MailInvitation, MailStatus, SavedJob } from "./types";

type Props = { records: SavedJob[]; onRecords: (records: SavedJob[]) => void };

function InvitationReview({ invitation, records, disabled, onReview }: {
  invitation: MailInvitation;
  records: SavedJob[];
  disabled: boolean;
  onReview: (id: string | null) => void;
}) {
  const [application, setApplication] = useState("");
  return <article className="tracked">
    <strong>{invitation.subject || "Interview email with no subject"}</strong>
    <p>{localDate(invitation.received_at)}</p>
    <label className="field">Link to application
      <select value={application} onChange={(event) => setApplication(event.target.value)}>
        <option value="">Choose a saved application</option>
        {records.map((record) => <option value={record.id} key={record.id}>{record.title} · {record.company || "Unknown company"}
          {record.requisition_id ? " · " + record.requisition_id : ""}</option>)}
      </select>
    </label>
    <div className="actions">
      <button disabled={disabled} onClick={() => onReview(null)}>Dismiss</button>
      <button disabled={disabled || !application} className="primary" onClick={() => onReview(application)}>
        Confirm interview
      </button>
    </div>
  </article>;
}

export function EmailAgent({ records, onRecords }: Props) {
  const [status, setStatus] = useState<MailStatus>();
  const [authorize, setAuthorize] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ text: string; error: boolean }>();
  const running = useRef(false);

  useEffect(() => {
    let active = true;
    let retryInFlight = false;
    const refresh = async () => {
      if (running.current || retryInFlight) return;
      retryInFlight = true;
      try {
        const next = await api.mailStatus();
        if (active && !running.current) setStatus(next);
      } catch (error) {
        if (active && !running.current) setNotice({ error: true, text: (error as Error).message });
      } finally {
        retryInFlight = false;
      }
    };
    void refresh();
    const timer = window.setInterval(refresh, 5_000);
    return () => { active = false; window.clearInterval(timer); };
  }, []);

  async function perform(action: () => Promise<void>, updateApplications = false) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setNotice(undefined);
    try {
      await action();
      setStatus(await api.mailStatus());
      if (updateApplications) onRecords(await api.jobs());
    } catch (error) {
      setNotice({ text: error instanceof Error ? error.message : "The email agent could not complete this action.", error: true });
    } finally {
      running.current = false;
      setBusy(false);
    }
  }

  function beginAuthorization() {
    void perform(async () => setAuthorize((await api.connectMail()).authorization_url));
  }

  return <>
    <section className="card">
      <div className="section-heading">
        <div><h1>Email Agent</h1><p>Log interview invitations in Tracker from your Gmail.</p></div>
        {status && <span className={"tag " + (status.connected ? "positive" : "neutral")}>{status.connected ? "Connected" : "Disconnected"}</span>}
      </div>
      {notice && <div className={"notice " + (notice.error ? "error" : "")} role={notice.error ? "alert" : "status"}>{notice.text}</div>}
      {!status && !notice && <p>Checking Gmail connection…</p>}
      {status && !status.configured && <p>Set the Google Desktop OAuth client in the local backend and restart JobFit to connect Gmail.</p>}
      {status?.configured && !status.connected && <>
        <p>Authorize read-only Gmail access to search for new interview invitations. JobFit uses subjects and snippets for local classification.</p>
        <div className="actions">
          <button disabled={busy} className="primary" onClick={beginAuthorization}>
            Connect Gmail
          </button>
        </div>
      </>}
      {status?.connected && <>
        <p>Checks about every {status.poll_seconds / 60} minutes with the local backend running. It starts from the time you connected Gmail.</p>
        <p className="review-status"><strong>{status.imported}</strong> linked invitation{status.imported === 1 ? "" : "s"}</p>
        <p>{status.last_checked_at ? "Last successful check " + localDate(status.last_checked_at) : "Waiting for the first successful check."}</p>
        {status.error && <p className="hint" role="alert">{status.error}</p>}
        <div className="actions">
          <button disabled={busy || !status.configured} onClick={() => void perform(async () => {
            await api.syncMail();
            setNotice({ text: "Check queued. Results will update here.", error: false });
          })}>Check now</button>
          {status.error && status.configured && <button disabled={busy} onClick={beginAuthorization}>Reconnect Gmail</button>}
          <button disabled={busy} className="danger text-button" onClick={() => {
            if (!window.confirm("Disconnect Gmail and delete the imported invitations and Gmail activity from JobFit?")) return;
            void perform(async () => {
              const { revoked } = await api.disconnectMail();
              setAuthorize("");
              setNotice({
                text: revoked ? "Gmail disconnected and imported data deleted."
                  : "Local Gmail data was deleted. Remove JobFit access in your Google Account if it is still listed.",
                error: !revoked,
              });
            }, true);
          }}>Disconnect & delete imported data</button>
        </div>
      </>}
      {authorize && (!status?.connected || status.error) &&
        <div className="actions"><a href={authorize} rel="noreferrer" target="_blank">Continue on Google</a></div>}
    </section>
    {Boolean(status?.pending.length) && <section className="card">
      <div className="section-heading"><div><h2>Needs review</h2><p>Choose the application that received each invitation.</p></div></div>
      {status?.pending.map((invitation) => <InvitationReview key={invitation.id} invitation={invitation} records={records}
        disabled={busy} onReview={(identifier) => void perform(async () => {
          await api.reviewMail(invitation.id, identifier);
        }, true)} />)}
    </section>}
    {Boolean(status?.recent.length) && <section className="card">
      <div className="section-heading"><h2>Recently linked</h2></div>
      {status?.recent.map((invitation) => <article className="tracked" key={invitation.id}>
        <strong>{invitation.subject || "Interview email with no subject"}</strong>
        <p>{localDate(invitation.received_at)}</p>
      </article>)}
    </section>}
  </>;
}
