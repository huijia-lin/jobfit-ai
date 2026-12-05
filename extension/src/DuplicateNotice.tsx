import { localDate, StageSelect } from "./Dashboard";
import type { Duplicate, SavedJob, Stage } from "./types";

const outcomes = {
  already_applied: "Already applied",
  previously_saved: "Previously saved",
  possible_duplicate: "Possible duplicate",
  new_opportunity: "New opportunity",
};

const methods = {
  requisition: "Company and requisition ID",
  url: "Canonical URL",
  details: "Company, role and location",
  description: "Job description text",
  semantic: "Description similarity",
};

type Props = {
  duplicate: Duplicate;
  canReanalyze: boolean;
  canMerge: boolean;
  onOpen: (record: SavedJob) => void;
  onStage: (record: SavedJob, stage: Stage) => void;
  onResume: (record: SavedJob) => void;
  onReanalyze: (record: SavedJob) => void;
  onMerge: (record: SavedJob) => void;
};

export function DuplicateNotice({ duplicate, canReanalyze, canMerge, onOpen, onStage, onResume, onReanalyze, onMerge }: Props) {
  const record = duplicate.application;
  return <section className={"card duplicate duplicate-" + duplicate.result}
    role={duplicate.result === "already_applied" ? "alert" : undefined}>
    <div className="section-heading"><h2>{outcomes[duplicate.result]}</h2></div>
    {record && <>
      <strong>{record.company || "Company unknown"} · {record.title}</strong>
      <p>{record.applied_at ? "Applied " + localDate(record.applied_at) : "Application date unknown"}
        {" · Previous match " + (record.score == null ? "unknown" : record.score + "%")}</p>
      {duplicate.method && <p className="hint">Matched on {methods[duplicate.method].toLowerCase()}.</p>}
      <div className="actions">
        <StageSelect record={record} onStage={(stage) => onStage(record, stage)} />
        <button onClick={() => onOpen(record)}>View previous application</button>
        {record.resume_id && <button onClick={() => onResume(record)}>Previous tailored resume</button>}
        {canReanalyze && <button onClick={() => onReanalyze(record)}>Update snapshot & reanalyze</button>}
        {canMerge && <button onClick={() => onMerge(record)}>Merge records</button>}
      </div>
    </>}
  </section>;
}
