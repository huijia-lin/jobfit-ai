from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from jobfit.llm import MockLLM, ProviderError
from jobfit.main import create_app

PATH = "/api/automation/intake"
TEST_TOKEN = "synthetic-for-tests-only-automation-token"
HEADERS = {"X-JobFit-Token": TEST_TOKEN}


@pytest.fixture
def automation_settings(settings):
    return settings.model_copy(update={"jobfit_automation_token": SecretStr(TEST_TOKEN)})


def confirm_profile(client, corpus):
    response = client.put("/api/profile", json={
        "confirmed": True, "needs_sponsorship": "yes", "facts": corpus["profile"],
    })
    assert response.status_code == 200


def test_intake_requires_configuration_token_and_confirmed_profile(client, automation_settings, corpus):
    job = corpus["jobs"][0]["job"]
    assert client.post(PATH, json=job, headers=HEADERS).status_code == 503
    with TestClient(create_app(automation_settings), base_url="http://127.0.0.1") as session:
        assert session.post(PATH, json=job).status_code == 401
        assert session.post(PATH, json=job, headers={"X-JobFit-Token": "invalid"}).status_code == 401
        assert session.post(PATH, json=job, headers=HEADERS).status_code == 409
        assert session.post(PATH, json={**job, "stage": "applied"}, headers=HEADERS).status_code == 422
        assert session.get("/api/jobs").json() == []


def test_intake_analysis_duplicate_and_human_review(automation_settings, provider, corpus):
    job = corpus["jobs"][0]["job"]
    with TestClient(create_app(automation_settings, provider), base_url="http://127.0.0.1") as session:
        confirm_profile(session, corpus)
        created = session.post(PATH, json=job, headers=HEADERS)
        assert created.status_code == 201, created.text
        result = created.json()
        assert result["status"] == "queued_for_review"
        assert result["priority"] == "C" and result["sponsorship_status"] == "not_supported"
        assert result["matched_requirements"] > 0 and result["hard_requirements_to_check"] > 0
        assert corpus["profile"][1]["text"] not in created.text
        identifier = result["application_id"]
        record, = session.get("/api/jobs").json()
        assert record["id"] == identifier and record["intake_review"] == "pending"
        assert record["stage"] == "discovered" and record["applied_at"] is None
        events = session.get(f"/api/jobs/{identifier}/events").json()
        assert events[0]["details"]["trigger"] == "n8n"

        repeated = session.post(PATH, json=job, headers=HEADERS)
        assert repeated.status_code == 200
        assert repeated.json()["application_id"] == identifier
        assert repeated.json()["status"] == "previously_saved"
        changed = {**job, "url": "https://example.test/roles/other", "requisition_id": "OTHER-999"}
        possible = session.post(PATH, json=changed, headers=HEADERS)
        assert possible.status_code == 200
        assert possible.json()["status"] == "possible_duplicate"
        assert possible.json()["review_required"]
        assert provider.calls == 1
        assert len(session.get("/api/jobs").json()) == 1

        analysis = session.post(f"/api/analysis?application_id={identifier}", json=job)
        assert analysis.status_code == 200 and analysis.json()["findings"][0]["job_quote"] in job["description"]
        assert provider.calls == 1
        reviewed = session.post(f"/api/jobs/{identifier}/review-intake").json()
        assert reviewed["intake_review"] == "reviewed"
        assert reviewed["stage"] == "discovered" and reviewed["applied_at"] is None
        session.post(f"/api/jobs/{identifier}/applied")
        assert session.post(PATH, json=job, headers=HEADERS).json()["status"] == "already_applied"
        assert provider.calls == 1


def test_failed_analysis_does_not_create_a_record(automation_settings, corpus):
    class OfflineProvider(MockLLM):
        def requirements(self, description):
            raise ProviderError("synthetic error")

    with TestClient(create_app(automation_settings, OfflineProvider()), base_url="http://127.0.0.1") as session:
        confirm_profile(session, corpus)
        assert session.post(PATH, json=corpus["jobs"][0]["job"], headers=HEADERS).status_code == 502
        assert session.get("/api/jobs").json() == []


def test_concurrent_intake_writes_one_record(automation_settings, corpus):
    wait = Barrier(2)

    class ParallelProvider(MockLLM):
        def requirements(self, description):
            wait.wait(timeout=5)
            return super().requirements(description)

    with TestClient(create_app(automation_settings, ParallelProvider()), base_url="http://127.0.0.1") as session:
        confirm_profile(session, corpus)
        job = corpus["jobs"][0]["job"]
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _call: session.post(PATH, json=job, headers=HEADERS), range(2)))
        assert sorted(result.status_code for result in results) == [200, 201]
        assert results[0].json()["application_id"] == results[1].json()["application_id"]
        assert len(session.get("/api/jobs").json()) == 1


def test_intake_prepares_high_priority_resume_in_same_transaction(automation_settings, corpus):
    with TestClient(create_app(automation_settings), base_url="http://127.0.0.1") as session:
        confirm_profile(session, corpus)
        response = session.post(PATH, json=corpus["jobs"][1]["job"], headers=HEADERS)
        assert response.status_code == 201, response.text
        draft = response.json()
        assert draft["priority"] == "S" and draft["draft_ready"]
        record, = session.get("/api/jobs").json()
        assert record["applied_at"] is None and record["stage"] == "discovered"
        document = session.get(f"/api/jobs/{record['id']}/application-draft")
        assert document.status_code == 200
