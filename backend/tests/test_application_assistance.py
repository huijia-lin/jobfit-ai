from io import BytesIO

import pytest
from docx import Document


def prepare(client, job):
    response = client.post("/api/jobs", json=job)
    assert response.status_code == 201, response.text
    identifier = response.json()["id"]
    analysis = client.post(f"/api/analysis?application_id={identifier}", json=job)
    assert analysis.status_code == 200, analysis.text
    return identifier


def eligible_posting(corpus):
    return {
        **corpus["jobs"][1]["job"],
        "description": "Responsibilities\nBuild internal reports.\nRequired skills\nPython and SQL\nVisa sponsorship is available.",
        "url": "https://example.test/careers/demo-42",
        "requisition_id": "SYNTH-42",
    }


def find_job(client, identifier):
    return next(record for record in client.get("/api/jobs").json() if record["id"] == identifier)


def test_prepare_then_verified_receipt_records_resume_and_reference_once(client, corpus, confirmed):
    job = eligible_posting(corpus)
    identifier = prepare(client, job)
    endpoint = f"/api/jobs/{identifier}"
    record = find_job(client, identifier)
    packet = record["application_packet"]
    assert record["priority"] == "S" and record["applied_at"] is None
    client.post(f"/api/analysis?application_id={identifier}", json=job)
    assert find_job(client, identifier)["application_packet"]["resume_id"] == packet["resume_id"]
    draft = client.get(endpoint + "/application-draft")
    assert draft.status_code == 200
    paragraphs = Document(BytesIO(draft.content)).paragraphs
    assert any(paragraph.text == corpus["profile"][1]["text"] and paragraph.runs[0].bold for paragraph in paragraphs)
    assert client.post(endpoint + "/start-application", json={
        "confirmed": False, "resume_id": packet["resume_id"],
    }).status_code == 422
    approved = client.post(endpoint + "/start-application", json={
        "confirmed": True, "resume_id": packet["resume_id"],
    }).json()
    assert approved["application_packet"]["state"] == "awaiting_confirmation"
    assert approved["stage"] == "saved" and approved["applied_at"] is None
    proof = {"url": job["url"] + "/confirmation",
             "text": "Application submitted successfully.\nData Analyst\nExample Analytics\nApplication ID: A1234"}
    for url, text in (
        ("https://different.test/confirmation", proof["text"]),
        (proof["url"], "Application submitted successfully.\nDifferent Position\nOther Employer"),
        (proof["url"], "Unable to submit\nData Analyst\nExample Analytics"),
        (proof["url"], proof["text"] + "\nRequisition ID: OTHER-999"),
    ):
        assert client.post(endpoint + "/confirm-receipt", json={"url": url, "text": text}).status_code == 409
        assert find_job(client, identifier)["applied_at"] is None
    completed = client.post(endpoint + "/confirm-receipt", json=proof)
    assert completed.status_code == 200, completed.text
    result = completed.json()
    assert result["stage"] == "applied" and result["applied_at"]
    assert result["application_packet"]["confirmation_reference"] == "A1234"
    assert result["resume_id"] == packet["resume_id"]
    replay = client.post(endpoint + "/confirm-receipt", json=proof)
    assert replay.json()["applied_at"] == result["applied_at"]
    events = [event for event in client.get(endpoint + "/events").json() if event["kind"] == "application_submitted"]
    assert len(events) == 1
    assert events[0]["source"] == "browser_receipt"
    assert events[0]["details"] == {"resume_id": packet["resume_id"], "confirmation_reference": "A1234"}
    snapshot, = client.get(endpoint + "/snapshots").json()
    assert snapshot["resume_id"] == packet["resume_id"]
    assert snapshot["profile_revision"] == confirmed["revision"]


def test_ineligible_and_outdated_drafts_are_not_approvable(client, corpus, confirmed):
    low = prepare(client, corpus["jobs"][0]["job"])
    assert find_job(client, low)["application_packet"] is None
    assert client.get(f"/api/jobs/{low}/application-draft").status_code == 404
    identifier = prepare(client, eligible_posting(corpus))
    path = f"/api/jobs/{identifier}"
    packet = find_job(client, identifier)["application_packet"]
    client.put("/api/profile", json={"confirmed": True, "needs_sponsorship": "yes", "facts": corpus["profile"]})
    assert client.post(path + "/start-application", json={
        "confirmed": True, "resume_id": packet["resume_id"],
    }).status_code == 409
    assert client.get(path + "/application-draft").status_code == 409
    assert client.delete("/api/profile").status_code == 204
    assert find_job(client, identifier)["application_packet"] is None


def test_review_edits_block_old_draft_until_current_export_and_preserve_approved_file(client, corpus, confirmed):
    identifier = prepare(client, eligible_posting(corpus))
    path = f"/api/jobs/{identifier}"
    original = find_job(client, identifier)["application_packet"]
    project = confirmed["facts"][2]
    assert client.get(path + "/application-draft").status_code == 200
    draft = client.get(path + "/resume-review").json()["draft"]
    saved = client.put(path + "/resume-review", json={**draft, "omitted_evidence_ids": [project["id"]]}).json()
    assert find_job(client, identifier)["draft_needs_update"]
    assert client.get(path + "/application-draft").status_code == 409

    assert client.post(path + "/start-application", json={"confirmed": True, "resume_id": original["resume_id"]}).status_code == 409
    selection = {"profile_revision": saved["profile_revision"], "application_id": identifier,
                 "evidence_ids": [], "omitted_evidence_ids": saved["omitted_evidence_ids"],
                 "review": {"analysis_key": saved["analysis_key"], "version": saved["version"]}}
    assert client.post("/api/resumes/export", json={**selection, "review": {**selection["review"], "version": 0}}).status_code == 409
    assert client.post("/api/resumes/export", json={**selection, "omitted_evidence_ids": []}).status_code == 409

    exported = client.post("/api/resumes/export", json=selection)
    assert exported.status_code == 200
    current = find_job(client, identifier)
    assert not current["draft_needs_update"]
    assert current["application_packet"]["review_version"] == saved["version"]
    assert current["resume_id"] != original["resume_id"]
    assert project["text"] not in [paragraph.text for paragraph in Document(BytesIO(exported.content)).paragraphs]
    assert client.get(path + "/application-draft").content == exported.content
    assert client.post(path + "/start-application", json={"confirmed": True, "resume_id": current["resume_id"]}).status_code == 200

    later = client.put(path + "/resume-review", json={**saved, "omitted_evidence_ids": []})
    assert later.status_code == 200
    assert not find_job(client, identifier)["draft_needs_update"]
    assert client.get(path + "/application-draft").content == exported.content
    assert client.post(path + "/cancel-application", json={"confirmed_not_submitted": True}).status_code == 200
    assert find_job(client, identifier)["draft_needs_update"]
    assert client.get(path + "/application-draft").status_code == 409

    current_draft = later.json()
    assert client.put(path + "/resume-review", json={**current_draft, "omitted_evidence_ids": [project["id"]]}).status_code == 200
    profile = client.post("/api/profile/evidence", json={"profile_revision": confirmed["revision"], "confirmed": True,
                          "fact": {"section": "skill", "text": "Maintained synthetic reporting schedules."}}).json()["profile"]
    assert client.post("/api/analysis", params={"application_id": identifier}, json=eligible_posting(corpus)).status_code == 200
    resumed = client.get(path + "/resume-review").json()["draft"]
    assert resumed["profile_revision"] == profile["revision"] and resumed["omitted_evidence_ids"] == [project["id"]]
    regenerated = client.get(path + "/application-draft")
    assert regenerated.status_code == 200
    assert project["text"] not in [paragraph.text for paragraph in Document(BytesIO(regenerated.content)).paragraphs]


def test_cancel_and_manual_confirmation_preserve_correct_version(client, corpus, confirmed):
    job = eligible_posting(corpus)
    identifier = prepare(client, job)
    prefix = f"/api/jobs/{identifier}"
    assert client.post("/api/resumes/export", json={
        "profile_revision": confirmed["revision"], "application_id": identifier,
        "evidence_ids": [confirmed["facts"][1]["id"]], "omitted_evidence_ids": [confirmed["facts"][2]["id"]],
    }).status_code == 200
    record = find_job(client, identifier)
    assert record["resume_id"] == record["application_packet"]["resume_id"]
    request = {"confirmed": True, "resume_id": record["resume_id"]}
    assert client.post(prefix + "/start-application", json=request).status_code == 200
    assert client.post(prefix + "/cancel-application", json={"confirmed_not_submitted": False}).status_code == 422
    cancelled = client.post(prefix + "/cancel-application", json={"confirmed_not_submitted": True}).json()
    assert cancelled["application_packet"]["state"] == "draft_ready" and not cancelled["applied_at"]
    assert client.post(prefix + "/start-application", json=request).status_code == 200
    applied = client.post(prefix + "/applied").json()
    assert applied["application_packet"]["state"] == "confirmed"
    assert applied["resume_id"] == record["resume_id"]
    assert client.get(prefix + "/events").json()[0]["source"] == "user"


@pytest.mark.parametrize("changed_input", ["market", "policy"])
def test_draft_status_download_and_approval_agree_after_screening_settings_change(client, corpus, confirmed, changed_input):
    job = {**eligible_posting(corpus), "location": "Seattle, WA"}
    identifier = prepare(client, job)
    path = f"/api/jobs/{identifier}"
    original = find_job(client, identifier)["application_packet"]
    assert not find_job(client, identifier)["draft_needs_update"]
    if changed_input == "market":
        market = next(item for item in client.get("/api/markets").json() if item["id"] == "us")
        market["preferences"]["resume_emphasis"] = "project"
        assert client.put("/api/markets/us", json=market).status_code == 200
    else:
        policy = client.get("/api/screening/policy").json()
        policy["minimum"] = 4.0
        assert client.put("/api/screening/policy", json=policy).status_code == 200

    assert find_job(client, identifier)["draft_needs_update"]
    download = client.get(path + "/application-draft")
    approval = client.post(path + "/start-application", json={"confirmed": True, "resume_id": original["resume_id"]})
    assert download.status_code == approval.status_code == 409
    assert download.json() == approval.json() and "Screening inputs changed" in download.json()["detail"]

    assert client.post("/api/analysis", params={"application_id": identifier}, json=job).status_code == 200
    refreshed = find_job(client, identifier)
    assert not refreshed["draft_needs_update"]
    fresh_id = refreshed["application_packet"]["resume_id"]
    assert fresh_id != original["resume_id"]
    current = client.get(path + "/application-draft")
    assert current.status_code == 200
    assert client.post(path + "/start-application", json={"confirmed": True, "resume_id": fresh_id}).status_code == 200
    policy = client.get("/api/screening/policy").json()
    policy["minimum"] = 4.25
    assert client.put("/api/screening/policy", json=policy).status_code == 200
    assert not find_job(client, identifier)["draft_needs_update"]
    assert client.get(path + "/application-draft").content == current.content
