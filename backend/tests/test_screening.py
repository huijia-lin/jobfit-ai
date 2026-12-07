import re
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from jobfit.llm import OpenAILLM
from jobfit.main import create_app
from jobfit.matching import sponsorship
from jobfit.models import Evidence, Finding, Job, Profile, ScreeningPolicy
from jobfit.screening import screen


def profile(client, *entries, needs="no"):
    response = client.put("/api/profile", json={
        "confirmed": True, "needs_sponsorship": needs,
        "facts": [{"section": "experience", "text": entry} for entry in entries],
    })
    assert response.status_code == 200, response.text
    return response.json()


def posting(description, **extra):
    return {"title": "Synthetic Analyst", "company": "Synthetic Operations",
            "requisition_id": "SYNTH-22", "description": description, **extra}


def quick(client, job, app_id=None):
    response = client.post("/api/screening", json=job, params={"application_id": app_id} if app_id else {})
    assert response.status_code == 200, response.text
    return response.json()


def test_quick_screen_is_local_and_keeps_unsupported_material_unknown(client, provider):
    confirmed = profile(client, "Built reports in SQL.")
    job = posting("Minimum qualifications\nSQL\nRust is required.\nTableau is advantageous.\nClick Apply Now to upload your resume.")
    result = quick(client, job)
    assert result["snapshot_id"] is None
    assert client.get("/api/jobs").json() == []
    assert provider.calls == 0
    assert result == quick(client, job)
    result = result["result"]
    assert result["eligibility"] == "eligible"
    assert result["score"] is None
    assert result["possible_score"] == [2.56, 5]
    assert result["evidence_coverage"] == 39
    assert result["recommendation"] == "verify_first"
    items = {item["label"]: item for item in result["requirements"]}
    assert items["SQL"]["evidence_ids"] == [confirmed["facts"][0]["id"]]
    assert items["Rust"]["importance"] == "mandatory" and items["Rust"]["status"] == "unknown"
    assert items["Tableau"]["importance"] == "preferred" and items["Tableau"]["status"] == "unknown"
    assert all(item["quote"] in job["description"] for item in items.values())
    assert len(result["questions"]) == 2
    assert "Rust" in result["questions"][0] and "Tableau" in result["questions"][1]


def test_rejects_invented_quotations_wrong_evidence_ids_and_changed_evidence_text():
    fact = Evidence(id=uuid4(), section="project", text="Built SQL reports.")
    candidate = Profile(revision=uuid4(), needs_sponsorship="no", facts=[fact])
    job = Job(**posting("Required qualifications\nExperience presenting results to leaders.\nPython is preferred."))
    findings = [
        Finding(label="Rust", job_quote="Rust is required.", status="matched", hard=True, evidence=[fact]),
        Finding(label="presenting results", job_quote="Experience presenting results to leaders.", status="matched", hard=True,
                evidence=[fact.model_copy(update={"id": uuid4()}), fact.model_copy(update={"text": "Presented results."})]),
        Finding(label="Python", job_quote="Python is preferred.", status="matched", hard=True, importance="mandatory", evidence=[]),
    ]
    result = screen(job, candidate, findings, sponsorship(job.description), ScreeningPolicy(), None, model="mock-provider", prompt="synthetic")
    assert all(not item.evidence_ids and item.status == "unknown" for item in result.requirements)
    assert {item.label: item.importance for item in result.requirements} == {"presenting results": "mandatory", "Python": "preferred"}


def test_weight_and_threshold_configuration(client):
    profile(client, "Used SQL for an internal project.", "No Rust experience.")
    job = posting("Minimum qualifications\nSQL\nPreferred skills\nRust")
    policy = client.get("/api/screening/policy").json()
    assert quick(client, job)["result"]["score"] == 4.11
    policy["weights"].update(skills=40, experience=20, seniority=5, domain=5, preferred=20, location=10)
    assert client.put("/api/screening/policy", json=policy).status_code == 200
    assessment = quick(client, job)["result"]
    assert assessment["score"] == 3.67 and assessment["recommendation"] == "consider"
    policy["minimum"] = 4
    assert client.put("/api/screening/policy", json=policy).status_code == 200
    assert quick(client, job)["result"]["recommendation"] == "skip"
    policy["weights"]["location"] = 20
    assert client.put("/api/screening/policy", json=policy).status_code == 422


def test_conflicting_sponsorship_statements_require_verification(client):
    profile(client, "Built reports with SQL.", needs="yes")
    job = posting("Requirements\nSQL\nWe cannot provide visa sponsorship.\nVisa sponsorship may be available for this vacancy.")
    result = quick(client, job)["result"]
    assert result["sponsorship"] == "unknown"
    assert result["eligibility"] == "requires_verification"
    assert result["recommendation"] == "verify_first"


@pytest.mark.parametrize(("declarations", "description", "state", "question_text"), [
    ({"local_presence": "no"}, "International applicants are not accepted.", "ineligible", None),
    ({"can_work_onsite": "no"}, "This role is fully on-site in Hong Kong.", "ineligible", None),
    ({"citizenship": "no"}, "Applicants must be a citizen.", "ineligible", None),
    ({"missing_licenses": ["CPA"]}, "A current CPA license is mandatory.", "ineligible", None),
    ({"unavailable_languages": ["Cantonese"]}, "Cantonese is mandatory.", "ineligible", None),
    ({"authorization": "approved_pending", "authorization_note": "approved Hong Kong TTPS status"},
     "Applicants must currently be authorized to work in Hong Kong.", "requires_verification", "TTPS"),
    ({"authorization": "not_authorized"},
     "Applicants must be authorized to work by the start date.", "requires_verification", "deadline"),
    ({"authorization": "authorized"}, "Applicants must currently be authorized to work in Hong Kong.", "eligible", None),
])
def test_eligibility_gates_use_market_declarations_without_changing_technical_fit(client, declarations, description, state, question_text):
    profile(client, "Built reports with SQL and Python.")
    market = next(item for item in client.get("/api/markets").json() if item["id"] == "hk")
    market["preferences"].update(declarations)
    assert client.put("/api/markets/hk", json=market).status_code == 200
    job = posting("Qualifications\nSQL and Python\n" + description, location="Hong Kong")
    result = quick(client, job)["result"]
    assert result["eligibility"] == state
    assert result["score"] == 5
    expected = {"eligible": "strong_apply", "requires_verification": "verify_first", "ineligible": "skip"}
    assert result["recommendation"] == expected[state]
    if question_text:
        assert question_text in result["questions"][0]
    if state == "ineligible":
        saved = client.post("/api/jobs", json=job).json()
        deep = client.post("/api/analysis", json=job, params={"application_id": saved["id"]}).json()
        assert deep["screening"]["eligibility"] == "ineligible"
        assert client.get("/api/jobs").json()[0]["application_packet"] is None


def test_outcomes_and_later_overrides_leave_application_time_snapshot_unchanged(client, settings):
    confirmed = profile(client, "Delivered SQL reports.")
    job = posting("Minimum qualifications\nSQL\nVisa sponsorship is available.", application_channel="referral",
                  location="Hong Kong")
    saved = client.post("/api/jobs", json=job).json()
    app_id = saved["id"]
    path = "/api/jobs/" + app_id
    first = quick(client, job, app_id)
    screen_id = first["snapshot_id"]
    assert screen_id and screen_id == quick(client, job, app_id)["snapshot_id"]
    override = {"screening_id": screen_id, "decision": "override_skip", "reason": "Synthetic decision"}
    decision = client.post(path + "/screening-decisions", json=override).json()
    assert decision == client.post(path + "/screening-decisions", json=override).json()
    second_job = client.post("/api/jobs", json=posting(job["description"], requisition_id="SYNTH-DIFFERENT",
                                                      company="Different Synthetic Company", title="Another Analyst"))
    assert second_job.status_code == 201
    assert client.post("/api/jobs/" + second_job.json()["id"] + "/screening-decisions", json=override).status_code == 409
    before = client.get("/api/jobs").json()
    assert all(record["applied_at"] is None for record in before)
    assert client.post("/api/jobs", json=job).status_code == 409
    deep = client.post("/api/analysis", json=job, params={"application_id": app_id})
    assert deep.status_code == 200
    marked = client.post(path + "/applied").json()
    frozen, = client.get(path + "/snapshots").json()
    assert frozen["captured_at"] == marked["applied_at"]
    assert frozen["screening_id"] != screen_id
    assert frozen["screening_decision"] == decision
    assert frozen["profile_revision"] == confirmed["revision"]
    assert frozen["posting"]["application_channel"] == "referral"
    assert marked["stage"] == "applied"
    assert not any(event["kind"] == "rejection_received" for event in client.get(path + "/events").json())

    for stage in ("recruiter_screen", "interviewing", "final_interview", "offer"):
        assert client.patch(path, json={"stage": stage}).status_code == 200
    profile(client, "New and synthetic experience.")
    assert client.get(path + "/screenings?latest=true").json()[0]["is_current"] is False
    changed = quick(client, job, app_id)
    assert changed["snapshot_id"] != screen_id
    assert client.post(path + "/screening-decisions", json=override).status_code == 409
    assert client.get(path + "/snapshots").json() == [frozen]

    with TestClient(create_app(settings), base_url="http://127.0.0.1") as restarted:
        assert restarted.get(path + "/snapshots").json() == [frozen]
        history = restarted.get(path + "/screenings").json()
        assert len(history) == 3 and history[-1]["decisions"] == [decision]
        assert history[-1]["snapshot"]["posting"]["description"] == job["description"]
        assert history[-1]["snapshot"]["result"]["rubric_version"]
        assert history[-1]["snapshot"]["description_version"]
        events = restarted.get(path + "/events").json()
        assert {"recruiter_response_received", "interview_invited", "interview_progressed", "offer_received"} <= {
            item["kind"] for item in events if item["occurred_at"] >= frozen["captured_at"]
        }
        assert restarted.delete("/api/profile").status_code == 204
        assert restarted.get(path + "/screenings").json() == []
        assert restarted.get(path + "/snapshots").json()[0]["screening_decision"] is None


def test_malformed_openai_output_does_not_change_quick_or_store_a_bad_snapshot(settings, monkeypatch):
    configured = settings.model_copy(update={"jobfit_mode": "openai"})
    provider = OpenAILLM("synthetic-test-key", configured.jobfit_openai_model)
    calls = []
    def malformed(**request):
        calls.append(request["text_format"])
        return SimpleNamespace(output_parsed={"items": [{"label": "Injected fabricated result"}]})
    monkeypatch.setattr(provider.client.responses, "parse", malformed)
    with TestClient(create_app(configured, provider), base_url="http://127.0.0.1") as client:
        profile(client, "Built reports with SQL.")
        job = posting("Required skills\nSQL and documented reporting practices.")
        assert quick(client, job)["result"]["model"] == "local"
        assert calls == []
        saved = client.post("/api/jobs", json=job).json()
        assert client.post("/api/analysis", json=job, params={"application_id": saved["id"]}).status_code == 502
        assert len(calls) == 1
        assert client.get("/api/jobs/" + saved["id"] + "/screenings").json() == []


@pytest.mark.parametrize("location", ["Remote - US", "Remote – US", "Remote (US)", "Remote US only", "Hybrid / US"])
def test_explicit_remote_country_code_applies_the_us_market(client, confirmed, location):
    market = next(item for item in client.get("/api/markets").json() if item["id"] == "us")
    market["preferences"]["authorization"] = "not_authorized"
    assert client.put("/api/markets/us", json=market).status_code == 200
    job = posting("Required skills\nPython and SQL\nVisa sponsorship is available.\n"
                  "Applicants must already be authorized to work in the United States.", location=location)
    result = quick(client, job)["result"]
    assert result["market_id"] == "us"
    assert result["eligibility"] == "ineligible" and result["recommendation"] == "skip"


def test_remote_market_aliases_respect_ambiguity_and_explicit_corrections(client, confirmed):
    market = {"id": "sg", "name": "Singapore", "country_code": "SG"}
    assert client.put("/api/markets/sg", json=market).status_code == 200
    job = posting("Required skills\nPython and SQL\nVisa sponsorship is available.")
    for location, extras, expected in [
        ("Remote - SG", {}, "sg"), ("Remote - US / SG", {}, None), ("Remote - US or JP", {}, None),
        ("Remote - US", {"market_confirmed": True, "market_id": "hk"}, "hk"),
        ("Remote - US", {"market_confirmed": True}, None), ("Remote", {}, None),
    ]:
        assert quick(client, {**job, "location": location, **extras})["result"]["market_id"] == expected


@pytest.mark.parametrize("endpoint", ["/api/screening", "/api/analysis"])
def test_refresh_links_new_market_inference_to_the_same_record(client, confirmed, monkeypatch, endpoint):
    market = next(item for item in client.get("/api/markets").json() if item["id"] == "us")
    market["preferences"]["authorization"] = "not_authorized"
    assert client.put("/api/markets/us", json=market).status_code == 200
    job = posting("Required skills\nPython and SQL\nVisa sponsorship is available.\n"
                  "Applicants must already be authorized to work in the United States.",
                  location="Remote - US")
    with monkeypatch.context() as previous:
        previous.setattr("jobfit.markets.REMOTE_COUNTRY", re.compile(r"(?!)"))
        record = client.post("/api/jobs", json={**job, "notes": "Keep this note."}).json()
        assert record["market_id"] is None
        old = quick(client, job, record["id"])
        assert old["result"]["recommendation"] == "verify_first"

    path = f"/api/jobs/{record['id']}/screenings"
    assert not client.get(path, params={"latest": True}).json()[0]["is_current"]
    request = {"application_id": record["id"]}
    refreshed = client.post(endpoint, params=request, json=job)
    assert refreshed.status_code == 200, refreshed.text
    fresh, historic = client.get(path).json()
    assert fresh["snapshot"]["result"]["recommendation"] == "skip"
    assert historic["snapshot"]["id"] == old["snapshot_id"] and historic["snapshot"]["result"] == old["result"]
    assert client.get(path, params={"latest": True}).json()[0]["is_current"]
    current, = client.get("/api/jobs").json()
    assert (current["id"], current["market_id"], current["notes"], current["discovered_at"]) == (
        record["id"], "us", record["notes"], record["discovered_at"],
    )
    edited = {**job, "description": job["description"] + "\nThis is an unsaved edit to the posting."}
    assert client.post(endpoint, params=request, json=edited).status_code == 409
    assert len(client.get(path).json()) == 2
