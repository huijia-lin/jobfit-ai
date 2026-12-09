from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from jobfit.main import create_app

POSTING = {
    "title": "Data Analyst",
    "company": "Example Analytics",
    "description": "Requirements:\nPython and SQL required. Tableau is preferred. Build metrics for the team.",
}


def save_job(client, **overrides):
    response = client.post("/api/jobs", json={**POSTING, **overrides})
    assert response.status_code == 201, response.text
    return response.json()


def rounds_url(job):
    return f"/api/jobs/{job['id']}/interviews"


def add_round(client, path, stage="Technical screen", **overrides):
    response = client.post(path, json={"stage": stage, **overrides})
    assert response.status_code == 201, response.text
    return response.json()


def test_round_schedule_persistence_and_no_application_outcome(client, settings, provider):
    job = save_job(client)
    path = rounds_url(job)
    added = add_round(client, path, starts_at_local="2030-01-18T10:30", time_zone="Asia/Hong_Kong", format="video")
    assert added["starts_at"] == "2030-01-18T02:30:00Z"
    assert added["round"]["source"] == "manual"
    unknown = add_round(client, path, "Final round")
    assert unknown["starts_at"] is None
    assert unknown["round"]["duration_minutes"] is None
    assert unknown["round"]["format"] == "unknown"
    with TestClient(create_app(settings, provider), base_url="http://127.0.0.1") as reopened:
        response = reopened.put(f"{path}/{added['round']['id']}", json={"stage": "Panel", "status": "completed"})
        assert response.status_code == 200
        assert response.json()["round"]["created_at"] == added["round"]["created_at"]
        assert [item["round"]["stage"] for item in reopened.get(path).json()] == ["Panel", "Final round"]
        assert reopened.delete(f"{path}/{unknown['round']['id']}").status_code == 204
        record = reopened.get("/api/jobs").json()[0]
        assert record["applied_at"] is None
        assert record["interviewed"] is False
        assert record["stage"] == "saved"


@pytest.mark.parametrize("schedule", [
    {"starts_at_local": "2030-01-18T10:30"},
    {"starts_at_local": "2030-01-18T10:30", "time_zone": "Not/A_Zone"},
    {"starts_at_local": "2030-01-18T10:30Z", "time_zone": "UTC"},
    {"starts_at_local": "2030-03-10T02:30", "time_zone": "America/New_York"},
    {"starts_at_local": "2030-11-03T01:30", "time_zone": "America/New_York"},
    {"meeting_url": "javascript:alert(1)"},
    {"meeting_url": "https://fake:secret@example.test/meeting"},
])
def test_invalid_schedule_or_meeting_link_returns_validation_error(client, schedule):
    path = rounds_url(save_job(client))
    assert client.post(path, json={"stage": "Screen", **schedule}).status_code == 422


def test_preparation_uses_exact_sources_and_retains_progress(client, confirmed, provider):
    job = save_job(client)
    path = rounds_url(job)
    round_view = add_round(client, path, format="take_home")
    prep_url = f"{path}/{round_view['round']['id']}/preparation"
    assert client.get(prep_url.replace("/preparation", "/report.html")).status_code == 409
    response = client.post(prep_url, json={"minutes": 61})
    assert response.status_code == 200, response.text
    view = response.json()
    assert provider.calls == 0
    evidence = {fact["id"]: fact for fact in confirmed["facts"] if fact["section"] != "contact"}
    assert view["preparation"]["profile_revision"] == confirmed["revision"]
    assert all(item == evidence[item["id"]] for item in view["evidence"])
    pack = view["preparation"]
    assert sum(block["minutes"] for block in pack["study_plan"]) == 61
    assert {item["category"] for item in pack["questions"]} == {"technical", "behavioral", "case", "format"}
    assert any(item["source_quote"] and "Python" in item["source_quote"] for item in pack["questions"])
    assert all(item["source_quote"] in POSTING["description"] for item in pack["questions"] if item["source_quote"])
    assert all(set(item["evidence_ids"]) <= evidence.keys() for item in pack["questions"])
    question = pack["questions"][0]["id"]
    assert client.put(f"{prep_url}/unknown", json={"completed": True}).status_code == 404
    progress = client.put(f"{prep_url}/{question}", json={"completed": True})
    assert progress.json()["preparation"]["completed"] == [question]
    assert client.get(path).json()[0]["preparation"]["completed"] == [question]
    refreshed = client.post(prep_url, json={"minutes": 30}).json()["preparation"]
    assert refreshed["completed"] == [question]
    assert [q["id"] for q in refreshed["questions"]] == [q["id"] for q in pack["questions"]]


def test_report_escapes_content_and_withholds_stale_evidence(client, confirmed):
    job = save_job(client, title="<img src=x onerror=alert(1)>")
    path = rounds_url(job)
    round_view = add_round(client, path, "<script>round</script>", notes="<script>private</script>",
                           meeting_url="https://example.test/private-meeting", recruiter="Synthetic Recruiter")
    root_url = f"{path}/{round_view['round']['id']}"
    response = client.post(root_url + "/preparation", json={"minutes": 40})
    assert response.status_code == 200, response.text
    exported = client.get(root_url + "/report.html")
    assert exported.status_code == 200
    assert "attachment" in exported.headers["content-disposition"]
    assert exported.headers["cache-control"] == "no-store"
    assert "Generated practice prompts" in exported.text
    assert "&lt;script&gt;private&lt;/script&gt;" in exported.text
    assert "<script>" not in exported.text and "<img" not in exported.text
    assert "private-meeting" not in exported.text and "Synthetic Recruiter" not in exported.text
    assert client.delete("/api/profile").status_code == 204
    view = client.get(path).json()[0]
    assert view["preparation_needs_update"] is True
    assert view["evidence"] == []
    assert client.get(root_url + "/report.html").status_code == 409
    fallback = client.post(root_url + "/preparation", json={"minutes": 15}).json()
    assert fallback["preparation_needs_update"] is False
    assert fallback["preparation"]["profile_revision"] is None
    assert fallback["evidence"] == []


def test_round_binding_merge_and_deletion(client, settings):
    keep = save_job(client)
    duplicate = save_job(client, company="Second Example")
    path = rounds_url(duplicate)
    view = add_round(client, path)
    round_id = view["round"]["id"]
    wrong = rounds_url(keep) + f"/{round_id}"
    assert client.post(wrong + "/preparation", json={"minutes": 60}).status_code == 404
    assert client.delete(wrong).status_code == 404
    assert client.get(f"/api/jobs/{uuid4()}/interviews").status_code == 404
    assert client.post(f"/api/jobs/{keep['id']}/merge",
                       json={"confirmed": True, "duplicate_id": duplicate["id"]}).status_code == 200
    assert client.get(rounds_url(keep)).json()[0]["round"]["id"] == round_id
    assert client.get(path).status_code == 404
    assert client.delete(f"/api/jobs/{keep['id']}").status_code == 204
    from jobfit.store import Store
    with Store(settings.database_path).connect() as connection:
        assert connection.execute("SELECT count(*) FROM interview_rounds").fetchone()[0] == 0
