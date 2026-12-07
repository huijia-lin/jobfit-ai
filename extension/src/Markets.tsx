import { useState } from "react";
import type { Job, Market, MarketPreferences } from "./types";

const defaultPreferences: MarketPreferences = {
  categories: [], expected_salary: null, salary_currency: null, salary_period: null,
  authorization: "unknown", sponsorship: null, preferred_locations: [], languages: [],
  availability: null, daily_target: null, resume_emphasis: "balanced",
};

const blank: Market = { id: "", name: "", country_code: "", aliases: [], preferences: defaultPreferences };

export function MarketChoice({ markets, job, onChange }: { markets: Market[]; job: Job; onChange: (job: Job) => void }) {
  return <label className="field">Job market
    <select value={job.market_id ?? (job.market_confirmed ? "unknown" : "")} onChange={(event) => {
      const value = event.target.value;
      const market = markets.find(({ id }) => id === value);
      onChange({
        ...job, market_id: market?.id ?? null, country_code: market?.country_code ?? null,
        region: market ? market.country_code === "US" ? "us" : "international" : null,
        city: null, admin_region: null, market_confirmed: Boolean(value),
      });
    }}>
      <option value="">Detect from posting</option><option value="unknown">Unknown</option>
      {markets.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
    </select>
  </label>;
}

function list(value: string) {
  return value.split(",").map((part) => part.trim()).filter(Boolean);
}

const qualificationLists = {
  fluent_languages: "Fluent or professional languages", unavailable_languages: "Languages you cannot work in",
  licenses: "Current professional licenses", missing_licenses: "Required licenses you do not hold",
};
const gateLabels = {
  citizenship: "Citizen of this market", permanent_residency: "Permanent resident of this market",
  local_presence: "Currently based in this market", can_work_onsite: "Can meet on-site requirements in this market",
};

function preferenceLists(market: Market) {
  const prefs = market.preferences;
  return {
    aliases: market.aliases.join(", "), categories: prefs.categories.join(", "),
    preferred_locations: prefs.preferred_locations.join(", "), languages: prefs.languages.join(", "),
    licenses: prefs.licenses?.join(", ") ?? "", missing_licenses: prefs.missing_licenses?.join(", ") ?? "",
    fluent_languages: prefs.fluent_languages?.join(", ") ?? "", unavailable_languages: prefs.unavailable_languages?.join(", ") ?? "",
  };
}

export function Markets({ markets, onSave }: { markets: Market[]; onSave: (market: Market) => void }) {
  const [editing, setEditing] = useState<Market>(markets[0] ?? blank);
  const prefs = editing.preferences;
  const [lists, setLists] = useState(() => preferenceLists(editing));
  function select(market: Market) {
    setEditing(market);
    setLists(preferenceLists(market));
  }
  const existing = markets.some(({ id }) => id === editing.id);
  function update(next: Partial<MarketPreferences>) {
    setEditing({ ...editing, preferences: { ...prefs, ...next } });
  }
  return <section className="card">
    <div className="section-heading"><div><h1>Job markets</h1><p>Set preferences for each hiring market.</p></div>
      <button onClick={() => select(blank)}>Add market</button></div>
    <div className="pill-list">{markets.map((market) => <button key={market.id} onClick={() => select(market)}
      aria-pressed={editing.id === market.id}>{market.name}</button>)}</div>
    <div className="split-fields">
      <label className="field">Market ID<input disabled={existing} value={editing.id} maxLength={40} placeholder="singapore"
        onChange={(event) => setEditing({ ...editing, id: event.target.value.toLowerCase() })} /></label>
      <label className="field">Market name<input value={editing.name} maxLength={100}
        onChange={(event) => setEditing({ ...editing, name: event.target.value })} /></label>
      <label className="field">Country or region code<input disabled={existing} value={editing.country_code} maxLength={2} placeholder="SG"
        onChange={(event) => setEditing({ ...editing, country_code: event.target.value.toUpperCase() })} /></label>
      <label className="field">Location aliases<input value={lists.aliases} placeholder="Singapore, 新加坡"
        onChange={(event) => setLists({ ...lists, aliases: event.target.value })} /></label>
    </div>
    <div className="split-fields">
      {Object.entries({ categories: "Target job categories", preferred_locations: "Preferred locations", languages: "Language capabilities" }).map(([name, label]) => {
        const key = name as keyof typeof lists;
        return <label className="field" key={key}>{label}<input value={lists[key]} placeholder="Comma-separated"
          onChange={(event) => setLists({ ...lists, [key]: event.target.value })} /></label>;
      })}
      <label className="field">Expected salary<input type="number" min="0" step="0.01" value={prefs.expected_salary ?? ""}
        onChange={(event) => update({ expected_salary: event.target.value || null })} /></label>
      <label className="field">Currency<input maxLength={3} value={prefs.salary_currency ?? ""}
        onChange={(event) => update({ salary_currency: event.target.value.toUpperCase() || null })} /></label>
      <label className="field">Salary period<select value={prefs.salary_period ?? ""}
        onChange={(event) => update({ salary_period: (event.target.value || null) as Job["salary_period"] })}>
        <option value="">Unknown</option><option value="annual">Annual</option><option value="monthly">Monthly</option><option value="hourly">Hourly</option>
      </select></label>
      <label className="field">Work authorization<select value={prefs.authorization}
        onChange={(event) => update({ authorization: event.target.value as MarketPreferences["authorization"] })}>
        <option value="unknown">Unknown</option><option value="authorized">Currently authorized</option>
        <option value="approved_pending">Approved, activation pending</option><option value="future">Expected in the future</option>
        <option value="not_authorized">Not currently authorized</option>
      </select></label>
      <label className="field">Needs sponsorship<select value={prefs.sponsorship ?? ""}
        onChange={(event) => update({ sponsorship: (event.target.value || null) as MarketPreferences["sponsorship"] })}>
        <option value="">Use profile setting</option><option value="yes">Yes</option><option value="no">No</option><option value="unsure">Unsure</option>
      </select></label>
      <label className="field">Availability<input value={prefs.availability ?? ""} maxLength={240}
        onChange={(event) => update({ availability: event.target.value || null })} /></label>
      <label className="field">Daily application target<input type="number" min="0" max="500" value={prefs.daily_target ?? ""}
        onChange={(event) => update({ daily_target: event.target.value ? Number(event.target.value) : null })} /></label>
      <label className="field">Resume emphasis<select value={prefs.resume_emphasis}
        onChange={(event) => update({ resume_emphasis: event.target.value as MarketPreferences["resume_emphasis"] })}>
        <option value="balanced">Matched evidence</option><option value="experience">Experience</option>
        <option value="project">Projects</option><option value="skill">Skills</option>
      </select></label>
    </div>
    <details className="screen-details">
      <summary>Eligibility declarations for {editing.name || "this market"}</summary>
      <p className="hint">Use current facts. Leave any status you have not confirmed as Unknown.</p>
      <div className="split-fields">
        <label className="field">Authorization details <small>optional</small><input value={prefs.authorization_note ?? ""} maxLength={240}
          onChange={(event) => update({ authorization_note: event.target.value || null })} /></label>
        <label className="field">Active security clearance<select value={prefs.security_clearance ?? "unknown"}
          onChange={(event) => update({ security_clearance: event.target.value as MarketPreferences["security_clearance"] })}>
          <option value="unknown">Unknown or not shared</option><option value="none">None</option>
          <option value="confidential">Confidential</option><option value="secret">Secret</option>
          <option value="top_secret">Top Secret</option><option value="other_active">Other active clearance</option>
        </select></label>
        {(Object.entries(gateLabels) as [keyof typeof gateLabels, string][]).map(([key, label]) =>
          <label className="field" key={key}>{label}<select value={prefs[key] ?? "unknown"}
            onChange={(event) => update({ [key]: event.target.value })}>
            <option value="unknown">Unknown</option><option value="yes">Yes</option><option value="no">No</option>
          </select></label>)}
        {(Object.entries(qualificationLists) as [keyof typeof qualificationLists, string][]).map(([key, label]) =>
          <label className="field" key={key}>{label}<input value={lists[key]} placeholder="Comma-separated"
            onChange={(event) => setLists({ ...lists, [key]: event.target.value })} /></label>)}
      </div>
    </details>
    <div className="actions"><button className="primary" disabled={!/^[a-z0-9][a-z0-9-]{0,39}$/.test(editing.id)
      || !/^[A-Z]{2}$/.test(editing.country_code) || !editing.name.trim()} onClick={() => onSave({
      ...editing, aliases: list(lists.aliases), preferences: { ...prefs, categories: list(lists.categories),
        preferred_locations: list(lists.preferred_locations), languages: list(lists.languages),
        licenses: list(lists.licenses), missing_licenses: list(lists.missing_licenses),
        fluent_languages: list(lists.fluent_languages), unavailable_languages: list(lists.unavailable_languages) },
    })}>Save market preferences</button></div>
  </section>;
}
