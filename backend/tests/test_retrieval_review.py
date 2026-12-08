from fastapi.testclient import TestClient
from pytest import approx

from jobfit.main import create_app
from jobfit.retrieval_review_report import agreement

BASE = "/api/retrieval-reviews"
QUERY = {"title": "Sales Insights Analyst", "company": "Fictional Lantern",
         "description": "Use SQL and Power BI to prepare weekly retail metrics and review trends.",
         "requisition_id": "LAB-10", "location": "Seattle, WA"}


def references(client):
    jobs = [
        {**QUERY, "title": "Retail BI Analyst"},
        {**QUERY, "title": "BI Reporting Analyst", "requisition_id": "LAB-20"},
        {"title": "Music Teacher", "company": "Synthetic Music School", "requisition_id": "LAB-30",
         "location": "Seattle, WA", "description": "Teach piano technique and organize recitals for students."},
    ]
    ids = []
    for job in jobs:
        response = client.post("/api/jobs", json={**job, "notes": "Synthetic note excluded from review"})
        assert response.status_code == 201, response.text
        ids.append(response.json()["id"])
    return ids


def create(client, ids):
    response = client.post(BASE, json={"query": QUERY, "candidate_job_ids": ids})
    assert response.status_code == 201, response.text
    return response.json()


def rate(client, path, pair, role, label):
    return client.put(f"{path}/pairs/{pair}?role={role}", json={"label": label})


def ratings(client, path, pair_ids, role, labels):
    for pair, label in zip(pair_ids, labels, strict=True):
        rate(client, path, pair, role, label).raise_for_status()
    client.post(path + "/finalize", params={"role": role}).raise_for_status()


def test_blinded_workflow_adjudication_and_report(client, settings):
    ids = references(client)
    batch = create(client, ids)
    assert create(client, list(reversed(ids)))["id"] == batch["id"]
    pairs = [item["id"] for item in batch["pairs"]]
    path = BASE + "/" + batch["id"]
    assert client.post(path + "/finalize", params={"role": "a"}).status_code == 409
    assert rate(client, path, pairs[0], "adjudicator", "same").status_code == 409
    ratings(client, path, pairs, "a", ["same", "related", "unrelated"])
    assert rate(client, path, pairs[0], "a", "unrelated").status_code == 409
    for role in ("b", "adjudicator"):
        blinded = client.get(path, params={"role": role}).json()
        assert all(item["label"] is None and item["reviewer_a"] is None
                   and item["resolved"] is None for item in blinded["pairs"])
    assert client.get(BASE + "/report").json()["double_reviewed_pairs"] == 0
    ratings(client, path, pairs, "b", ["same", "unrelated", "unrelated"])
    adjudication = client.get(path, params={"role": "adjudicator"}).json()
    assert adjudication["pairs"][1]["reviewer_a"] == "related"
    assert adjudication["pairs"][1]["reviewer_b"] == "unrelated"
    assert rate(client, path, pairs[0], "adjudicator", "related").status_code == 409
    pending = client.get(BASE + "/report").json()
    assert pending["pending_adjudication"] == 1 and pending["scored_batches"] == 0
    assert pending["agreement"] == approx(2 / 3) and pending["cohen_kappa"] == approx(0.5)
    rate(client, path, pairs[1], "adjudicator", "related").raise_for_status()
    report = client.get(BASE + "/report", params={"market_id": "us"}).json()
    assert report["scored_batches"] == 1 and report["resolved_pairs"] == 3
    assert report["methods"]["rules"]["exact_recovered"] == 1
    assert report["methods"]["rules"]["wrong_review_flags"] == 1
    assert report["methods"]["lexical"]["wrong_review_flags"] == 0
    assert client.get(BASE + "/report", params={"market_id": "hk"}).json()["total_batches"] == 0
    blind = client.get(path, params={"role": "a"}).json()["pairs"][1]
    assert blind["reviewer_b"] is None and blind["resolved"] is None and blind["label"] == "related"
    assert "notes" not in batch["pairs"][0]["posting"]
    assert "Fictional Lantern" not in str(report)

    with TestClient(create_app(settings), base_url="http://127.0.0.1") as reopened:
        assert reopened.get(path, params={"role": "adjudicator"}).json()["pairs"][1]["resolved"] == "related"
        assert reopened.delete("/api/jobs/" + ids[0]).status_code == 204
        assert reopened.get(path, params={"role": "a"}).status_code == 404
        assert reopened.get(BASE + "/report").json()["total_pairs"] == 0


def test_unknown_keeps_shortlist_unscored_and_posting_snapshots_fixed(client):
    ids = references(client)
    assert client.post(BASE, json={"query_job_id": ids[0], "candidate_job_ids": ids}).status_code == 422
    assert client.post(BASE, json={"query": QUERY, "candidate_job_ids": [ids[0], ids[0], ids[1]]}).status_code == 422
    batch = create(client, ids)
    pair_ids = [item["id"] for item in batch["pairs"]]
    path = BASE + "/" + batch["id"]
    ratings(client, path, pair_ids, "a", ["same", "related", "unknown"])
    ratings(client, path, pair_ids, "b", ["same", "related", "unknown"])
    client.put("/api/jobs/" + ids[2], json={
        "title": "Edited music posting", "company": "Synthetic Music School", "requisition_id": "LAB-30",
        "description": "Teach theory and coach small groups of students in music history.",
    }).raise_for_status()
    assert client.get(path, params={"role": "a"}).json()["pairs"][2]["posting"]["title"] == "Music Teacher"
    report = client.get(BASE + "/report").json()
    assert report["unknown_pairs"] == 1 and report["resolved_pairs"] == 2
    assert report["pending_adjudication"] == 0 and report["scored_batches"] == 0 and report["agreement"] == 1
    rate(client, path, pair_ids[2], "adjudicator", "unrelated").raise_for_status()
    assert client.get(BASE + "/report").json()["scored_batches"] == 1
    assert client.delete("/api/data").status_code == 204
    assert client.get(BASE).json() == []


def test_agreement_is_undefined_without_variation():
    assert agreement([]) == (None, None)
    assert agreement([("same", "same"), ("same", "same")]) == (1, None)
