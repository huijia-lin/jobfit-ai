import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { contactFields, prefillApplication } from "./applicationForm";
import { captureApplicationReceipt } from "./applicationReceipt";
import { captureActiveJob } from "./capture";
import { DataHealth, needsAlertReview } from "./DataHealth";
import { Dashboard, toApplication, toJob, type DuplicateStats } from "./Dashboard";
import { DuplicateNotice } from "./DuplicateNotice";
import { EmailAgent } from "./EmailAgent";
import { H1BSettings } from "./H1B";
import { boardPermissions, isExtension } from "./jobBoards";
import { JobWorkspace } from "./JobWorkspace";
import { Markets } from "./Markets";
import { recordsForMarket } from "./marketMetrics";
import { ProfileEditor } from "./ProfileEditor";
import { resumeSelections, type ReviewDecision, type ReviewDecisions } from "./RequirementReview";
import { ScreeningSettings } from "./ScreeningSettings";
import type { Analysis, DataHealthReport, Duplicate, Fact, Job, Market, NeedsSponsorship, Profile, ResumeReviewDraft, SavedJob, ScreeningChoice, ScreeningPolicy,
  ScreeningView, Stage, TrackerEvent } from "./types";

const blankJob: Job = { title: "", company: "", description: "", url: null };
const views = { job: "Workspace", profile: "Profile", saved: "Tracker", markets: "Markets", mail: "Email Agent", health: "Data Health" };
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
  const [capturedUpdate, setCapturedUpdate] = useState<Job | null>(null);
  const [captureNeedsReview, setCaptureNeedsReview] = useState(false);
  const [resumeOnboarding, setResumeOnboarding] = useState(false);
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
  const [healthReport, setHealthReport] = useState<DataHealthReport>();
  const [screening, setScreening] = useState<ScreeningView | null>(null);
  const [screeningPolicy, setScreeningPolicy] = useState<ScreeningPolicy>();
  const [showReview, setShowReview] = useState(false);
  const [reviews, setReviews] = useState<ReviewDecisions>({});
  const [omitted, setOmitted] = useState<string[]>([]);
  const [reviewVersion, setReviewVersion] = useState<number>();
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

  function setAnalysis(result: Analysis | null, draft?: ResumeReviewDraft) {
    setAnalysisResult(result);
    setReviews(draft?.decisions ?? {});
    setOmitted(draft?.omitted_evidence_ids ?? []);
    setReviewVersion(draft?.version);
    if (result) setAnalysisRun((current) => current + 1);
  }

  function applyProfile(current: Profile | null) {
    setProfile(current);
    setFacts(current?.facts.map(({ section, text }) => ({ section, text })) ?? []);
    setNeeds(current?.needs_sponsorship ?? "unsure");
    setAnalysis(null);
    setScreening(null);
    setDirty(false);
  }

  function connect() {
    return run("Connecting…", async () => {
      const [health, current, saved, stats, configured, policy] = await Promise.all([
        api.health(), api.profile(), api.jobs(), api.duplicateStats(), api.markets(), api.screeningPolicy(),
      ]);
      setMode(health.mode);
      setModel(health.model);
      applyProfile(current);
      setJobs(saved);
      setDuplicateStats(stats);
      setMarkets(configured);
      setScreeningPolicy(policy);
    });
  }

  useEffect(() => { void connect(); }, []);
  useEffect(() => {
    if (!mode) return;
    let active = true;
    async function poll() {
      if (pending.current) return;
      try {
        const report = await api.dataHealth();
        if (active && !pending.current) setHealthReport(report);
      } catch {}
    }
    void poll();
    const timer = window.setInterval(poll, 30_000);
    return () => { active = false; window.clearInterval(timer); };
  }, [mode]);
  useEffect(() => {
    if (!showReview || !analysis) return;
    const review = document.getElementById("resume-review");
    review?.focus();
    setShowReview(false);
  }, [showReview, analysis]);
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
    setScreening(null);
    setDuplicate(null);
    setCapturedUpdate(null);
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
    setCaptureNeedsReview(false);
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
    return result;
  }

  const linked = jobs.find((record) => record.id === linkedId) ?? jobs.find((record) => sameJob(job, record));
  const matching = linked && sameJob(job, linked) ? linked : undefined;
  const detection = duplicate ?? autoDuplicate;

  function importProfile(file: File) {
    void run("Reading resume…", async () => {
      if (dirty && !window.confirm("Replace your unsaved profile edits with this import?")) return;
      setFacts(await api.importResume(file));
      setDirty(true);
      notify("Draft imported. Review and confirm the entries below.");
    });
  }

  async function persistReview(nextReviews: ReviewDecisions, removed: string[], revision = profile?.revision) {
    setReviews(nextReviews);
    setOmitted(removed);
    if (matching && revision && analysis?.review_key && reviewVersion !== undefined) {
      try {
        const draft = await api.saveResumeReview(matching.id, {
          analysis_key: analysis.review_key, profile_revision: revision, version: reviewVersion,
          decisions: nextReviews, omitted_evidence_ids: removed,
        });
        setReviewVersion(draft.version);
      } catch (error) {
        setReviews(reviews);
        setOmitted(omitted);
        throw error;
      }
    }
  }

  function review(index: number, decision: ReviewDecision) {
    void run("Saving resume review…", () => persistReview({ ...reviews, [index]: decision }, omitted));
  }

  async function screenCaptured(posting: Job, canAnalyze: boolean) {
    const record = linkExactDuplicate(await check(posting), posting);
    if (record) {
      if (canAnalyze) await restoreTrackedWorkspace(record, false);
      if (posting.description.trim() !== record.description.trim()) {
        notify("Opened the saved record. Use Update snapshot & reanalyze to review the latest posting text.");
      }
      return;
    }
    if (canAnalyze) setScreening(await api.quickScreen(posting));
    else notify("Posting captured. Import your resume to see Quick Fit.");
  }

  function linkExactDuplicate(result: Duplicate, posting: Job): SavedJob | undefined {
    const record = result.application;
    if (!record || !["already_applied", "previously_saved"].includes(result.result)) return;
    replace(record);
    setLinkedId(record.id);
    setJob(toJob(record));
    setCapturedUpdate(posting.description.trim() !== record.description.trim() ? posting : null);
    setAnalysis(null);
    setScreening(null);
    return record;
  }

  async function restoreTrackedWorkspace(record: SavedJob, fillMissingAnalysis: boolean) {
    if (!profile) return;
    const [review, prior] = await Promise.all([api.resumeReview(record.id), latestScreening(record)]);
    if (review?.draft.profile_revision === profile.revision) {
      setAnalysis(review.analysis, review.draft);
    } else if (fillMissingAnalysis && (record.intake_review === "pending" || record.application_packet?.state === "draft_ready")) {
      await analyzePosting(toJob(record), record);
      return;
    }
    if (prior) setScreening(prior);
    else await quickPosting(toJob(record), record);
  }

  async function analyzeCurrentPosting() {
    const record = matching ?? (linked ? undefined : linkExactDuplicate(await check(job), job));
    await analyzePosting(record ? toJob(record) : job, record);
  }

  async function latestScreening(record: SavedJob): Promise<ScreeningView | null> {
    const [latest] = await api.latestScreening(record.id);
    return latest && sameJob(toJob(record), latest.snapshot.posting) ? {
      result: latest.snapshot.result, snapshot_id: latest.snapshot.id, decision: latest.decisions[0] ?? null,
      stale: latest.is_current === false,
    } : null;
  }

  async function refreshWorkspaceRecord(id: string): Promise<SavedJob> {
    const records = await api.jobs();
    const record = records.find((item) => item.id === id);
    if (!record) throw new Error("This posting was removed from Tracker.");
    setJobs(records);
    replace(record);
    setLinkedId(record.id);
    setJob(toJob(record));
    return record;
  }

  async function quickPosting(posting: Job, record?: SavedJob) {
    const screened = await api.quickScreen(posting, record?.id);
    if (record) {
      const refreshed = await refreshWorkspaceRecord(record.id);
      if (!sameJob(record, refreshed)) setAnalysis(null);
    }
    setScreening(screened);
  }

  async function analyzePosting(posting: Job, record?: SavedJob) {
    const analyzed = await api.analyze(posting, record?.id);
    const refreshed = record ? await refreshWorkspaceRecord(record.id) : undefined;
    const review = refreshed ? await api.resumeReview(refreshed.id) : null;
    setAnalysis(analyzed, review?.draft.analysis_key === analyzed.review_key ? review.draft : undefined);
    if (analyzed.screening) {
      setScreening(refreshed ? await latestScreening(refreshed) : { result: analyzed.screening, snapshot_id: null, decision: null });
    }
  }

  async function saveWorkspace(discovered = false) {
    const saved = matching ? !discovered && matching.stage === "discovered" ? await api.setStage(matching.id, "saved") : matching
      : linked ? await api.updateJob(linked.id, { ...job, notes: linked.notes }) : await api.saveJob(job, discovered);
    replace(saved);
    setLinkedId(saved.id);
    setJob(toJob(saved));
    return saved;
  }

  async function attachScreening(record: SavedJob) {
    if (!screening || (screening.snapshot_id && matching?.id === record.id)) return screening;
    if (analysis?.screening) {
      const scored = await api.analyze(toJob(record), record.id);
      const stored = await api.resumeReview(record.id);
      if (stored?.draft.analysis_key === scored.review_key) {
        const decisions = Object.fromEntries(scored.findings.flatMap((item, index) => {
          const before = analysis.findings.findIndex((prior) => prior.job_quote === item.job_quote && prior.label === item.label);
          return reviews[before] !== undefined ? [[index, reviews[before]]] : [];
        }));
        const draft = Object.keys(decisions).length || omitted.length
          ? await api.saveResumeReview(record.id, { ...stored.draft, decisions, omitted_evidence_ids: omitted }) : stored.draft;
        setAnalysis(scored, draft);
      }
      const latest = await latestScreening(record);
      setScreening(latest);
      setJobs(await api.jobs());
      return latest;
    }
    const attached = await api.quickScreen(toJob(record), record.id);
    setScreening(attached);
    return attached;
  }

  function decideScreening(decision: ScreeningChoice, reason: string) {
    void run("Recording your decision…", async () => {
      const record = await saveWorkspace(true);
      const attached = await attachScreening(record);
      if (!attached?.snapshot_id) throw new Error("Run Quick Fit again for this saved posting.");
      const chosen = await api.screeningDecision(record.id, attached.snapshot_id, decision, reason);
      setScreening({ ...attached, decision: chosen });
      notify("Your decision is saved in Tracker.");
    });
  }

  function markWorkspaceApplied() {
    if (matching) { markApplied(matching); return; }
    if (!window.confirm("Has the employer confirmed your application?")) return;
    void run("Recording application…", async () => {
      const record = await saveWorkspace(true);
      await attachScreening(record);
      replace(await api.markApplied(record.id));
      notify("Application recorded.");
    });
  }

  const connection = mode ? mode === "demo" ? "Demo mode" : "OpenAI mode" : busy ? "Connecting" : "Offline";
  const openAlerts = healthReport?.alerts.filter(needsAlertReview).length ?? 0;
  function refreshHealth() {
    void run("Refreshing Data Health…", async () => setHealthReport(await api.dataHealth()));
  }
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
          if (key === "health") refreshHealth();
          if (key === "saved") void run("Refreshing dashboard…", async () => {
            const [records, stats] = await Promise.all([api.jobs(), api.duplicateStats(marketFilter)]);
            setJobs(records);
            setDuplicateStats(stats);
          });
        }}>
        {name}{key === "saved" && jobs.length > 0 && <span className="nav-count">{jobs.length}</span>}
        {key === "health" && openAlerts > 0 && <span className="nav-count health-count" aria-label={openAlerts + " alerts"}>{openAlerts}</span>}
      </button>)}
    </nav>
    <main>
      {(busy || message) && <div className={"notice " + (message?.error ? "error" : "")} role={message?.error ? "alert" : "status"}>
        {busy || message?.text}{!mode && !busy && <button onClick={connect}>Retry connection</button>}
      </div>}
      {!mode && !busy && <details className="card posting-details offline-setup">
        <summary>Start the local JobFit backend</summary>
        <p className="hint">In Terminal, open the JobFit project folder. Run these commands, then choose Retry connection.</p>
        <pre>{"cd backend\n.venv/bin/python -m uvicorn jobfit.main:create_app --factory --host 127.0.0.1 --port 8000"}</pre>
        <p className="hint">For a fresh installation, start with the Quick start section in the project README.</p>
      </details>}
      <fieldset disabled={Boolean(busy) || !mode}>
        {view === "profile" && <ProfileEditor
          mode={mode} facts={facts} needs={needs} saved={Boolean(profile)}
          onFacts={(next) => { setFacts(next); setDirty(true); }}
          onNeeds={(next) => { setNeeds(next); setDirty(true); }}
          onImport={importProfile}
          onSave={() => void run("Saving profile…", async () => {
            const saved = await api.saveProfile(facts, needs);
            applyProfile(saved);
            const ready = job.title.trim() && job.description.trim().length >= 30;
            if (resumeOnboarding || (!profile && ready)) {
              setView("job");
              setResumeOnboarding(false);
              if (ready && !captureNeedsReview) await quickPosting(job, matching);
            }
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
            const capture = duplicate ? null : await captureActiveJob();
            if (capture?.needsReview) throw new Error("Read and confirm the posting in Workspace before updating the saved record.");
            const latest = capture?.posting ?? capturedUpdate ?? job;
            const updated = await api.updateJob(record.id, { ...toApplication(record), ...latest, notes: record.notes });
            replace(updated);
            openJob(updated);
            await analyzePosting(toJob(updated), updated);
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
        {view === "job" && <JobWorkspace job={job} result={analysis} screening={screening} analysisRun={analysisRun} mode={mode} model={model}
          isSaved={Boolean(matching && matching.stage !== "discovered")} markets={markets}
          canUpdate={Boolean(linked) && !matching}
          captureNeedsReview={captureNeedsReview}
          onConfirmCapture={() => void run("Checking the confirmed posting…", async () => {
            await screenCaptured(job, Boolean(profile));
            setCaptureNeedsReview(false);
          })}
          onDiscardCapture={() => { setCaptureNeedsReview(false); setLinkedId(undefined); setAutoDuplicate(null); editJob(blankJob); }}
          onStartProfile={(file) => { setResumeOnboarding(true); setView("profile"); if (file) importProfile(file); }}
          profile={profile} onJob={editJob}
          onCapture={() => void run("Reading the active tab…", async () => {
            const { posting, needsReview } = await captureActiveJob();
            setLinkedId(undefined);
            setAutoDuplicate(null);
            editJob(posting);
            setCaptureNeedsReview(needsReview);
            if (!needsReview) await screenCaptured(posting, Boolean(profile));
          })}
          onQuick={() => void run("Checking fit locally…", async () => {
            if (linked) await quickPosting(job, matching);
            else await screenCaptured(job, Boolean(profile));
          })}
          onCheck={() => void run("Checking local applications…", async () => {
            const result = await check(job);
            if (linked && !matching) return;
            const record = linkExactDuplicate(result, job);
            if (record) await restoreTrackedWorkspace(record, false);
          })}
          onAnalyze={() => void run("Analyzing requirements…", analyzeCurrentPosting)}
          onTailor={() => void run("Opening resume review…", async () => {
            if (!analysis) await analyzeCurrentPosting();
            setShowReview(true);
          })}
          onSave={() => void run("Saving job…", async () => {
            await attachScreening(await saveWorkspace());
            notify("Job saved to your tracker.");
          })}
          onDiscover={() => void run("Recording discovery…", async () => {
            await attachScreening(await saveWorkspace(true));
            notify("Job recorded as discovered.");
          })}
          onApplied={matching?.applied_at ? undefined : markWorkspaceApplied}
          onDecision={decideScreening}
          reviews={reviews}
          reviewStored={reviewVersion !== undefined}
          omitted={omitted}
          onOmitEntry={(id) => void run("Saving resume preview…", () => {
            if (omitted.includes(id)) return persistReview(reviews, omitted.filter((entry) => entry !== id));
            return persistReview(reviews, [...omitted, id]);
          })}
          onReview={review}
          onSkipRemaining={() => {
            if (!analysis) return;
            void run("Saving resume review…", () => persistReview(Object.fromEntries(analysis.findings.map((_finding, index) =>
              [index, reviews[index] ?? null])), omitted));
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
              await persistReview({ ...reviews, [index]: result.evidence.id }, omitted.filter((id) => id !== result.evidence.id), result.profile.revision);
              onSaved();
              notify("Evidence saved to your profile and selected for this resume.");
            });
          }}
          onExport={() => {
            if (profile && analysis?.findings.every((_finding, index) => reviews[index] !== undefined)) void run("Preparing Word resume…", async () => {
              const review = matching && analysis.review_key && reviewVersion !== undefined
                ? { analysis_key: analysis.review_key, version: reviewVersion } : undefined;
              await api.exportResume(profile.revision, resumeSelections(reviews).filter((id) => !omitted.includes(id)), omitted, matching?.id, review);
              if (matching) setJobs(await api.jobs());
              notify("Word resume ready.");
            });
          }}
        />}
        {view === "markets" && <>
          <H1BSettings />
          {screeningPolicy && <ScreeningSettings policy={screeningPolicy} onSave={(policy) => void run("Saving screening settings…", async () => {
            setScreeningPolicy(await api.saveScreeningPolicy(policy));
            setScreening(null);
            setAnalysis(null);
            notify("Screening settings saved.");
          })} />}
          <Markets markets={markets} onSave={(market) => void run("Saving market…", async () => {
          await api.saveMarket(market);
          setMarkets(await api.markets());
          setAnalysis(null);
          setScreening(null);
          notify("Market preferences saved.");
          })} />
        </>}
        {view === "mail" && <EmailAgent records={jobs} onRecords={setJobs} />}
        {view === "health" && <DataHealth report={healthReport} onRefresh={refreshHealth}
          onDatasets={() => setView("markets")}
          onFeedback={(id, state) => void run("Saving alert feedback…", async () => {
            const updated = await api.alertFeedback(id, state);
            setHealthReport((report) => report && { ...report, alerts: report.alerts.map((alert) => alert.id === id ? updated : alert) });
          })}
          onOpenJob={(id) => void run("Opening Tracker record…", async () => {
            const record = (await api.jobs()).find((job) => job.id === id);
            if (!record) throw new Error("This Tracker record was removed.");
            show(record);
          })} />}
        {view === "saved" && <Dashboard records={recordsForMarket(jobs, marketFilter)} stats={duplicateStats} focused={focused}
          markets={markets} selectedMarket={marketFilter} events={events}
          onMarket={(next) => { setFocused(null); setMarketFilter(next); }}
          onFocus={setFocused} onStage={setStage} onOpen={(record, focusReview) => {
            openJob(record);
            if (profile) void run("Opening screening…", async () => {
              await restoreTrackedWorkspace(record, true);
              if (focusReview) setShowReview(true);
            });
          }} onResume={previousResume}
          onCsv={(family, level) => void run("Exporting CSV…", async () => api.exportCsv(marketFilter, family, level))}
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
              setCaptureNeedsReview(false);
              setResumeOnboarding(false);
              setFocused(null);
              notify("Application removed.");
            });
          }}
        />}
        <footer>
          <span>{mode === "demo" ? "Local Demo Mode" : "Local workspace"}</span>
          <button className="text-button danger" onClick={() => {
            if (window.confirm("Delete workspace data including saved jobs, the profile, drafts, and alert history?")) void run("Deleting workspace data…", async () => {
              await api.deleteAll();
              applyProfile(null);
              setJobs([]);
              setMarkets(await api.markets());
              setScreeningPolicy(await api.screeningPolicy());
              setMarketFilter("");
              setLinkedId(undefined);
              setFocused(null);
              setAutoDuplicate(null);
              setDuplicateStats({});
              setHealthReport(await api.dataHealth());
              editJob(blankJob);
              notify("Workspace data deleted.");
            });
          }}>Delete workspace data</button>
        </footer>
      </fieldset>
    </main>
  </div>;
}
