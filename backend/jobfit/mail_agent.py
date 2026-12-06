import asyncio
import logging
import secrets
from datetime import UTC, datetime, timedelta
from threading import Lock
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from starlette.concurrency import run_in_threadpool

from .gmail import GmailClient, GmailError, GmailMessage, interview_candidate, match_application, oauth_secrets
from .models import Model
from .store import Store

POLL_SECONDS = 120


class Consent(Model):
    confirmed: Literal[True]


class Review(Model):
    application_id: UUID | None = None


class CallbackLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return not (
            isinstance(record.args, tuple) and len(record.args) >= 3
            and str(record.args[2]).startswith("/api/gmail/callback")
        )


class MailAgent:
    def __init__(self, store: Store, gmail: GmailClient):
        self.store = store
        self.gmail = gmail
        self.wake = asyncio.Event()
        self.oauth_lock = Lock()
        self.sync_lock = Lock()
        self.pending: tuple[str, str, float] | None = None
        self.access: tuple[str, str, float] | None = None

    @staticmethod
    def connection(database):
        return database.execute(
            "SELECT generation, refresh_token, connected_at, checked_at, last_error, account_key FROM gmail_connection"
        ).fetchone()

    def status(self):
        with self.store.connect() as database:
            account = self.connection(database)
            pending = [
                {"id": identifier, "subject": subject, "received_at": received}
                for identifier, subject, received in database.execute(
                    "SELECT id, subject, received_at FROM gmail_invitations WHERE state = 'pending' "
                    "ORDER BY received_at DESC LIMIT 100"
                )
            ]
            linked = [
                {"id": identifier, "subject": subject, "received_at": received, "application_id": application_id}
                for identifier, subject, received, application_id in database.execute(
                    "SELECT id, subject, received_at, application_id FROM gmail_invitations WHERE state = 'linked' "
                    "ORDER BY received_at DESC LIMIT 10"
                )
            ]
            count = database.execute("SELECT count(*) FROM gmail_invitations WHERE state = 'linked'").fetchone()[0]
        return {
            "configured": self.gmail.configured, "connected": account is not None,
            "last_checked_at": account[3] if account else None, "error": account[4] if account else None,
            "imported": count, "pending": pending, "recent": linked, "poll_seconds": POLL_SECONDS,
        }

    def start_consent(self) -> str:
        if not self.gmail.configured:
            raise HTTPException(503, "Configure the Gmail Desktop OAuth client in the backend first.")
        with self.oauth_lock:
            state, verifier = oauth_secrets()
            self.pending = (state, verifier, monotonic() + 600)
            return self.gmail.authorize(state, verifier)

    def finish_consent(self, state: str, code: str):
        with self.oauth_lock:
            grant = self.pending
            if not grant or grant[2] < monotonic() or not secrets.compare_digest(grant[0], state):
                raise GmailError("This authorization link is invalid or expired. Start again in JobFit.")
            self.pending = None
            if not code:
                raise GmailError("Gmail permission was not granted. Return to JobFit to try again.")
            token, account_key = self.gmail.exchange(code, grant[1])
            with self.store.connect(write=True) as database:
                current = self.connection(database)
                if not current:
                    database.execute(
                        "INSERT INTO gmail_connection (singleton, generation, account_key, refresh_token, connected_at) "
                        "VALUES (1, ?, ?, ?, ?)", (str(uuid4()), account_key, token, datetime.now(UTC).isoformat()),
                    )
                elif current[5] == account_key:
                    database.execute(
                        "UPDATE gmail_connection SET generation = ?, refresh_token = ?, last_error = NULL",
                        (str(uuid4()), token),
                    )
            if current and current[5] != account_key:
                self.gmail.revoke(token)
                raise GmailError("Use the same Gmail account to reconnect. Disconnect the existing account to switch.")

    @staticmethod
    def record_link(store: Store, database, identifier: UUID, application_id: UUID, received_at: datetime):
        database.execute(
            "UPDATE gmail_invitations SET state = 'linked', application_id = ? WHERE id = ?",
            (str(application_id), str(identifier)),
        )
        store.append_event(
            database, application_id, "interview_invited", received_at, "gmail", event_id=identifier,
        )

    def review(self, identifier: UUID, application_id: UUID | None):
        with self.store.connect(write=True) as database:
            row = database.execute(
                "SELECT received_at FROM gmail_invitations WHERE id = ? AND state = 'pending'", (str(identifier),),
            ).fetchone()
            if not row:
                raise HTTPException(409, "This invitation was already reviewed or deleted.")
            if application_id:
                if not self.store.get_application(database, application_id):
                    raise HTTPException(404, "Choose an application saved in Tracker.")
                self.record_link(self.store, database, identifier, application_id, datetime.fromisoformat(row[0]))
            else:
                database.execute("UPDATE gmail_invitations SET state = 'dismissed', subject = '' WHERE id = ?", (str(identifier),))

    def disconnect(self) -> bool:
        with self.oauth_lock:
            self.pending = None
            self.access = None
            with self.store.connect(write=True) as database:
                account = self.connection(database)
                database.execute("DELETE FROM gmail_connection")
                database.execute("DELETE FROM application_events WHERE source = 'gmail'")
                database.execute("DELETE FROM gmail_invitations")
            return not account or self.gmail.revoke(account[1])

    def import_message(self, generation: str, message: GmailMessage, until: datetime) -> bool:
        with self.store.connect(write=True) as database:
            account = self.connection(database)
            if account is None or account[0] != generation:
                return False
            if not datetime.fromisoformat(account[2]) <= message.received_at <= until:
                return True
            if not interview_candidate(message) or database.execute(
                "SELECT 1 FROM gmail_invitations WHERE message_key = ?", (message.key,),
            ).fetchone():
                return True
            record = match_application(message, self.store.records(database))
            identifier = uuid4()
            database.execute(
                "INSERT INTO gmail_invitations VALUES (?, ?, ?, ?, 'pending', NULL)",
                (str(identifier), message.key, message.subject, message.received_at.isoformat()),
            )
            if record:
                self.record_link(self.store, database, identifier, record.id, message.received_at)
            return True

    def sync(self):
        if not self.gmail.configured or not self.sync_lock.acquire(blocking=False):
            return
        try:
            with self.store.connect() as database:
                account = self.connection(database)
            if not account:
                return
            generation, refresh, connected, checked, _error, _account_key = account
            first = datetime.fromisoformat(connected)
            since = max(first, datetime.fromisoformat(checked) - timedelta(minutes=5)) if checked else first
            until = datetime.now(UTC)
            error = None
            try:
                cached = self.access
                if cached and cached[0] == generation and monotonic() < cached[2]:
                    access = cached[1]
                else:
                    access, seconds = self.gmail.refresh(refresh)
                    self.access = generation, access, monotonic() + max(0, seconds - 60)
                for mail in self.gmail.messages(access, since, until):
                    if not self.import_message(generation, mail, until):
                        return
            except GmailError as failure:
                self.access = None
                error = str(failure)
            except (KeyError, TypeError, ValueError):
                self.access = None
                error = "Gmail returned an unexpected response. JobFit will retry."
            with self.store.connect(write=True) as database:
                database.execute(
                    "UPDATE gmail_connection SET checked_at = COALESCE(?, checked_at), last_error = ? WHERE generation = ?",
                    (until.isoformat() if error is None else None, error, generation),
                )
        finally:
            self.sync_lock.release()

    async def run(self):
        while True:
            await run_in_threadpool(self.sync)
            try:
                await asyncio.wait_for(self.wake.wait(), timeout=POLL_SECONDS)
            except TimeoutError:
                pass
            self.wake.clear()

    def router(self) -> APIRouter:
        router = APIRouter(prefix="/api/gmail", tags=["Gmail Agent"])

        @router.get("")
        def status():
            return self.status()

        @router.post("/connect")
        def connect(_consent: Consent):
            return {"authorization_url": self.start_consent()}

        @router.get("/callback", include_in_schema=False)
        async def callback(request: Request):
            state = request.query_params.get("state", "")
            code = request.query_params.get("code", "")
            try:
                await run_in_threadpool(self.finish_consent, state, code)
                self.wake.set()
                heading = "Gmail connected"
                message = "You can close this tab and return to JobFit AI."
                status = 200
            except GmailError as error:
                heading = "Gmail connection incomplete"
                message = str(error)
                status = 400
            return HTMLResponse(
                f"<!doctype html><html lang='en'><title>{heading}</title><h1>{heading}</h1><p>{message}</p></html>",
                status_code=status, headers={"Referrer-Policy": "no-referrer", "Content-Security-Policy": "default-src 'none'"},
            )

        @router.post("/sync", status_code=202)
        async def sync():
            if not self.status()["connected"] or not self.gmail.configured:
                raise HTTPException(409, "Connect Gmail to check for interview invitations.")
            self.wake.set()
            return {"queued": True}

        @router.post("/review/{identifier}", status_code=204)
        def review(identifier: UUID, decision: Review):
            self.review(identifier, decision.application_id)

        @router.delete("")
        def disconnect():
            return {"revoked": self.disconnect()}

        return router
