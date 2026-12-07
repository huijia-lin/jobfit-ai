from datetime import UTC, datetime, timedelta
from io import BytesIO

from docx import Document
from fastapi.testclient import TestClient
from pytest import approx

from jobfit.experiments import ExperimentReport, Observation, summarize
from jobfit.main import create_app
from jobfit.store import Store

CONSENT = {"confirmed_eligible_and_intend_to_apply": True}


def save(client, corpus, number=101, **fields):
    job = {**corpus["jobs"][0]["job"], "requisition_id": f"EX-{number}",
           "url": f"https://example.test/jobs/{number}", **fields}
    response = client.post("/api/jobs", json=job)
    assert response.status_code == 201, response.text
    return job, f"/api/jobs/{response.json()['id']}"


def test_assignment_export_and_actual_resume_attestation(client, corpus, confirmed, settings, monkeypatch):
    monkeypatch.setattr("jobfit.experiments.randbelow", lambda _: 1)
    job, path = save(client, corpus, category="analytics")
    experiment = path + "/resume-experiment"
    assert client.get(experiment).json() is None
    assert client.post(experiment, json={}).status_code == 422
    enrolled = client.post(experiment, json=CONSENT)
    assert enrolled.status_code == 200, enrolled.text
    assignment = enrolled.json()
    assert assignment["arm"] == "tailored" and assignment["category"] == "analytics"
    assert client.post(experiment, json=CONSENT).json() == assignment
    generic = client.get(experiment + "/generic-resume")
    assert generic.status_code == 200
    doc = Document(BytesIO(generic.content))
    assert all(fact["text"] in {p.text for p in doc.paragraphs} for fact in confirmed["facts"])
    assert "jobfit-generic-resume.docx" in generic.headers["content-disposition"]
    record = client.get("/api/jobs").json()[0]
    assert record["applied_at"] is None and record["resume_id"] is None
    submit = experiment + "/submission"
    assert client.post(submit, json={"variant": "generic"}).status_code == 409
    assert client.put(path, json={**job, "requisition_id": "DIFFERENT"}).status_code == 409

    client.post(path + "/applied").raise_for_status()
    snapshot = client.get(path + "/snapshots").json()[0]
    assert snapshot["experiment_group"] == "tailored" and snapshot["resume_id"] is None
    generic_id = assignment["generic_resume_id"]
    assert client.post(submit, json={"variant": "tailored", "resume_id": generic_id}).status_code == 409
    reported = client.post(submit, json={"variant": "generic", "resume_id": generic_id})
    assert reported.status_code == 200, reported.text
    assert reported.json()["submission"]["resume_id"] == generic_id
    assert reported.json()["arm"] == "tailored"

    with TestClient(create_app(settings), base_url="http://127.0.0.1") as reopened:
        assert reopened.get(experiment).json() == reported.json()
        assert reopened.post(submit, json={"variant": "generic", "resume_id": generic_id}).json() == reported.json()
        corrected = reopened.post(submit, json={"variant": "unknown"}).json()
        assert corrected["submission"]["variant"] == "unknown"
        assert reopened.get(path + "/snapshots").json()[0] == snapshot
        reopened.delete(path).raise_for_status()
        assert reopened.get(experiment).status_code == 404
        assert reopened.get(experiment + "/generic-resume").status_code == 404
    with Store(settings.database_path).connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM resume_experiment_submissions").fetchone()[0] == 0


def test_enrollment_guards_and_report_market(client, corpus, confirmed):
    _, prior = save(client, corpus, 201)
    _, eligible = save(client, corpus, 202)
    assert client.post(prior + "/applied").status_code == 200
    assert client.post(prior + "/resume-experiment", json=CONSENT).status_code == 409
    assignment = client.post(eligible + "/resume-experiment", json=CONSENT).json()
    report = "/api/experiments/resume-strategy"
    counts = ExperimentReport.model_validate(client.get(report).json())
    assert sum(arm.pending for arm in counts.arms) == 1
    assert counts.lift is None
    selected = client.get(report, params={"market_id": assignment["market_id"]}).json()
    assert sum(arm["enrolled"] for arm in selected["arms"]) == 1
    separate = client.get(report, params={"market_id": "other-market"}).json()
    assert sum(arm["enrolled"] for arm in separate["arms"]) == 0
    merge = client.post(eligible + "/merge", json={"confirmed": True, "duplicate_id": prior.rsplit("/", 1)[1]})
    assert merge.status_code == 409

    # The Tracker permits a possible duplicate to remain separate after a conflicting requisition ID.
    _, alias = save(client, corpus, 203, url="https://example.test/jobs/202?utm_source=alias")
    assert client.post(alias + "/resume-experiment", json=CONSENT).status_code == 409


def test_report_counts_all_mature_assignments_and_deduplicates_events(client, corpus, confirmed, settings, monkeypatch):
    monkeypatch.setattr("jobfit.experiments.randbelow", lambda _: 1)
    _, path = save(client, corpus, 305)
    identifier = path.rsplit("/", 1)[1]
    client.post(path + "/resume-experiment", json=CONSENT).raise_for_status()
    client.post(path + "/applied").raise_for_status()
    for _ in range(2):
        client.post(path + "/events", json={"kind": "interview_invited"}).raise_for_status()
    now = datetime.now(UTC)
    with Store(settings.database_path).connect(write=True) as connection:
        connection.execute("UPDATE resume_experiment_assignments SET assigned_at = ?", ((now - timedelta(days=41)).isoformat(),))
        connection.execute("UPDATE applications SET payload = json_set(payload, '$.applied_at', ?) WHERE id = ?",
                           ((now - timedelta(days=40)).isoformat(), identifier))
        connection.execute("UPDATE application_events SET occurred_at = ? WHERE kind = 'interview_invited'",
                           ((now - timedelta(days=38)).isoformat(),))
    report = ExperimentReport.model_validate(client.get("/api/experiments/resume-strategy").json())
    tailored = report.arms[1]
    assert (tailored.interviews, tailored.matured, tailored.submitted, tailored.unknown_submitted_variant) == (1, 1, 1, 1)
    assert tailored.interview_rate == 1 and report.lift is None


def test_manually_applied_experiment_can_attest_prepared_resume(client, corpus, confirmed):
    job, path = save(client, corpus, 401, **{
        key: value for key, value in corpus["jobs"][1]["job"].items() if key not in {"url", "requisition_id", "description"}
    }, description="Responsibilities\nBuild internal reports.\nRequired skills\nPython and SQL\nVisa sponsorship is available.")
    identifier = path.rsplit("/", 1)[1]
    client.post(path + "/resume-experiment", json=CONSENT).raise_for_status()
    client.post(f"/api/analysis?application_id={identifier}", json=job).raise_for_status()
    record = next(item for item in client.get("/api/jobs").json() if item["id"] == identifier)
    prepared_id = record["application_packet"]["resume_id"]
    client.get(path + "/application-draft").raise_for_status()
    applied = client.post(path + "/applied").json()
    assert applied["application_packet"] is None and applied["resume_id"] is None
    reported = client.post(path + "/resume-experiment/submission", json={"variant": "tailored", "resume_id": prepared_id})
    assert reported.status_code == 200, reported.text
    assert reported.json()["submission"]["resume_id"] == prepared_id


def test_itt_window_and_interval():
    now = datetime.now(UTC)
    mature = now - timedelta(days=31)
    applied = mature + timedelta(days=1)
    observed = [
        Observation("generic", mature, applied, applied + timedelta(days=1), "tailored"),
        Observation("generic", mature, None, None),
        Observation("tailored", mature, applied, applied + timedelta(days=1), "tailored"),
        Observation("tailored", mature, applied, mature + timedelta(days=30), None),
        Observation("tailored", mature, applied, now, "tailored"),
        Observation("tailored", mature, applied, mature, "generic"),
        Observation("tailored", now, None, None),
    ]
    result = summarize(observed, now)
    generic, tailored = result.arms
    assert (generic.submitted, generic.followed_assignment, generic.interviews, generic.matured) == (1, 0, 1, 2)
    assert (tailored.submitted, tailored.followed_assignment, tailored.interviews, tailored.matured) == (4, 2, 2, 4)
    assert tailored.pending == 1 and result.lift == approx(0)
    assert result.confidence_interval[0] < 0 < result.confidence_interval[1]
    assert summarize([], now).confidence_interval is None
