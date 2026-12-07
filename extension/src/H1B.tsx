import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import type { H1BEmployer, H1BHistory as History, H1BWindow, Job } from "./types";

const hub = "https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub";
const titles = {
  history_found: "Petition history found",
  possible_match: "Possible legal employer match",
  ambiguous: "Several possible legal employers",
  no_match: "No matching record in imported exports",
  insufficient_data: "Data coverage incomplete",
  company_unknown: "Enter a company name to check",
  no_reported_decisions: "Employer found · no positive counts reported",
};

function EmployerName({ employer }: { employer: H1BEmployer }) {
  return <>{employer.name}{employer.states.length > 0 && " · " + employer.states.join(", ")}
    {employer.tax_suffix && " · Tax ID ending " + employer.tax_suffix}</>;
}

function DashboardLink() {
  return <a href={hub} target="_blank" rel="noreferrer">USCIS Employer Data Hub</a>;
}

export function H1BHistory({ job }: { job: Job }) {
  const [history, setHistory] = useState<History | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    let active = true;
    setHistory(null);
    setError(false);
    void api.h1bHistory(job).then((value) => { if (active) setHistory(value); })
      .catch(() => { if (active) setError(true); });
    return () => { active = false; };
  }, [job]);

  if (!history) return error && job.country_code === "US"
    ? <p className="hint">H-1B history is temporarily unavailable. <DashboardLink /></p> : null;

  const { fiscal_years: years, datasets, counts, employer, candidates, status } = history;
  const complete = new Set(datasets.filter((dataset) => dataset.complete_year).map((dataset) => dataset.fiscal_year));
  const partial = new Set(datasets.map((dataset) => dataset.fiscal_year));
  return <section className="h1b-history" aria-label="USCIS H-1B history">
    <div className="h1b-heading"><h3>USCIS H-1B history</h3><span className={"tag " + (status === "history_found" ? "positive" : "neutral")}>
      {titles[status]}
    </span></div>
    <p className="hint">FY {years[0]}–{years[years.length - 1]} · {years.filter((year) => complete.has(year)).length}/3 complete exports loaded</p>
    {employer && <p><EmployerName employer={employer} /></p>}
    {status === "possible_match" && <p className="hint">Check the legal employer in Posting details to verify this match.</p>}
    {candidates.length > 0 && <ul className="evidence">{candidates.map((candidate) =>
      <li key={candidate.name + candidate.tax_suffix}><EmployerName employer={candidate} /></li>)}</ul>}
    {status === "insufficient_data" && <p className="hint">Import more fiscal years in Markets → USCIS H-1B datasets, or check the official source.</p>}
    <details className="h1b-details">
      <summary>Fiscal years and petition counts</summary>
      <table>
        <thead><tr><th scope="col">Fiscal year</th><th scope="col">Initial<br />approved / denied</th><th scope="col">Continuing<br />approved / denied</th></tr></thead>
        <tbody>{[...years].reverse().map((year) => {
          const row = counts.find((item) => item.fiscal_year === year);
          const state = complete.has(year) ? "Complete" : partial.has(year) ? "Partial" : "Not loaded";
          const pair = (first: number | null | undefined, second: number | null | undefined) =>
            (first?.toLocaleString() ?? "—") + " / " + (second?.toLocaleString() ?? "—");
          return <tr key={year}><th scope="row">FY {year}<br /><small>{state}</small></th>
            <td>{pair(row?.initial_approval, row?.initial_denial)}</td><td>{pair(row?.continuing_approval, row?.continuing_denial)}</td></tr>;
        })}</tbody>
      </table>
    </details>
    <p className="hint">Historical petition decisions do not establish sponsorship for this posting. <DashboardLink /></p>
  </section>;
}

export function H1BSettings() {
  const [coverage, setCoverage] = useState<H1BWindow | null>(null);
  const [complete, setComplete] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);
  useEffect(() => {
    let active = true;
    void api.h1bDatasets().then((value) => { if (active) setCoverage(value); })
      .catch(() => { if (active) setError("Could not load USCIS dataset coverage."); });
    return () => { active = false; };
  }, []);
  async function change(action: () => Promise<string>) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const message = await action();
      setCoverage(await api.h1bDatasets());
      setNotice(message);
    } catch (error) {
      setError(error instanceof Error ? error.message : "The USCIS datasets could not be saved.");
    } finally {
      setBusy(false);
    }
  }
  return <details className="card screen-settings">
    <summary>USCIS H-1B datasets</summary>
    <p className="hint">Open the <DashboardLink />, choose Crosstab View and filter to one fiscal year. Under Download to Excel, choose CSV and import it here.</p>
    {coverage && <p className="hint">Current lookup window · {coverage.fiscal_years.map((year) => "FY " + year).join(", ")}</p>}
    <label className="field">USCIS CSV<input ref={fileInput} type="file" accept=".csv,.tsv,text/csv" disabled={busy}
      onChange={() => { setComplete(false); setNotice(""); }} /></label>
    <label className="assist-check"><input type="checkbox" checked={complete} disabled={busy} onChange={(event) => setComplete(event.target.checked)} />
      This export covers all employers for the complete fiscal year through Q4.</label>
    <div className="actions"><button className="primary" disabled={busy} onClick={() => {
      const input = fileInput.current;
      const file = input?.files?.[0];
      if (!file) { setError("Select a USCIS CSV first."); return; }
      void change(async () => {
        const result = await api.importH1BDataset(file, complete);
        input.value = "";
        setComplete(false);
        return "Imported FY " + result.fiscal_year + (result.complete_year ? " complete export." : " partial export.");
      });
    }}>{busy ? "Working…" : "Import USCIS CSV"}</button></div>
    {error && <p className="notice error" role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {coverage?.datasets.map((dataset) => <div className="h1b-dataset" key={dataset.fiscal_year}>
      <span><strong>FY {dataset.fiscal_year}</strong> · {dataset.complete_year ? "Complete" : "Partial"} · {new Date(dataset.imported_at).toLocaleDateString()}</span>
      <button disabled={busy} onClick={() => {
        if (!window.confirm("Remove the imported FY " + dataset.fiscal_year + " data?")) return;
        void change(async () => { await api.deleteH1BDataset(dataset.fiscal_year); return "Deleted FY " + dataset.fiscal_year + "."; });
      }}>Delete FY {dataset.fiscal_year}</button>
    </div>)}
  </details>;
}
