import json
from datetime import UTC, datetime

import httpx
from fastapi.testclient import TestClient
from openai import OpenAI
from pydantic import SecretStr

from jobfit.interview_research import OpenAIInterviewResearch, ReportedTheme, ResearchResult, SearchContext
from jobfit.main import create_app
from jobfit.store import Store

POSTING = {
    "title": "Data Analyst",
    "company": "Synthetic Analytics",
    "description": "Requirements:\nPython and SQL required. Design metrics and validate reports. recruiter@example.test.",
}
REPORT = {
    "title": "Synthetic interview account",
    "url": "https://www.reddit.com/r/mock/comments/test/interview/",
    "topic": "SQL joins and validation",
    "summary": "The fixture author describes a data validation exercise.",
    "relevance": "same_company_role",
    "category": "technical",
    "reported_date": "2026-01-01",
}


def make_round(client):
    response = client.post("/api/jobs", json=POSTING)
    assert response.status_code == 201, response.text
    job = response.json()
    path = f"/api/jobs/{job['id']}/interviews"
    round_body = {"stage": "Technical screen with Private Person", "format": "video",
                  "notes": "Private interview notes", "recruiter": "Private Recruiter",
                  "meeting_url": "https://example.test/private-meeting"}
    response = client.post(path, json=round_body)
    assert response.status_code == 201, response.text
    return job, f"{path}/{response.json()['round']['id']}"


def test_demo_mock_is_grounded_without_live_search_or_profile(client):
    job, path = make_round(client)
    response = client.get(path + "/mock")
    assert response.status_code == 200, response.text
    mock = response.json()
    assert mock["search_available"] is False
    assert mock["research"] is None
    assert "SQL" in " ".join(item["prompt"] for item in mock["questions"])
    assert all(item["jd_quote"] in job["description"] for item in mock["questions"] if item["jd_quote"])
    assert all(item["report_url"] is None for item in mock["questions"])
    assert client.post(path + "/mock/research", json={"confirmed_public_search": True}).status_code == 409


def test_research_is_explicit_round_scoped_reusable_and_deletable(settings, provider):
    calls = []

    def search(context):
        calls.append(context.model_dump())
        reports = [
            ReportedTheme.model_validate(REPORT),
            ReportedTheme.model_validate({**REPORT, "url": "https://www.glassdoor.com/Interview/synthetic.htm",
                                          "relevance": "similar_role"}),
        ]
        return ResearchResult(retrieved_at=datetime.now(UTC), model="synthetic-test-model", reports=reports)

    settings = settings.model_copy(update={
        "jobfit_mode": "openai", "openai_api_key": SecretStr("synthetic-test-key"),
        "jobfit_openai_daily_call_limit": 3,
    })
    with TestClient(create_app(settings, provider, interview_search=search), base_url="http://127.0.0.1") as client:
        job, path = make_round(client)
        assert client.get(path + "/mock").json()["research"] is None
        assert client.post(path + "/mock/research", json={"confirmed_public_search": False}).status_code == 422
        assert calls == []
        response = client.post(path + "/mock/research", json={"confirmed_public_search": True})
        assert response.status_code == 200, response.text
        mock = response.json()
        assert calls == [{"company": "Synthetic Analytics", "role": "Data Analyst", "stage": "technical",
                          "format": "video", "jd_topics": ["Python", "SQL"]}]
        assert len(mock["research"]["reports"]) == 2
        inspired = [item for item in mock["questions"] if item["report_url"]]
        assert len(inspired) == 1  # Two reports mention the same theme.
        assert "SQL" in inspired[0]["jd_quote"]
        assert all("rubric" in item for item in mock["questions"])
        assert client.post(path + "/mock/research", json={"confirmed_public_search": True}).json() == mock
        assert len(calls) == 1
        edited = client.put(path, json={"stage": "Final round", "format": "video"})
        assert edited.status_code == 200
        assert client.get(path + "/mock").json()["research"] is None
        latest = client.post(path + "/mock/research", json={"confirmed_public_search": True, "refresh": True})
        assert latest.status_code == 200
        assert calls[-1]["stage"] == "final"
        assert client.delete(path + "/mock/research").status_code == 204
        assert client.get(path + "/mock").json()["research"] is None
        assert client.post(path + "/mock/research", json={"confirmed_public_search": True}).status_code == 200
        over_budget = client.post(path + "/mock/research", json={"confirmed_public_search": True, "refresh": True})
        assert over_budget.status_code == 429
        assert len(calls) == 3
        assert client.get(path + "/mock").status_code == 200
        assert client.delete(f"/api/jobs/{job['id']}").status_code == 204
        with Store(settings.database_path).connect() as connection:
            assert connection.execute("SELECT count(*) FROM interview_research").fetchone()[0] == 0


def test_openai_sdk_ignores_unobserved_unsafe_and_duplicate_urls():
    input_context = SearchContext(company="Synthetic Analytics", role="Data Analyst", stage="technical",
                                  format="video", jd_topics=["SQL"])
    outside = "https://reddit.com.example.test/untrusted"
    unseen = "https://www.glassdoor.com/Interview/not-returned.htm"
    post = "https://www.1point3acres.com/bbs/forum.php?mod=viewthread&tid=123"
    reports = [
        REPORT,
        {**REPORT, "url": REPORT["url"] + "?utm_source=test"},
        {**REPORT, "url": outside},
        {**REPORT, "url": unseen},
        {**REPORT, "url": post, "relevance": "similar_role"},
    ]
    output = [
        {"type": "web_search_call", "id": "ws_fixture", "status": "completed", "action": {
            "type": "search", "query": "Synthetic Analytics Data Analyst SQL 面经", "sources": [
                {"type": "url", "url": url} for url in [REPORT["url"], outside, post]
            ],
        }},
        {"id": "msg_fixture", "type": "message", "status": "completed", "role": "assistant", "content": [{
            "type": "output_text", "text": json.dumps({"reports": reports}), "annotations": [],
        }]},
    ]

    def respond(request):
        body = json.loads(request.content)
        assert body["tools"][0]["filters"]["allowed_domains"] == ["reddit.com", "glassdoor.com", "1point3acres.com"]
        assert body["tool_choice"] == "required"
        assert not body["store"]
        assert json.loads(body["input"][1]["content"]) == input_context.model_dump()
        return httpx.Response(200, json={"id": "resp_fixture", "object": "response", "status": "completed",
                                        "created_at": 0, "model": "fixture", "output": output})

    search = OpenAIInterviewResearch("synthetic-test-key", "fixture")
    with httpx.Client(transport=httpx.MockTransport(respond)) as transport:
        search.client = OpenAI(api_key="synthetic-test-key", http_client=transport)
        result = search(input_context)
    assert [report.url for report in result.reports] == [REPORT["url"].rstrip("/"), post]
