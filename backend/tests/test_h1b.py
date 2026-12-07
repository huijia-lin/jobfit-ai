import csv
import io
from datetime import date

import pytest

from jobfit.h1b import fiscal_window, parse_csv

ARCHIVE = ["Fiscal Year", "Employer", "Tax ID", "State", "Initial Approval", "Initial Denial",
           "Continuing Approval", "Continuing Denial"]
CROSSTAB = ["Fiscal Year", "Employer (Petitioner) Name", "Tax ID Last 4", "Petitioner State"] + [
    f"{category} {outcome}"
    for category in ("New Employment", "New Concurrent", "Continuation", "Change with Same Employer",
                     "Change of Employer", "Amended")
    for outcome in ("Approval", "Denial")
]


def export(rows, *, headings=ARCHIVE, delimiter=",", encoding="utf-8-sig"):
    output = io.StringIO()
    writer = csv.writer(output, delimiter=delimiter)
    writer.writerow(headings)
    writer.writerows(rows)
    return output.getvalue().encode(encoding)


def upload(client, rows, *, complete=False, **encoding):
    return client.post("/api/h1b/datasets", files={"file": ("public.csv", export(rows, **encoding), "text/csv")},
                       data={"complete_year": str(complete).lower()})


def check(client, name, **job):
    response = client.post("/api/h1b/lookup", json={
        "title": "Synthetic Analyst", "company": name, "location": "Seattle, WA",
        "description": "Requirements\nSQL and professional reporting experience.", **job,
    })
    assert response.status_code == 200
    return response.json()


def test_federal_fiscal_year_rollover():
    assert fiscal_window(date(2026, 9, 30)) == [2023, 2024, 2025]
    assert fiscal_window(date(2026, 10, 1)) == [2024, 2025, 2026]


def test_crosstab_utf16_counts_distinguish_missing_and_zero():
    year, result = parse_csv(export([
        [2025, "Synthetic Labs, L.L.C.", "0123", "WA", "1,024", 1, 9, 3, 10, 0, 20, "", 30, 0, 40, 0],
        [2025, "Synthetic Labs LLC", "0123", "OR", 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    ], headings=CROSSTAB, delimiter="\t", encoding="utf-16"))
    employer = result[("synthetic labs llc", "0123")]
    assert year == 2025
    assert employer.counts == [1034, 4, 100, None]
    assert employer.states == {"WA", "OR"} and employer.has_decisions


def test_history_cannot_change_posting_sponsorship(client):
    latest = fiscal_window()[-1]
    company = "Synthetic Analytics Inc."
    assert check(client, company)["status"] == "insufficient_data"
    old = upload(client, [[latest - 3, company, "9999", "AZ", 99, 0, 99, 0]], complete=True)
    assert old.status_code == 201
    assert check(client, company)["status"] == "insufficient_data"
    assert upload(client, [[latest, company, "0123", "WA", 5, 2, 12, 0]], complete=True).status_code == 201

    found = check(client, "Synthetic Analytics, Inc")
    assert found["status"] == "history_found"
    assert found["counts"] == [{"fiscal_year": latest, "initial_approval": 5, "initial_denial": 2,
                                "continuing_approval": 12, "continuing_denial": 0}]
    assert check(client, "Synthetic Analytics")["status"] == "possible_match"
    assert check(client, "")["status"] == "company_unknown"
    assert check(client, company, location="Hong Kong") is None
    assert check(client, company, location="Remote") is None
    assert check(client, company, market_id="us", market_confirmed=True)["status"] == "history_found"

    client.put("/api/profile", json={"needs_sponsorship": "yes", "confirmed": True,
                                    "facts": [{"section": "skill", "text": "SQL"}]})
    job = {"title": "Synthetic Analyst", "company": company, "location": "Seattle, WA",
           "description": "Requirements\nSQL. Visa sponsorship is not available for this role."}
    screening = client.post("/api/screening", json=job).json()["result"]
    assert screening["sponsorship"] == "not_supported"
    assert screening["eligibility"] == "ineligible"


def test_coverage_ambiguity_and_updates(client):
    oldest, middle, latest = fiscal_window()
    assert upload(client, [[oldest, "Other Lab Inc", "1111", "WA", 0, 1, 0, 0]], complete=True).status_code == 201
    assert upload(client, [[middle, "Synthetic Lab Inc", "1234", "WA", 1, 0, 0, 0]], complete=True).status_code == 201
    tx = [[latest, "Synthetic Lab LLC", "5678", "TX", 0, 0, 0, 1],
          [latest, "Other Lab Inc", "2222", "TX", 1, 0, 0, 0]]
    assert upload(client, tx).status_code == 201
    assert check(client, "Missing Company")["status"] == "insufficient_data"
    assert upload(client, tx, complete=True).status_code == 201

    assert check(client, "Missing Company")["status"] == "no_match"
    ambiguous = check(client, "Synthetic Lab")
    assert ambiguous["status"] == "ambiguous" and ambiguous["counts"] == []
    assert {employer["tax_suffix"] for employer in ambiguous["candidates"]} == {"1234", "5678"}
    same_name = check(client, "Other Lab Inc")
    assert same_name["status"] == "ambiguous"
    assert check(client, "Synthetic Lab Inc")["status"] == "history_found"
    assert upload(client, tx).status_code == 409
    assert client.delete(f"/api/h1b/datasets/{latest}").status_code == 204
    assert check(client, "Missing Company")["status"] == "insufficient_data"
    assert client.delete("/api/data").status_code == 204
    assert client.get("/api/h1b/datasets").json()["datasets"] == []


def test_invalid_csv_preserves_prior_import(client):
    latest = fiscal_window()[-1]
    valid = [latest, "Synthetic Analytics", "0123", "WA", 5, 2, 12, 0]
    assert upload(client, [valid], complete=True).status_code == 201
    assert upload(client, [valid, [latest - 1, *valid[1:]]], complete=True).status_code == 422
    assert upload(client, [[*valid[:-1], "unknown invalid value"]], complete=True).status_code == 422
    assert check(client, "Synthetic Analytics")["counts"][0]["initial_approval"] == 5


@pytest.mark.parametrize("missing_count", ["", "-", "NULL"])
def test_missing_counts_are_never_converted_to_zero(missing_count):
    _, result = parse_csv(export([[2025, "Synthetic Lab", "", "WA", missing_count, 0, 0, 0]]))
    employer = result[("synthetic lab", "")]
    assert employer.counts == [None, 0, 0, 0]
    assert not employer.has_decisions
