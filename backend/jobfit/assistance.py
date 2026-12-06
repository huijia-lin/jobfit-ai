import re
from urllib.parse import urlsplit

from .models import Analysis, ApplicationReceipt, SavedJob
from .tracking import REQ_LABEL, normalize, normalized_company, normalized_req

SUCCESS = re.compile(
    r"^(?:your )?(?:job )?application (?:has been |was )?(?:successfully submitted|submitted successfully|"
    r"submitted|received)|^thank you for (?:applying|(?:submitting )?your application)|"
    r"^(?:你的|您的)?(?:求职)?申请(?:已提交成功|已成功提交|提交成功|已收到)|^(?:您的)?申請(?:已成功提交|已提交|已收到)",
    re.I,
)
NEGATIVE = re.compile(
    r"\b(?:application (?:was |is )?not submitted|unable to submit|submission failed|"
    r"there was an error|verify you are human|access denied)\b|提交失败|提交失敗|未能提交|尚未提交", re.I,
)
REFERENCE = re.compile(
    r"^\s*(?:application (?:id|number|reference)|confirmation (?:id|number)|申请编号|申請編號)"
    r"\s*[:：#]?\s*([A-Za-z0-9][A-Za-z0-9_.-]{1,79})\s*$", re.I | re.M,
)


class ApplicationConflict(Exception):
    pass


def ready_for_preparation(analysis: Analysis) -> bool:
    return (
        analysis.priority in {"A", "S"}
        and (analysis.screening is None or analysis.screening.recommendation in {"apply", "strong_apply"})
        and any(finding.status == "matched" and finding.evidence for finding in analysis.findings)
        and not any(finding.hard and finding.status != "matched" for finding in analysis.findings)
    )


def validate_receipt(record: SavedJob, receipt: ApplicationReceipt) -> str | None:
    original = urlsplit(str(record.url)) if record.url else None
    observed = urlsplit(str(receipt.url))
    if not original or original.scheme != "https" or not observed.hostname or observed.username or observed.password or (
        original.scheme, original.hostname, original.port or 443
    ) != (observed.scheme, observed.hostname, observed.port or 443):
        raise ApplicationConflict("Open the confirmation page on the original posting site, or confirm manually.")

    source = receipt.text
    if NEGATIVE.search(source) or not any(
        SUCCESS.fullmatch(line.strip().rstrip(".!。！")) for line in source.splitlines()
    ):
        raise ApplicationConflict("No clear submission confirmation was visible. The application is still awaiting confirmation.")

    title = normalize(record.title)
    company = normalized_company(record.company)
    normalized = f" {normalize(source)} "
    path = original.path.rstrip("/")
    posting_path = bool(path and (observed.path.rstrip("/") == path or observed.path.startswith(path + "/")))
    requisition = normalized_req(record.requisition_id)
    detected_ids = {normalized_req(match[1]) for match in REQ_LABEL.finditer(source)}
    if requisition and detected_ids and detected_ids != {requisition}:
        raise ApplicationConflict("The receipt refers to a different requisition. This application is still pending.")
    same_requisition = bool(requisition and detected_ids == {requisition})
    same_title = bool(title and f" {title} " in normalized)
    same_company = bool(company and f" {company} " in normalized)
    if not ((posting_path and (same_title or same_requisition)) or (
        same_title and same_company and (not requisition or same_requisition)
    )):
        raise ApplicationConflict("The receipt could not be tied to this posting. Compare the employer and role before confirming manually.")

    reference = REFERENCE.search(source)
    return reference[1] if reference else None
