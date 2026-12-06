import asyncio
import logging
import re
from contextlib import asynccontextmanager, suppress
from hashlib import sha256
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .config import Settings
from .gmail import GmailClient
from .llm import EVIDENCE_PROMPT_VERSION, LLM, REQUIREMENTS_PROMPT_VERSION, MockLLM, OpenAILLM, ProviderError
from .matching import MATCHER_VERSION, analyze
from .markets import Market, market_reasons
from .mail_agent import CallbackLogFilter, MailAgent
from .models import (
    AddedEvidence, Analysis, ApplicationEvent, ApplicationInput, ApplicationSnapshot, ConfirmEvidence, ConfirmProfile, Duplicate,
    DuplicateCheck, ExportSelection, Fact, Job, LogEvent, MergeApplication, Profile, SavedJob,
    ScoreContext, Stage, UpdateStage,
)
from .resumes import MAX_UPLOAD, draft_facts, read_lines, render_resume
from .store import DuplicateApplication, Store
from .tracking import export_csv

WEB_ORIGIN = "http://127.0.0.1:5173"
EXTENSION_ORIGIN = re.compile(r"chrome-extension://[a-p]{32}")
DOCX_MEDIA = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def create_app(settings: Settings | None = None, provider: LLM | None = None, gmail: GmailClient | None = None) -> FastAPI:
    settings = settings or Settings()
    store = Store(settings.database_path)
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

    @asynccontextmanager
    async def lifespan(_app):
        store.initialize()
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
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[WEB_ORIGIN],
        allow_origin_regex=EXTENSION_ORIGIN.pattern,
        allow_methods=["GET", "PUT", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )

    @app.middleware("http")
    async def local_origin(request: Request, call_next):
        origin = request.headers.get("origin")
        allowed = {WEB_ORIGIN, "http://127.0.0.1:8000", "http://localhost:8000"}
        if origin is not None and origin not in allowed and not EXTENSION_ORIGIN.fullmatch(origin):
            return JSONResponse({"detail": "This origin cannot access the local JobFit API."}, status_code=403)
        length = request.headers.get("content-length", "0")
        if not length.isdecimal() or int(length) > MAX_UPLOAD + 64 * 1024:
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

    @app.exception_handler(DuplicateApplication)
    async def duplicate_error(_request: Request, error: DuplicateApplication):
        return JSONResponse(
            {"detail": "This posting already exists. Open the previous application.",
             "duplicate": error.result.model_dump(mode="json")},
            status_code=409,
        )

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

    @app.post("/api/analysis")
    def analyze_job(job: Job, application_id: UUID | None = None) -> Analysis:
        profile = require_profile()
        job, market = store.job_context(job)
        prefs = market.preferences if market else None
        openai_mode = settings.jobfit_mode == "openai"
        model = settings.jobfit_openai_model if openai_mode else "mock"
        extract_prompt = REQUIREMENTS_PROMPT_VERSION if openai_mode else "mock-rules-v2"
        prompt = f"{extract_prompt}+{EVIDENCE_PROMPT_VERSION}" if openai_mode else extract_prompt
        cache_key = sha256((
            f"{MATCHER_VERSION}:{model}:{prompt}:{profile.revision}:{job.model_dump_json()}:"
            + (prefs.model_dump_json() if prefs else "")
        ).encode()).hexdigest()
        result = store.get_cache(cache_key)
        cached = result is not None
        extracted = None
        if result is None:
            requirement_key = sha256(f"{model}:{extract_prompt}:{job.description}".encode()).hexdigest()
            requirements = store.get_requirements(requirement_key)
            if requirements is None:
                requirements = provider.requirements(job.description)
                extracted = (requirement_key, requirements)
            matching_profile = profile.model_copy(update={"needs_sponsorship": prefs.sponsorship}) \
                if prefs and prefs.sponsorship else profile
            matcher = provider.match_evidence if openai_mode else None
            result = analyze(job, matching_profile, requirements, matcher)
            if prefs:
                reasons, verify = market_reasons(job, prefs)
                result.reasons.extend(reasons)
                if verify and result.priority in {"S", "A"}:
                    result.priority = "B"

        def coverage(hard: bool):
            skills = [finding for finding in result.findings if finding.hard == hard and finding.status != "review"]
            return round(100 * sum(finding.status == "matched" for finding in skills) / len(skills)) if skills else None

        context = ScoreContext(
            profile_revision=profile.revision, algorithm_version=MATCHER_VERSION, model=model, prompt_version=prompt,
            required_skill_coverage=coverage(True), optional_skill_coverage=coverage(False),
        )
        if not store.save_analysis(cache_key, result, job, application_id, context, cached, extracted):
            raise HTTPException(409, "The profile changed during analysis. Analyze the job again.")
        return result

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
        document = render_resume(resume_profile, selected, emphasis).getvalue()
        logged = store.save_resume(selection.application_id, profile.revision, document) if selection.application_id \
            else store.log_unlinked_resume(profile.revision)
        if not logged:
            raise HTTPException(409, "The application or profile changed. Reopen the workspace and try again.")
        return download_docx(document)

    def download_docx(document: bytes):
        return Response(document, media_type=DOCX_MEDIA,
                        headers={"Content-Disposition": 'attachment; filename="jobfit-resume.docx"'})

    @app.get("/api/jobs")
    def get_jobs() -> list[SavedJob]:
        return store.jobs()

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
    def csv_download(market_id: str | None = None):
        return Response(
            "\ufeff" + export_csv([item for item in store.jobs() if not market_id or item.market_id == market_id]), media_type="text/csv",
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
