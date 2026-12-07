from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from jobfit.data_health import DataHealth, UsageBudgetExceeded
from jobfit.llm import MockLLM, ProviderError
from jobfit.main import create_app
from jobfit.store import Store

TOKEN = "synthetic-for-tests-only-automation-token"
AUTOMATION = "/api/automation/intake"
HEALTH = "/api/data-health"
PROFILE = {
    "confirmed": True, "needs_sponsorship": "yes",
    "facts": [{"section": "experience", "text": "Built fictional reports using SQL and Python."}],
}


@pytest.fixture(autouse=True)
def keep_requests_in_one_time_window(monkeypatch):
    from jobfit import data_health

    now = datetime.now(UTC)
    fixed = now.replace(minute=(now.minute // 15) * 15, second=0, microsecond=0)

    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed.astimezone(tz) if tz else fixed.replace(tzinfo=None)

    monkeypatch.setattr(data_health, "datetime", FixedDatetime)


def job(title, *, slug="example", reference="001"):
    return {"title": title, "company": "Fictional Analytics", "requisition_id": reference,
            "description": f"Responsibilities\nMaintain internal reporting for {title}.\nRequired skills\n"
                           "Python and SQL\nVisa sponsorship is available.",
            "url": f"https://job-boards.greenhouse.io/{slug}/jobs/{reference}"}


def review_draft(client, posting):
    saved = client.post("/api/jobs", json=posting).json()
    identifier = saved["id"]
    scored = client.post("/api/analysis", params={"application_id": identifier}, json=posting)
    assert scored.status_code == 200, scored.text
    record = next(item for item in client.get("/api/jobs").json() if item["id"] == identifier)
    assert record["application_packet"]["state"] == "draft_ready"
    started = client.post(f"/api/jobs/{identifier}/start-application", json={
        "confirmed": True, "resume_id": record["application_packet"]["resume_id"],
    })
    assert started.status_code == 200, started.text
    return identifier


def receipt(client, identifier, posting):
    return client.post(f"/api/jobs/{identifier}/confirm-receipt", json={
        "url": posting["url"] + "/confirmation", "text": "Application submitted successfully.\n"
        f"{posting['title']}\nApplication ID: SYNTHETIC-RCPT-01",
    })


def rules(client):
    return {item["rule"]: item for item in client.get(HEALTH).json()["alerts"]}


def test_receipt_conflict_blocks_second_submission_and_survives_mutable_posting_edits(client):
    client.put("/api/profile", json=PROFILE)
    first = job("Reporting Analyst")
    first_id = review_draft(client, first)
    recorded = receipt(client, first_id, first)
    assert recorded.status_code == 200 and recorded.json()["applied_at"]
    assert receipt(client, first_id, first).json()["applied_at"] == recorded.json()["applied_at"]
    edited = client.put(f"/api/jobs/{first_id}", json={**first, "url": "https://example.test/updated"})
    assert edited.status_code == 200

    second = job("Operations Analyst", reference="002")
    second_id = review_draft(client, second)
    for _ in range(2):
        response = receipt(client, second_id, second)
        assert response.status_code == 409 and "Data Health" in response.json()["detail"]
    jobs = {item["id"]: item for item in client.get("/api/jobs").json()}
    assert jobs[second_id]["applied_at"] is None
    assert jobs[second_id]["application_packet"]["state"] == "awaiting_confirmation"
    alert = rules(client)["receipt_conflict"]
    assert alert["severity"] == "critical" and alert["count"] == 2
    assert alert["application_id"] == second_id and alert["related_application_id"] == first_id
    assert "SYNTHETIC-RCPT-01" not in client.get(HEALTH).text

    unrelated = job("Research Analyst", slug="different-tenant", reference="003")
    unrelated_id = review_draft(client, unrelated)
    assert receipt(client, unrelated_id, unrelated).status_code == 200
    assert client.delete(f"/api/jobs/{first_id}").status_code == 204
    assert "receipt_conflict" not in rules(client)


def test_automation_replays_and_authentication_warnings_do_not_change_applications(settings):
    configured = settings.model_copy(update={"jobfit_automation_token": SecretStr(TOKEN)})
    headers = {"X-JobFit-Token": TOKEN}
    posting = job("Synthetic Analyst")
    with TestClient(create_app(configured), base_url="http://127.0.0.1") as client:
        assert client.put("/api/profile", json=PROFILE).status_code == 200
        created = client.post(AUTOMATION, headers=headers, json=posting)
        assert created.status_code == 201
        for _ in range(2):
            assert client.post(AUTOMATION, headers=headers, json=posting).status_code == 200
        assert not rules(client)
        weak_match = {**posting, "url": "https://example.test/different", "requisition_id": "DIFFERENT"}
        assert client.post(AUTOMATION, headers=headers, json=weak_match).json()["status"] == "possible_duplicate"
        assert not rules(client)
        for _ in range(2):
            assert client.post(AUTOMATION, headers=headers, json=posting).status_code == 200
        alert = rules(client)["automation_duplicates"]
        assert alert["count"] == 4 and alert["application_id"] == created.json()["application_id"]

        feedback = f"{HEALTH}/alerts/{alert['id']}"
        assert client.patch(feedback, json={"state": "false_positive"}).json()["state"] == "false_positive"
        assert client.patch(feedback, json={"state": "false_positive"}).status_code == 200
        assert client.post(AUTOMATION, headers=headers, json=posting).status_code == 200
        assert rules(client)["automation_duplicates"]["state"] == "false_positive"
        assert client.patch(feedback, json={"state": "open"}).json()["state"] == "open"

        for _ in range(19):
            response = client.post(AUTOMATION, headers={"X-JobFit-Token": "synthetic-wrong-value"}, json=posting)
            assert response.status_code == 401
        assert rules(client)["automation_auth_failures"]["severity"] == "warning"
        throttled = client.post(AUTOMATION, json=posting)
        assert throttled.status_code == 429 and int(throttled.headers["Retry-After"]) > 0
        assert rules(client)["automation_auth_failures"]["severity"] == "critical"
        assert client.post(AUTOMATION, headers=headers, json=posting).status_code == 200
        tracked, = client.get("/api/jobs").json()
        assert tracked["applied_at"] is None
        assert "synthetic-wrong-value" not in client.get(HEALTH).text

    with TestClient(create_app(configured), base_url="http://127.0.0.1") as client:
        assert rules(client)["automation_duplicates"]["state"] == "open"
        assert client.patch(f"{HEALTH}/alerts/not-a-real-alert", json={"state": "dismissed"}).status_code == 404
        with Store(settings.database_path).connect() as connection:
            assert connection.execute("SELECT state FROM health_feedback ORDER BY sequence").fetchall() == [
                ("false_positive",), ("open",),
            ]
        assert client.delete("/api/data").status_code == 204
        assert client.get(HEALTH).json() == {"alerts": [], "openai_usage": None}


def test_uscis_alert_uses_complete_years_and_resolves(client):
    assert not rules(client)
    years = client.get("/api/h1b/datasets").json()["fiscal_years"]

    def load(year, complete=True):
        body = ("Fiscal Year,Employer,Tax ID,State,Initial Approval,Initial Denial,Continuing Approval,Continuing Denial\n"
                f"{year},Synthetic Employer LLC,5555,WA,3,0,1,0\n")
        uploaded = client.post("/api/h1b/datasets", files={"file": ("synthetic.csv", body, "text/csv")},
                               data={"complete_year": str(complete).lower()})
        assert uploaded.status_code == 201, uploaded.text

    load(years[0])
    load(years[1], complete=False)
    coverage = rules(client)["h1b_coverage"]
    assert coverage["severity"] == "info" and coverage["missing_years"] == years[1:]
    assert rules(client)["h1b_coverage"] == coverage
    load(years[1])
    load(years[2])
    assert rules(client)["h1b_coverage"]["resolved_at"]
    client.delete(f"/api/h1b/datasets/{years[1]}")
    opened = rules(client)["h1b_coverage"]
    assert opened["id"] == coverage["id"] and opened["resolved_at"] is None
    assert opened["missing_years"] == [years[1]]


def test_openai_budget_counts_provider_calls_and_leaves_cache_and_quick_fit_available(settings):
    configured = settings.model_copy(update={"jobfit_mode": "openai", "jobfit_openai_daily_call_limit": 5})
    with TestClient(create_app(configured, MockLLM()), base_url="http://127.0.0.1") as client:
        client.put("/api/profile", json=PROFILE)
        first = job("Reporting Analyst")
        assert client.post("/api/analysis", json=first).status_code == 200
        assert client.get(HEALTH).json()["openai_usage"]["attempts"] == 2
        assert client.post("/api/analysis", json=first).status_code == 200
        assert client.get(HEALTH).json()["openai_usage"]["attempts"] == 2
        assert client.post("/api/analysis", json=job("Operations Analyst", reference="002")).status_code == 200
        budget = rules(client)["openai_budget"]
        assert budget["severity"] == "warning" and budget["count"] == 4
        assert client.patch(f"{HEALTH}/alerts/{budget['id']}", json={"state": "dismissed"}).status_code == 200
        third = job("Research Analyst", reference="003")
        blocked = client.post("/api/analysis", json=third)
        assert blocked.status_code == 429 and int(blocked.headers["Retry-After"]) > 0
        assert client.post("/api/analysis", json=third).status_code == 429
        assert rules(client)["openai_budget"]["count"] == 5
        assert rules(client)["openai_budget"]["state"] == "open"
        assert client.get(HEALTH).json()["openai_usage"]["attempts"] == 5
        assert client.post("/api/screening", json=third).status_code == 200
        assert client.post("/api/analysis", json=first).status_code == 200


def test_provider_errors_preserve_metadata_only(settings):
    class BrokenProvider(MockLLM):
        def requirements(self, description):
            raise ProviderError("SYNTHETIC-PRIVATE-REQUEST")

    configured = settings.model_copy(update={"jobfit_mode": "openai"})
    with TestClient(create_app(configured, BrokenProvider()), base_url="http://127.0.0.1") as client:
        client.put("/api/profile", json=PROFILE)
        for _ in range(3):
            assert client.post("/api/analysis", json=job("Synthetic Analyst")).status_code == 502
        report = client.get(HEALTH)
        assert report.json()["openai_usage"]["failures"] == 3
        assert rules(client)["openai_failures"]["count"] == 3
        assert "SYNTHETIC-PRIVATE-REQUEST" not in report.text


def test_budget_reservations_are_atomic_and_expire_at_utc_midnight(settings):
    store = Store(settings.database_path)
    store.initialize()
    now = datetime(2026, 12, 5, 23, 59, 45, tzinfo=UTC)
    health = DataHealth(store, 3, clock=lambda: now)

    def attempt(_):
        try:
            return health.reserve_call()
        except UsageBudgetExceeded:
            return None

    with ThreadPoolExecutor(max_workers=8) as executor:
        attempts = list(executor.map(attempt, range(8)))
    assert len([value for value in attempts if value is not None]) == 3
    with pytest.raises(UsageBudgetExceeded) as exceeded:
        health.reserve_call()
    assert exceeded.value.resets_at == datetime(2026, 12, 6, tzinfo=UTC)
    started = next(value for value in attempts if value is not None)
    now += timedelta(seconds=15)
    health.failed_call(started)
    assert health.report().openai_usage.failures == 0
    assert health.reserve_call() > started
    assert health.report().openai_usage.attempts == 1
    now += timedelta(days=31)
    assert not health.report().alerts
