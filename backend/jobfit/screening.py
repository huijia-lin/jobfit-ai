"""Evidence projection, eligibility gates and deterministic Quick Fit scoring."""

import re
from collections.abc import Iterable
from hashlib import sha256
from typing import get_args

from .markets import LANGUAGES, MarketPreferences
from .matching import (
    EVIDENCE_SECTIONS, NEGATIVE_EVIDENCE, OPTIONAL, REQUIRED, SKILLS, TOOL_ALIASES, VISA_MENTION, contains,
    clauses, requirement_lines,
)
from .models import (
    Dimension, DimensionScore, Eligibility, EligibilityCheck, Evidence, Finding, Job, Profile, Recommendation,
    ScreenRequirement, ScreeningPolicy, ScreeningResult, Section, Sponsorship,
)

RUBRIC_VERSION = "quick-fit-v3"
LOCAL_PROMPT_VERSION = "local-requirements-v1"
DIMENSIONS = get_args(Dimension)
YEARS = re.compile(r"\b(\d{1,2})(?:\+|\s*[-–]\s*\d{1,2})?\s+years?\b|(?<!\d)(\d{1,2})[年]", re.I)
SENIORITY = re.compile(
    r"\b(?:senior(?:ity)?|mid[- ]level|entry[- ]level|junior|staff|principal|lead)[- ]"
    r"(?:level|role|position|engineer|analyst|developer|designer|manager|scientist)\b", re.I,
)
EXPERIENCE = re.compile(r"\b(?:professional background|track record|hands.on|proven ability|experience|degree|bachelor|master|phd)\b|经验|經驗|学历|學歷", re.I)
PROFESSIONAL = re.compile(r"\b(?:professional (?:experience|background)|track record|proven (?:ability|experience)|hands.on experience)\b", re.I)
DOMAIN = re.compile(
    r"\b(?:(?:experience|background|expertise|knowledge)\s+(?:working\s+)?(?:with|in|within|of)\s+"
    r"([\w][\w /&-]{2,70}?)(?=\s+(?:is |will be |would be )?(?:preferred|required|mandatory|a plus)\b|[.,;()]|$)"
    r"|([\w-]+(?:\s+[\w-]+){0,3})\s+(?:industry|sector|domain)\b)", re.I,
)
DOMAIN_NAMES = re.compile(r"\b(?:healthcare|health care|fintech|banking|insurance|retail|e-commerce|manufacturing|biotech|government|education|logistics|telecommunications|energy|automotive|pharma(?:ceutical)?|financial services)\b", re.I)
AUTH = re.compile(r"\b(?:work authori[sz]ation|authori[sz]ed to work|eligible to work|right to work|work rights|work permit|work eligibility)\b|工作许可|工作許可|工作資格", re.I)
CITIZEN = re.compile(r"\b(?:citizen(?:s|ship)?|nationality)\b|公民|國籍|国籍", re.I)
RESIDENCE = re.compile(r"\b(?:permanent residen(?:ts?|ce|cy)|green card(?: holders?)?)\b|永久居[民留]", re.I)
OVERSEAS = re.compile(
    r"\b(?:no (?:overseas|international) applicants|(?:overseas|international|foreign.based) applicants? "
    r"(?:are )?not (?:accepted|eligible|considered)|(?:domestic|local) (?:applicants?|candidates?) only|"
    r"(?:already|currently|must) (?:live|reside|be based) in|only (?:local|domestic) (?:applicants?|candidates?)|"
    r"(?:do not|cannot|will not) (?:accept|consider) (?:overseas|international) applicants?)\b|不接受海外", re.I,
)
ONSITE = re.compile(r"\b(?:on[- ]?site|in[- ]office|hybrid|commut(?:e|ing)|relocat(?:e|ion))\b|到岗|到崗|驻场|駐場", re.I)
LICENSE = re.compile(r"\b(?:licen[cs](?:e|ed|ing|ure))\b|执照|執照", re.I)
CLEARANCE = re.compile(r"\b(?:security clearance|(?:top secret|secret|confidential|TS/SCI) clearance)\b|安全审查许可|安全審查許可", re.I)
CLEARANCE_LEVEL = re.compile(r"\b(top secret|secret|confidential)\b", re.I)
CLEARANCE_CONDITIONS = re.compile(r"\b(?:SCI|polygraph|SAP|obtain|obtainable|eligible|eligibility|interim|before start)\b", re.I)
LOCATION_HINT = re.compile(r"^(?:job )?location\s*[:：]|^(?:work arrangement|work model)\s*[:：]", re.I)
LANGUAGE = re.compile(r"\b(?:fluen(?:t in|cy in)|native speaker|bilingual|language proficiency)\b|流利|雙語|双语", re.I)
ALTERNATIVE = re.compile(r"\b(?:or|either|one of)\b|或者|或", re.I)
LIMITED_EXPERIENCE = re.compile(r"\b(?:only|exactly)\s+\d+|\bless than\b", re.I)
EXPLICIT_ABSENCE = r"\b(?:no|lack|do not have|never used|have not used)(?: any| prior| professional| verified)?\s+"
SKILL_PREFIX = re.compile(r"^\s*(?:[-*•]\s*)?(?:(?:must|required to)\s+)?(?:have\s+)?(?:proficiency in|knowledge of|experience (?:with|using))\s+", re.I)


def listed_languages(text: str) -> list[tuple[str, tuple[str, ...]]]:
    return [(name, aliases) for name, aliases in LANGUAGES.items() if any(contains(text, alias) for alias in aliases)]


def eligibility_kinds(quote: str) -> list[str]:
    checks = []
    nationality = [kind for kind, pattern in (("citizenship", CITIZEN), ("permanent_residency", RESIDENCE)) if pattern.search(quote)]
    # An explicit alternative can be met with either status.
    checks.extend(["status_alternative"] if len(nationality) == 2 and ALTERNATIVE.search(quote) else nationality)
    for kind, pattern in (("authorization", AUTH), ("local_presence", OVERSEAS), ("license", LICENSE),
                          ("security_clearance", CLEARANCE), ("onsite", ONSITE)):
        if pattern.search(quote) and not (kind == "onsite" and OVERSEAS.search(quote)):
            checks.append(kind)
    if LOCATION_HINT.search(quote) and re.search(r"\bonly\b", quote, re.I) and not checks:
        checks.append("local_presence")
    named = listed_languages(quote)
    if (LANGUAGE.search(quote) and not re.search(r"\bprogramming language\b", quote, re.I)) or (
        named and (REQUIRED.search(quote) or any(contains(quote, phrase) for phrase in ("proficiency", "fluency"))
                   or any(quote.strip(" -*•.").casefold() == alias.casefold() for _, aliases in named for alias in aliases))
    ):
        checks.append("language")
    return checks


def fit_dimension(label: str, quote: str, importance: str) -> Dimension:
    if importance == "preferred":
        return "preferred"
    kinds = eligibility_kinds(quote)
    if kinds:
        return "location" if any(kind in kinds for kind in ("authorization", "local_presence", "onsite")) else "experience"
    if YEARS.search(quote) or SENIORITY.search(quote):
        return "seniority"
    if DOMAIN_NAMES.search(quote) or ("industry" in quote.casefold() and DOMAIN.search(quote)):
        return "domain"
    if PROFESSIONAL.search(quote):
        return "experience"
    if label != "Mandatory condition" and any(contains(label, skill) for skill in SKILLS):
        return "skills"
    if EXPERIENCE.search(quote):
        return "experience"
    return "skills"


def make_requirement(label: str, quote: str, importance: str, dimension: Dimension, *,
                     status="unknown", evidence: Iterable[Evidence] = (), explanation: str) -> ScreenRequirement:
    identity = sha256(f"{dimension}\0{importance}\0{label.casefold()}\0{quote}".encode()).hexdigest()[:24]
    return ScreenRequirement(
        id=identity, label=label, quote=quote, importance=importance, dimension=dimension,
        evidence_ids=list(dict.fromkeys(fact.id for fact in evidence))[:3], status=status,
        score={"matched": 5, "partial": 3, "missing": 1}.get(status), explanation=explanation,
        confidence={"matched": "high", "missing": "high", "partial": "medium", "unknown": "low"}[status],
    )


def requirements_from_findings(job: Job, findings: list[Finding]):
    classified = list(requirement_lines(job.description))
    accepted: dict[str, list[Finding]] = {}
    for finding in findings:
        if finding.job_quote and finding.job_quote in job.description:
            accepted.setdefault(finding.job_quote, []).append(finding)
    for quote, hard, preferred in classified:
        if quote not in job.description or re.search(r"\bnot required\b", quote, re.I):
            continue
        if VISA_MENTION.search(quote) and not eligibility_kinds(quote):
            continue
        extracted = accepted.get(quote, [])
        gates = eligibility_kinds(quote)
        # Essential headings take precedence over provider classifications.
        mandatory = not preferred and (hard or bool(OVERSEAS.search(quote)) or bool(re.search(r"\bonly\b", quote, re.I) and gates)
                     or bool(ONSITE.search(quote) and re.search(r"\b(?:fully|exclusively)\b|\bfive days (?:a|per) week\b", quote, re.I))
                     or bool(re.match(r"^[-*•\s]*(?:fluent in|fluency in)\b", quote, re.I) and "language" in gates))
        default_importance = "preferred" if preferred else "mandatory" if mandatory else "unclear"
        primary = [finding for finding in extracted if finding.label != "Mandatory condition"]
        if gates or YEARS.search(quote) or SENIORITY.search(quote) or DOMAIN_NAMES.search(quote) or re.search(r"\b(?:degree|bachelor|master|phd)\b", quote, re.I):
            yield quote, quote.strip("-*• "), default_importance, None
        elif primary and not ALTERNATIVE.search(quote):
            for finding in primary:
                level = finding.importance if default_importance == "unclear" else default_importance
                yield quote, finding.label, level, finding
        elif mandatory or preferred or primary:
            term = SKILL_PREFIX.sub("", OPTIONAL.split(quote)[0]).strip(" -*•.,")
            term = re.sub(r"\s+(?:is |are )?(?:required|mandatory|essential)$", "", term, flags=re.I)
            yield quote, term or quote, default_importance, None


def evaluate_requirement(label: str, quote: str, importance: str, dimension: Dimension, finding: Finding | None,
                         candidates: dict, allow_semantic: bool) -> ScreenRequirement:
    facts = list(candidates.values())
    valid_links = [candidates[fact.id] for fact in (finding.evidence if finding else [])
                   if fact.id in candidates and candidates[fact.id] == fact and not NEGATIVE_EVIDENCE.search(fact.text)]
    concepts = [skill for skill in SKILLS if contains(label, skill) or (dimension == "seniority" and contains(quote, skill))]
    terms = {label} if 2 <= len(label) <= 80 and label != "Mandatory condition" else set()
    if dimension == "domain":
        terms.update(match[0] for match in DOMAIN_NAMES.finditer(quote))
    if dimension in {"experience", "preferred"}:
        domain = DOMAIN.search(quote)
        if domain:
            terms.update(part for part in domain.groups() if part)
    if dimension == "seniority" and (level := SENIORITY.search(quote)):
        terms.add(level[0])
    degree = re.search(r"\b(?:bachelor|master|phd)\b", quote, re.I)
    degree_subject = re.search(r"\b(?:degree|phd)\s+in\s+([\w ]+?)(?=[,.]|\s+or\b|$)", quote, re.I)

    def related(fact: Evidence) -> bool:
        if degree and dimension in {"experience", "preferred"}:
            return (fact.section == Section.EDUCATION and contains(fact.text, degree[0])
                    and (not degree_subject or contains(fact.text, degree_subject[1].strip())))
        if dimension in {"seniority", "domain", "experience"} and fact.section == Section.SKILL:
            return False
        if concepts:
            hits = [any(contains(fact.text, alias) for alias in (concept, *TOOL_ALIASES.get(concept, ()))) for concept in concepts]
            return any(hits) if ALTERNATIVE.search(quote) else all(hits)
        return any(contains(fact.text, term) for term in terms)

    matches = [fact for fact in facts if related(fact) and not NEGATIVE_EVIDENCE.search(fact.text)]
    if years := YEARS.search(quote):
        minimum = int(years[1] or years[2])
        generic_duration = re.search(r"\byears? of (?:relevant |professional |work )?experience[. ]*$", quote, re.I)
        relevant = [fact for fact in facts if EXPERIENCE.search(fact.text)] if generic_duration else matches
        explicit_years = [(fact, YEARS.search(fact.text)) for fact in relevant
                          if fact.section in {Section.EXPERIENCE, Section.SUMMARY} and not NEGATIVE_EVIDENCE.search(fact.text)]
        direct = [fact for fact, amount in explicit_years if amount and int(amount[1] or amount[2]) >= minimum]
        if direct:
            return make_requirement(label, quote, importance, dimension, status="matched", evidence=direct,
                                    explanation="Confirmed experience explicitly meets the stated minimum duration.")
        below = [fact for fact, amount in explicit_years if amount and LIMITED_EXPERIENCE.search(fact.text)]
        if below:
            return make_requirement(label, quote, importance, dimension, status="missing", evidence=below,
                                    explanation="The candidate explicitly reports a shorter total duration than required.")
        if matches or any(amount for _, amount in explicit_years):
            return make_requirement(label, quote, importance, dimension, evidence=matches or [fact for fact, amount in explicit_years if amount],
                                    explanation="Related experience is confirmed. Its total duration against this minimum still needs verification.")

    if matches and not years:
        return make_requirement(label, quote, importance, dimension, status="matched", evidence=matches,
                                explanation="The confirmed profile directly names the requirement.")
    negatives = [fact for fact in facts if not ALTERNATIVE.search(quote) and len(concepts) == 1
                 and re.search(EXPLICIT_ABSENCE + re.escape(concepts[0]) + r"(?![\w+#])", fact.text, re.I)]
    if negatives:
        return make_requirement(label, quote, importance, dimension, status="missing", evidence=negatives,
                                explanation="A confirmed profile entry explicitly indicates a gap.")
    if valid_links and allow_semantic and not years:
        return make_requirement(label, quote, importance, dimension, status="partial", evidence=valid_links,
                                explanation="The cited experience is related. Direct equivalence with the quoted requirement needs review.")
    return make_requirement(label, quote, importance, dimension,
                            explanation="The confirmed profile does not establish whether this requirement is met.")


def known_state(values: list[str], *, any_of: bool = False) -> Eligibility:
    if (any if any_of else all)(value == "yes" for value in values):
        return "eligible"
    if (all if any_of else any)(value == "no" for value in values):
        return "ineligible"
    return "requires_verification"


def gate(kind: str, quote: str, prefs: MarketPreferences) -> tuple[Eligibility, str, str]:
    yes_no = {
        "citizenship": (prefs.citizenship, "Does this role require citizenship in the hiring market?"),
        "permanent_residency": (prefs.permanent_residency, "Does the employer require permanent residency for this role?"),
        "local_presence": (prefs.local_presence, "Can the employer accept applicants currently based outside this market?"),
        "onsite": (prefs.can_work_onsite, "What on-site attendance and start location are required?"),
    }
    if kind in yes_no:
        value, question = yes_no[kind]
        state = known_state([value])
    elif kind == "status_alternative":
        state = known_state([prefs.citizenship, prefs.permanent_residency], any_of=True)
        question = "Which citizenship or residency statuses does the employer accept?"
    elif kind == "authorization":
        pending = prefs.authorization in {"approved_pending", "future"}
        state = known_state([{"authorized": "yes", "not_authorized": "no"}.get(prefs.authorization, "unknown")])
        status = prefs.authorization_note or ("approved but not activated authorization" if prefs.authorization == "approved_pending"
                                              else "future authorization")
        question = f"Will the employer accept {status} before it becomes active?" if pending else "Which current work authorization does the employer require?"
        if pending:
            state = "requires_verification"
            return state, "This market preference records future or inactive authorization. Current eligibility needs confirmation.", question
        if state == "ineligible" and re.search(r"\b(?:by (?:the )?start|before (?:starting|employment)|upon hire)\b", quote, re.I):
            state = "requires_verification"
            question = "What is the deadline to obtain work authorization before starting?"
    elif kind == "security_clearance":
        question = "What clearance level and active status does the employer require by the start date?"
        level = CLEARANCE_LEVEL.search(quote)
        expected = level[0].casefold().replace(" ", "_") if level else None
        if CLEARANCE_CONDITIONS.search(quote) or ALTERNATIVE.search(quote):
            state = "requires_verification"
        elif prefs.security_clearance == "none":
            state = "ineligible"
        elif prefs.security_clearance == expected or (expected is None and prefs.security_clearance != "unknown"
                                                     and re.search(r"\bactive security clearance\b", quote, re.I)):
            state = "eligible"
        else:
            state = "requires_verification"
    elif kind == "language":
        languages = listed_languages(quote)
        if not languages:
            return "requires_verification", "The required language cannot be resolved from your market settings.", "Which language and proficiency level does the employer require?"
        values = []
        for name, aliases in languages:
            positive = prefs.fluent_languages if re.search(r"\b(?:fluen\w*|native|proficien\w*)\b|流利", quote, re.I) else prefs.fluent_languages + prefs.languages
            yes = any(contains(value, alias) for value in positive for alias in aliases)
            no = any(contains(value, alias) for value in prefs.unavailable_languages for alias in aliases)
            values.append("yes" if yes and not no else "no" if no and not yes else "unknown")
        state = known_state(values, any_of=bool(ALTERNATIVE.search(quote)))
        names = " or ".join(name for name, _ in languages) if ALTERNATIVE.search(quote) else " and ".join(name for name, _ in languages)
        question = f"Is {names} mandatory, and what level does the employer require?"
    else:
        yes = [name for name in prefs.licenses if name and contains(quote, name)]
        no = [name for name in prefs.missing_licenses if name and contains(quote, name)]
        complex_requirement = bool(re.search(r"\b(?:and|or|equivalent)\b", quote, re.I))
        state = known_state(["yes" if yes and not no and not complex_requirement
                             else "no" if no and not yes and not complex_requirement else "unknown"])
        question = "Which exact professional license and issuing jurisdiction does the employer accept?"
    explanation = {
        "eligible": "Your confirmed market settings support this requirement.",
        "ineligible": "Your confirmed market settings explicitly conflict with this requirement.",
        "requires_verification": "Your market settings do not resolve the quoted eligibility requirement.",
    }[state]
    return state, explanation, question


def score_dimension(dimension: Dimension, items: list[ScreenRequirement], *, applicable: bool = False) -> DimensionScore:
    values = [item.score for item in items if item.score is not None]
    unknown = len(items) - len(values)
    count = len(items)
    if not count:
        return DimensionScore(dimension=dimension, applicable=applicable, score=None, evidence_coverage=0)
    lower = (sum(values) + unknown) / count
    upper = (sum(values) + 5 * unknown) / count
    return DimensionScore(dimension=dimension, applicable=True, score=round(lower, 2) if not unknown else None,
                          possible_score=(lower, upper), evidence_coverage=round(100 * len(values) / count))


def recommend(value: float, policy: ScreeningPolicy) -> Recommendation:
    if value < policy.minimum:
        return "skip"
    if value >= policy.strong_apply:
        return "strong_apply"
    if value >= policy.apply:
        return "apply"
    return "consider" if value >= policy.consider else "skip"


def overall(dimensions: list[DimensionScore], policy: ScreeningPolicy):
    included = [(item, policy.weights.get(item.dimension, 0)) for item in dimensions
                if item.possible_score and policy.weights.get(item.dimension, 0)]
    weight = sum(weight for _, weight in included)
    if not weight:
        return None, None, 0
    lower, upper = (
        sum(item.possible_score[index] * weight_for_dimension for item, weight_for_dimension in included) / weight
        for index in (0, 1)
    )
    coverage = round(sum(item.evidence_coverage * weight_for_dimension for item, weight_for_dimension in included) / weight)
    complete = all(item.score is not None for item, _ in included)
    return round(lower, 2) if complete else None, (lower, upper), coverage


def screen(job: Job, profile: Profile, findings: list[Finding], visa: Sponsorship, policy: ScreeningPolicy,
           prefs: MarketPreferences | None, *, model: str, prompt: str) -> ScreeningResult:
    candidates = {fact.id: fact for fact in profile.facts if fact.section in EVIDENCE_SECTIONS | {Section.SUMMARY}}
    settings = prefs or MarketPreferences()
    needs = settings.sponsorship or profile.needs_sponsorship
    items: dict[str, ScreenRequirement] = {}
    checks = []
    questions = []
    optional_questions = []
    sources = list(requirements_from_findings(job, findings))
    for quote in clauses(job.description):
        if LOCATION_HINT.search(quote) and quote in job.description:
            if REQUIRED.search(quote) or re.search(r"\bonly\b", quote, re.I):
                sources.append((quote, "Work location", "mandatory", None))
                continue
            matches_location = any(location and contains(quote, location) for location in settings.preferred_locations)
            item = make_requirement("Work location", quote, "unclear", "location",
                                    status="matched" if matches_location else "unknown",
                                    explanation="The quoted location matches a stated market preference." if matches_location
                                    else "The posting lists a location, and compatibility with your preferences is unconfirmed.")
            items[item.id] = item
            if not matches_location:
                listed = re.split(r"[:：]\s*", quote, maxsplit=1)[-1]
                optional_questions.append((4, "location", f"Can you meet the posting’s location or work arrangement ({listed[:75]})?"))
    for quote, label, importance, finding in sources:
        if importance == "mandatory" and (kinds := eligibility_kinds(quote)):
            for kind in kinds:
                state, explanation, question = gate(kind, quote, settings)
                dimension = "location" if kind in {"authorization", "local_presence", "onsite", "citizenship",
                                                   "permanent_residency", "status_alternative"} else "experience"
                item = make_requirement(kind.replace("_", " ").capitalize(), quote, importance, dimension,
                                        status={"eligible": "matched", "ineligible": "missing", "requires_verification": "unknown"}[state],
                                        explanation=explanation)
                items[item.id] = item
                checks.append(EligibilityCheck(kind=kind, state=state, requirement_id=item.id, explanation=explanation, question=question))
                if state == "requires_verification":
                    questions.append((0, kind, question))
            continue
        dimension = fit_dimension(label, quote, importance)
        item = evaluate_requirement(label, quote, importance, dimension, finding, candidates, model not in {"local", "mock"})
        items[item.id] = item
        if item.status == "unknown" and importance != "preferred":
            question = {
                "domain": "Will the hiring team accept relevant experience from another industry?",
                "seniority": "How does the hiring team count related experience toward the stated seniority requirement?",
                "skills": f"What production-level experience is expected for {label[:100].rstrip('.?')}?",
                "location": "Which locations or work arrangements does the employer accept for this role?",
            }.get(dimension, f"Which confirmed experience does the employer accept for “{quote[:120].rstrip('.?')}”?")
            questions.append((2 if importance == "mandatory" else 3, f"{dimension}:{label.casefold()}", question))
        elif item.status == "unknown":
            optional_questions.append((5, dimension + label.casefold(),
                                      f"How important is hands-on experience with {label[:80].rstrip('.?')} in the interview?"))

    state = "eligible" if needs == "no" or (needs == "yes" and visa.status == "supported") else (
        "ineligible" if needs == "yes" and visa.status == "not_supported" else "requires_verification"
    )
    visa_explanation = {
        "eligible": "The confirmed preference requires no sponsorship, or the posting explicitly offers it.",
        "ineligible": "Your confirmed preference requires sponsorship and the posting explicitly excludes it.",
        "requires_verification": "Your sponsorship need or the employer’s policy still needs confirmation.",
    }[state]
    for quote in visa.quotes:
        if quote in job.description:
            item = make_requirement("Visa sponsorship", quote, "mandatory" if visa.status == "not_supported" else "unclear",
                                    "sponsorship", status={"eligible": "matched", "ineligible": "missing",
                                                           "requires_verification": "unknown"}[state], explanation=visa_explanation)
            items[item.id] = item
    visa_id = next((item.id for item in items.values() if item.dimension == "sponsorship"), None)
    visa_type = " for H-1B candidates" if any(re.search(r"\bh-?1b\b", quote, re.I) for quote in visa.quotes) else ""
    visa_question = f"Does this requisition offer work visa sponsorship{visa_type}?"
    checks.append(EligibilityCheck(kind="sponsorship", state=state, requirement_id=visa_id, explanation=visa_explanation,
                                   question=visa_question))
    if state == "requires_verification":
        questions.append((0, "sponsorship", visa_question))
    eligibility = ("ineligible" if any(check.state == "ineligible" for check in checks) else "requires_verification"
                   if any(check.state == "requires_verification" for check in checks) else "eligible")
    gate_ids = {check.requirement_id for check in checks if check.kind != "sponsorship"}
    dimensions = [score_dimension(dimension, [item for item in items.values() if item.dimension == dimension and item.id not in gate_ids],
                                  applicable=(dimension == "sponsorship" and needs != "no")) for dimension in DIMENSIONS]
    score, bounds, coverage = overall(dimensions, policy)
    decision = "verify_first"
    if eligibility == "ineligible":
        decision = "skip"
    elif eligibility == "eligible" and bounds:
        floor, ceiling = (recommend(round(bound, 2), policy) for bound in bounds)
        if floor == ceiling:
            decision = floor
        elif floor == "apply" and ceiling == "strong_apply":
            decision = "apply"
    ranked = {}
    if decision == "verify_first":
        questions.extend(optional_questions)
    for _, key, question in sorted(questions, key=lambda item: item[0]):
        if key not in ranked and question not in ranked.values():
            ranked[key] = question
    return ScreeningResult(
        profile_revision=profile.revision, rubric_version=RUBRIC_VERSION, model=model, prompt_version=prompt,
        policy=policy, score=score, possible_score=tuple(round(value, 2) for value in bounds) if bounds else None,
        evidence_coverage=coverage, eligibility=eligibility, recommendation=decision, dimensions=dimensions,
        requirements=list(items.values()), checks=checks, questions=list(ranked.values())[:2], sponsorship=visa.status,
        market_id=job.market_id,
    )
