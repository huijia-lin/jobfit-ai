"""Local interview rounds and evidence-grounded practice packs."""
from datetime import UTC, datetime
from hashlib import sha256
from html import escape
from typing import Annotated, Literal, TYPE_CHECKING
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Response
from pydantic import Field, HttpUrl, StringConstraints, model_validator

from .matching import sponsorship
from .models import Evidence, Model, Profile, ScreeningResult, ScreeningSnapshot, Section, Short
from .screening import LOCAL_PROMPT_VERSION, screen

if TYPE_CHECKING:
    from .analysis_service import JobAnalyzer
    from .models import SavedJob
    from .store import Store

SCHEMA = """
    CREATE TABLE IF NOT EXISTS interview_rounds (
        id TEXT PRIMARY KEY,
        application_id TEXT NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
        payload TEXT NOT NULL,
        preparation TEXT
    );
    CREATE INDEX IF NOT EXISTS interview_rounds_by_application ON interview_rounds (application_id);
"""
TEMPLATE_VERSION = "local-practice-v1"
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=8_000)]
InterviewFormat = Literal["unknown", "phone", "video", "onsite", "take_home"]
QuestionType = Literal["technical", "behavioral", "case", "format"]


class RoundInput(Model):
    stage: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    status: Literal["scheduled", "completed", "cancelled"] = "scheduled"
    starts_at_local: datetime | None = None
    time_zone: Short | None = None
    format: InterviewFormat = "unknown"
    duration_minutes: int | None = Field(default=None, ge=1, le=1440)
    recruiter: Short = ""
    interviewer: Short = ""
    meeting_url: HttpUrl | None = None
    instructions: Notes = ""
    notes: Notes = ""

    @model_validator(mode="after")
    def validate_schedule(self):
        if self.starts_at_local is not None:
            self.start_utc()
        if self.meeting_url and (self.meeting_url.username or self.meeting_url.password):
            raise ValueError("Remove embedded credentials from the meeting link.")
        return self

    def start_utc(self) -> datetime | None:
        local = self.starts_at_local
        if local is None:
            return None
        if local.tzinfo is not None or not self.time_zone:
            raise ValueError("Use a local interview time and an IANA time zone, for example America/New_York.")
        try:
            zone = ZoneInfo(self.time_zone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Use a valid IANA time zone, for example America/New_York.") from exc
        possibilities = {
            local.replace(tzinfo=zone, fold=fold).astimezone(UTC)
            for fold in (0, 1)
        }
        valid = [instant for instant in possibilities if instant.astimezone(zone).replace(tzinfo=None) == local]
        if len(valid) != 1:
            raise ValueError("This time is skipped or repeated in the selected zone. Enter the equivalent UTC time.")
        return valid[0]


class InterviewRound(RoundInput):
    id: UUID
    source: Literal["manual"] = "manual"
    created_at: datetime
    updated_at: datetime


class PracticeQuestion(Model):
    id: str
    category: QuestionType
    prompt: str
    source_quote: str | None = None
    evidence_ids: list[UUID] = Field(default_factory=list)


class StudyBlock(Model):
    minutes: int
    task: str


class Preparation(Model):
    generated_at: datetime
    origin: Literal["generated_practice"] = "generated_practice"
    profile_revision: UUID | None
    resume_id: UUID | None
    context_hash: str
    questions: list[PracticeQuestion]
    study_plan: list[StudyBlock]
    completed: list[str] = Field(default_factory=list)


class RoundView(Model):
    round: InterviewRound
    starts_at: datetime | None
    preparation: Preparation | None
    preparation_needs_update: bool
    evidence: list[Evidence] = Field(default_factory=list)


class PrepRequest(Model):
    minutes: int = Field(ge=15, le=480)


class PracticeProgress(Model):
    completed: bool


def resume_reference(record: "SavedJob") -> UUID | None:
    packet = record.application_packet
    return packet.resume_id if packet and packet.state == "confirmed" else record.resume_id


def context_hash(record: "SavedJob", round_: InterviewRound, profile: Profile | None) -> str:
    return sha256(str((
        TEMPLATE_VERSION, record.title, record.company, record.requisition_id, record.description, round_.format,
        profile.revision if profile else None, resume_reference(record),
    )).encode()).hexdigest()


def practice_questions(record: "SavedJob", format_: InterviewFormat, profile: Profile | None,
                       result: ScreeningResult | None) -> list[PracticeQuestion]:
    questions = []

    def add(category: QuestionType, prompt: str, quote: str | None = None, ids: list[UUID] | None = None):
        identifier = sha256(str((category, prompt, quote, ids)).encode()).hexdigest()[:20]
        questions.append(PracticeQuestion(
            id=identifier, category=category, prompt=prompt, source_quote=quote, evidence_ids=ids or [],
        ))

    profile_facts = {fact.id: fact for fact in profile.facts if fact.section != Section.CONTACT} if profile else {}
    story_sections = {Section.EXPERIENCE, Section.PROJECT}
    sourced = [item for item in result.requirements if item.quote and item.quote in record.description
               and item.dimension in {"skills", "experience", "domain", "preferred"}] if result else []
    seen = set()
    for item in sorted(sourced, key=lambda item: (item.importance != "mandatory", item.status == "matched")):
        if item.quote in seen:
            continue
        seen.add(item.quote)
        ids = [identifier for identifier in item.evidence_ids if identifier in profile_facts][:2]
        topic = item.label
        if item.status in {"missing", "unknown", "partial"}:
            prompt = (f"How would you approach a task involving {topic}? Explain your first steps, "
                      "how you would check your work, and what you would need to learn.")
        else:
            prompt = f"Explain how you would use {topic} to solve a realistic problem. What trade-offs would you consider?"
        add("technical", prompt, item.quote, ids)
        if len(questions) == 3:
            break

    if not questions:
        add("technical", "Choose a skill explicitly named in the posting. Explain your approach, a trade-off, and how you would test the result.")

    supported_story = next(((item.quote, identifier) for item in sourced for identifier in item.evidence_ids
                            if identifier in profile_facts and profile_facts[identifier].section in story_sections), None)
    fallback_story = next((fact.id for fact in profile_facts.values() if fact.section in story_sections), None)
    quote, evidence = supported_story or (None, fallback_story)
    add("behavioral",
        "Prepare a STAR answer about a relevant challenge. Explain the situation, your task, what you personally "
        "did, and the result you can verify. Use a real example and leave unsupported metrics out.",
        quote, [evidence] if evidence else None)
    add("case",
        "Suppose this team receives a vague request with a tight deadline. Clarify the goal, prioritize your "
        "first steps, and explain how you would measure success.")
    format_prompts = {
        "phone": "Practice a 60-second introduction, then summarize why this role fits your experience.",
        "video": "Practice explaining a decision aloud while sharing a brief example or diagram.",
        "onsite": "Rehearse a whiteboard explanation and ask the interviewer to clarify assumptions as you go.",
        "take_home": "Outline a time-boxed submission with assumptions, a reproducible approach, and a short results summary.",
    }
    if format_ in format_prompts:
        add("format", format_prompts[format_])
    return questions


def make_view(record: "SavedJob", round_: InterviewRound, preparation: Preparation | None, profile: Profile | None) -> RoundView:
    stale = preparation is not None and preparation.context_hash != context_hash(record, round_, profile)
    linked = {identifier for question in preparation.questions for identifier in question.evidence_ids} if preparation and not stale else set()
    evidence = [fact for fact in profile.facts if fact.id in linked and fact.section != Section.CONTACT] if profile else []
    return RoundView(round=round_, starts_at=round_.start_utc(), preparation=preparation,
                     preparation_needs_update=stale, evidence=evidence)


def render_report(record: "SavedJob", view: RoundView, prep: Preparation) -> str:
    def text(value):
        return escape(str(value))

    round_ = view.round
    evidence = {item.id: item.text for item in view.evidence}
    items = []
    for question in prep.questions:
        quote = f"<blockquote>{text(question.source_quote)}</blockquote>" if question.source_quote else ""
        facts = "".join(f"<li>{text(evidence[key])}</li>" for key in question.evidence_ids if key in evidence)
        marker = "Complete" if question.id in prep.completed else "To practice"
        items.append(f"<li><strong>{text(question.category.title())} · {marker}</strong>"
                     f"<p>{text(question.prompt)}</p>{quote}"
                     + (f"<p>Confirmed profile evidence</p><ul>{facts}</ul>" if facts else "") + "</li>")
    tasks = "".join(f"<li>{block.minutes} min · {text(block.task)}</li>" for block in prep.study_plan)
    local_time = round_.starts_at_local.isoformat(sep=" ", timespec="minutes") if round_.starts_at_local else None
    date = text(f"{local_time} ({round_.time_zone})") if local_time else "Time unknown"
    duration = f" · {round_.duration_minutes} min" if round_.duration_minutes else ""
    resume = f'<p>Saved resume reference: {text(prep.resume_id)}</p>' if prep.resume_id else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Interview preparation · {text(record.title)}</title>
<style>
body {{ max-width: 52rem; margin: auto; padding: 2rem 1.25rem; font: 1rem/1.55 system-ui; color: #202338; background: #f8f8fc; }}
h1, h2 {{ line-height: 1.2; }} h2 {{ margin-top: 2rem; }} blockquote {{ border-left: 3px solid #8373c9; padding-left: 1rem; }}
p, li, blockquote {{ white-space: pre-wrap; overflow-wrap: anywhere; }} li {{ margin-bottom: .65rem; }}
</style></head><body><main>
<h1>Interview preparation</h1><p>{text(record.title)} · {text(record.company or "Company unknown")}</p>
<p>{text(round_.stage)} · {date} · {text(round_.format.replace("_", " ").title())}{duration}</p>{resume}
<h2>Study plan</h2><ol>{tasks}</ol>
<h2>Practice questions</h2><p>Generated practice prompts based on the saved posting and confirmed profile. The employer's actual questions are unverified.</p>
<ol>{''.join(items)}</ol><h2>Preparation instructions</h2><p>{text(round_.instructions or "None recorded.")}</p>
<h2>Personal notes</h2><p>{text(round_.notes or "None recorded.")}</p>
<details><summary>Saved job description</summary><p>{text(record.description)}</p></details>
</main></body></html>"""


def screening_for_preparation(store: "Store", analyzer: "JobAnalyzer", connection,
                              record: "SavedJob", profile: Profile | None) -> ScreeningResult | None:
    if profile is None:
        return None
    row = store.screening_rows(connection, record.id).fetchone()
    saved = ScreeningSnapshot.model_validate_json(row[0]) if row else None
    if saved and store.saved_screening_is_current(connection, record, saved, profile.revision):
        return saved.result
    posting = store.market_job(connection, store.posting(record))
    market = next((item for item in store.market_records(connection) if item.id == posting.market_id), None)
    return screen(
        posting, profile, analyzer.local_findings(posting, profile), sponsorship(posting.description),
        store.read_screening_policy(connection), market.preferences if market else None,
        model="local", prompt=LOCAL_PROMPT_VERSION,
    )


def interview_router(store: "Store", analyzer: "JobAnalyzer") -> APIRouter:
    router = APIRouter(prefix="/api/jobs/{application_id}/interviews", tags=["Interview preparation"])

    def require_record(connection, application_id):
        record = store.get_application(connection, application_id)
        if record is None:
            raise HTTPException(404, "Application not found.")
        return record

    def unpack(row):
        return InterviewRound.model_validate_json(row[0]), Preparation.model_validate_json(row[1]) if row[1] else None

    def get_round(connection, application_id, round_id):
        row = connection.execute("SELECT payload, preparation FROM interview_rounds WHERE application_id = ? AND id = ?",
                                 (str(application_id), str(round_id))).fetchone()
        if row is None:
            raise HTTPException(404, "Interview round not found.")
        return unpack(row)

    @router.get("")
    def list_rounds(application_id: UUID) -> list[RoundView]:
        with store.connect() as connection:
            connection.execute("BEGIN")
            record = require_record(connection, application_id)
            profile = store.read_profile(connection)
            rows = connection.execute("SELECT payload, preparation FROM interview_rounds WHERE application_id = ?",
                                      (str(application_id),))
            rounds = [make_view(record, *unpack(row), profile) for row in rows]
            return sorted(rounds, key=lambda item: (item.starts_at is None, item.starts_at or item.round.created_at))

    @router.post("", status_code=201)
    def create_round(application_id: UUID, body: RoundInput) -> RoundView:
        with store.connect(write=True) as connection:
            record = require_record(connection, application_id)
            now = datetime.now(UTC)
            round_ = InterviewRound(**body.model_dump(), id=uuid4(), created_at=now, updated_at=now)
            connection.execute("INSERT INTO interview_rounds (id, application_id, payload) VALUES (?, ?, ?)",
                               (str(round_.id), str(application_id), round_.model_dump_json()))
            return make_view(record, round_, None, None)

    @router.put("/{round_id}")
    def edit_round(application_id: UUID, round_id: UUID, body: RoundInput) -> RoundView:
        with store.connect(write=True) as connection:
            record = require_record(connection, application_id)
            existing, prep = get_round(connection, application_id, round_id)
            round_ = InterviewRound(**body.model_dump(), id=existing.id, created_at=existing.created_at,
                                    updated_at=datetime.now(UTC), source=existing.source)
            connection.execute("UPDATE interview_rounds SET payload = ? WHERE id = ?", (round_.model_dump_json(), str(round_id)))
            return make_view(record, round_, prep, store.read_profile(connection))

    @router.delete("/{round_id}", status_code=204)
    def delete_round(application_id: UUID, round_id: UUID):
        with store.connect(write=True) as connection:
            deleted = connection.execute("DELETE FROM interview_rounds WHERE application_id = ? AND id = ?",
                                         (str(application_id), str(round_id)))
            if not deleted.rowcount:
                raise HTTPException(404, "Interview round not found.")

    @router.post("/{round_id}/preparation")
    def generate(application_id: UUID, round_id: UUID, request: PrepRequest) -> RoundView:
        with store.connect(write=True) as connection:
            record = require_record(connection, application_id)
            round_, previous = get_round(connection, application_id, round_id)
            profile = store.read_profile(connection)
            result = screening_for_preparation(store, analyzer, connection, record, profile)
            questions = practice_questions(record, round_.format, profile, result)
            minutes = request.minutes
            planning, practice = minutes // 4, minutes // 2
            prep = Preparation(
                generated_at=datetime.now(UTC), profile_revision=profile.revision if profile else None,
                resume_id=resume_reference(record), context_hash=context_hash(record, round_, profile),
                questions=questions, completed=[q.id for q in questions if previous and q.id in previous.completed],
                study_plan=[
                    StudyBlock(minutes=planning, task="Read the posting and interview instructions. Pick the most important gaps to practice."),
                    StudyBlock(minutes=practice, task="Answer the technical and case prompts aloud. Practice the round format when known."),
                    StudyBlock(minutes=minutes - planning - practice,
                               task="Rehearse a STAR story from confirmed experience and prepare questions for the interviewer."),
                ],
            )
            connection.execute("UPDATE interview_rounds SET preparation = ? WHERE id = ?", (prep.model_dump_json(), str(round_id)))
            return make_view(record, round_, prep, profile)

    def current_prep(connection, application_id, round_id):
        record = require_record(connection, application_id)
        round_, prep = get_round(connection, application_id, round_id)
        profile = store.read_profile(connection)
        view = make_view(record, round_, prep, profile)
        if prep is None or view.preparation_needs_update:
            raise HTTPException(409, "Generate an up-to-date practice pack first.")
        return record, view, prep

    @router.put("/{round_id}/preparation/{question_id}")
    def update_progress(application_id: UUID, round_id: UUID, question_id: str, body: PracticeProgress) -> RoundView:
        with store.connect(write=True) as connection:
            _, view, prep = current_prep(connection, application_id, round_id)
            question_ids = [question.id for question in prep.questions]
            if question_id not in question_ids:
                raise HTTPException(404, "Practice question not found.")
            completed = set(prep.completed)
            if body.completed:
                completed.add(question_id)
            else:
                completed.discard(question_id)
            prep.completed = [key for key in question_ids if key in completed]
            connection.execute("UPDATE interview_rounds SET preparation = ? WHERE id = ?", (prep.model_dump_json(), str(round_id)))
            return view

    @router.get("/{round_id}/report.html")
    def export_report(application_id: UUID, round_id: UUID):
        with store.connect() as connection:
            connection.execute("BEGIN")
            record, view, prep = current_prep(connection, application_id, round_id)
            return Response(render_report(record, view, prep), media_type="text/html", headers={
                "Content-Disposition": 'attachment; filename="jobfit-interview-prep.html"',
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            })

    return router
