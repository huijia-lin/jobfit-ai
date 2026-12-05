import csv
from datetime import UTC, datetime
from io import BytesIO, StringIO

from docx import Document
from fastapi.testclient import TestClient

from jobfit.main import create_app
from jobfit.tracking import canonical_url, salary_fields


def saved(client, job):
    response = client.post("/api/jobs", json=job)
    assert response.status_code == 201, response.text
    return response.json()


def check(client, job, track=False):
    response = client.post("/api/jobs/duplicates", json={"job": job, "track": track})
    assert response.status_code == 200, response.text
    return response.json()


def input_fields(record):
    return {key: record[key] for key in (
        "title", "company", "description", "url", "location", "requisition_id", "notes",
    )}


def test_cross_platform_different_requisitions_and_confirmation(client, corpus):
    first = corpus["jobs"][0]["job"]
    original = saved(client, first)
    other = {**first, "company": "EXAMPLE Analytics LLC", "url": "https://jobs.lever.co/example/a",
             "description": first["description"].replace("R-2048", "R 2048"), "requisition_id": "R_2048"}
    result = check(client, other)
    assert (result["result"], result["method"]) == ("previously_saved", "requisition")
    assert client.post("/api/jobs", json=other).status_code == 409
    client.post(f"/api/jobs/{original['id']}/applied")
    assert check(client, other)["result"] == "already_applied"
    same_url = {**first, "url": "http://boards.greenhouse.io/example/jobs/10101/?ref=example#top", "company": ""}
    assert check(client, same_url)["method"] == "url"
    distinct = {**other, "requisition_id": "R-2049"}
    assert check(client, distinct)["result"] == "possible_duplicate"
    assert check(client, {**distinct, "url": first["url"]})["result"] == "possible_duplicate"
    second = saved(client, distinct)
    endpoint = f"/api/jobs/{original['id']}/merge"
    assert client.post(endpoint, json={"duplicate_id": second["id"], "confirmed": False}).status_code == 422
    assert len(client.get("/api/jobs").json()) == 2
    assert client.post(endpoint, json={"duplicate_id": second["id"], "confirmed": True}).status_code == 200
    assert len(client.get("/api/jobs").json()) == 1


def test_hash_fallback_and_canonical_keeps_listing_ids(client, corpus):
    first = corpus["jobs"][2]["job"]
    assert check(client, first)["result"] == "new_opportunity"
    saved(client, first)
    result = check(client, {**first, "company": "", "title": "Another title", "description": first["description"].upper()})
    assert result["method"] == "description"
    assert result["result"] == "possible_duplicate"
    base = "https://www.indeed.com/viewjob"
    assert canonical_url(base + "?jk=x&utm_medium=abc") != canonical_url(base + "?jk=y")
    assert canonical_url(base + "?jk=x&utm_medium=abc") == canonical_url(base + "?jk=x#abc")


def test_explicit_timestamp_stages_snapshot_and_resume(client, corpus, confirmed, provider):
    job = corpus["jobs"][0]["job"]
    market = next(item for item in client.get("/api/markets").json() if item["id"] == "us")
    market["preferences"]["sponsorship"] = "no"
    assert client.put("/api/markets/us", json=market).status_code == 200
    record = saved(client, {**job, "category": "analytics", "application_channel": "referral"})
    identifier = record["id"]
    endpoint = f"/api/jobs/{identifier}"
    analysis = client.post(f"/api/analysis?application_id={identifier}", json=job).json()
    assert analysis["priority"] == "B"
    assert client.post(f"/api/analysis?application_id={identifier}", json=job).status_code == 200
    assert provider.calls == 1
    response = client.post("/api/resumes/export", json={
        "profile_revision": confirmed["revision"], "evidence_ids": [confirmed["facts"][1]["id"]], "application_id": identifier,
    })
    assert response.status_code == 200, response.text
    assert Document(BytesIO(response.content)).paragraphs[0].text == "Alex Demo"
    assert client.get(endpoint + "/resume").content == response.content
    generated = client.get("/api/jobs").json()[0]
    assert generated["stage"] == "resume_generated"
    assert generated["applied_at"] is None
    before = datetime.now(UTC)
    applied = client.post(endpoint + "/applied").json()
    assert before <= datetime.fromisoformat(applied["applied_at"]) <= datetime.now(UTC)
    assert applied["stage"] == "applied"
    assert client.post(endpoint + "/applied").json()["applied_at"] == applied["applied_at"]
    screened = client.patch(endpoint, json={"stage": "recruiter_screen"}).json()
    assert screened["first_response_at"]
    for stage in ("interviewing", "final_interview", "offer", "rejected", "withdrawn"):
        assert client.patch(endpoint, json={"stage": stage}).json()["stage"] == stage
    assert client.patch(endpoint, json={"stage": "not-a-status"}).status_code == 422
    assert client.post(endpoint + "/events", json={"kind": "interview_completed"}).status_code == 201
    events = [event["kind"] for event in client.get(endpoint + "/events").json()]
    assert events.count("application_submitted") == 1
    assert {"job_analyzed", "resume_generated", "recruiter_response_received", "interview_invited",
            "interview_completed", "offer_received", "rejection_received"} <= set(events)
    snapshot = client.get(endpoint + "/snapshots").json()[0]
    assert snapshot["captured_at"] == applied["applied_at"]
    assert snapshot["posting"]["category"] == "analytics"
    assert snapshot["posting"]["market_id"] == "us"
    assert snapshot["market_preferences"]["sponsorship"] == "no"
    assert snapshot["scoring"]["profile_revision"] == confirmed["revision"]
    assert snapshot["scoring"]["algorithm_version"]
    assert snapshot["resume_id"] == generated["resume_id"]
    assert client.post("/api/resumes/export", json={
        "profile_revision": confirmed["revision"], "evidence_ids": [], "application_id": identifier,
    }).status_code == 200
    assert client.get("/api/jobs").json()[0]["resume_id"] != snapshot["resume_id"]
    changed = client.put(endpoint, json={**input_fields(record), "market_id": "hk", "market_confirmed": True}).json()
    assert changed["market_id"] == "hk"
    assert changed["country_code"] == "HK"
    assert client.get(endpoint + "/snapshots").json() == [snapshot]
    changed_market = {**market, "preferences": {**market["preferences"], "sponsorship": "yes"}}
    client.put("/api/markets/us", json=changed_market)
    assert client.get(endpoint + "/snapshots").json() == [snapshot]
    assert client.post("/api/analysis", json=job).json()["priority"] == "C"
    assert provider.calls == 1


def test_salary_market_detection_filter_and_csv(client, corpus, settings):
    us, hk, unknown = [saved(client, entry["job"]) for entry in corpus["jobs"]]
    assert (us["market_id"], us["city"], us["admin_region"], us["country_code"]) == ("us", "Seattle", "WA", "US")
    assert (us["salary_min"], us["salary_max"], us["salary_currency"], us["salary_period"]) == ("90000", "110000", "USD", "annual")
    assert (hk["market_id"], hk["salary_currency"], hk["salary_period"]) == ("hk", "HKD", "monthly")
    assert unknown["market_id"] is None
    assert all(unknown[key] is None for key in ("salary_min", "salary_max", "salary_currency", "salary_period"))
    for record in (us, hk):
        fields = input_fields(record)
        fields.pop("notes")
        assert check(client, fields, track=True)["result"] == "previously_saved"
    assert client.get("/api/jobs/duplicate-stats").json() == {"previously_saved": 2}
    assert client.get("/api/jobs/duplicate-stats?market_id=us").json() == {"previously_saved": 1}
    assert client.get("/api/jobs/duplicate-stats?market_id=hk").json() == {"previously_saved": 1}
    edit = {**input_fields(unknown), "notes": "=SUM(1,2)", "salary_currency": "cad"}
    changed = client.put(f"/api/jobs/{unknown['id']}", json=edit)
    assert changed.json()["salary_currency"] == "CAD"
    assert client.put(f"/api/jobs/{unknown['id']}", json={**edit, "salary_min": "90", "salary_max": "12"}).status_code == 422
    assert client.put(f"/api/jobs/{unknown['id']}", json={**edit, "salary_currency": "dollars"}).status_code == 422
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as reopened:
        assert len(reopened.get("/api/jobs").json()) == 3
        output = reopened.get("/api/jobs/export.csv").text.lstrip("\ufeff")
        rows = list(csv.DictReader(StringIO(output)))
        assert len(rows) == 3
        assert next(row for row in rows if row["id"] == unknown["id"])["notes"] == "'=SUM(1,2)"
        hk_rows = list(csv.DictReader(StringIO(reopened.get("/api/jobs/export.csv?market_id=hk").text.lstrip("\ufeff"))))
        assert [row["id"] for row in hk_rows] == [hk["id"]]


def test_custom_market_and_ambiguous_location(client):
    market = {"id": "sg", "name": "Singapore", "country_code": "SG", "aliases": ["新加坡"]}
    assert client.put("/api/markets/sg", json=market).status_code == 200
    job = {"title": "Engineer", "company": "Sample", "description": "Location: Singapore\nBuild synthetic services with SQL and Python."}
    assert saved(client, job)["market_id"] == "sg"
    another = {**job, "title": "Specialist", "description": "Location: Remote, USA or Hong Kong\nManage analytical operations for fictional clients."}
    assert saved(client, another)["market_id"] is None


def test_salary_keeps_unknown_currency_and_single_bound():
    unknown_currency = salary_fields("Salary range: $30 to $42 per hour")
    assert unknown_currency["salary_min"] == 30 and unknown_currency["salary_max"] == 42
    assert "salary_currency" not in unknown_currency
    bound = salary_fields("Salary: up to CAD 80,000 per year")
    assert bound["salary_max"] == 80_000 and bound["salary_currency"] == "CAD"
    assert "salary_min" not in bound
    assert salary_fields("Salary range: USD 70k to EUR 85k") == {}
