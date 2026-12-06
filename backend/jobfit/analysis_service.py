from hashlib import sha256

from .config import Settings
from .llm import EVIDENCE_PROMPT_VERSION, LLM, REQUIREMENTS_PROMPT_VERSION
from .matching import MATCHER_VERSION, analyze
from .markets import market_reasons
from .models import AnalysisRun, Finding, Job, Profile, ScoreContext
from .store import Store


def coverage(findings: list[Finding], hard: bool) -> int | None:
    skills = [finding for finding in findings if finding.hard == hard and finding.status != "review"]
    return round(100 * sum(finding.status == "matched" for finding in skills) / len(skills)) if skills else None


class JobAnalyzer:
    def __init__(self, store: Store, provider: LLM, settings: Settings):
        self.store = store
        self.provider = provider
        self.mode = settings.jobfit_mode
        self.model = settings.jobfit_openai_model if self.mode == "openai" else "mock"

    def prepare(self, job: Job, profile: Profile) -> AnalysisRun:
        job, market = self.store.job_context(job)
        prefs = market.preferences if market else None
        openai_mode = self.mode == "openai"
        extract_prompt = REQUIREMENTS_PROMPT_VERSION if openai_mode else "mock-rules-v2"
        prompt = f"{extract_prompt}+{EVIDENCE_PROMPT_VERSION}" if openai_mode else extract_prompt
        cache_key = sha256((
            f"{MATCHER_VERSION}:{self.model}:{prompt}:{profile.revision}:{job.model_dump_json()}:"
            + (prefs.model_dump_json() if prefs else "")
        ).encode()).hexdigest()
        result = self.store.get_cache(cache_key)
        cached = result is not None
        extracted = None
        if result is None:
            requirement_key = sha256(f"{self.model}:{extract_prompt}:{job.description}".encode()).hexdigest()
            requirements = self.store.get_requirements(requirement_key)
            if requirements is None:
                requirements = self.provider.requirements(job.description)
                extracted = (requirement_key, requirements)
            matching_profile = profile.model_copy(update={"needs_sponsorship": prefs.sponsorship}) \
                if prefs and prefs.sponsorship else profile
            matcher = self.provider.match_evidence if openai_mode else None
            result = analyze(job, matching_profile, requirements, matcher)
            if prefs:
                reasons, verify = market_reasons(job, prefs)
                result.reasons.extend(reasons)
                if verify and result.priority in {"S", "A"}:
                    result.priority = "B"
        scoring = ScoreContext(
            profile_revision=profile.revision, algorithm_version=MATCHER_VERSION, model=self.model, prompt_version=prompt,
            required_skill_coverage=coverage(result.findings, True),
            optional_skill_coverage=coverage(result.findings, False),
        )
        return AnalysisRun(job, result, scoring, cache_key, cached, extracted)
