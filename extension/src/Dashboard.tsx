import { useEffect, useState } from "react";
import { api } from "./api";
import { milestoneLabels, stages, type ApplicationInput, type Job, type Market, type Milestone,
  type SavedJob, type Stage, type TrackerEvent } from "./types";
import type { Duplicate, Fact, JobClassificationOption, ScreeningChoice } from "./types";
import { MarketChoice } from "./Markets";
import { marketMetrics } from "./marketMetrics";
import { ApplicationAssist } from "./ApplicationAssist";
import { ResumeExperiment, ResumeExperimentResults } from "./ResumeExperiment";
import { InterviewPrep } from "./InterviewPrep";
import { RetrievalReview } from "./RetrievalReview";
import { screeningChoices } from "./ScreeningCard";

export type DuplicateStats = Partial<Record<Duplicate["result"], number>>;

function activityLabel(event: TrackerEvent) {
  if (event.kind === "screening_decision") {
    const decision = screeningChoices[event.details.decision as ScreeningChoice];
    return decision ? "Screening · " + decision : "Screening decision";
  }
  if (event.kind === "interview_progressed") return "Final interview";
  return milestoneLabels[event.kind as Milestone] ?? event.kind.replaceAll("_", " ");
}

export function toApplication(record: SavedJob): ApplicationInput {
  return {
    title: record.title, company: record.company, description: record.description, url: record.url,
    location: record.location, requisition_id: record.requisition_id, source: record.source,
    employment_type: record.employment_type, work_arrangement: record.work_arrangement,
    salary_min: record.salary_min, salary_max: record.salary_max, salary_currency: record.salary_currency,
    salary_period: record.salary_period, notes: record.notes, region: record.region,
    market_id: record.market_id, market_confirmed: record.market_confirmed, country_code: record.country_code,
    admin_region: record.admin_region, city: record.city, work_authorization: record.work_authorization,
    language_requirements: record.language_requirements, category: record.category, seniority: record.seniority,
    industry: record.industry, application_channel: record.application_channel,
    job_family_override: record.job_family_override, job_level_override: record.job_level_override,
  };
}

export function toJob(record: SavedJob): Job {
  const { notes: _notes, job_family_override: _family, job_level_override: _level, ...job } = toApplication(record);
  return job;
}

export function localDate(value: string) {
  return new Date(value).toLocaleString();
}

export function StageSelect({ record, onStage }: { record: SavedJob; onStage: (stage: Stage) => void }) {
  return <select aria-label={"Status for " + record.title} value={record.stage}
    onChange={(event) => onStage(event.target.value as Stage)}>
    {Object.entries(stages).map(([key, name]) => <option value={key} key={key}>{name}</option>)}
  </select>;
}

type Props = {
  records: SavedJob[];
  stats: DuplicateStats;
  focused: string | null;
  markets: Market[];
  selectedMarket: string;
  events: TrackerEvent[];
  onMarket: (market: string) => void;
  onMilestone: (record: SavedJob, kind: Milestone) => void;
  onFocus: (id: string | null) => void;
  onOpen: (record: SavedJob, focusReview?: boolean) => void;
  onStage: (record: SavedJob, stage: Stage) => void;
  onApplied: (record: SavedJob) => void;
  onReviewIntake: (record: SavedJob) => void;
  contacts: Fact[];
  profileRevision?: string;
  onDownloadDraft: (record: SavedJob) => void;
  onApproveDraft: (record: SavedJob, resumeId: string) => void;
  onVerifyReceipt: (record: SavedJob) => void;
  onPrefillForm: (record: SavedJob) => void;
  onCancelApplication: (record: SavedJob) => void;
  onUpdate: (record: SavedJob, fields: ApplicationInput) => void;
  onDelete: (record: SavedJob) => void;
  onResume: (record: SavedJob) => void;
  onCsv: (family: string, level: string) => void;
};

function salary(record: SavedJob) {
  if (!record.salary_min && !record.salary_max) return "Salary unknown";
  const range = [record.salary_min, record.salary_max].filter((item): item is string => item != null).join("–");
  return [record.salary_currency, range, record.salary_period].filter(Boolean).join(" ");
}

function salaryCompare(left: SavedJob, right: SavedJob) {
  const leftAmount = left.salary_max ?? left.salary_min;
  const rightAmount = right.salary_max ?? right.salary_min;
  if (!leftAmount || !rightAmount) return Number(!leftAmount) - Number(!rightAmount);
  const group = (record: SavedJob) => (record.salary_currency ?? "~") + "|" + (record.salary_period ?? "~");
  return group(left).localeCompare(group(right)) || Number(rightAmount) - Number(leftAmount);
}

function ClassificationSelect({ label, placeholder, value, options, onChange }: {
  label: string; placeholder: string; value: string; options: JobClassificationOption[]; onChange: (value: string) => void;
}) {
  if (!options.length) return null;
  return <label className="field">{label}<select value={value} onChange={(event) => onChange(event.target.value)}>
    <option value="">{placeholder}</option>
    {options.map(({ id, label: name }) => <option key={id} value={id}>{name}</option>)}
  </select></label>;
}

function RecordEditor({ record, markets, families, levels, onSave }: {
  record: SavedJob; markets: Market[]; families: JobClassificationOption[]; levels: JobClassificationOption[]; onSave: (input: ApplicationInput) => void;
}) {
  const [draft, setDraft] = useState(toApplication(record));
  const labels = { title: "Job title", company: "Company", requisition_id: "Requisition ID",
    location: "Location", source: "Application source", url: "Original job URL", salary_min: "Minimum salary",
    salary_max: "Maximum salary", salary_currency: "Salary currency", country_code: "Country or region code",
    admin_region: "State or administrative region", city: "City", category: "Job category",
    seniority: "Seniority", industry: "Industry" } as const;
  const options = { employment_type: ["full_time", "part_time", "contract", "internship", "temporary"],
    work_arrangement: ["onsite", "hybrid", "remote"], salary_period: ["annual", "monthly", "hourly"],
    application_channel: ["direct", "referral", "recruiter", "job_board", "other"] } as const;
  const invalidSalary = draft.salary_min != null && draft.salary_max != null && Number(draft.salary_min) > Number(draft.salary_max);
  return <>
    <MarketChoice markets={markets} job={draft} onChange={(next) => setDraft({ ...next, notes: draft.notes })} />
    <div className="split-fields">
      <ClassificationSelect label="Job family override" placeholder="Use automatic classification" options={families}
        value={draft.job_family_override ?? ""} onChange={(value) => setDraft({ ...draft, job_family_override: value || null })} />
      <ClassificationSelect label="Job level override" placeholder="Use automatic classification" options={levels}
        value={draft.job_level_override ?? ""} onChange={(value) => setDraft({ ...draft, job_level_override: value || null })} />
    </div>
    <div className="split-fields">
      {Object.entries(labels).map(([name, label]) => {
        const key = name as keyof typeof labels;
        return <label className="field" key={key}>{label}<input
          type={key === "url" ? "url" : key.startsWith("salary_") && key !== "salary_currency" ? "number" : "text"}
          min="0" step="0.01" maxLength={key === "salary_currency" ? 3 : key === "country_code" ? 2 : key === "url" ? 2083 : 240}
          value={draft[key] ?? ""}
          onChange={(event) => {
            const value = event.target.value;
            setDraft({ ...draft, [key]: key === "title" || key === "company" ? value : value || null });
          }} /></label>;
      })}
      {Object.entries(options).map(([name, values]) => {
        const key = name as keyof typeof options;
        return <label className="field" key={key}>{key.replaceAll("_", " ")}
          <select value={draft[key] ?? ""} onChange={(event) => setDraft({ ...draft, [key]: event.target.value || null })}>
            <option value="">Unknown</option>
            {values.map((value) => <option key={value} value={value}>{value.replaceAll("_", " ")}</option>)}
          </select>
        </label>;
      })}
    </div>
    <label className="field">Job description snapshot<textarea rows={5} maxLength={30_000} value={draft.description}
      onChange={(event) => setDraft({ ...draft, description: event.target.value })} /></label>
    <label className="field">Notes<textarea rows={3} maxLength={10_000} value={draft.notes}
      onChange={(event) => setDraft({ ...draft, notes: event.target.value })} /></label>
    <label className="field">Work authorization requirements<textarea rows={2} maxLength={3100} value={draft.work_authorization ?? ""}
      onChange={(event) => setDraft({ ...draft, work_authorization: event.target.value || null })} /></label>
    <label className="field">Language requirements<textarea rows={2} maxLength={3100} value={draft.language_requirements ?? ""}
      onChange={(event) => setDraft({ ...draft, language_requirements: event.target.value || null })} /></label>
    {invalidSalary && <p className="hint">Maximum salary must be at least the minimum.</p>}
    <button className="primary" disabled={invalidSalary || !draft.title.trim() || draft.description.trim().length < 30}
      onClick={() => onSave(draft)}>Save application details</button>
  </>;
}

export function Dashboard({ records, stats, focused, markets, selectedMarket, events, onMarket, onMilestone,
  onFocus, onOpen, onStage, onApplied, onReviewIntake, contacts, profileRevision, onDownloadDraft, onApproveDraft,
  onVerifyReceipt, onPrefillForm, onCancelApplication, onUpdate, onDelete, onResume, onCsv }: Props) {
  const [search, setSearch] = useState("");
  const [company, setCompany] = useState("");
  const [family, setFamily] = useState("");
  const [level, setLevel] = useState("");
  const [families, setFamilies] = useState<JobClassificationOption[]>([]);
  const [levels, setLevels] = useState<JobClassificationOption[]>([]);
  const [location, setLocation] = useState("");
  const [stage, setStage] = useState("");
  const [reviewOnly, setReviewOnly] = useState(false);
  const [assistedOnly, setAssistedOnly] = useState(false);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [sort, setSort] = useState("applied");
  const [milestone, setMilestone] = useState<Milestone>("recruiter_response_received");
  useEffect(() => {
    let active = true;
    void api.jobFamilies().then((items) => { if (active) setFamilies(items); }).catch(() => {});
    void api.jobLevels().then((items) => { if (active) setLevels(items); }).catch(() => {});
    return () => { active = false; };
  }, []);
  const counts = marketMetrics(records);
  const unique = (key: "company" | "location") => [...new Set(records.map((record) => record[key]).filter(Boolean))].sort();
  const needle = search.trim().toLocaleLowerCase();
  const inPreparation = (record: SavedJob) => Boolean(record.application_packet && !record.applied_at);
  const filtered = records.filter((record) => {
    const date = (record.applied_at ?? record.discovered_at).slice(0, 10);
    const searchable = [record.title, record.company, record.location, record.requisition_id, record.notes,
      record.job_family?.label, record.job_level?.label]
      .join(" ").toLocaleLowerCase();
    return searchable.includes(needle) && (!company || record.company === company) &&
      (!family || (record.job_family?.id ?? "unknown") === family) &&
      (!level || (record.job_level?.id ?? "unknown") === level) &&
      (!location || record.location === location) && (!stage || record.stage === stage) &&
      (!from || date >= from) && (!to || date <= to) && (!reviewOnly || record.intake_review === "pending") &&
      (!assistedOnly || inPreparation(record));
  }).sort((left, right) => {
    if (sort === "salary") return salaryCompare(left, right);
    if (sort === "score") return (right.score ?? -1) - (left.score ?? -1);
    return (right.applied_at ?? "").localeCompare(left.applied_at ?? "") ||
      right.discovered_at.localeCompare(left.discovered_at);
  });
  const selected = records.find((record) => record.id === focused);
  const metrics = [
    ["Applied today", counts.today], ["Applied this week", counts.week],
    ["Applications with interviews", counts.withInterviews],
    ["Interview conversion", counts.interviewRate == null ? "—" : counts.interviewRate + "%"],
    ["Application-to-offer", counts.offerRate == null ? "—" : counts.offerRate + "%"],
    ["Avg. logged response", counts.responseDays == null ? "—" : counts.responseDays.toFixed(1) + " days"],
    ["Previously applied hits", stats.already_applied ?? 0],
    ["Previously saved hits", stats.previously_saved ?? 0],
    ["Possible duplicate hits", stats.possible_duplicate ?? 0],
  ];

  return <>
    <section className="card">
      <div className="section-heading">
        <div><h1>Application dashboard</h1><p>Local history and application activity · dates in UTC</p></div>
        <button onClick={() => onCsv(family, level)}>Export CSV</button>
      </div>
      <label className="field market-filter">Market filter<select value={selectedMarket} onChange={(event) => onMarket(event.target.value)}>
        <option value="">All Markets</option>{markets.map((market) => <option value={market.id} key={market.id}>{market.name}</option>)}
      </select></label>
      <div className="metrics">{metrics.map(([label, value]) => <div className="metric" key={label}><strong>{value}</strong><span>{label}</span></div>)}</div>
      <div className="distribution">
        <strong>Location breakdown</strong>
        <p>US {records.filter((record) => record.region === "us").length} · International {records.filter((record) => record.region === "international").length} · Unknown {records.filter((record) => !record.region).length}</p>
        <strong>Status distribution</strong>
        <div className="pill-list">{Object.entries(stages).map(([key, name]) => <span className="tag" key={key}>
          {name} {records.filter((record) => record.stage === key).length}
        </span>)}</div>
        <strong>Match score distribution</strong>
        <div className="pill-list">{counts.scoreBuckets.map(([label, total]) => <span className="tag" key={label}>{label} · {total}</span>)}</div>
      </div>
      <ResumeExperimentResults key={selectedMarket} marketId={selectedMarket} />
      <RetrievalReview key={"retrieval-" + selectedMarket} records={records} market={selectedMarket} />
    </section>
    {selected && <section className="card">
      <div className="section-heading">
        <div><h2>{selected.title}</h2><p>{selected.company || "Company unknown"} · {stages[selected.stage]}</p></div>
        <button onClick={() => onFocus(null)}>Close details</button>
      </div>
      <p>Discovered {localDate(selected.discovered_at)}</p>
      <p>{selected.applied_at ? "Applied " + localDate(selected.applied_at) : "Application date unknown"} · Updated {localDate(selected.updated_at)}</p>
      <p>Match {selected.score == null ? "Unknown" : selected.score + "%"} · Priority {selected.priority ?? "Unknown"} · Sponsorship {selected.sponsorship_status.replaceAll("_", " ")}</p>
      {selected.job_family && <div>
        <p>Job family · {selected.job_family.label}{selected.job_family.source === "manual" && " · User selected"}</p>
        {selected.job_family.evidence.length > 0 && <details>
          <summary>{selected.job_family.source === "title" ? "Original title evidence" : "Job description evidence"}</summary>
          {selected.job_family.evidence.map((quote) => <blockquote key={quote}>{quote}</blockquote>)}
        </details>}
      </div>}
      {selected.job_level && <div>
        <p>Job level · {selected.job_level.label}
          {selected.job_level.source === "manual" && " · User selected"}
          {selected.job_level.source === "scope" && " · Inferred from scope"}
          {selected.job_level.source === "unknown" && selected.job_level.evidence.length > 0 && " · Conflicting evidence"}
        </p>
        {selected.job_level.track !== "unknown" && <p>{selected.job_level.track === "individual_contributor"
          ? "Individual contributor" : "People management"}</p>}
        {(selected.job_level.evidence.length > 0 || selected.job_level.track_evidence.length > 0) && <details>
          <summary>Job level evidence</summary>
          {[...new Set([...selected.job_level.evidence, ...selected.job_level.track_evidence])].map((quote) =>
            <blockquote key={quote}>{quote}</blockquote>)}
        </details>}
      </div>}
      {selected.canonical_url && <p>Canonical URL {selected.canonical_url}</p>}
      <ApplicationAssist key={selected.application_packet?.resume_id ?? selected.id} record={selected}
        contacts={selected.application_packet?.profile_revision === profileRevision ? contacts : []}
        onDownload={() => onDownloadDraft(selected)} onApprove={(resumeId) => onApproveDraft(selected, resumeId)}
        onVerify={() => onVerifyReceipt(selected)} onCancel={() => onCancelApplication(selected)}
        onPrefill={() => onPrefillForm(selected)} onReview={() => onOpen(selected, true)} />
      <div className="actions">
        <StageSelect record={selected} onStage={(value) => onStage(selected, value)} />
        {!selected.applied_at && <button className="primary" onClick={() => onApplied(selected)}>Mark as Applied</button>}
        <button onClick={() => onOpen(selected)}>{selected.intake_review === "pending" ? "Review in workspace" : "Open in workspace"}</button>
        {selected.url && <a href={selected.url} target="_blank" rel="noreferrer">View original posting</a>}
        {selected.resume_id && <button onClick={() => onResume(selected)}>Previous tailored resume</button>}
      </div>
      <InterviewPrep key={`${selected.id}:${selected.updated_at}:${profileRevision ?? ""}`} applicationId={selected.id} />
      <ResumeExperiment key={selected.id} record={selected} />
      {selected.intake_review === "pending" && <div className="activity">
        <h2>Workflow review pending</h2>
        <p>Review the matching evidence in Workspace, then mark this posting reviewed.</p>
        <div className="actions"><button onClick={() => onReviewIntake(selected)}>Mark reviewed</button></div>
      </div>}
      <div className="activity">
        <h2>Application activity</h2>
        <div className="actions">
          <select aria-label="Activity type" value={milestone} onChange={(event) => setMilestone(event.target.value as Milestone)}>
            {Object.entries(milestoneLabels).map(([key, label]) => <option value={key} key={key}>{label}</option>)}
          </select>
          <button onClick={() => onMilestone(selected, milestone)}>Record activity</button>
        </div>
        {events.slice(0, 8).map((event) => <p key={event.id}>
          {activityLabel(event)} · {localDate(event.occurred_at)}
          {event.source === "gmail" && " · Gmail"}
          {event.source === "browser_receipt" && " · Browser receipt"}
        </p>)}
      </div>
      <RecordEditor key={selected.id + selected.updated_at} markets={markets} families={families} levels={levels}
        record={selected} onSave={(body) => onUpdate(selected, body)} />
      <button className="danger text-button" onClick={() => onDelete(selected)}>Delete application</button>
    </section>}
    <section className="card">
      <div className="section-heading"><div><h2>Application history</h2><p>{filtered.length} of {records.length} records</p></div></div>
      <button aria-pressed={reviewOnly} onClick={() => setReviewOnly(!reviewOnly)}>
        Pending workflow review ({records.filter((record) => record.intake_review === "pending").length})
      </button>
      <button aria-pressed={assistedOnly} onClick={() => setAssistedOnly(!assistedOnly)}>
        Application prep ({records.filter(inPreparation).length})
      </button>
      <label className="field">Search applications<input type="search" value={search} onChange={(event) => setSearch(event.target.value)}
        placeholder="Title, company, requisition ID or notes" /></label>
      <div className="split-fields">
        <ClassificationSelect label="Job family filter" placeholder="All job families" options={families} value={family} onChange={setFamily} />
        <ClassificationSelect label="Job level filter" placeholder="All job levels" options={levels} value={level} onChange={setLevel} />
        <label className="field">Company filter<select value={company} onChange={(event) => setCompany(event.target.value)}>
          <option value="">All companies</option>{unique("company").map((name) => <option key={name}>{name}</option>)}
        </select></label>
        <label className="field">Location filter<select value={location} onChange={(event) => setLocation(event.target.value)}>
          <option value="">All locations</option>{unique("location").map((name) => <option key={name}>{name}</option>)}
        </select></label>
        <label className="field">Status filter<select value={stage} onChange={(event) => setStage(event.target.value)}>
          <option value="">All statuses</option>{Object.entries(stages).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
        </select></label>
        <label className="field">Sort by<select value={sort} onChange={(event) => setSort(event.target.value)}>
          <option value="applied">Application date</option><option value="score">Match score</option>
          <option value="salary">Salary within currency and period</option>
        </select></label>
        <label className="field">From<input type="date" value={from} onChange={(event) => setFrom(event.target.value)} /></label>
        <label className="field">To<input type="date" value={to} onChange={(event) => setTo(event.target.value)} /></label>
      </div>
      <p className="hint">Date filters use the application date, or discovery date for unsubmitted jobs.</p>
      {!filtered.length && <p className="empty">No matching applications.</p>}
      {filtered.map((record) => {
        const classifications = [record.job_family, record.job_level].flatMap((item) =>
          item && item.id !== "unknown" ? [item.label] : []);
        return <article className="tracked" key={record.id}>
          <div className="finding-heading"><strong>{record.title}</strong><span className="tag">{stages[record.stage]}</span></div>
          {record.intake_review === "pending" && <span className="tag review">Pending review</span>}
          {inPreparation(record) && <span className="tag review">{record.application_packet?.state === "awaiting_confirmation"
            ? "Awaiting confirmation" : "Resume draft ready"}</span>}
          <p>{[record.company || "Company unknown", record.location || "Location unknown", salary(record)].join(" · ")}</p>
          {classifications.length > 0 && <p>{classifications.join(" · ")}</p>}
          <p>{record.applied_at ? "Applied " + record.applied_at.slice(0, 10) : "Discovered " + record.discovered_at.slice(0, 10)}
            {record.score != null && " · " + record.score + "% match"}</p>
          <div className="actions">
            <button onClick={() => onFocus(record.id)}>View application</button>
            {!record.applied_at && <button onClick={() => onApplied(record)}>Mark as Applied</button>}
          </div>
        </article>;
      })}
    </section>
  </>;
}
