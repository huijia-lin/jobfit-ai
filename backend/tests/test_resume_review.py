from io import BytesIO
from uuid import uuid4

import pytest
from docx import Document
from fastapi.testclient import TestClient

from jobfit.main import create_app
from jobfit.store import Store


def test_resume_review_reopens_without_reanalysis_and_rejects_stale_edits(client, settings, provider, confirmed, corpus):
    job = corpus["jobs"][1]["job"]
    identifier = client.post("/api/jobs", json=job).json()["id"]
    path = f"/api/jobs/{identifier}/resume-review"
    analysis = client.post("/api/analysis", params={"application_id": identifier}, json=job).json()
    review = client.get(path).json()
    assert review["analysis"] == analysis
    draft = review["draft"]
    assert draft["analysis_key"] == analysis["review_key"] and draft["version"] == 0

    fact = confirmed["facts"][1]["id"]
    draft["decisions"] = {"0": fact, "1": None}
    assert client.put(path, json={**draft, "omitted_evidence_ids": [str(uuid4())]}).status_code == 422
    assert client.put(path, json={**draft, "decisions": {"0": str(uuid4())}}).status_code == 422
    assert client.put(path, json={**draft, "decisions": {"99": None}}).status_code == 422
    draft["omitted_evidence_ids"] = [fact]
    result = client.put(path, json=draft)
    assert result.status_code == 200, result.text
    saved = result.json()
    assert saved["version"] == 1 and saved["decisions"] == draft["decisions"]
    assert saved["omitted_evidence_ids"] == [fact]
    assert client.put(path, json=draft).status_code == 409

    with Store(settings.database_path).connect(write=True) as connection:
        connection.execute("UPDATE analysis_cache SET created_at = '2000-01-01T00:00:00+00:00'")
    with TestClient(create_app(settings, provider), base_url="http://127.0.0.1") as restarted:
        assert restarted.get(path).json() == {"analysis": analysis, "draft": saved}
        assert restarted.post("/api/analysis", params={"application_id": identifier}, json=job).json() == analysis
        assert restarted.get(path).json()["draft"] == saved
        assert provider.calls == 1

        added_to_profile = restarted.post("/api/profile/evidence", json={
            "confirmed": True, "profile_revision": confirmed["revision"],
            "fact": {"section": "skill", "text": "ETL for a fictional dashboard."},
        }).json()["profile"]
        assert restarted.get(path).json()["draft"] == {**saved, "profile_revision": added_to_profile["revision"]}
        assert restarted.put(path, json=saved).status_code == 409
        assert restarted.delete("/api/profile").status_code == 204
        assert restarted.get(path).json() is None


def test_export_preserves_confirmed_content_until_explicitly_removed_and_blocks_contact_only(client, confirmed):
    data = {"profile_revision": confirmed["revision"], "evidence_ids": []}
    response = client.post("/api/resumes/export", json=data)
    assert response.status_code == 200
    paragraphs = {item.text for item in Document(BytesIO(response.content)).paragraphs}
    assert {fact["text"] for fact in confirmed["facts"]} <= paragraphs

    project = next(fact for fact in confirmed["facts"] if fact["section"] == "project")
    trimmed = client.post("/api/resumes/export", json={**data, "omitted_evidence_ids": [project["id"]]})
    assert project["text"] not in {item.text for item in Document(BytesIO(trimmed.content)).paragraphs}

    invalid = client.post("/api/resumes/export", json={
        **data, "omitted_evidence_ids": [fact["id"] for fact in confirmed["facts"] if fact["section"] != "contact"],
    })
    assert invalid.status_code == 422
    assert "Keep at least one confirmed" in invalid.json()["detail"]


@pytest.mark.parametrize(("clause", "clearance", "eligibility", "requires_gate"), [
    ("An active Secret security clearance is mandatory.", "unknown", "requires_verification", True),
    ("An active Secret security clearance is mandatory.", "none", "ineligible", True),
    ("An active Secret security clearance is mandatory.", "secret", "eligible", True),
    ("Active Top Secret security clearance with SCI is mandatory.", "top_secret", "requires_verification", True),
    ("Applicants must be able to obtain a security clearance.", "none", "requires_verification", True),
    ("An active security clearance is preferred.", "none", "eligible", False),
    ("No security clearance is required.", "none", "eligible", False),
])
def test_clearance_is_a_distinct_gate(client, confirmed, clause, clearance, eligibility, requires_gate):
    market = next(item for item in client.get("/api/markets").json() if item["id"] == "us")
    market["preferences"]["security_clearance"] = clearance
    assert client.put("/api/markets/us", json=market).status_code == 200
    job = {"title": "Synthetic Analyst", "company": "Example Analytics", "location": "Seattle, WA",
           "description": f"Required skills\nPython and SQL\n{clause}\nVisa sponsorship is available."}
    response = client.post("/api/screening", json=job)
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["eligibility"] == eligibility
    checks = [check for check in result["checks"] if check["kind"] == "security_clearance"]
    assert bool(checks) == requires_gate
    if checks:
        source = next(item for item in result["requirements"] if item["id"] == checks[0]["requirement_id"])
        assert source["quote"] == clause
    if eligibility == "requires_verification":
        assert result["recommendation"] == "verify_first"
    if eligibility == "ineligible":
        assert result["recommendation"] == "skip"
