from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from openai import OpenAI
from pydantic import SecretStr

from jobfit.main import create_app
from jobfit.mock_feedback import MAX_WEBM_BYTES, WEBM_HEADER, OpenAIMockCoach, RubricAssessment, verified_feedback

AUDIO = WEBM_HEADER + b"synthetic-private-audio-fixture"
ANSWER = "I validate synthetic source totals before joining the orders."
AUDIO_HEADERS = {"Content-Type": "audio/webm", "X-JobFit-Audio-Consent": "yes"}


def mock_path(client):
    posting = client.post("/api/jobs", json={
        "title": "Data Analyst", "company": "Synthetic Analytics",
        "description": "Requirements:\nSQL required. Validate reports and investigate discrepancies.",
    })
    assert posting.status_code == 201
    root = f"/api/jobs/{posting.json()['id']}/interviews"
    round_ = client.post(root, json={"stage": "Technical screen", "notes": "Synthetic private note"})
    assert round_.status_code == 201
    return f"{root}/{round_.json()['round']['id']}/mock"


class TestCoach:
    __test__ = False

    def __init__(self):
        self.calls = []

    def transcribe(self, audio):
        assert audio == AUDIO
        self.calls.append("voice")
        return ANSWER

    def assess(self, **data):
        self.calls.append(data)
        dimensions = {
            name: {"points": points, "feedback": "Synthetic feedback", "quote": quote}
            for name, points, quote in (
                ("relevance", 4, "source totals"), ("structure", 3, None),
                ("specificity", 5, "an invented excerpt"), ("reasoning", 2, None),
            )
        }
        return RubricAssessment.model_validate({"dimensions": dimensions, "next_step": "Describe an example test."})


def test_feedback_is_optional_in_demo(client):
    path = mock_path(client)
    mock = client.get(path).json()
    assert mock["feedback_available"] is False
    assert mock["questions"][0]["id"]
    assert client.post(path + "/transcribe", content=AUDIO, headers=AUDIO_HEADERS).status_code == 409
    assert client.post(path + f"/questions/{mock['questions'][0]['id']}/score",
                       json={"answer": ANSWER, "confirmed_send": True}).status_code == 409


def test_transcription_and_scoring_are_explicit_metered_and_ephemeral(settings, provider):
    settings = settings.model_copy(update={"jobfit_mode": "openai", "openai_api_key": SecretStr("synthetic-key"),
                                           "jobfit_openai_daily_call_limit": 2})
    coach = TestCoach()
    with TestClient(create_app(settings, provider, mock_coach=coach), base_url="http://127.0.0.1") as client:
        path = mock_path(client)
        mock = client.get(path).json()
        assert mock["feedback_available"] is True
        question = mock["questions"][0]
        score_path = path + f"/questions/{question['id']}/score"
        assert coach.calls == []
        preflight = client.options(path + "/transcribe", headers={
            "Origin": "http://127.0.0.1:5173", "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-jobfit-audio-consent",
        })
        assert preflight.status_code == 200
        assert client.post(path + "/transcribe", content=AUDIO, headers={"Content-Type": "audio/webm"}).status_code == 422
        assert client.post(path + "/transcribe", content=AUDIO, headers={"Content-Type": "audio/wav"}).status_code == 415
        assert client.post(path + "/transcribe", content=b"not webm", headers=AUDIO_HEADERS).status_code == 422
        assert client.post(path + "/transcribe", content=WEBM_HEADER + bytes(MAX_WEBM_BYTES),
                           headers=AUDIO_HEADERS).status_code == 413
        assert client.post(score_path, json={"answer": ANSWER, "confirmed_send": False}).status_code == 422
        assert client.post(path + "/questions/stale/score",
                           json={"answer": ANSWER, "confirmed_send": True}).status_code == 409
        bad_path = path.replace(path.split("/")[-2], str(uuid4()))
        assert client.post(bad_path + "/transcribe", content=AUDIO, headers=AUDIO_HEADERS).status_code == 404
        assert coach.calls == []
        result = client.post(path + "/transcribe", content=AUDIO, headers=AUDIO_HEADERS)
        assert result.status_code == 200 and result.json()["text"] == ANSWER
        scored = client.post(score_path, json={"answer": ANSWER, "confirmed_send": True})
        assert scored.status_code == 200, scored.text
        assert scored.json()["score"] == 70
        assert scored.json()["dimensions"]["relevance"]["quote"] == "source totals"
        assert scored.json()["dimensions"]["specificity"]["quote"] is None
        assert coach.calls == ["voice", {
            "question": question["prompt"], "rubric": question["rubric"], "category": question["category"],
            "jd_quote": question["jd_quote"], "answer": ANSWER,
        }]
        assert client.post(score_path, json={"answer": ANSWER, "confirmed_send": True}).status_code == 429
        tracked = settings.database_path.read_bytes()
        assert ANSWER.encode() not in tracked and AUDIO not in tracked


def test_transcription_sdk_sends_webm_and_returns_recognized_text():
    def response(request):
        assert request.url.path == "/v1/audio/transcriptions"
        assert b'name="model"\r\n\r\ngpt-transcribe' in request.content
        assert b'filename="mock-answer.webm"' in request.content
        assert AUDIO in request.content
        return httpx.Response(200, json={"text": ANSWER, "languages": [{"code": "en"}]})

    coach = OpenAIMockCoach("synthetic-key", "synthetic-model", "gpt-transcribe")
    with httpx.Client(transport=httpx.MockTransport(response)) as http:
        coach.llm.client = OpenAI(api_key="synthetic-key", http_client=http)
        assert coach.transcribe(AUDIO) == ANSWER


def test_insufficient_answer_does_not_get_a_numeric_score():
    result = verified_feedback(RubricAssessment(dimensions=None, next_step="Explain your first step."), "Unsure")
    assert result.score is None
