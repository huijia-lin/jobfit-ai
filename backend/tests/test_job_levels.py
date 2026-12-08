import csv
from io import StringIO

from jobfit.job_levels import LEVEL_VERSION

POSTING = {
    "title": "Senior BI Analyst",
    "company": "Fictional Level Analytics",
    "description": "Build Power BI reporting dashboards for internal teams. Partner with operations analysts on weekly reporting.",
    "location": "Seattle, WA",
    "requisition_id": "LEVEL-001",
    "seniority": "Employer level 6",
}


def test_independent_level_and_family_overrides_and_immutable_application_snapshot(client):
    saved = client.post("/api/jobs", json={**POSTING, "job_family_override": "data_analytics"}).raise_for_status().json()
    assert saved["title"] == POSTING["title"] and saved["seniority"] == POSTING["seniority"]
    assert saved["job_level"]["id"] == "senior" and saved["job_level"]["evidence"] == [POSTING["title"]]
    assert saved["job_family"]["id"] == "data_analytics" and saved["job_family"]["source"] == "manual"
    path = "/api/jobs/" + saved["id"]
    client.post(path + "/applied").raise_for_status()
    original = client.get(path + "/snapshots").raise_for_status().json()[0]
    assert original["job_level"] == saved["job_level"]
    revised = client.put(path, json={**POSTING, "job_level_override": "staff"}).raise_for_status().json()
    assert revised["job_family"] == saved["job_family"]
    assert revised["job_level"]["id"] == "staff" and revised["job_level"]["source"] == "manual"
    assert revised["applied_at"] and revised["requisition_id"] == POSTING["requisition_id"]
    latest = client.put(path, json={**POSTING, "job_family_override": None}).raise_for_status().json()
    assert latest["job_level"] == revised["job_level"] and latest["job_family"]["id"] == "business_intelligence"
    assert client.get(path + "/snapshots").raise_for_status().json()[0] == original
    cleared = client.put(path, json={**POSTING, "job_level_override": None}).raise_for_status().json()
    assert cleared["job_level"] == saved["job_level"]


def test_scope_and_csv_filters(client):
    role = {**POSTING, "title": "Lead BI Analyst", "requisition_id": "LEVEL-002",
            "description": "This role has no direct reports. Set technical direction across multiple engineering teams. "
                           "Define architecture standards for multiple engineering teams."}
    lead = client.post("/api/jobs", json=role).raise_for_status().json()
    direct = client.post("/api/jobs", json=POSTING).raise_for_status().json()
    assert direct["id"] != lead["id"] and direct["job_family"]["id"] == lead["job_family"]["id"]
    assert lead["job_level"]["id"] == "staff" and lead["job_level"]["source"] == "scope"
    assert lead["job_level"]["track"] == "individual_contributor"
    assert lead["job_level"]["track_evidence"] == ["This role has no direct reports."]
    assert len(lead["job_level"]["evidence"]) == 2
    assert all(quote in role["description"] for quote in lead["job_level"]["evidence"])

    response = client.get("/api/jobs/export.csv", params={
        "market_id": "us", "job_family": "business_intelligence", "job_level": "staff",
    }).raise_for_status()
    row, = csv.DictReader(StringIO(response.content.decode("utf-8-sig")))
    assert row["id"] == lead["id"]
    assert row["title"] == role["title"] and row["job_level_label"] == "Staff"
    assert row["job_level_source"] == "scope" and row["job_level_version"] == LEVEL_VERSION
    assert row["job_level_track"] == "individual_contributor"
    assert client.get("/api/jobs/export.csv", params={"job_level": "invalid"}).status_code == 422


def test_people_management_is_separate_from_ic_level(client):
    role = {**POSTING, "title": "Senior Engineering Manager",
            "description": "Manage a team of software engineers. Own performance reviews for your direct reports."}
    saved = client.post("/api/jobs", json=role).raise_for_status().json()
    assert saved["job_level"]["id"] == "unknown"
    assert saved["job_level"]["track"] == "people_management"
    assert saved["job_level"]["track_evidence"] == ["Manage a team of software engineers."]
    levels = client.get("/api/job-levels").raise_for_status().json()
    assert {level["id"] for level in levels} == {"junior", "mid", "senior", "staff", "principal", "unknown"}
