import logging
from datetime import UTC, datetime
from threading import Lock
from time import monotonic, sleep
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi.testclient import TestClient

from jobfit.gmail import GMAIL_REDIRECT, GMAIL_SCOPE, GmailClient
from jobfit.mail_agent import CallbackLogFilter
from jobfit.main import create_app


class SyntheticGmail:
    def __init__(self):
        self.mail = {}
        self.lock = Lock()
        self.calls: list[str] = []
        self.revoked = False
        self.failure = False
        self.client = GmailClient("test-client", "test-secret", httpx.Client(transport=httpx.MockTransport(self.handle)))

    def add(self, identifier, subject, snippet):
        with self.lock:
            self.mail[identifier] = {
                "internalDate": str(int(datetime.now(UTC).timestamp() * 1000)),
                "payload": {"headers": [{"name": "Subject", "value": subject}]},
                "snippet": snippet,
            }

    def handle(self, request):
        path = request.url.path
        self.calls.append(path)
        if path == "/token":
            form = parse_qs(request.content.decode())
            if form["grant_type"] == ["authorization_code"]:
                assert form["code"] == ["synthetic-code"]
                assert form["redirect_uri"] == [GMAIL_REDIRECT]
                assert len(form["code_verifier"][0]) >= 43
                return httpx.Response(200, json={"refresh_token": "test-refresh", "access_token": "test-access", "scope": GMAIL_SCOPE})
            assert form["refresh_token"] == ["test-refresh"]
            return httpx.Response(200, json={"access_token": "test-access", "expires_in": 3600})
        if path == "/revoke":
            assert parse_qs(request.content.decode()) == {"token": ["test-refresh"]}
            self.revoked = True
            return httpx.Response(200)
        assert request.headers["authorization"] == "Bearer test-access"
        if path.endswith("/profile"):
            assert request.url.params["fields"] == "emailAddress"
            return httpx.Response(200, json={"emailAddress": "synthetic@example.test"})
        with self.lock:
            if path.endswith("/messages"):
                if self.failure:
                    return httpx.Response(503)
                query = request.url.params["q"]
                assert "after:" in query and "before:" in query and "interview" in query
                identifiers = list(self.mail)
                if "pageToken" not in request.url.params and len(identifiers) > 1:
                    return httpx.Response(200, json={"messages": [{"id": identifiers[0]}], "nextPageToken": "test-page-2"})
                if "pageToken" in request.url.params:
                    assert request.url.params["pageToken"] == "test-page-2"
                    identifiers = identifiers[1:]
                return httpx.Response(200, json={"messages": [{"id": identifier} for identifier in identifiers]})
            mail = self.mail[path.rsplit("/", 1)[1]]
            if request.url.params["format"] == "metadata":
                assert request.url.params["fields"] == "payload(headers(name,value))"
                assert request.url.params["metadataHeaders"] == "Subject"
                return httpx.Response(200, json={"payload": mail["payload"]})
            assert request.url.params["format"] == "full"
            assert request.url.params["fields"] == "internalDate,snippet"
            return httpx.Response(200, json={key: mail[key] for key in ("internalDate", "snippet")})


def await_status(client, predicate):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        result = client.get("/api/gmail").json()
        if predicate(result):
            return result
        sleep(0.025)
    raise AssertionError("The Gmail check did not reach the expected state.")


def save_job(client, title, company, requisition):
    saved = client.post("/api/jobs", json={
        "title": title, "company": company, "requisition_id": requisition,
        "description": f"Synthetic job posting for a {title} position. Reference {requisition}.",
    })
    assert saved.status_code == 201, saved.text
    identifier = saved.json()["id"]
    assert client.post(f"/api/jobs/{identifier}/applied").json()["stage"] == "applied"
    return identifier


def stored_job(client, identifier):
    return next(item for item in client.get("/api/jobs").json() if item["id"] == identifier)


def test_no_tracking_without_gmail_opt_in(client):
    status = client.get("/api/gmail").json()
    assert not status["configured"] and not status["connected"]
    assert client.post("/api/gmail/connect", json={"confirmed": False}).status_code == 422
    assert client.post("/api/gmail/connect", json={"confirmed": True}).status_code == 503
    assert client.post("/api/gmail/sync").status_code == 409


def test_background_gmail_import_review_retry_and_disconnect(settings):
    gmail = SyntheticGmail()
    with TestClient(create_app(settings, gmail=gmail.client), base_url="http://127.0.0.1") as client:
        analyst = save_job(client, "Data Analyst", "Example North", "REQ-42")
        engineer = save_job(client, "Data Engineer", "Example North", "REQ-75")
        another = save_job(client, "Data Engineer", "Example North", "REQ-76")
        assert not gmail.calls
        gmail.add("old", "Interview invitation", "We invite you to interview for Data Analyst at Example North.")

        link = client.post("/api/gmail/connect", json={"confirmed": True}).json()["authorization_url"]
        consent = parse_qs(urlsplit(link).query)
        assert urlsplit(link).hostname == "accounts.google.com"
        assert consent["scope"] == [GMAIL_SCOPE]
        assert consent["code_challenge_method"] == ["S256"]
        assert client.get("/api/gmail/callback", params={"state": "bad", "code": "synthetic-code"}).status_code == 400
        assert not gmail.calls
        callback = {"state": consent["state"][0], "code": "synthetic-code"}
        allowed = client.get("/api/gmail/callback", params=callback)
        assert allowed.status_code == 200
        assert allowed.headers["referrer-policy"] == "no-referrer"
        assert client.get("/api/gmail/callback", params=callback).status_code == 400
        connected = await_status(client, lambda state: state["last_checked_at"] is not None)
        assert connected["connected"] and connected["imported"] == 0
        assert "token" not in str(connected)

        gmail.add("clear", "Interview invitation for Data Analyst · Example North",
                 "Requisition ID: REQ-42. We invite you to interview. The snippet is temporary.")
        gmail.add("ambiguous", "Interview invitation for Data Engineer · Example North", "Please schedule your interview.")
        gmail.add("other", "Interview invitation for Sales Analyst", "Requisition ID: REQ-89. Choose a time to interview.")
        gmail.add("rejected", "Re: Interview invitation for Data Analyst at Example North",
                 "Unfortunately, we have decided not to proceed with your application.")
        gmail.add("reminder", "Interview reminder for Data Analyst at Example North", "Your interview is scheduled tomorrow.")

        assert client.post("/api/gmail/sync").status_code == 202
        results = await_status(client, lambda state: state["imported"] == 1 and len(state["pending"]) == 2)
        assert results["recent"][0]["application_id"] == analyst
        assert "The snippet is temporary." not in str(results)
        applied = stored_job(client, analyst)
        assert applied["stage"] == "interviewing" and applied["interviewed"]
        assert datetime.fromisoformat(applied["first_response_at"]) >= datetime.fromisoformat(applied["applied_at"])
        endpoint = f"/api/jobs/{analyst}/events"
        events = client.get(endpoint).json()
        event = next(item for item in events if item["source"] == "gmail")
        assert event["kind"] == "interview_invited"
        assert event["occurred_at"] == applied["first_response_at"]
        assert event["details"] == {}
        assert stored_job(client, another)["stage"] == "applied"

        pending = {item["subject"]: item["id"] for item in results["pending"]}
        review = f"/api/gmail/review/{pending['Interview invitation for Data Engineer · Example North']}"
        assert client.post(review, json={"application_id": engineer}).status_code == 204
        assert client.post(review, json={"application_id": engineer}).status_code == 409
        assert stored_job(client, engineer)["stage"] == "interviewing"
        assert client.post(f"/api/gmail/review/{pending['Interview invitation for Sales Analyst']}",
                           json={"application_id": None}).status_code == 204
        assert client.patch(f"/api/jobs/{analyst}", json={"stage": "offer"}).json()["stage"] == "offer"
        gmail.failure = True
        assert client.post("/api/gmail/sync").status_code == 202
        await_status(client, lambda state: state["error"] is not None)
        gmail.failure = False
        assert client.post("/api/gmail/sync").status_code == 202
        retry = await_status(client, lambda state: state["error"] is None)
        assert retry["imported"] == 2 and not retry["pending"]
        assert sum(item["source"] == "gmail" for item in client.get(endpoint).json()) == 1
        assert stored_job(client, analyst)["stage"] == "offer"
        reconnect = client.post("/api/gmail/connect", json={"confirmed": True}).json()
        new_state = parse_qs(urlsplit(reconnect["authorization_url"]).query)["state"][0]
        assert client.get("/api/gmail/callback", params={"state": new_state, "code": "synthetic-code"}).status_code == 200
        assert client.get("/api/gmail").json()["imported"] == 2

        assert client.delete("/api/gmail").json() == {"revoked": True}
        assert gmail.revoked
        assert not client.get("/api/gmail").json()["connected"]
        assert all(item["source"] != "gmail" for item in client.get(endpoint).json())
        assert stored_job(client, analyst)["stage"] == "offer"
        assert not stored_job(client, analyst)["interviewed"]
        assert stored_job(client, engineer)["stage"] == "applied"
        assert client.post("/api/gmail/sync").status_code == 409


def test_oauth_callback_query_is_excluded_from_access_log():
    path = "/api/gmail/callback?state=synthetic&code=synthetic"
    log = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, "%s %s %s", ("local", "GET", path), None)
    assert not CallbackLogFilter().filter(log)


def test_gmail_polls_automatically_after_connection(settings, monkeypatch):
    monkeypatch.setattr("jobfit.mail_agent.POLL_SECONDS", 0.05)
    gmail = SyntheticGmail()
    with TestClient(create_app(settings, gmail=gmail.client), base_url="http://127.0.0.1") as client:
        identifier = save_job(client, "Data Analyst", "Example North", "REQ-123")
        link = client.post("/api/gmail/connect", json={"confirmed": True}).json()["authorization_url"]
        state = parse_qs(urlsplit(link).query)["state"][0]
        assert client.get("/api/gmail/callback", params={"state": state, "code": "synthetic-code"}).status_code == 200
        await_status(client, lambda status: status["last_checked_at"] is not None)
        gmail.add("automatic", "Phone screen invitation for Data Analyst at Example North",
                 "Requisition ID: REQ-123. See our interview preparation materials before the call.")
        status = await_status(client, lambda status: status["imported"] == 1)
        assert status["recent"][0]["application_id"] == identifier
        assert stored_job(client, identifier)["stage"] == "interviewing"
