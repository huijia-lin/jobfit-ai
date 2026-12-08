"""Conservative local classification of explicitly leveled roles and technical scope."""

import re
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel

from .job_families import DUTY, OPTIONAL_OR_NEGATIVE, RESPONSIBILITY_HEADING, RESPONSIBILITY_PREFIX, title_tokens

LEVEL_VERSION = "job-level-v1"


class JobLevel(StrEnum):
    JUNIOR = "junior"
    MID = "mid"
    SENIOR = "senior"
    STAFF = "staff"
    PRINCIPAL = "principal"
    UNKNOWN = "unknown"


LEVEL_LABELS = {
    JobLevel.JUNIOR: "Junior",
    JobLevel.MID: "Mid-level",
    JobLevel.SENIOR: "Senior",
    JobLevel.STAFF: "Staff",
    JobLevel.PRINCIPAL: "Principal",
    JobLevel.UNKNOWN: "Unknown",
}


class LevelOption(BaseModel):
    id: JobLevel
    label: str


class LevelClassification(BaseModel):
    id: JobLevel
    label: str
    source: Literal["title", "description", "scope", "manual", "unknown"]
    version: str
    evidence: tuple[str, ...] = ()
    track: Literal["individual_contributor", "people_management", "unknown"] = "unknown"
    track_evidence: tuple[str, ...] = ()


LEVEL_ALIASES = {
    "junior": JobLevel.JUNIOR, "jr": JobLevel.JUNIOR, "entry level": JobLevel.JUNIOR,
    "mid": JobLevel.MID, "mid level": JobLevel.MID, "midlevel": JobLevel.MID, "intermediate": JobLevel.MID,
    "senior": JobLevel.SENIOR, "sr": JobLevel.SENIOR, "senior level": JobLevel.SENIOR,
    "staff": JobLevel.STAFF, "staff level": JobLevel.STAFF,
    "principal": JobLevel.PRINCIPAL, "principal level": JobLevel.PRINCIPAL,
}
LEVEL_WORDS = "|".join(sorted(LEVEL_ALIASES, key=len, reverse=True))
LEVEL_MARKER = re.compile(rf"\b({LEVEL_WORDS})\b")
LEVEL_AT_EDGE = re.compile(rf"^(?:{LEVEL_WORDS})\b|\b(?:{LEVEL_WORDS})$")
TECHNICAL_TITLE = re.compile(r"\b(?:engineer|scientist|architect|analyst|designer|researcher|developer)\b")
MANAGER_TITLE = re.compile(r"\b(?:manager|director|supervisor|vp|vice president|chief|head of)\b")
NON_RANK_PREFIX = re.compile(r"^(?:senior (?:living|care|services)|junior (?:school|varsity))\b")
TECHNICAL_LEAD = re.compile(
    r"\b(?:tech lead|technical lead|(?:lead\s+(?:\w+\s+){0,3}(?:engineer|scientist|architect|analyst|designer|researcher|developer)))\b",
)
SELF_LEVEL = re.compile(
    rf"^(?:(?:role|job|position) level (?:is )?(?P<listed>{LEVEL_WORDS})(?: individual contributor)?$"
    rf"|(?:this is (?:a|an) |this role is (?:a|an) |this position is (?:a|an) )(?:full time )?"
    rf"(?P<declared>{LEVEL_WORDS}) (?:individual contributor(?: role| position)?|role|position|opening)\b)",
)
LEVEL_RANGE = re.compile(
    rf"^(?:(?:role|job|position) level (?:is )?|(?:this is |this role is |this position is )(?:a |an )?)"
    rf"({LEVEL_WORDS})(?: (?:or|to|through|and))? ({LEVEL_WORDS})\b",
)
IC_STATEMENT = re.compile(
    r"^(?:this is an individual contributor\b|this (?:role|position) is an individual contributor\b"
    r"|this (?:role|position) has no direct reports\b|no direct reports$)",
)
MANAGEMENT_DUTY = re.compile(
    r"^(?:(?:directly )?manage (?:a |the )?team of\b|supervise (?:a |the )?team of\b"
    r"|(?:own|conduct|lead) (?:formal )?performance reviews for (?:your |the )?direct reports\b"
    r"|this (?:role|position) has (?:[1-9]\d*|one|two|three|four|five|six|seven|eight|nine|ten|several) direct reports\b)",
)
SCOPE_RULES = {
    JobLevel.STAFF: (
        re.compile(r"^(?:lead|own|set) technical direction\b.{0,75}\b(?:across|for) multiple (?:product |engineering )?teams\b"),
        re.compile(r"^(?:establish|define|own|set)\b.{0,55}\b(?:architecture|technical|engineering) standards\b.{0,65}\b(?:across|for) multiple (?:product |engineering )?teams\b"),
    ),
    JobLevel.PRINCIPAL: (
        re.compile(r"^(?:own|define|set|lead)\b.{0,40}\b(?:company wide|organization wide|enterprise wide)\b.{0,45}\b(?:architecture|technical|engineering) strategy\b"),
        re.compile(r"^(?:establish|define|own|set)\b.{0,60}\b(?:architecture|technical|engineering) (?:standards|governance)\b.{0,70}\bacross (?:multiple |all )?business units\b"),
    ),
}


def matching_title(title: str) -> tuple[set[JobLevel], bool]:
    key = " ".join(title_tokens(title))
    if NON_RANK_PREFIX.match(key):
        return set(), False
    inferred = {LEVEL_ALIASES[match[1]] for match in LEVEL_MARKER.finditer(key)}
    conflicting = len(inferred) > 1
    if MANAGER_TITLE.search(key) or not LEVEL_AT_EDGE.search(key) or conflicting:
        return set(), conflicting
    if inferred & {JobLevel.STAFF, JobLevel.PRINCIPAL} and not TECHNICAL_TITLE.search(key):
        return set(), False
    return inferred, False


def clauses(description: str) -> list[tuple[str, str]]:
    result = []
    for match in DUTY.finditer(description):
        quote = match.group().strip(" \t•–—-*")
        if not quote or len(quote) > 350:
            continue
        stripped = RESPONSIBILITY_PREFIX.sub("", RESPONSIBILITY_HEADING.sub("", quote))
        result.append((quote, " ".join(title_tokens(stripped))))
    return result


def classify_level(title: str, description: str, override: JobLevel | None = None) -> LevelClassification:
    normalized_title = " ".join(title_tokens(title))
    entries = clauses(description)
    ic = next((quote for quote, body in entries if not OPTIONAL_OR_NEGATIVE.search(quote)
               and (IC_STATEMENT.match(body) or ("individual contributor" in body and SELF_LEVEL.match(body)))), None)
    manager = next((quote for quote, body in entries if MANAGEMENT_DUTY.match(body)
                    and not OPTIONAL_OR_NEGATIVE.search(quote)), None)
    track = ("people_management" if manager and not ic else
             "individual_contributor" if ic and not manager else "unknown")
    track_evidence = tuple(quote for quote in (ic, manager) if quote)

    def result(level, source, evidence=()):
        return LevelClassification(id=level, label=LEVEL_LABELS[level], source=source, version=LEVEL_VERSION,
                                   evidence=evidence, track=track, track_evidence=track_evidence)

    if override is not None:
        return result(override, "manual")
    if manager or (MANAGER_TITLE.search(normalized_title) and not ic):
        return result(JobLevel.UNKNOWN, "unknown")
    title_levels, conflicting_title = matching_title(title)
    declared = {}
    ranges = []
    for quote, body in entries:
        if OPTIONAL_OR_NEGATIVE.search(quote):
            continue
        if match := SELF_LEVEL.match(body):
            level = LEVEL_ALIASES[match["listed"] or match["declared"]]
            declared.setdefault(level, quote)
        if (span := LEVEL_RANGE.match(body)) and LEVEL_ALIASES[span[1]] != LEVEL_ALIASES[span[2]]:
            ranges.append(quote)
    if conflicting_title or ranges or len(title_levels | declared.keys()) > 1:
        evidence = ((title,) if title_levels or conflicting_title else ()) + tuple(declared.values()) + tuple(ranges)
        return result(JobLevel.UNKNOWN, "unknown", evidence)
    if title_levels:
        return result(next(iter(title_levels)), "title", (title,))
    if declared:
        level, quote = next(iter(declared.items()))
        return result(level, "description", (quote,))
    if ic and TECHNICAL_LEAD.search(normalized_title):
        supported = {}
        for level, (direction, standards) in SCOPE_RULES.items():
            directions = [quote for quote, body in entries if direction.match(body) and not OPTIONAL_OR_NEGATIVE.search(quote)]
            standards_quotes = [quote for quote, body in entries if standards.match(body) and not OPTIONAL_OR_NEGATIVE.search(quote)]
            pair = next(((left, right) for left in directions for right in standards_quotes if left != right), None)
            if pair:
                supported[level] = pair
        if len(supported) == 1:
            level, quotes = next(iter(supported.items()))
            return result(level, "scope", quotes)
    return result(JobLevel.UNKNOWN, "unknown")
