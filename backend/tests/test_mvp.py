from io import BytesIO
from uuid import uuid4

import pytest
from docx import Document
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from jobfit.matching import sponsorship


def test_word_import_confirmation_fact_export_and_delete(client, corpus):
    document = Document()
    document.add_paragraph("Alex Demo")
    document.add_heading("Experience", level=1)
    document.add_paragraph("Built Python and SQL pipelines for 3 internal reports.")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).merge(table.cell(0, 1)).text = "Mentored 2 teammates."
    content = BytesIO()
    document.save(content)
    imported = client.post("/api/resumes/import", files={"file": ("resume.docx", content.getvalue())})
    assert imported.status_code == 200, imported.text
    assert imported.json()[-1] == {"section": "experience", "text": "Mentored 2 teammates."}
    assert len(imported.json()) == 3
    assert client.get("/api/profile").json() is None
    job = corpus["jobs"][0]["job"]
    assert client.post("/api/analysis", json=job).status_code == 409
    settings = {"facts": imported.json(), "needs_sponsorship": "yes"}
    assert client.put("/api/profile", json={**settings, "confirmed": False}).status_code == 422
    profile = client.put("/api/profile", json={**settings, "confirmed": True}).json()
    analysis = client.post("/api/analysis", json=job).json()
    matched = next(finding for finding in analysis["findings"] if finding["label"] == "Python")
    assert matched["evidence"][0]["text"] == imported.json()[1]["text"]
    request = {"profile_revision": profile["revision"], "evidence_ids": [matched["evidence"][0]["id"]]}
    response = client.post("/api/resumes/export", json=request)
    assert response.status_code == 200, response.text
    output = Document(BytesIO(response.content))
    assert [paragraph.text for paragraph in output.paragraphs] == [
        "Alex Demo", "Experience", imported.json()[1]["text"], "Mentored 2 teammates.",
    ]
    assert output.paragraphs[2].runs[0].bold
    assert client.post("/api/resumes/export", json={**request, "evidence_ids": [str(uuid4())]}).status_code == 422
    client.put("/api/profile", json={**settings, "confirmed": True})
    assert client.post("/api/resumes/export", json=request).status_code == 409
    assert client.delete("/api/profile").status_code == 204
    assert client.get("/api/profile").json() is None


def test_pdf_upload_and_invalid_files(client):
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({
            NameObject("/F1"): DictionaryObject({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }),
        }),
    })
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 60 700 Td (Alex Demo) Tj 0 -24 Td (Skills) Tj 0 -24 Td (SQL) Tj ET")
    page.replace_contents(stream)
    result = BytesIO()
    writer.write(result)
    response = client.post("/api/resumes/import", files={"file": ("demo.pdf", result.getvalue())})
    assert response.status_code == 200, response.text
    assert response.json() == [{"section": "contact", "text": "Alex Demo"}, {"section": "skill", "text": "SQL"}]
    for name, content in [("legacy.doc", b"data"), ("broken.pdf", b"data"), ("broken.docx", b"data")]:
        assert client.post("/api/resumes/import", files={"file": (name, content)}).status_code == 422


def test_confirm_review_evidence_and_export_choices(client, confirmed):
    base = "/api/profile/evidence"
    request = {
        "profile_revision": confirmed["revision"], "confirmed": True,
        "fact": {"section": "education", "text": "Completed a synthetic data methods certificate."},
    }
    assert client.post(base, json={**request, "confirmed": False}).status_code == 422
    assert client.get("/api/profile").json() == confirmed
    added = client.post(base, json=request)
    assert added.status_code == 200, added.text
    current, evidence = added.json()["profile"], added.json()["evidence"]
    assert current["revision"] != confirmed["revision"]
    assert current["facts"] == [*confirmed["facts"], evidence]
    assert client.post(base, json=request).status_code == 409
    request["profile_revision"] = current["revision"]
    assert client.post(base, json=request).json() == added.json()

    skipped = confirmed["facts"][2]
    body = {"profile_revision": current["revision"], "evidence_ids": [evidence["id"]],
            "omitted_evidence_ids": [skipped["id"]]}
    response = client.post("/api/resumes/export", json=body)
    assert response.status_code == 200, response.text
    paragraphs = Document(BytesIO(response.content)).paragraphs
    assert all(skipped["text"] != paragraph.text for paragraph in paragraphs)
    assert any(paragraph.text == evidence["text"] and paragraph.runs[0].bold for paragraph in paragraphs)
    assert client.get("/api/profile").json() == current
    for invalid in ([str(uuid4())], [evidence["id"]]):
        assert client.post("/api/resumes/export", json={**body, "omitted_evidence_ids": invalid}).status_code == 422


def test_analysis_distinguishes_preferred_skills_and_application_instructions(client, confirmed):
    description = "\n".join([
        "Requirements",
        "Bachelor's degree in a related discipline.",
        "5+ years of relevant experience.",
        "DAX and ETL experience would be advantageous.",
        "Fluent in English and Cantonese; Mandarin is a plus.",
        "If interested, please click 'apply now' and upload your resume.",
        "Alternatively, contact our team for a confidential chat.",
        "Please note that only shortlisted candidates will be notified.",
    ])
    response = client.post("/api/analysis", json={"title": "Analyst", "description": description})
    assert response.status_code == 200, response.text
    findings = response.json()["findings"]
    assert {item["job_quote"] for item in findings if item["hard"]} == {
        "Bachelor's degree in a related discipline.", "5+ years of relevant experience.",
        "Fluent in English and Cantonese",
    }
    assert {item["label"] for item in findings if not item["hard"]} == {"DAX", "ETL"}


def test_evaluation_and_cached_requirements(client, provider, corpus, confirmed):
    for case in corpus["jobs"]:
        first = client.post("/api/analysis", json=case["job"])
        assert first.status_code == 200, first.text
        assert first.json()["sponsorship"]["status"] == case["visa"]
        assert first.json()["priority"] == case["priority"]
        assert all(finding["job_quote"] in case["job"]["description"] for finding in first.json()["findings"])
        assert first.json() == client.post("/api/analysis", json=case["job"]).json()
    assert provider.calls == len(corpus["jobs"])


@pytest.mark.parametrize(("text", "status"), [
    ("We do not offer employment visa sponsorship.", "not_supported"),
    ("This role is not eligible for visa sponsorship.", "not_supported"),
    ("Visa sponsorship: no", "not_supported"),
    ("Candidates must be authorized to work without sponsorship.", "not_supported"),
    ("Visa sponsorship is available.", "supported"),
    ("Visa sponsorship is available.\nNo visa sponsorship.", "unknown"),
    ("Visa sponsorship is sometimes available for eligible candidates.", "unknown"),
    ("We sponsor a community event.", "unknown"),
    ("We don't require sponsorship from candidates.", "unknown"),
    ("There is no information about this in the description.", "unknown"),
])
def test_sponsorship(text, status):
    assert sponsorship(text).status == status


def test_local_request_boundary(client):
    assert client.get("/api/profile", headers={"Origin": "https://untrusted.example"}).status_code == 403
    assert client.delete("/api/data", headers={"Origin": "null"}).status_code == 403
    assert client.get("/api/profile", headers={"Host": "untrusted.example"}).status_code == 400
    extension = "chrome-extension://" + "a" * 32
    response = client.get("/api/health", headers={"Origin": extension})
    assert response.headers["access-control-allow-origin"] == extension
    assert response.headers["cache-control"] == "no-store"
