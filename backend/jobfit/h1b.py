"""Local lookups of public USCIS H-1B Employer Data Hub CSV exports."""

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from itertools import chain
from typing import TYPE_CHECKING, Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Form, HTTPException, UploadFile

from .models import Job, Model

if TYPE_CHECKING:
    from .store import Store

USCIS_HUB = "https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub"
MAX_H1B_UPLOAD = 40 * 1024 * 1024
COUNTS = ("initial_approval", "initial_denial", "continuing_approval", "continuing_denial")
CATEGORIES = (
    ("newemployment",),
    ("newconcurrent", "newconcurrentemployment"),
    ("continuation", "continuationofemployment", "continuationofpreviouslyapprovedemployment"),
    ("changewithsameemployer", "changeinsameemployer", "changeofpreviouslyapprovedemployment"),
    ("changeofemployer",),
    ("amended", "amendment", "amendedpetition"),
)
LEGAL_SUFFIX = re.compile(r"\s+(?:incorporated|inc|corporation|corp|company|co|llc|llp|ltd|limited|pllc|lp|pc)$")
EMPTY_VALUES = {"", "-", "null", "none", "(null)", "n/a", "na", "<null>"}


class Dataset(Model):
    fiscal_year: int
    complete_year: bool
    imported_at: datetime
    employer_rows: int


class FiscalWindow(Model):
    fiscal_years: list[int]
    datasets: list[Dataset]
    source_url: str = USCIS_HUB


class YearCounts(Model):
    fiscal_year: int
    initial_approval: int | None
    initial_denial: int | None
    continuing_approval: int | None
    continuing_denial: int | None


class Employer(Model):
    name: str
    states: list[str]
    tax_suffix: str | None = None


class History(FiscalWindow):
    status: Literal["history_found", "possible_match", "ambiguous", "no_match", "insufficient_data",
                    "company_unknown", "no_reported_decisions"]
    employer: Employer | None = None
    candidates: list[Employer] = []
    counts: list[YearCounts] = []


def fiscal_window(as_of: date | None = None) -> list[int]:
    as_of = as_of or datetime.now(ZoneInfo("America/New_York")).date()
    latest = as_of.year if as_of.month >= 10 else as_of.year - 1
    return [latest - 2, latest - 1, latest]


def employer_key(name: str) -> str:
    text = unicodedata.normalize("NFKC", name).casefold()
    text = re.sub(r"[.'’]", "", text).replace("&", " and ")
    return " ".join(re.findall(r"[^\W_]+", text))


def related_key(key: str) -> str:
    while shortened := LEGAL_SUFFIX.sub("", key):
        if shortened == key:
            break
        key = shortened
    return key


def compact(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.casefold())


def cell_count(text: str) -> int | None:
    if text.casefold() in EMPTY_VALUES:
        return None
    if not re.fullmatch(r"(?:\d{1,9}|\d{1,3}(?:,\d{3}){1,2})(?:\.0+)?", text):
        raise ValueError("A USCIS petition count is not a non-negative whole number.")
    return int(text.split(".")[0].replace(",", ""))


def sum_counts(counts: list[int | None]) -> int | None:
    return None if any(count is None for count in counts) else sum(count for count in counts if count is not None)


def count_columns(fields: dict[str, str]) -> list[list[str]]:
    legacy = [compact(name) for name in COUNTS]
    if all(key in fields for key in legacy):
        return [[fields[key]] for key in legacy]
    groups = []
    for categories in (CATEGORIES[:2], CATEGORIES[2:]):
        for statuses in (("approval", "approved", "approvals"), ("denial", "denied", "denials")):
            group = []
            for aliases in categories:
                labels = {left + right for alias in aliases for status in statuses
                          for left, right in ((alias, status), (status, alias))}
                candidates = [value for key, value in fields.items()
                              if key.removeprefix("sum").removesuffix("count") in labels]
                if len(candidates) != 1:
                    raise ValueError("Expected the USCIS CSV Crosstab with all approval and denial columns.")
                group.extend(candidates)
            groups.append(group)
    return groups


@dataclass
class EmployerRow:
    name: str
    states: set[str] = field(default_factory=set)
    counts: list[int | None] = field(default_factory=lambda: [0] * len(COUNTS))
    has_decisions: bool = False


def parse_csv(payload: bytes) -> tuple[int, dict[tuple[str, str], EmployerRow]]:
    encoding = "utf-16" if payload.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    with io.TextIOWrapper(io.BytesIO(payload), encoding=encoding, newline="") as stream:
        header = next((line for line in stream if line.strip()), "")
        reader = csv.DictReader(chain((header,), stream), delimiter="\t" if "\t" in header else ",", strict=True)
        return parse_rows(reader)


def parse_rows(reader: csv.DictReader) -> tuple[int, dict[tuple[str, str], EmployerRow]]:
    headers = reader.fieldnames or []
    fields = {compact(col): col for col in headers if compact(col)}
    if len(fields) < len([col for col in headers if compact(col)]):
        raise ValueError("The CSV contains duplicate column labels.")
    def column(*aliases: str) -> str | None:
        return next((fields[key] for key in aliases if key in fields), None)

    fiscal = column("fiscalyear", "fy")
    employer = column("employer", "employername", "employerpetitionername", "petitionername")
    if not fiscal or not employer:
        raise ValueError("Choose a USCIS CSV with Fiscal Year and Employer Name columns.")
    state_col = column("state", "petitionerstate", "employerstate")
    tax_col = column("taxid", "taxidlast4", "taxidlast4digits", "last4oftaxid", "last4digitsoftaxid")
    columns = count_columns(fields)
    rows: dict[tuple[str, str], EmployerRow] = {}
    years = set()
    for row in reader:
        if None in row or any(value is None for value in row.values()):
            raise ValueError("The CSV contains an incomplete or extra field.")
        name = row[employer].strip()
        year_cell = row[fiscal].strip()
        if not any(value.strip() for value in row.values()) or employer_key(name) == "grand total":
            continue
        year_value = re.fullmatch(r"(?:FY\s*)?(20\d{2})", year_cell, re.I)
        if not year_value or int(year_value[1]) < 2009:
            raise ValueError("Each row must specify a USCIS fiscal year from 2009 onward.")
        years.add(int(year_value[1]))
        if len(years) != 1:
            raise ValueError("Export and import one fiscal year per file.")
        name_key = employer_key(name)
        if not name_key or name.casefold() in EMPTY_VALUES or name_key in {"unknown", "not available"}:
            continue
        if len(name) > 300 or any(ord(char) < 32 for char in name):
            raise ValueError("The CSV contains an invalid employer name.")
        suffix = row.get(tax_col, "").strip() if tax_col else ""
        suffix = re.sub(r"^[*xX -]+", "", suffix)
        if re.fullmatch(r"\d{1,4}", suffix):
            suffix = suffix.zfill(4)
        else:
            suffix = ""
        state = row.get(state_col, "").strip().upper() if state_col else ""
        entry = rows.setdefault((name_key, suffix), EmployerRow(name))
        raw = [[cell_count(row[col].strip()) for col in group] for group in columns]
        entry.counts = [sum_counts([prior, sum_counts(group)]) for prior, group in zip(entry.counts, raw, strict=True)]
        entry.has_decisions |= any(value is not None and value > 0 for group in raw for value in group)
        if re.fullmatch(r"[A-Z]{2}", state):
            entry.states.add(state)
    if not rows:
        raise ValueError("The CSV contains no employer rows.")
    return years.pop(), rows


def window(connection, years: list[int]) -> FiscalWindow:
    rows = connection.execute("SELECT fiscal_year, complete_year, imported_at, employer_rows FROM h1b_datasets ORDER BY fiscal_year DESC")
    return FiscalWindow(fiscal_years=years, datasets=[
        Dataset(fiscal_year=year, complete_year=complete, imported_at=timestamp, employer_rows=count)
        for year, complete, timestamp, count in rows
    ])


def save_dataset(store: "Store", year: int, employers: dict[tuple[str, str], EmployerRow], complete_year: bool) -> Dataset:
    latest = fiscal_window()[-1]
    if year > latest + 1 or (year > latest and complete_year):
        raise HTTPException(422, "Only finished fiscal years can be marked complete.")
    imported_at = datetime.now(UTC)
    with store.connect(write=True) as connection:
        prior = connection.execute("SELECT complete_year FROM h1b_datasets WHERE fiscal_year = ?", (year,)).fetchone()
        if prior and prior[0] and not complete_year:
            raise HTTPException(409, "A complete export for this year is already imported. Import another complete export to replace it.")
        connection.execute("DELETE FROM h1b_datasets WHERE fiscal_year = ?", (year,))
        connection.execute("INSERT INTO h1b_datasets VALUES (?, ?, ?, ?)",
                           (year, complete_year, imported_at.isoformat(), len(employers)))
        connection.executemany("INSERT INTO h1b_employers VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (
            (year, key, related_key(key), suffix, row.name, ",".join(sorted(row.states)), *row.counts, row.has_decisions)
            for (key, suffix), row in employers.items()
        ))
    return Dataset(fiscal_year=year, complete_year=complete_year, imported_at=imported_at, employer_rows=len(employers))


def lookup(store: "Store", company: str, years: list[int]) -> History:
    key = employer_key(company)
    with store.connect() as connection:
        connection.execute("BEGIN")
        metadata = window(connection, years)
        rows = connection.execute(
            "SELECT name_key, tax_suffix, name, states, fiscal_year, initial_approval, initial_denial, continuing_approval, "
            "continuing_denial, has_decisions FROM h1b_employers WHERE base_key = ? AND fiscal_year BETWEEN ? AND ? "
            "ORDER BY fiscal_year DESC, name_key, tax_suffix", (related_key(key), years[0], years[-1]),
        ).fetchall() if key else []
    context = metadata.model_dump()
    if not key:
        return History(status="company_unknown", **context)
    exact = [row for row in rows if row[0] == key]
    if exact and related_key(key) != key:
        rows = exact
    groups: dict[tuple[str, str], list] = {}
    for row in rows:
        groups.setdefault((row[0], row[1]), []).append(row)
    if not groups:
        complete = set(years).issubset(dataset.fiscal_year for dataset in metadata.datasets if dataset.complete_year)
        return History(status="no_match" if complete else "insufficient_data", **context)

    def identity(group: list) -> Employer:
        return Employer(name=group[0][2], states=sorted({state for row in group for state in row[3].split(",") if state}),
                        tax_suffix=group[0][1] or None)

    if len(groups) > 1:
        return History(status="ambiguous", candidates=[identity(group) for group in list(groups.values())[:8]], **context)
    group = next(iter(groups.values()))
    status = ("possible_match" if group[0][0] != key else "history_found" if any(row[-1] for row in group)
              else "no_reported_decisions")
    return History(status=status, employer=identity(group),
                   counts=[YearCounts(fiscal_year=row[4], **dict(zip(COUNTS, row[5:9], strict=True))) for row in group],
                   **context)


def h1b_router(store: "Store") -> APIRouter:
    router = APIRouter(prefix="/api/h1b", tags=["USCIS H-1B"])

    @router.get("/datasets")
    def datasets() -> FiscalWindow:
        with store.connect() as connection:
            return window(connection, fiscal_window())

    @router.post("/datasets", status_code=201)
    def upload_dataset(file: UploadFile, complete_year: Annotated[bool, Form()] = False) -> Dataset:
        data = file.file.read(MAX_H1B_UPLOAD + 1)
        if len(data) > MAX_H1B_UPLOAD:
            raise HTTPException(413, "Choose a USCIS CSV file up to 40 MB.")
        try:
            year, employers = parse_csv(data)
        except (UnicodeError, csv.Error) as error:
            raise HTTPException(422, "The CSV could not be read. Choose a UTF-8 or UTF-16 USCIS Crosstab export.") from error
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        return save_dataset(store, year, employers, complete_year)

    @router.delete("/datasets/{year}", status_code=204)
    def delete_dataset(year: int):
        with store.connect(write=True) as connection:
            connection.execute("DELETE FROM h1b_datasets WHERE fiscal_year = ?", (year,))

    @router.post("/lookup")
    def lookup_posting(job: Job) -> History | None:
        posting, _ = store.job_context(job)
        if posting.country_code != "US":
            return None
        return lookup(store, posting.company, fiscal_window())

    return router
