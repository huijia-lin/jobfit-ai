import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { contactFields, prefillApplication } from "./applicationForm";
import { captureApplicationReceipt } from "./applicationReceipt";
import { captureActiveJob } from "./capture";
import { Dashboard, toApplication, toJob, type DuplicateStats } from "./Dashboard";
import { DuplicateNotice } from "./DuplicateNotice";
import { EmailAgent } from "./EmailAgent";
import { boardPermissions, isExtension } from "./jobBoards";
import { JobWorkspace } from "./JobWorkspace";
import { Markets } from "./Markets";
import { recordsForMarket } from "./marketMetrics";
import { ProfileEditor } from "./ProfileEditor";
import { resumeSelections, skipFinding, type ReviewDecision, type ReviewDecisions } from "./RequirementReview";
import type { Analysis, Duplicate, Fact, Job, Market, NeedsSponsorship, Profile, SavedJob, Stage, TrackerEvent } from "./types";

const blankJob: Job = { title: "", company: "", description: "", url: null };
const views = { job: "Workspace", profile: "Profile", saved: "Tracker", markets: "Markets", mail: "Email Agent" };
type View = keyof typeof views;

function sameJob(first: Job, second: Job) {
  return first.title.trim() === second.title && first.company.trim() === second.company
    && first.description.trim() === second.description && first.url === second.url
    && (first.market_id || null) === (second.market_id || null)
    && Boolean(first.market_confirmed) === Boolean(second.market_confirmed)
    && (first.location || null) === (second.location || null)
    && (first.requisition_id || null) === (second.requisition_id || null);
}

export default function App() {
  const [view, setView] = useState<View>("job");
  const [mode, setMode] = useState<"demo" | "openai">();
  const [model, setModel] = useState<string | null>(null);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [facts, setFacts] = useState<Fact[]>([]);
  const [needs, setNeeds] = useState<NeedsSponsorship>("unsure");
  const [job, setJob] = useState<Job>(blankJob);
  const [jobs, setJobs] = useState<SavedJob[]>([]);
  const [linkedId, setLinkedId] = useState<string>();
  const [focused, setFocused] = useState<string | null>(null);
  const [duplicate, setDuplicate] = useState<Duplicate | null>(null);
  const [autoDuplicate, setAutoDuplicate] = useState<Duplicate | null>(null);
  const [duplicateStats, setDuplicateStats] = useState<DuplicateStats>({});
  const [automatic, setAutomatic] = useState(false);
  const [markets, setMarkets] = useState<Market[]>([]);
  const [marketFilter, setMarketFilter] = useState("");
  const [events, setEvents] = useState<TrackerEvent[]>([]);
  const [analysis, setAnalysisResult] = useState<Analysis | null>(null);
  const [reviews, setReviews] = useState<ReviewDecisions>({});
  const [analysisRun, setAnalysisRun] = useState(0);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState<{ error: boolean; text: string }>();
  const [dirty, setDirty] = useState(false);
  const pending = useRef(false);

  async function run(label: string, action: () => Promise<void>) {
    if (pending.current) return;
    pending.current = true;
    setBusy(label);
    setMessage(undefined);
    try {
      await action();
    } catch (error) {
      if (error instanceof Error && "duplicate" in error && error.duplicate) setDuplicate(error.duplicate as Duplicate);
      setMessage({ error: true, text: error instanceof Error ? error.message : "Something went wrong." });
    } finally {
      pending.current = false;
      setBusy("");
    }
  }

  function notify(text: string) {
    setMessage({ error: false, text });
  }

  function setAnalysis(result: Analysis | null) {
    setAnalysisResult(result);
    setReviews({});
    if (result) setAnalysisRun((current) => current + 1);
  }

  function review(index: number, decision: ReviewDecision) {
    setReviews((current) => ({ ...current, [index]: decision }));
  }

  function applyProfile(current: Profile | null) {
    setProfile(current);
    setFacts(current?.facts.map(({ section, text }) => ({ section, text })) ?? []);
    setNeeds(current?.needs_sponsorship ?? "unsure");
    setAnalysis(null);
    setDirty(false);
  }

  function connect() {
    return run("Connecting…", async () => {
      const [health, current, saved, stats, configured] = await Promise.all([
        api.health(), api.profile(), api.jobs(), api.duplicateStats(), api.markets(),
      ]);
      setMode(health.mode);
      setModel(health.model);
      applyProfile(current);
      setJobs(saved);
      setDuplicateStats(stats);
      setMarkets(configured);
    });
  }

  useEffect(() => { void connect(); }, []);
  useEffect(() => {
    if (view !== "saved") return;
    let active = true;
    void api.duplicateStats(marketFilter).then((stats) => { if (active) setDuplicateStats(stats); }).catch(() => {});
    return () => { active = false; };
  }, [view, marketFilter]);
  useEffect(() => {
    if (view !== "saved") return;
    let active = true;
    const timer = window.setInterval(async () => {
      if (pending.current) return;
      try {
        const records = await api.jobs();
        if (active && !pending.current) setJobs((current) => JSON.stringify(current) === JSON.stringify(records) ? current : records);
      } catch {}
    }, 20_000);
    return () => { active = false; window.clearInterval(timer); };
  }, [view]);
  useEffect(() => {
    if (!focused) { setEvents([]); return; }
    let active = true;
    setEvents([]);
    void api.events(focused).then((entries) => { if (active) setEvents(entries); }).catch(() => {});
    return () => { active = false; };
  }, [focused, jobs]);

  useEffect(() => {
    if (!isExtension()) return;
    let scanNumber = 0;
    function scanCurrent() {
      const request = ++scanNumber;
      setAutoDuplicate(null);
      void chrome.runtime.sendMessage({ type: "jobfit-scan-current" }).then((result: Duplicate | null) => {
        if (request === scanNumber) setAutoDuplicate(result);
      }).catch(() => {});
    }
    const refresh = () => {
      void chrome.permissions.contains({ origins: boardPermissions }).then(setAutomatic);
      scanCurrent();
    };
    function receive(message: { type: string; tabId: number; result: Duplicate | null }) {
      if (message.type !== "jobfit-duplicate-result") return;
      void chrome.tabs.query({ active: true, currentWindow: true }).then(([tab]) => {
        if (tab?.id === message.tabId) setAutoDuplicate(message.result);
      });
    }
    chrome.runtime.onMessage.addListener(receive);
    chrome.tabs.onActivated.addListener(scanCurrent);
    chrome.permissions.onAdded.addListener(refresh);
    chrome.permissions.onRemoved.addListener(refresh);
    refresh();
    return () => {
      scanNumber++;
      chrome.runtime.onMessage.removeListener(receive);
      chrome.tabs.onActivated.removeListener(scanCurrent);
      chrome.permissions.onAdded.removeListener(refresh);
      chrome.permissions.onRemoved.removeListener(refresh);
    };
  }, []);

  function editJob(next: Job) {
    setJob(next);
    setAnalysis(null);
    setDuplicate(null);
  }

  function replace(record: SavedJob) {
    setJobs((current) => current.some(({ id }) => id === record.id)
      ? current.map((item) => item.id === record.id ? record : item)
      : [record, ...current]);
    setDuplicate((current) => current?.application?.id === record.id ? {
      ...current, result: current.result === "previously_saved" && record.applied_at ? "already_applied" : current.result,
      application: record,
    } : current);
    setAutoDuplicate((current) => current?.application?.id === record.id ? {
      ...current, result: current.result === "previously_saved" && record.applied_at ? "already_applied" : current.result,
      application: record,
    } : current);
  }

  function show(record: SavedJob) {
    replace(record);
    setFocused(record.id);
    if (marketFilter && marketFilter !== record.market_id) setMarketFilter("");
    setView("saved");
  }

  function openJob(record: SavedJob) {
    editJob(toJob(record));
    setLinkedId(record.id);
    setView("job");
  }

  function setStage(record: SavedJob, stage: Stage) {
    void run("Updating application…", async () => replace(await api.setStage(record.id, stage)));
  }

  function previousResume(record: SavedJob) {
    void run("Downloading previous resume…", async () => api.previousResume(record.id));
  }

  function markApplied(record: SavedJob) {
    if (record.application_packet?.state === "awaiting_confirmation" &&
        !window.confirm("Confirm that the employer accepted the application before recording it manually.")) return;
    void run("Recording application…", async () => replace(await api.markApplied(record.id)));
  }

  async function check(next: Job) {
    const result = await api.duplicate(next, true);
    setDuplicate(result);
    setDuplicateStats(await api.duplicateStats(marketFilter));
  }

  const linked = jobs.find((record) => record.id === linkedId) ?? jobs.find((record) => sameJob(job, record));
  const matching = linked && sameJob(job, linked) ? linked : undefined;
  const detection = duplicate ?? autoDuplicate;
  const connection = mode ? mode === "demo" ? "Demo mode" : "OpenAI mode" : busy ? "Connecting" : "Offline";
  return <div className="shell">
    <header className="brand">
      <div className="wordmark"><span className="logo" aria-hidden="true"><i /><i /><i /></span> JobFit <span>AI</span></div>
      <span className={"mode " + (mode ? "online" : "")}>{connection}</span>
    </header>
    <nav aria-label="JobFit navigation">
      {Object.entries(views).map(([key, name]) => <button key={key} disabled={Boolean(busy)}
        aria-current={view === key ? "page" : undefined} onClick={() => {
          setView(key as View);
          setMessage(undefined);
          if (key === "saved") void run("Refreshing dashboard…", async () => {
            const [records, stats] = await Promise.all([api.jobs(), api.duplicateStats(marketFilter)]);
            setJobs(records);
            setDuplicateStats(stats);
          });
        }}>
        {name}{key === "saved" && jobs.length > 0 && <span className="nav-count">{jobs.length}</span>}
      </button>)}
    </nav>
    <main>
      {(busy || message) && <div className={"notice " + (message?.error ? "error" : "")} role={message?.error ? "alert" : "status"}>
        {busy || message?.text}{!mode && !busy && <button onClick={connect}>Retry connection</button>}
      </div>}
      <fieldset disabled={Boolean(busy) || !mode}>
        {view === "profile" && <ProfileEditor
          mode={mode} facts={facts} needs={needs} saved={Boolean(profile)}
          onFacts={(next) => { setFacts(next); setDirty(true); }}
          onNeeds={(next) => { setNeeds(next); setDirty(true); }}
          onImport={(file) => void run("Reading resume…", async () => {
            if (dirty && !window.confirm("Replace your unsaved profile edits with this import?")) return;
            setFacts(await api.importResume(file));
            setDirty(true);
            notify("Draft imported. Review and confirm the entries below.");
          })}
          onSave={() => void run("Saving profile…", async () => {
            applyProfile(await api.saveProfile(facts, needs));
            notify("Profile confirmed and saved.");
          })}
          onDelete={() => {
            if (window.confirm("Delete your saved profile and discard all profile edits?")) void run("Deleting profile…", async () => {
              await api.deleteProfile();
              applyProfile(null);
              const [records, configured] = await Promise.all([api.jobs(), api.markets()]);
              setJobs(records);
              setMarkets(configured);
              setDuplicate(null);
              setAutoDuplicate(null);
              notify("Profile deleted.");
            });
          }}
        />}
        {view === "job" && isExtension() && <section className="card compact">
          <div><strong>Automatic duplicate checks</strong><p>Greenhouse, Lever, Ashby and Workday job pages.</p></div>
          <button onClick={() => void run("Updating board access…", async () => {
            const accepted = automatic ? await chrome.permissions.remove({ origins: boardPermissions })
              : await chrome.permissions.request({ origins: boardPermissions });
            if (accepted) setAutomatic(!automatic);
          })}>{automatic ? "Disable" : "Enable"}</button>
        </section>}
        {view === "job" && detection && <DuplicateNotice duplicate={detection}
          canReanalyze={Boolean(profile && detection.result !== "possible_duplicate" && detection.application)}
          canMerge={Boolean(matching && detection.application && matching.id !== detection.application.id && detection.result === "possible_duplicate")}
          onOpen={show} onStage={setStage} onResume={previousResume}
          onReanalyze={(record) => void run("Updating job snapshot…", async () => {
            const latest = duplicate ? job : await captureActiveJob();
            const updated = await api.updateJob(record.id, { ...toApplication(record), ...latest, notes: record.notes });
            replace(updated);
            openJob(updated);
            setAnalysis(await api.analyze(toJob(updated), updated.id));
            replace((await api.jobs()).find((item) => item.id === updated.id) ?? updated);
          })}
          onMerge={(other) => {
            if (matching && window.confirm("Merge the previous record into this application? The previous record will be removed.")) {
              void run("Merging applications…", async () => {
                const merged = await api.merge(matching.id, other.id);
                setJobs(await api.jobs());
                setAutoDuplicate(null);
                openJob(merged);
                notify("Applications merged.");
              });
            }
          }}
        />}
        {view === "job" && <JobWorkspace job={job} result={analysis} analysisRun={analysisRun} mode={mode} model={model} isSaved={Boolean(matching)} markets={markets}
          canUpdate={Boolean(linked) && !matching}
          profile={profile} onJob={editJob}
          onCapture={() => void run("Reading the active tab…", async () => {
            const next = await captureActiveJob();
            setLinkedId(undefined);
            editJob(next);
            await check(next);
            notify("Page captured. Review the description before analyzing.");
          })}
          onCheck={() => void run("Checking local applications…", async () => check(job))}
          onAnalyze={() => void run("Analyzing requirements…", async () => {
            if (!matching) await check(job);
            setAnalysis(await api.analyze(job, matching?.id));
            if (matching) {
              const records = await api.jobs();
              setJobs(records);
              if (records.find(({ id }) => id === matching.id)?.application_packet?.state === "draft_ready") {
                notify("An application draft is ready in Tracker.");
              }
            }
          })}
          onSave={() => void run("Saving job…", async () => {
            const saved = linked ? await api.updateJob(linked.id, { ...job, notes: linked.notes }) : await api.saveJob(job);
            replace(saved);
            setLinkedId(saved.id);
            setJob(toJob(saved));
            if (analysis) {
              await api.analyze(toJob(saved), saved.id);
              setJobs(await api.jobs());
            }
            notify("Job saved to your tracker.");
          })}
          onDiscover={() => void run("Recording discovery…", async () => {
            const saved = await api.saveJob(job, true);
            replace(saved);
            setLinkedId(saved.id);
            setJob(toJob(saved));
            if (analysis) {
              await api.analyze(toJob(saved), saved.id);
              setJobs(await api.jobs());
            }
            notify("Job recorded as discovered.");
          })}
          onApplied={matching && !matching.applied_at
            ? () => markApplied(matching) : undefined}
          reviews={reviews}
          onReview={review}
          onSkipRemaining={() => {
            if (!analysis) return;
            setReviews((current) => Object.fromEntries(analysis.findings.map((finding, index) =>
              [index, current[index] ?? skipFinding(finding)])));
          }}
          onConfirmEvidence={(index, fact, onSaved) => {
            if (!profile) return;
            void run("Saving confirmed evidence…", async () => {
              const result = await api.addEvidence(profile.revision, fact);
              setProfile(result.profile);
              if (result.profile.revision !== profile.revision) {
                const { section, text } = result.evidence;
                setFacts((current) => [...current, { section, text }]);
              }
              review(index, { included: result.evidence.id });
              onSaved();
              notify("Evidence saved to your profile and selected for this resume.");
            });
          }}
          onExport={() => {
            if (profile && analysis?.findings.every((_finding, index) => reviews[index])) void run("Preparing Word resume…", async () => {
              const { selected, omitted } = resumeSelections(reviews);
              await api.exportResume(profile.revision, selected, omitted, matching?.id);
              if (matching) setJobs(await api.jobs());
              notify("Word resume ready.");
            });
          }}
        />}
        {view === "markets" && <Markets markets={markets} onSave={(market) => void run("Saving market…", async () => {
          await api.saveMarket(market);
          setMarkets(await api.markets());
          setAnalysis(null);
          notify("Market preferences saved.");
        })} />}
        {view === "mail" && <EmailAgent records={jobs} onRecords={setJobs} />}
        {view === "saved" && <Dashboard records={recordsForMarket(jobs, marketFilter)} stats={duplicateStats} focused={focused}
          markets={markets} selectedMarket={marketFilter} events={events}
          onMarket={(next) => { setFocused(null); setMarketFilter(next); }}
          onFocus={setFocused} onStage={setStage} onOpen={(record) => {
            openJob(record);
            if ((record.intake_review === "pending" || record.application_packet?.state === "draft_ready") && profile) void run("Loading matching evidence…", async () => {
              setAnalysis(await api.analyze(toJob(record), record.id));
            });
          }} onResume={previousResume}
          onCsv={() => void run("Exporting CSV…", async () => api.exportCsv(marketFilter))}
          onMilestone={(record, kind) => void run("Recording activity…", async () => replace(await api.addEvent(record.id, kind)))}
          onApplied={markApplied}
          contacts={profile?.facts.filter(({ section }) => section === "contact") ?? []}
          profileRevision={profile?.revision}
          onDownloadDraft={(record) => void run("Downloading application draft…", async () => api.downloadApplicationDraft(record.id))}
          onApproveDraft={(record, resumeId) => void run("Approving application draft…", async () => {
            replace(await api.startApplication(record.id, resumeId));
            notify("Draft approved. Open the employer’s posting to finish the application.");
          })}
          onVerifyReceipt={(record) => void run("Verifying submission receipt…", async () => {
            if (!record.url) return;
            const receipt = await captureApplicationReceipt(record.url);
            replace(await api.confirmReceipt(record.id, receipt));
            notify("Receipt verified. Application recorded.");
          })}
          onPrefillForm={(record) => void run("Filling confirmed contact fields…", async () => {
            if (!record.url || !profile || profile.revision !== record.application_packet?.profile_revision) {
              throw new Error("The profile changed after this resume was prepared. Enter your contact details manually.");
            }
            const filled = await prefillApplication(record.url, contactFields(profile.facts));
            notify(filled === 1 ? "One contact field filled. Review the form before submitting." :
              "Contact fields filled. Review the form before submitting.");
          })}
          onCancelApplication={(record) => {
            if (!window.confirm("Reset this draft only if no application was submitted.")) return;
            void run("Resetting pending submission…", async () => replace(await api.cancelApplication(record.id)));
          }}
          onReviewIntake={(record) => void run("Completing workflow review…", async () => {
            replace(await api.reviewIntake(record.id));
            notify("Workflow review completed.");
          })}
          onUpdate={(record, fields) => void run("Saving application…", async () => {
            const updated = await api.updateJob(record.id, fields);
            replace(updated);
            if (linkedId === record.id) editJob(toJob(updated));
            notify("Application details saved.");
          })}
          onDelete={(record) => {
            if (window.confirm("Delete this application and its saved resume?")) void run("Deleting application…", async () => {
              await api.deleteJob(record.id);
              setJobs((current) => current.filter((item) => item.id !== record.id));
              if (linkedId === record.id) setLinkedId(undefined);
              setDuplicate(null);
              setAutoDuplicate(null);
              setFocused(null);
              notify("Application removed.");
            });
          }}
        />}
        <footer>
          <span>{mode === "demo" ? "Local Demo Mode" : "Local workspace"}</span>
          <button className="text-button danger" onClick={() => {
            if (window.confirm("Delete all saved jobs, the saved profile, and drafts from this workspace?")) void run("Deleting workspace data…", async () => {
              await api.deleteAll();
              applyProfile(null);
              setJobs([]);
              setMarkets(await api.markets());
              setMarketFilter("");
              setLinkedId(undefined);
              setFocused(null);
              setAutoDuplicate(null);
              setDuplicateStats({});
              editJob(blankJob);
              notify("Workspace data deleted.");
            });
          }}>Delete workspace data</button>
        </footer>
      </fieldset>
    </main>
  </div>;
}
