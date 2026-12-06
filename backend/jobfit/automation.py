from secrets import compare_digest
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Response

from .analysis_service import JobAnalyzer
from .models import Duplicate, Job, Model, VisaStatus
from .store import DuplicateApplication, Store


class IntakeResult(Model):
    status: Literal["queued_for_review", "already_applied", "previously_saved", "possible_duplicate"]
    application_id: UUID
    review_required: bool
    duplicate_method: Literal["requisition", "url", "details", "description", "semantic"] | None = None
    score: int | None = None
    priority: Literal["S", "A", "B", "C"] | None = None
    sponsorship_status: VisaStatus | None = None
    matched_requirements: int | None = None
    hard_requirements_to_check: int | None = None
    draft_ready: bool | None = None


def duplicate_notice(match: Duplicate) -> IntakeResult:
    if match.application is None or match.result == "new_opportunity":
        raise ValueError("A duplicate notice requires a matching application.")
    return IntakeResult(
        status=match.result, application_id=match.application.id, duplicate_method=match.method,
        review_required=match.result == "possible_duplicate" or match.application.intake_review == "pending",
    )


def automation_router(store: Store, analyzer: JobAnalyzer, token: str) -> APIRouter:
    def authorize(value: Annotated[str | None, Header(alias="X-JobFit-Token")] = None):
        if len(token) < 32:
            raise HTTPException(503, "Enable automation by setting JOBFIT_AUTOMATION_TOKEN to a strong secret.")
        if not value or not compare_digest(value.encode(), token.encode()):
            raise HTTPException(401, "A valid X-JobFit-Token is required.")

    router = APIRouter(prefix="/api/automation", tags=["Automation"], dependencies=[Depends(authorize)])

    @router.post("/intake", status_code=201, responses={200: {"description": "Duplicate check result"}})
    def intake(job: Job, response: Response) -> IntakeResult:
        match = store.check_duplicate(job, track=False)
        if match.result != "new_opportunity":
            response.status_code = 200
            return duplicate_notice(match)
        profile = store.profile()
        if profile is None:
            raise HTTPException(409, "Confirm and save a candidate profile before running automation.")
        run = analyzer.prepare(job, profile)
        try:
            record = store.save_automation_intake(run)
        except DuplicateApplication as conflict:
            response.status_code = 200
            return duplicate_notice(conflict.result)
        if record is None:
            raise HTTPException(409, "The candidate profile changed during analysis. Retry the workflow.")
        return IntakeResult(
            status="queued_for_review", application_id=record.id, review_required=True,
            score=record.score, priority=record.priority, sponsorship_status=record.sponsorship_status,
            matched_requirements=sum(item.status == "matched" for item in run.result.findings),
            hard_requirements_to_check=sum(item.hard and item.status != "matched" for item in run.result.findings),
            draft_ready=record.application_packet is not None,
        )

    return router
