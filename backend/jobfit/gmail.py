import base64
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from urllib.parse import urlencode

import httpx

from .models import SavedJob
from .tracking import normalize, normalized_company, normalized_req

GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
GMAIL_REDIRECT = "http://127.0.0.1:8000/api/gmail/callback"
TOKEN_URL = "https://oauth2.googleapis.com/token"
MESSAGES_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
SEARCH = '{interview 面试 面試 "recruiter screen" "phone screen"} -in:sent -in:drafts'
INVITATION = re.compile(
    r"\b(?:interview invitation|(?:phone|recruiter) screen invitation|invite you (?:to|for).{0,55}interview|"
    r"invitation to (?:an? )?interview|interview (?:is )?(?:confirmed|scheduled)|"
    r"(?:schedule|arrange|book) (?:a |an |your )?(?:\w+ ){0,3}interview|"
    r"(?:availability|available times).{0,55}interview|"
    r"interview.{0,55}(?:your availability|choose a time|select a time))\b"
    r"|(?:邀请|邀請).{0,20}(?:面试|面試)|(?:面试|面試)(?:邀约|邀約|邀请|邀請|确认|確認|安排)", re.I,
)
NON_INVITATION_SUBJECT = re.compile(
    r"\b(?:interview (?:tips|practice|coach\w*|reminder|feedback|preparation|"
    r"was cancel\w*|cancel\w*|reschedul\w*)|mock interview|"
    r"(?:cancel\w*|reschedul\w*|reminder).{0,32}interview)\b"
    r"|取消.{0,16}(?:面试|面試)|(?:面试|面試)(?:取消|改期|提醒)|不予錄取|不予录取", re.I,
)
REJECTION = re.compile(
    r"\b(?:decided not to (?:proceed|move forward)|not (?:moving forward|selected|proceeding)|"
    r"no longer under consideration)\b|不予錄取|不予录取", re.I,
)
REQ_ID = re.compile(
    r"(?:\b(?:requisition(?:\s+(?:id|number))?|job\s+(?:id|number)|req\s*(?:id|#))|职位编号|職位編號)"
    r"\s*[:#：-]?\s*([A-Z0-9][A-Z0-9_.-]{1,39})\b", re.I,
)


class GmailError(Exception):
    pass


@dataclass(frozen=True)
class GmailMessage:
    identifier: str
    subject: str
    snippet: str
    received_at: datetime

    @property
    def key(self) -> str:
        return sha256(self.identifier.encode()).hexdigest()

    @property
    def text(self) -> str:
        return f"{self.subject}\n{self.snippet}"


def interview_candidate(message: GmailMessage) -> bool:
    return (
        not NON_INVITATION_SUBJECT.search(message.subject)
        and not REJECTION.search(message.text)
        and bool(INVITATION.search(message.text))
    )


def match_application(message: GmailMessage, jobs: list[SavedJob]) -> SavedJob | None:
    if re.match(r"^\s*(?:fw|fwd|re)\s*:", message.subject, re.I):
        return None
    requisitions = {normalized_req(match[1]) for match in REQ_ID.finditer(message.text) if any(char.isdigit() for char in match[1])}
    text = f" {normalize(message.text)} "
    candidates = []
    for job in jobs:
        company = normalized_company(job.company)
        title = normalize(job.title)
        company_matches = bool(company and f" {company} " in text)
        title_matches = bool(title and f" {title} " in text)
        if requisitions:
            if len(requisitions) == 1 and normalized_req(job.requisition_id) in requisitions and company_matches:
                candidates.append(job)
        elif company_matches and title_matches:
            candidates.append(job)
    if len(candidates) != 1:
        return None
    candidate = candidates[0]
    return candidate if candidate.applied_at and candidate.applied_at <= message.received_at else None


class GmailClient:
    def __init__(self, client_id: str, client_secret: str, client: httpx.Client | None = None):
        self.client_id = client_id.strip()
        self.client_secret = client_secret.strip()
        self.http = client or httpx.Client(timeout=12, trust_env=False)

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    def authorize(self, state: str, verifier: str) -> str:
        challenge = base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
            "client_id": self.client_id, "redirect_uri": GMAIL_REDIRECT, "response_type": "code",
            "scope": GMAIL_SCOPE, "access_type": "offline", "prompt": "consent",
            "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
        })

    def token(self, **fields):
        try:
            response = self.http.post(TOKEN_URL, data={
                "client_id": self.client_id, "client_secret": self.client_secret, **fields,
            })
            if not response.is_success:
                if response.json().get("error") == "invalid_grant":
                    raise GmailError("Gmail authorization expired or was revoked. Reconnect Gmail.")
                raise GmailError("Google rejected Gmail authentication. Check your Desktop OAuth credentials.")
            return response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise GmailError("Could not reach Google for Gmail authentication. Try again.") from error

    def exchange(self, code: str, verifier: str) -> tuple[str, str]:
        token = self.token(code=code, code_verifier=verifier, redirect_uri=GMAIL_REDIRECT, grant_type="authorization_code")
        refresh = token.get("refresh_token")
        try:
            if not refresh or not token.get("access_token") or GMAIL_SCOPE not in token.get("scope", "").split():
                raise GmailError("Google did not grant ongoing read-only Gmail access. Reconnect and allow that permission.")
            profile = self.get("https://gmail.googleapis.com/gmail/v1/users/me/profile", token["access_token"],
                               {"fields": "emailAddress"})
            address = profile.get("emailAddress", "") if profile else ""
            if not address:
                raise GmailError("Google did not identify the Gmail account.")
            return refresh, sha256(address.strip().casefold().encode()).hexdigest()
        except GmailError:
            if refresh:
                self.revoke(refresh)
            raise

    def refresh(self, refresh_token: str) -> tuple[str, int]:
        data = self.token(refresh_token=refresh_token, grant_type="refresh_token")
        access = data.get("access_token")
        if not access:
            raise GmailError("Google did not return a Gmail access token. Reconnect Gmail.")
        return access, int(data.get("expires_in", 3600))

    def revoke(self, refresh_token: str) -> bool:
        try:
            response = self.http.post("https://oauth2.googleapis.com/revoke", data={"token": refresh_token})
            return response.is_success or (response.status_code == 400 and response.json().get("error") == "invalid_token")
        except (httpx.HTTPError, ValueError):
            return False

    def get(self, url: str, access: str, params: dict):
        try:
            response = self.http.get(url, headers={"Authorization": f"Bearer {access}"}, params=params)
            if response.status_code == 404 and url != MESSAGES_URL:
                return None
            if response.status_code in {401, 403}:
                raise GmailError("Gmail access was denied. Verify Gmail API access and reconnect.")
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise GmailError("Gmail could not be checked. JobFit will retry.") from error

    def messages(self, access: str, since: datetime, until: datetime):
        params = {
            "q": f"after:{int(since.timestamp()) - 1} before:{int(until.timestamp()) + 1} {SEARCH}",
            "maxResults": "100", "fields": "messages(id),nextPageToken",
        }
        while True:
            page = self.get(MESSAGES_URL, access, params)
            for item in page.get("messages", []):
                identifier = item["id"]
                if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", identifier):
                    continue
                url = f"{MESSAGES_URL}/{identifier}"
                headers = self.get(url, access, {
                    "format": "metadata", "metadataHeaders": "Subject", "fields": "payload(headers(name,value))",
                })
                if not headers:
                    continue
                data = self.get(url, access, {"format": "full", "fields": "internalDate,snippet"})
                if not data or "internalDate" not in data:
                    continue
                received = datetime.fromtimestamp(int(data["internalDate"]) / 1000, UTC)
                subject = next((item["value"] for item in headers.get("payload", {}).get("headers", [])
                                if item["name"].casefold() == "subject"), "")
                yield GmailMessage(identifier, " ".join(subject.split())[:250], data.get("snippet", "")[:1500], received)
            page_token = page.get("nextPageToken")
            if not page_token:
                return
            params["pageToken"] = page_token


def oauth_secrets():
    return secrets.token_urlsafe(32), secrets.token_urlsafe(64)
