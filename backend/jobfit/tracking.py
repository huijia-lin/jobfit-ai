import csv
import hashlib
import io
import re
import unicodedata
from decimal import Decimal
from typing import Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit

from .models import ApplicationInput, Duplicate, Job, SavedJob

REMOVABLE_QUERY = re.compile(
    r"^(?:utm_.*|ref|referrer|source|src|tracking.*|gh_src|lever-source|fbclid|gclid|"
    r"mc_.*|_gl|campaign|channel|from|trk|trackingid|refid|fromage)$", re.I,
)
METHODS = ("requisition", "url", "details", "description", "semantic")
REQ_LABEL = re.compile(
    r"^\s*(?:job (?:id|number|req(?:uisition)?)|requisition(?: (?:id|number))?|req(?:uisition)?\s*[#№]|职位编号)"
    r"\s*[:#：-]?\s*([A-Z0-9][A-Z0-9_.-]{1,39})\s*$", re.I | re.M,
)
SALARY_LABEL = re.compile(r"^\s*(?:base salary|salary(?: range)?|pay range|compensation)\s*[:：]\s*(.+)$", re.I | re.M)
AMOUNT = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?\s*([kK])?(?![\w.])")
CURRENCIES = re.compile(r"\b(?:USD|CAD|AUD|NZD|GBP|EUR|JPY|CNY|HKD|SGD|CHF|INR|MXN|BRL|KRW|SEK|NOK|DKK|PLN|AED|ZAR)\b")


class SimilarityProvider(Protocol):
    def score(self, incoming: str, previous: str) -> float: ...


def normalize(value: str | None) -> str:
    if not value:
        return ""
    clean = unicodedata.normalize("NFKC", value).casefold().replace("&", " and ")
    return " ".join(re.findall(r"\w+", clean))


def normalized_company(value: str | None) -> str:
    clean = normalize(value)
    return re.sub(r" (?:inc(?:orporated)?|llc|ltd|limited|corp(?:oration)?|plc|gmbh|co)(?: ltd)?$", "", clean)


def normalized_req(value: str | None) -> str:
    return re.sub(r"[\s‐‑–—_-]+", "", unicodedata.normalize("NFKC", value or "").casefold())


def canonical_url(value: str | None) -> str | None:
    if not value:
        return None
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return None
    host = parts.hostname.lower().removeprefix("www.")
    if host in {"boards.greenhouse.io", "job-boards.greenhouse.io"}:
        host = "job-boards.greenhouse.io"
    path = parts.path.rstrip("/") or "/"
    if host.endswith(".myworkdayjobs.com"):
        path = re.sub(r"^/[a-z]{2}-[a-zA-Z]{2}(?=/)", "", path)
    if host == "linkedin.com":
        linked_id = re.search(r"^/jobs/view/(?:[^/]+-)?(\d+)$", path)
        if linked_id:
            path = "/jobs/view/" + linked_id[1]
    if parts.port is not None and parts.port not in {80, 443}:
        host = f"{'[' + host + ']' if ':' in host else host}:{parts.port}"
    elif ":" in host:
        host = f"[{host}]"
    query = sorted(
        (key.lower() if re.fullmatch(r"(?:gh_jid|job_?id|req_?id|currentjobid|jk|id)", key, re.I) else key, val)
        for key, val in parse_qsl(parts.query)
        if not REMOVABLE_QUERY.fullmatch(key)
    )
    return f"https://{host}{path}" + ("?" + urlencode(query) if query else "")


def description_hash(description: str) -> str:
    return hashlib.sha256(normalize(description).encode()).hexdigest()


def location_key(location: str | None) -> str:
    clean = normalize(location)
    clean = re.sub(r"\b(?:united states of america|united states|usa|u s a|u s|us)$", "", clean).strip()
    for long, short in {"california": "ca", "new york": "ny", "texas": "tx", "washington": "wa",
                        "massachusetts": "ma", "arizona": "az", "illinois": "il", "florida": "fl"}.items():
        if clean.endswith(" " + long):
            clean = clean.removesuffix(long) + short
            break
    return clean


def salary_fields(description: str) -> dict:
    match = SALARY_LABEL.search(description)
    if not match:
        return {}
    line = match[1]
    currencies = set(CURRENCIES.findall(line.upper()))
    for marker, code in {"US$": "USD", "CA$": "CAD", "AU$": "AUD", "€": "EUR", "£": "GBP", "₹": "INR"}.items():
        if marker in line.upper():
            currencies.add(code)
    if len(currencies) > 1:
        return {}
    terms = tuple(AMOUNT.finditer(line))
    fields = {}
    def amount(term):
        return Decimal(term[1].replace(",", "") + ("." + term[2] if term[2] else "")) * (1_000 if term[3] else 1)

    if len(terms) == 2 and re.fullmatch(r"\s*(?:[-–—]|to)\s*[^0-9]*", line[terms[0].end():terms[1].start()], re.I):
        values = [amount(term) for term in terms]
        if values[0] <= values[1] <= Decimal("999999999999.99") and bool(terms[0][3]) == bool(terms[1][3]):
            fields.update(salary_min=values[0], salary_max=values[1])
    elif len(terms) == 1 and amount(terms[0]) <= Decimal("999999999999.99"):
        suffix = line[terms[0].end():]
        if re.search(r"\b(?:up to|at most|maximum)\b", line, re.I):
            fields["salary_max"] = amount(terms[0])
        elif re.search(r"\b(?:from|starting at|at least|minimum)\b", line, re.I) or suffix.startswith("+"):
            fields["salary_min"] = amount(terms[0])
        elif not re.search(r"[-–—]|~|\b(?:about|approx(?:imately)?|around)\b", line, re.I):
            fields.update(salary_min=amount(terms[0]), salary_max=amount(terms[0]))
    if currencies:
        fields["salary_currency"] = currencies.pop()
    for period, pattern in {"annual": r"annual|per year|/year|/yr", "monthly": r"monthly|per month|/month|/mo\b",
                            "hourly": r"hourly|per hour|/hour|/hr"}.items():
        if re.search(pattern, line, re.I):
            fields["salary_period"] = period
            break
    return fields


def enrich[Input: Job](job: Input) -> Input:
    updates = {}
    labels = {
        "location": r"(?:Job Location|Location|工作地点)",
        "company": r"(?:Company|Employer|公司)",
        "employment_type": r"(?:Employment Type|Job Type|职位类型)",
        "work_arrangement": r"(?:Work Arrangement|Work Model|Workplace Type|工作模式)",
    }
    allowed = {
        "employment_type": {"full_time", "part_time", "contract", "internship", "temporary"},
        "work_arrangement": {"onsite", "hybrid", "remote"},
    }
    for field, label in labels.items():
        match = re.search(rf"^[ \t]*{label}[ \t]*[:：][ \t]*([^\r\n]{{1,240}})$", job.description, re.I | re.M)
        if not getattr(job, field) and match:
            value = match[1].strip()
            if field in allowed:
                value = normalize(value).replace(" ", "_").replace("on_site", "onsite")
                if value not in allowed[field]:
                    continue
            updates[field] = value
    match = REQ_LABEL.search(job.description)
    if not job.requisition_id and match and any(character.isdigit() for character in match[1]):
        updates["requisition_id"] = match[1]
    for field, value in salary_fields(job.description).items():
        if getattr(job, field) is None:
            updates[field] = value
    minimum = job.salary_min if job.salary_min is not None else updates.get("salary_min")
    maximum = job.salary_max if job.salary_max is not None else updates.get("salary_max")
    if minimum is not None and maximum is not None and minimum > maximum:
        updates.pop("salary_min", None)
        updates.pop("salary_max", None)
    if job.url and not job.source:
        updates["source"] = job.url.host
    location = job.location or updates.get("location")
    if location and not job.region:
        if re.search(r"\b(?:United States(?: of America)?|USA)\b|,\s*(?:CA|NY|TX|AZ|MA|WA|IL|FL|CO|NC)(?:\s+\d{5})?$", location, re.I):
            updates["region"] = "us"
        elif re.search(r"\b(?:Canada|Mexico|United Kingdom|Germany|France|China|Japan|India|Australia|Singapore|Ireland|Netherlands)\b", location, re.I):
            updates["region"] = "international"
    return job.model_copy(update=updates)


def duplicate(job: Job, records: list[SavedJob], semantic: SimilarityProvider | None = None) -> Duplicate:
    job = enrich(job)
    company = normalized_company(job.company)
    req = normalized_req(job.requisition_id)
    canonical = canonical_url(str(job.url)) if job.url else None
    location = location_key(job.location)
    digest = description_hash(job.description)
    candidates = []
    for previous in records:
        same_company = bool(company and company == normalized_company(previous.company))
        previous_req = normalized_req(previous.requisition_id)
        conflicting = bool(req and previous_req and req != previous_req)
        definite = False
        if same_company and req and req == previous_req:
            method, definite = "requisition", True
        elif canonical and canonical == previous.canonical_url:
            method, definite = "url", not conflicting
        elif same_company and location and location == location_key(previous.location) and normalize(job.title) == normalize(previous.title):
            method = "details"
        elif digest == description_hash(previous.description):
            method = "description"
        elif semantic and not conflicting and semantic.score(job.description, previous.description) >= 0.9:
            method = "semantic"
        else:
            continue
        candidates.append((definite, method, previous))
    if not candidates:
        return Duplicate(result="new_opportunity", method=None, application=None)
    definite, method, previous = min(
        candidates, key=lambda item: (not item[0], METHODS.index(item[1]), item[2].applied_at is None),
    )
    result = (
        "possible_duplicate" if not definite else "already_applied"
        if previous.applied_at or previous.stage == "applied" else "previously_saved"
    )
    return Duplicate(result=result, method=method, application=previous)


def export_csv(records: list[SavedJob]) -> str:
    output = io.StringIO(newline="")
    fields = [field for field in SavedJob.model_fields if field != "draft_needs_update"]
    family_fields = ["job_family", "job_family_label", "job_family_source", "job_family_taxonomy_version"]
    level_fields = ["job_level", "job_level_label", "job_level_source", "job_level_version", "job_level_track"]
    writer = csv.DictWriter(output, [*fields, *family_fields, *level_fields])
    writer.writeheader()
    for record in records:
        row = record.model_dump(mode="json", include=set(fields))
        family = record.job_family
        row.update(job_family=family.id.value, job_family_label=family.label, job_family_source=family.source,
                   job_family_taxonomy_version=family.taxonomy_version)
        level = record.job_level
        row.update(job_level=level.id.value, job_level_label=level.label, job_level_source=level.source,
                   job_level_version=level.version, job_level_track=level.track)
        writer.writerow({
            key: "'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")) else value
            for key, value in row.items()
        })
    return output.getvalue()


class ApplicationConfirmationSource(Protocol):
    """Future consented connectors produce reviewable signals without writing application status."""

    def detect(self) -> list[Job]: ...
