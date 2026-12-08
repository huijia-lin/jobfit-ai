import csv
from io import StringIO

from jobfit.job_families import TAXONOMY_VERSION


ANALYST = {
    "title": "BI Analyst",
    "company": "Fictional Cohort Analytics",
    "description": "Develop Power BI reports and maintain the reporting catalog for internal users.",
    "requisition_id": "FAMILY-001",
    "location": "Seattle, WA",
    "category": "Finance Operations",
}


def test_family_filter_and_manual_override_preserve_posting_identity_and_history(client):
    first = client.post("/api/jobs", json=ANALYST)
    assert first.status_code == 201, first.text
    original = first.json()
    alternate = {**ANALYST, "title": "Business Intelligence Analyst", "requisition_id": "FAMILY-002"}
    second = client.post("/api/jobs", json=alternate)
    assert second.status_code == 201, second.text
    assert original["id"] != second.json()["id"]
    assert original["job_family"]["id"] == second.json()["job_family"]["id"] == "business_intelligence"
    assert original["title"] == "BI Analyst" and second.json()["title"] == alternate["title"]
    assert original["category"] == "Finance Operations"

    def export(**params):
        response = client.get("/api/jobs/export.csv", params=params).raise_for_status()
        return list(csv.DictReader(StringIO(response.content.decode("utf-8-sig"))))

    rows = export(market_id="us", job_family="business_intelligence")
    assert {row["requisition_id"] for row in rows} == {"FAMILY-001", "FAMILY-002"}
    assert {row["job_family_taxonomy_version"] for row in rows} == {TAXONOMY_VERSION}
    assert {row["job_family_source"] for row in rows} == {"title"}
    assert not export(market_id="hk", job_family="business_intelligence")
    assert client.get("/api/jobs/export.csv", params={"job_family": "not-a-family"}).status_code == 422

    path = "/api/jobs/" + original["id"]
    client.post(path + "/applied").raise_for_status()
    snapshot = client.get(path + "/snapshots").raise_for_status().json()[0]
    assert snapshot["job_family"] == original["job_family"]
    assert snapshot["posting"]["title"] == original["title"]
    updated = client.put(path, json={**ANALYST, "job_family_override": "data_analytics"}).raise_for_status().json()
    assert updated["job_family"]["source"] == "manual"
    assert updated["job_family"]["id"] == "data_analytics"
    assert updated["requisition_id"] == original["requisition_id"] and updated["applied_at"]
    assert client.put(path, json=ANALYST).raise_for_status().json()["job_family"] == updated["job_family"]
    assert client.get(path + "/snapshots").raise_for_status().json()[0] == snapshot
    assert [row["id"] for row in export(job_family="data_analytics")] == [original["id"]]

    forced_unknown = client.put(path, json={**ANALYST, "job_family_override": "unknown"}).raise_for_status().json()
    assert forced_unknown["job_family"]["source"] == "manual" and forced_unknown["job_family"]["id"] == "unknown"
    restored = client.put(path, json={**ANALYST, "job_family_override": None}).raise_for_status().json()
    assert restored["job_family"] == original["job_family"]


def test_description_fallback_evidence_and_taxonomy_choices(client):
    posting = {**ANALYST, "title": "Business Analyst",
               "description": "Responsibilities\nBuild Power BI dashboards for the sales team.\nDefine DAX measures for reporting."}
    job = client.post("/api/jobs", json=posting).raise_for_status().json()
    family = job["job_family"]
    assert family["source"] == "description" and family["id"] == "business_intelligence"
    assert family["evidence"] == ["Build Power BI dashboards for the sales team.", "Define DAX measures for reporting."]
    choices = client.get("/api/job-families").raise_for_status().json()
    assert {item["id"] for item in choices} >= {"data_analytics", "product_analytics", "business_intelligence", "unknown"}
    assert client.put("/api/jobs/" + job["id"], json={**posting, "job_family_override": "unlisted"}).status_code == 422


def test_job_family_correction_keeps_prepared_resume_current(client, corpus, confirmed):
    posting = {
        **corpus["jobs"][1]["job"], "url": "https://example.test/jobs/family-030", "requisition_id": "FAMILY-030",
        "description": "Responsibilities\nBuild internal reports.\nRequired skills\nPython and SQL\nVisa sponsorship is available.",
    }
    record = client.post("/api/jobs", json=posting).raise_for_status().json()
    path = "/api/jobs/" + record["id"]
    client.post("/api/analysis", params={"application_id": record["id"]}, json=posting).raise_for_status()
    prepared = client.get(path + "/application-draft").raise_for_status().content
    updated = client.put(path, json={**posting, "job_family_override": "business_intelligence"}).raise_for_status().json()
    assert updated["application_packet"] and not updated["draft_needs_update"]
    assert client.get(path + "/application-draft").raise_for_status().content == prepared
