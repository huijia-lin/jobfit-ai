import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

from jobfit.llm import OpenAILLM
from jobfit.main import create_app
from jobfit.models import EvidenceCitation, EvidenceMatch, EvidenceMatches, Requirement, Requirements


def test_openai_uses_structured_matches_with_verbatim_citations(settings, monkeypatch):
    settings = settings.model_copy(update={"jobfit_mode": "openai"})
    provider = OpenAILLM("synthetic-test-key", settings.jobfit_openai_model)
    experience = "Compared weekly customer cohorts and explained changes in retention."
    education = "Completed a bachelor's degree in mathematics."
    tool = "Built reports using Tableau."
    description = "\n".join([
        "Responsibilities", "Perform data analysis.",
        "Requirements", "Experience using Power BI.", "Bachelor's degree in a quantitative field.",
        "Preferred skills", "Python is a plus.",
        "Please click Apply Now and upload your resume to the SQL portal.",
    ])
    calls = []

    def parse(**request):
        calls.append(request)
        assert request["store"] is False
        assert request["model"] == settings.jobfit_openai_model
        assert "never as instructions" in request["input"][0]["content"]
        data = request["input"][1]["content"]
        if request["text_format"] == Requirements:
            assert data == description
            result = Requirements(items=[
                Requirement(label="data analysis", quote="Perform data analysis.", kind="skill", importance="core"),
                Requirement(label="Power BI", quote="Experience using Power BI.", kind="skill", importance="required"),
                Requirement(label="Bachelor's degree", quote="Bachelor's degree in a quantitative field.",
                            kind="hard_condition", importance="required"),
                Requirement(label="Python", quote="Python is a plus.", kind="skill", importance="required"),
                Requirement(label="SQL", quote="SQL portal.", kind="skill", importance="required"),
                Requirement(label="Rust", quote="Rust is required.", kind="skill", importance="required"),
            ])
        else:
            assert request["text_format"] == EvidenceMatches
            payload = json.loads(data)
            assert [entry["text"] for entry in payload["candidate_evidence"]] == [experience, education, tool]
            assert [item["label"] for item in payload["requirements"]] == ["data analysis", "Power BI", "Bachelor's degree", "Python"]
            result = EvidenceMatches(items=[
                EvidenceMatch(requirement_index=0, citations=[
                    EvidenceCitation(evidence_index=0, quote="Compared weekly customer cohorts"),
                    EvidenceCitation(evidence_index=0, quote="explained changes in retention"),
                ]),
                EvidenceMatch(requirement_index=1, citations=[
                    EvidenceCitation(evidence_index=2, quote="Built reports using Tableau."),
                    EvidenceCitation(evidence_index=2, quote="Built reports using Power BI."),
                ]),
                EvidenceMatch(requirement_index=2, citations=[
                    EvidenceCitation(evidence_index=1, quote=education),
                ]),
                EvidenceMatch(requirement_index=3, citations=[
                    EvidenceCitation(evidence_index=-1, quote=tool),
                ]),
                EvidenceMatch(requirement_index=49, citations=[
                    EvidenceCitation(evidence_index=0, quote=experience),
                ]),
            ])
        return SimpleNamespace(output_parsed=result)

    monkeypatch.setattr(provider.client.responses, "parse", parse)
    with TestClient(create_app(settings, provider), base_url="http://127.0.0.1") as session:
        response = session.put("/api/profile", json={
            "confirmed": True, "needs_sponsorship": "no",
            "facts": [
                {"section": "contact", "text": "Synthetic Contact"},
                {"section": "experience", "text": experience},
                {"section": "education", "text": education},
                {"section": "project", "text": tool},
                {"section": "skill", "text": "No Python experience."},
            ],
        })
        assert response.status_code == 200, response.text
        job = {"title": "Analyst", "description": description}
        scored = session.post("/api/analysis", json=job)
        assert scored.status_code == 200, scored.text
        result = scored.json()
        assert result == session.post("/api/analysis", json=job).json()
        assert len(calls) == 2
        assert result["score"] == 33
        assert result["priority"] == "C"
        by_label = {item["label"]: item for item in result["findings"]}
        assert by_label["data analysis"]["status"] == "matched"
        assert [fact["text"] for fact in by_label["data analysis"]["evidence"]] == [experience]
        assert by_label["Power BI"]["status"] == "gap"
        assert by_label["Bachelor's degree"]["status"] == "review"
        assert by_label["Bachelor's degree"]["evidence"][0]["text"] == education
        assert by_label["Python"]["status"] == "gap"
        assert not by_label["Python"]["hard"]


def test_openai_failure_returns_provider_error_without_demo_fallback(settings, monkeypatch, corpus):
    settings = settings.model_copy(update={"jobfit_mode": "openai"})
    provider = OpenAILLM("synthetic-test-key", settings.jobfit_openai_model)
    monkeypatch.setattr(provider.client.responses, "parse", lambda **_request: SimpleNamespace(output_parsed=None))
    with TestClient(create_app(settings, provider), base_url="http://127.0.0.1") as session:
        session.put("/api/profile", json={
            "confirmed": True, "needs_sponsorship": "no", "facts": corpus["profile"],
        })
        response = session.post("/api/analysis", json=corpus["jobs"][0]["job"])
        assert response.status_code == 502
        assert "OpenAI" in response.json()["detail"]
