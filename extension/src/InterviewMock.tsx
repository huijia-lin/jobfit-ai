import { useState } from "react";
import { api } from "./api";
import { MockVoiceAnswer } from "./MockVoiceAnswer";
import type { AnswerFeedback, MockInterview } from "./types";

const relevance = {
  same_company_role: "Same company and role",
  same_company_other_role: "Same company · different role",
  similar_role: "Similar role · different or unverified employer",
};
const categoryLabels = { technical: "Technical", behavioral: "Behavioral", case: "Business case", format: "Format rehearsal" };
const siteNames: Record<string, string> = {
  "reddit.com": "Reddit", "glassdoor.com": "Glassdoor", "1point3acres.com": "1Point3Acres",
};

function sourceSite(url: string) {
  return siteNames[new URL(url).hostname.replace(/^www\./, "")] ?? "Source";
}

function MockSession({ mock, applicationId, roundId }: { mock: MockInterview; applicationId: string; roundId: string }) {
  const [position, setPosition] = useState(0);
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [review, setReview] = useState(false);
  const [ratings, setRatings] = useState<Record<number, { answer: string; feedback: AnswerFeedback }>>({});
  const [scoring, setScoring] = useState(false);
  const [error, setError] = useState("");
  const question = mock.questions[position];
  if (!question) {
    const count = Object.values(answers).filter((answer) => answer.trim()).length;
    const graded = Object.entries(ratings).flatMap(([key, rating]) =>
      rating.answer === answers[Number(key)]?.trim() && rating.feedback.score !== null ? [rating.feedback.score] : [],
    );
    const mean = graded.length ? Math.round(graded.reduce((total, point) => total + point, 0) / graded.length) : null;
    return <div className="prep-question">
      <h4>Mock interview complete</h4>
      <p>{count} of {mock.questions.length} questions have private draft answers.</p>
      {mean !== null && <p><strong>{mean}/100</strong> average on {graded.length} scored answers.</p>}
      <button onClick={() => { setPosition(0); setReview(false); }}>Review questions again</button>
    </div>;
  }
  const answer = answers[position]?.trim() ?? "";
  const rating = ratings[position]?.answer === answer ? ratings[position].feedback : null;
  const report = mock.research?.reports.find((entry) => entry.url === question.report_url);
  async function scoreAnswer() {
    setScoring(true);
    setError("");
    try {
      const feedback = await api.scoreMockAnswer(applicationId, roundId, question.id, answer);
      setRatings((current) => ({ ...current, [position]: { answer, feedback } }));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not score this answer.");
    } finally {
      setScoring(false);
    }
  }

  function advance(index: number) {
    setError("");
    setPosition(index);
    setReview(false);
  }

  return <div className="prep-question">
    <p className="hint">Question {position + 1} of {mock.questions.length} · {categoryLabels[question.category]}</p>
    <p><strong>{question.prompt}</strong></p>
    {question.jd_quote && <details><summary>Job description basis</summary><blockquote>{question.jd_quote}</blockquote></details>}
    {report && <p className="hint">Inspired by a candidate-reported theme on <a target="_blank" rel="noreferrer"
      href={report.url}>{sourceSite(report.url)}</a>.</p>}
    {mock.feedback_available && <MockVoiceAnswer key={question.id}
      transcribe={(audio) => api.transcribeMockAnswer(applicationId, roundId, audio)}
      onTranscript={(text) => setAnswers((current) => ({
        ...current, [position]: [current[position], text].filter(Boolean).join("\n").slice(0, 8000),
      }))} />}
    <label className="field">Your practice answer (optional)
      <textarea rows={4} maxLength={8000} value={answers[position] ?? ""}
        onChange={(event) => setAnswers({ ...answers, [position]: event.target.value })} />
      <small>Draft answers stay in this session.</small>
    </label>
    <button type="button" className="prep-extra" aria-expanded={review} onClick={() => setReview(!review)}>
      {review ? "Hide answer checklist" : "Show answer checklist"}
    </button>
    {review && <p>{question.rubric}</p>}
    {mock.feedback_available && <div className="prep-feedback">
      <p className="hint">Scoring sends the answer text, question and rubric to OpenAI for practice feedback.</p>
      <button type="button" disabled={!answer || scoring || Boolean(rating)} onClick={() => void scoreAnswer()}>Score answer</button>
      {scoring && <p className="hint" role="status">Scoring answer…</p>}
      {error && <p role="alert" className="error">{error}</p>}
      {rating && <AnswerScore feedback={rating} />}
    </div>}
    {!mock.feedback_available && <p className="hint">OpenAI mode enables voice transcription and scored feedback.</p>}
    <div className="actions">
      <button type="button" disabled={position === 0 || scoring} onClick={() => advance(position - 1)}>Previous question</button>
      <button type="button" className="primary" disabled={scoring} onClick={() => advance(position + 1)}>
        {position + 1 === mock.questions.length ? "Finish mock interview" : "Next question"}
      </button>
    </div>
  </div>;
}

function AnswerScore({ feedback }: { feedback: AnswerFeedback }) {
  return <div aria-live="polite">
    <p><strong>{feedback.score === null ? "More detail needed to score" : `Practice score · ${feedback.score}/100`}</strong></p>
    {feedback.dimensions && <dl>{Object.entries(feedback.dimensions).map(([name, item]) => <div key={name}>
      <dt>{name[0].toUpperCase() + name.slice(1)} · {item.points}/5</dt>
      <dd>{item.feedback}</dd>
      {item.quote && <dd><blockquote>{item.quote}</blockquote></dd>}
    </div>)}</dl>}
    <p><strong>Try next</strong> · {feedback.next_step}</p>
  </div>;
}

export function InterviewMock({ applicationId, roundId }: { applicationId: string; roundId: string }) {
  const [mock, setMock] = useState<MockInterview>();
  const [working, setWorking] = useState("");
  const [error, setError] = useState("");
  const [runningMock, setRunningMock] = useState(false);

  async function run(label: string, action: () => Promise<MockInterview>) {
    setWorking(label);
    setError("");
    try {
      setMock(await action());
      setRunningMock(false);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not load interview research.");
    } finally {
      setWorking("");
    }
  }

  const open = () => void run("Loading mock interview…", () => api.mockInterview(applicationId, roundId));
  return <details className="prep-mock" onToggle={(event) => {
    if (!event.currentTarget.open) setRunningMock(false);
    else if (!mock && !working && !error) open();
  }}>
    <summary>Interview research & mock</summary>
    {working && <p role="status" className="hint">{working}</p>}
    {error && <p role="alert" className="error">{error}</p>}
    {!mock && error && <button type="button" disabled={Boolean(working)} onClick={open}>Retry</button>}
    {mock && <>
      {mock.search_available
        ? <p className="hint">Search public Reddit, Glassdoor and 1Point3Acres interview reports. OpenAI receives the
          company, role, round type, format and selected JD skill labels.</p>
        : <p className="hint">OpenAI mode enables public interview research. You can start a JD-based mock now.</p>}
      <div className="actions">
        {mock.search_available && !runningMock && <button type="button" disabled={Boolean(working)}
          onClick={() => void run("Researching public interview reports…", () =>
            api.researchInterview(applicationId, roundId, Boolean(mock.research)))}>
          {mock.research ? "Refresh public research" : "Search public interview reports"}
        </button>}
        {!runningMock && <button type="button" className="primary" disabled={Boolean(working)}
          onClick={() => setRunningMock(true)}>Start mock interview</button>}
        {runningMock && <button type="button" onClick={() => {
          if (window.confirm("End this mock interview and clear the practice drafts?")) setRunningMock(false);
        }}>End practice session</button>}
      </div>
      {runningMock ? <MockSession mock={mock} applicationId={applicationId} roundId={roundId} /> : mock.research && <div>
        <h3>Candidate-reported themes</h3>
        <p className="hint">Retrieved {new Date(mock.research.retrieved_at).toLocaleDateString()} ·
          Reports reflect individual experiences. Mock questions are generated exercises.</p>
        {mock.research.reports.length === 0 && <p>No usable public reports were returned. The mock uses the saved JD.</p>}
        {mock.research.reports.map((report) => <article key={report.url} className="prep-question">
          <span className="hint">{relevance[report.relevance]}{report.reported_date && " · " + report.reported_date}</span>
          <p><strong>{report.topic}</strong></p><p>{report.summary}</p>
          <a href={report.url} target="_blank" rel="noreferrer">{sourceSite(report.url)} · {report.title}</a>
        </article>)}
        <button type="button" className="prep-extra" disabled={Boolean(working)} onClick={() => {
          if (window.confirm("Delete saved research from this interview round?")) {
            void run("Deleting saved research…", async () => {
              await api.deleteInterviewResearch(applicationId, roundId);
              return api.mockInterview(applicationId, roundId);
            });
          }
        }}>Delete saved research</button>
      </div>}
    </>}
  </details>;
}
