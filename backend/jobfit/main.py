import asyncio
import logging
import re
from collections.abc import Callable
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from math import ceil
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .analysis_service import JobAnalyzer
from .assistance import ApplicationConflict
from .automation import automation_router
from .config import Settings
from .data_health import DataHealth, MeteredLLM, UsageBudgetExceeded, data_health_router
from .experiments import experiment_router
from .gmail import GmailClient
from .h1b import MAX_H1B_UPLOAD, h1b_router
from .interview_prep import interview_router
from .interview_research import OpenAIInterviewResearch, ResearchResult, SearchContext, research_router
from .job_families import LABELS, FamilyOption, JobFamily
from .job_levels import LEVEL_LABELS, JobLevel, LevelOption
from .llm import LLM, MockLLM, OpenAILLM, ProviderError
from .markets import Market
from .mail_agent import CallbackLogFilter, MailAgent
from .mock_feedback import MockCoach, OpenAIMockCoach
from .models import (
    AddedEvidence, Analysis, ApplicationEvent, ApplicationInput, ApplicationReceipt, ApplicationSnapshot, CancelApplication,
    ConfirmEvidence, ConfirmProfile, Duplicate,
    DuplicateCheck, ExportSelection, Fact, Job, LogEvent, MergeApplication, Profile, SavedJob,
    ResumeReview, ResumeReviewDraft, ScreeningDecision, ScreeningDecisionInput, ScreeningHistoryEntry, ScreeningPolicy,
    ScreeningView, Section, Stage, StartApplication, UpdateStage,
)
from .resumes import MAX_UPLOAD, draft_facts, read_lines, render_resume
from .retrieval_review import review_router
from .store import DuplicateApplication, Store
from .tracking import export_csv

WEB_ORIGIN = "http://127.0.0.1:5173"
EXTENSION_ORIGIN = re.compile(r"chrome-extension://[a-p]{32}")
DOCX_MEDIA = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def create_app(settings: Settings | None = None, provider: LLM | None = None, gmail: GmailClient | None = None,
               *, interview_search: Callable[[SearchContext], ResearchResult] | None = None,
               mock_coach: MockCoach | None = None) -> FastAPI:
    settings = settings or Settings()
    store = Store(settings.database_path)
    data_health = DataHealth(store, settings.jobfit_openai_daily_call_limit if settings.jobfit_mode == "openai" else None)
    gmail = gmail or GmailClient(
        settings.jobfit_gmail_client_id,
        settings.jobfit_gmail_client_secret.get_secret_value() if settings.jobfit_gmail_client_secret else "",
    )
    agent = MailAgent(store, gmail)
    if provider is None:
        provider = (
            OpenAILLM(settings.openai_api_key.get_secret_value(), settings.jobfit_openai_model)
            if settings.jobfit_mode == "openai" and settings.openai_api_key
            else MockLLM()
        )
    if settings.jobfit_mode == "openai":
        provider = MeteredLLM(provider, data_health)
    analyzer = JobAnalyzer(store, provider, settings)
    if interview_search is None and settings.jobfit_mode == "openai" and settings.openai_api_key:
        interview_search = OpenAIInterviewResearch(
            settings.openai_api_key.get_secret_value(),
            settings.jobfit_interview_research_model or settings.jobfit_openai_model,
        )
    if mock_coach is None and settings.jobfit_mode == "openai" and settings.openai_api_key:
        mock_coach = OpenAIMockCoach(settings.openai_api_key.get_secret_value(), settings.jobfit_openai_model,
                                    settings.jobfit_transcription_model)
    search = interview_search

    def metered_research(context: SearchContext) -> ResearchResult:
        return data_health.call(lambda: search(context))


    @asynccontextmanager
    async def lifespan(_app):
        store.initialize()
        data_health.housekeeping()
        access_log = logging.getLogger("uvicorn.access")
        filter_callback = CallbackLogFilter()
        access_log.addFilter(filter_callback)
        task = asyncio.create_task(agent.run()) if gmail.configured else None
        try:
            yield
        finally:
            if task:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
            access_log.removeFilter(filter_callback)
            if not task or not agent.sync_lock.locked():
                gmail.http.close()

    app = FastAPI(title="JobFit AI", version="0.1.0", lifespan=lifespan)
    app.include_router(agent.router())
    app.include_router(h1b_router(store))
    app.include_router(data_health_router(data_health))
    app.include_router(experiment_router(store))
    app.include_router(review_router(store))
    app.include_router(interview_router(store, analyzer))
    app.include_router(research_router(store, analyzer, metered_research if search else None, mock_coach, data_health))
    app.include_router(automation_router(
        store, analyzer, settings.jobfit_automation_token.get_secret_value() if settings.jobfit_automation_token else "",
        data_health,
    ))
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[WEB_ORIGIN],
        allow_origin_regex=EXTENSION_ORIGIN.pattern,
        allow_methods=["GET", "PUT", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-JobFit-Audio-Consent"],
    )

    @app.middleware("http")
    async def local_origin(request: Request, call_next):
        origin = request.headers.get("origin")
        allowed = {WEB_ORIGIN, "http://127.0.0.1:8000", "http://localhost:8000"}
        if origin is not None and origin not in allowed and not EXTENSION_ORIGIN.fullmatch(origin):
            return JSONResponse({"detail": "This origin cannot access the local JobFit API."}, status_code=403)
        length = request.headers.get("content-length", "0")
        limit = MAX_H1B_UPLOAD if request.method == "POST" and request.url.path == "/api/h1b/datasets" else MAX_UPLOAD
        if not length.isdecimal() or int(length) > limit + 64 * 1024:
            return JSONResponse({"detail": "Request is too large."}, status_code=413)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, error: RequestValidationError):
        return JSONResponse(
            {"detail": [{"loc": item["loc"], "msg": item["msg"]} for item in error.errors()]},
            status_code=422,
        )

    @app.exception_handler(ProviderError)
    async def provider_error(_request: Request, _error: ProviderError):
        return JSONResponse(
            {"detail": "OpenAI could not complete the request. Check the backend API key, billing, and model access."},
            status_code=502,
        )

    @app.exception_handler(UsageBudgetExceeded)
    async def usage_budget_error(_request: Request, error: UsageBudgetExceeded):
        seconds = max(1, ceil((error.resets_at - datetime.now(UTC)).total_seconds()))
        return JSONResponse({"detail": "The daily OpenAI call limit was reached. Quick Fit is still available.",
                             "resets_at": error.resets_at.isoformat()}, status_code=429,
                            headers={"Retry-After": str(seconds)})

    @app.exception_handler(DuplicateApplication)
    async def duplicate_error(_request: Request, error: DuplicateApplication):
        return JSONResponse(
            {"detail": "This posting already exists. Open the previous application.",
             "duplicate": error.result.model_dump(mode="json")},
            status_code=409,
        )

    @app.exception_handler(ApplicationConflict)
    async def application_conflict(_request: Request, error: ApplicationConflict):
        return JSONResponse({"detail": str(error)}, status_code=409)

    @app.get("/api/health")
    def health():
        return {
            "status": "ok", "mode": settings.jobfit_mode,
            "model": settings.jobfit_openai_model if settings.jobfit_mode == "openai" else None,
        }

    @app.post("/api/resumes/import")
    async def import_resume(file: UploadFile) -> list[Fact]:
        try:
            data = await file.read(MAX_UPLOAD + 1)
            lines = await run_in_threadpool(read_lines, file.filename or "", data)
            hints = await run_in_threadpool(provider.sections, lines)
            return draft_facts(lines, hints)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        finally:
            await file.close()

    @app.get("/api/profile")
    def get_profile() -> Profile | None:
        return store.profile()

    @app.put("/api/profile")
    def put_profile(draft: ConfirmProfile) -> Profile:
        return store.save_profile(draft)

    @app.post("/api/profile/evidence")
    def add_profile_evidence(draft: ConfirmEvidence) -> AddedEvidence:
        try:
            result = store.add_evidence(draft)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        if result is None:
            raise HTTPException(409, "The profile changed. Reopen the workspace before adding evidence.")
        return result

    @app.delete("/api/profile", status_code=204)
    def delete_profile():
        store.delete_profile()

    def require_profile() -> Profile:
        profile = store.profile()
        if profile is None:
            raise HTTPException(409, "Confirm and save a candidate profile first.")
        return profile

    def screening_input(job: Job, application_id: UUID | None) -> Job:
        if application_id is None:
            return job
        posting = store.screening_input(job, application_id)
        if posting is None:
            raise HTTPException(404, "Application not found.")
        return posting

    @app.post("/api/analysis")
    def analyze_job(job: Job, application_id: UUID | None = None) -> Analysis:
        run = analyzer.prepare(screening_input(job, application_id), require_profile())
        saved = store.save_analysis(run, application_id)
        if saved is None:
            raise HTTPException(404, "Application not found.")
        if not saved:
            raise HTTPException(409, "The profile changed during analysis. Analyze the job again.")
        return run.result

    @app.get("/api/screening/policy")
    def get_screening_policy() -> ScreeningPolicy:
        return store.screening_policy()

    @app.put("/api/screening/policy")
    def set_screening_policy(policy: ScreeningPolicy) -> ScreeningPolicy:
        return store.save_screening_policy(policy)

    @app.post("/api/screening")
    def quick_screen(job: Job, application_id: UUID | None = None) -> ScreeningView:
        posting, result, prefs = analyzer.quick(screening_input(job, application_id), require_profile())
        view = store.save_quick_screening(posting, result, prefs, application_id)
        if view is None:
            raise HTTPException(404, "Application not found.")
        return view

    @app.get("/api/jobs/{identifier}/screenings")
    def screening_history(identifier: UUID, latest: bool = False) -> list[ScreeningHistoryEntry]:
        history = store.screening_history(identifier, latest=latest)
        if history is None:
            raise HTTPException(404, "Application not found.")
        return history

    @app.post("/api/jobs/{identifier}/screening-decisions", status_code=201)
    def screening_decision(identifier: UUID, request: ScreeningDecisionInput) -> ScreeningDecision:
        decision = store.record_screening_decision(identifier, request)
        if decision is None:
            raise HTTPException(404, "Application not found.")
        return decision

    @app.post("/api/resumes/export")
    def export_resume(selection: ExportSelection):
        profile = require_profile()
        if profile.revision != selection.profile_revision:
            raise HTTPException(409, "The profile changed. Analyze the job again before exporting.")
        selected = set(selection.evidence_ids)
        omitted = set(selection.omitted_evidence_ids)
        if not (selected | omitted).issubset({fact.id for fact in profile.facts}):
            raise HTTPException(422, "Select only entries from the confirmed profile.")
        if selected & omitted:
            raise HTTPException(422, "An entry cannot be both selected and omitted.")
        market = store.application_market(selection.application_id) if selection.application_id else None
        emphasis = market.preferences.resume_emphasis if market else "balanced"
        resume_profile = profile.model_copy(update={"facts": [fact for fact in profile.facts if fact.id not in omitted]})
        if not any(fact.section != Section.CONTACT for fact in resume_profile.facts):
            raise HTTPException(422, "Keep at least one confirmed experience, skill, education or other resume entry.")
        document = render_resume(resume_profile, selected, emphasis).getvalue()
        logged = store.save_resume(selection.application_id, selection, document) if selection.application_id \
            else store.log_unlinked_resume(profile.revision)
        if not logged:
            raise HTTPException(409, "The application or profile changed. Reopen the workspace and try again.")
        return download_docx(document)

    @app.get("/api/jobs/{identifier}/resume-review")
    def get_resume_review(identifier: UUID) -> ResumeReview | None:
        return store.resume_review(identifier)

    @app.put("/api/jobs/{identifier}/resume-review")
    def put_resume_review(identifier: UUID, draft: ResumeReviewDraft) -> ResumeReviewDraft:
        try:
            return store.save_resume_review(identifier, draft)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    def download_docx(document: bytes):
        return Response(document, media_type=DOCX_MEDIA,
                        headers={"Content-Disposition": 'attachment; filename="jobfit-resume.docx"'})

    @app.get("/api/jobs")
    def get_jobs() -> list[SavedJob]:
        return store.jobs()

    @app.get("/api/job-families")
    def job_families() -> list[FamilyOption]:
        return [FamilyOption(id=family, label=label) for family, label in LABELS.items()]

    @app.get("/api/job-levels")
    def job_levels() -> list[LevelOption]:
        return [LevelOption(id=level, label=label) for level, label in LEVEL_LABELS.items()]

    @app.post("/api/jobs", status_code=201)
    def save_job(job: ApplicationInput, discovered: bool = False) -> SavedJob:
        return store.add_job(job, Stage.DISCOVERED if discovered else Stage.SAVED)

    def require_record(record: SavedJob | None) -> SavedJob:
        if record is None:
            raise HTTPException(404, "Application not found.")
        return store.view_application(record)

    @app.post("/api/jobs/duplicates")
    def check_duplicate(candidate: DuplicateCheck) -> Duplicate:
        return store.check_duplicate(candidate.job, candidate.track)

    @app.get("/api/jobs/duplicate-stats")
    def duplicate_stats(market_id: str | None = None) -> dict[str, int]:
        return store.duplicate_stats(market_id)

    @app.get("/api/jobs/export.csv")
    def csv_download(market_id: str | None = None, job_family: JobFamily | None = None,
                     job_level: JobLevel | None = None):
        records = [item for item in store.jobs() if (not market_id or item.market_id == market_id)
                   and (job_family is None or item.job_family.id == job_family)
                   and (job_level is None or item.job_level.id == job_level)]
        return Response(
            "\ufeff" + export_csv(records), media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="jobfit-applications.csv"'},
        )

    @app.patch("/api/jobs/{identifier}")
    def set_stage(identifier: UUID, update: UpdateStage) -> SavedJob:
        return require_record(store.set_stage(identifier, update.stage, explicit_applied=update.stage == Stage.APPLIED))

    @app.put("/api/jobs/{identifier}")
    def update_job(identifier: UUID, job: ApplicationInput) -> SavedJob:
        return require_record(store.update_job(identifier, job))

    @app.post("/api/jobs/{identifier}/applied")
    def mark_applied(identifier: UUID) -> SavedJob:
        return require_record(store.set_stage(identifier, Stage.APPLIED, explicit_applied=True))

    @app.post("/api/jobs/{identifier}/review-intake")
    def review_intake(identifier: UUID) -> SavedJob:
        return require_record(store.review_intake(identifier))

    @app.get("/api/jobs/{identifier}/application-draft")
    def application_draft(identifier: UUID):
        document = store.packet_document(identifier)
        if document is None:
            raise HTTPException(404, "No prepared resume for this posting. Analyze it in the Workspace.")
        return download_docx(document)

    @app.post("/api/jobs/{identifier}/start-application")
    def start_application(identifier: UUID, request: StartApplication) -> SavedJob:
        return require_record(store.start_application(identifier, request))

    @app.post("/api/jobs/{identifier}/cancel-application")
    def cancel_application(identifier: UUID, _request: CancelApplication) -> SavedJob:
        return require_record(store.cancel_application(identifier))

    @app.post("/api/jobs/{identifier}/confirm-receipt")
    def confirm_receipt(identifier: UUID, receipt: ApplicationReceipt) -> SavedJob:
        return require_record(store.confirm_application(identifier, receipt))

    @app.post("/api/jobs/{identifier}/merge")
    def merge_job(identifier: UUID, request: MergeApplication) -> SavedJob:
        if identifier == request.duplicate_id:
            raise HTTPException(422, "Choose two different application records.")
        try:
            return require_record(store.merge_jobs(identifier, request.duplicate_id))
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.get("/api/jobs/{identifier}/resume")
    def get_previous_resume(identifier: UUID):
        document = store.previous_resume(identifier)
        if document is None:
            raise HTTPException(404, "No tailored resume is saved for this application.")
        return download_docx(document)

    @app.get("/api/jobs/{identifier}/events")
    def application_events(identifier: UUID) -> list[ApplicationEvent]:
        events = store.events(identifier)
        if events is None:
            raise HTTPException(404, "Application not found.")
        return events

    @app.post("/api/jobs/{identifier}/events", status_code=201)
    def log_event(identifier: UUID, request: LogEvent) -> SavedJob:
        return require_record(store.log_milestone(identifier, request.kind))

    @app.get("/api/jobs/{identifier}/snapshots")
    def snapshots(identifier: UUID) -> list[ApplicationSnapshot]:
        result = store.snapshots(identifier)
        if result is None:
            raise HTTPException(404, "Application not found.")
        return result

    @app.get("/api/markets")
    def list_markets() -> list[Market]:
        return store.markets()

    @app.put("/api/markets/{identifier}")
    def save_market(identifier: str, market: Market) -> Market:
        if identifier != market.id:
            raise HTTPException(422, "Market IDs must match.")
        try:
            return store.save_market(market)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.delete("/api/jobs/{identifier}", status_code=204)
    def delete_job(identifier: UUID):
        if not store.delete_job(identifier):
            raise HTTPException(404, "Saved job not found.")

    @app.delete("/api/data", status_code=204)
    def delete_data():
        agent.disconnect()
        store.delete_all()

    return app
