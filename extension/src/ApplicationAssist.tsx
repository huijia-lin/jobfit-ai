import { useState } from "react";
import { contactFields } from "./applicationForm";
import type { Fact, SavedJob } from "./types";

type Props = {
  record: SavedJob;
  contacts: Fact[];
  onDownload: () => void;
  onApprove: (resumeId: string) => void;
  onVerify: () => void;
  onCancel: () => void;
  onPrefill: () => void;
  onReview: () => void;
};

export function ApplicationAssist({ record, contacts, onDownload, onApprove, onVerify, onCancel, onPrefill, onReview }: Props) {
  const [reviewed, setReviewed] = useState(false);
  const packet = record.application_packet;
  if (!packet) return null;
  if (packet.state === "confirmed") return packet.confirmation_reference
    ? <p>Application reference {packet.confirmation_reference}</p> : null;
  if (packet.state === "draft_ready" && record.draft_needs_update) return <section className="activity">
    <h2>Draft needs update</h2>
    <p>Open the resume review and export the current Word file before approval. If screening inputs changed, analyze the posting again first.</p>
    <div className="actions"><button className="primary" onClick={onReview}>Open resume review</button></div>
  </section>;

  const awaiting = packet.state === "awaiting_confirmation";
  const postingUrl = record.url?.startsWith("https://") ? record.url : null;
  const fields = contactFields(contacts);
  return <section className="activity">
    <h2>{awaiting ? "Awaiting submission confirmation" : "Tailored application draft"}</h2>
    {awaiting
      ? <p>Finish and submit on the employer’s site. Then open JobFit on the confirmation tab and verify the receipt.</p>
      : <p>Review the Word draft before picking it for this application. Edit evidence in Workspace if needed.</p>}
    <div className="actions">
      <button onClick={onDownload}>Download prepared resume</button>
      {awaiting && postingUrl && <a href={postingUrl} target="_blank" rel="noreferrer">Open posting</a>}
    </div>
    {awaiting ? <>
      {contacts.length > 0 && <details className="assist-contact">
        <summary>Confirmed contact details for the form</summary>
        {contacts.map(({ text }, index) => <p key={index}>{text}</p>)}
        {postingUrl && (fields.email || fields.phone) && <button onClick={onPrefill}>
          Fill confirmed contact fields on this tab
        </button>}
      </details>}
      <p className="hint">Check application questions and declarations yourself. If the receipt can't be verified, use Mark as Applied only after confirming success.</p>
      <div className="actions">
        <button disabled={!postingUrl} className="primary" onClick={onVerify}>Verify active receipt</button>
        <button onClick={onCancel}>I did not submit</button>
      </div>
    </> : <>
      {!postingUrl && <p className="hint">Add the HTTPS posting URL and analyze the job again before continuing.</p>}
      <label className="assist-check">
        <input type="checkbox" checked={reviewed} onChange={(event) => setReviewed(event.target.checked)} />
        I reviewed this Word draft and will use it for this posting.
      </label>
      <div className="actions"><button className="primary" disabled={!reviewed || !postingUrl}
        onClick={() => {
          setReviewed(false);
          onApprove(packet.resume_id);
        }}>Approve draft for application</button></div>
    </>}
  </section>;
}
