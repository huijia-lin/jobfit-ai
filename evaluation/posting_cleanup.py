"""Conservative, auditable boilerplate removal for offline job-text evaluation."""

import re
from dataclasses import dataclass
from unicodedata import normalize

SENTENCE_END = re.compile(r"[.!?](?=[ \t]+(?:[A-Z0-9]|[•–—-])|[ \t]*$)")
ABBREVIATION = re.compile(r"(?:\b(?:[A-Za-z]\.){2,}|\b(?:Mr|Ms|Dr|Inc|Ltd|Co|vs|etc)\.)$", re.I)
PROTECTED = re.compile(
    r"\b(?:visa|sponsor(?:ship|ed|ing|s)?|work authori[sz](?:ation|ed)|authori[sz]ed to work|right to work|citizenship"
    r"|green card|clearance|background check|background investigation|relocation|qualifications?|eligib\w*|must"
    r"|requir\w*|minimum|preferred|years? of (?:work |relevant )?experience|licen[cs]\w*|certif\w*|degree|remote"
    r"|on[- ]?site|hybrid|salary|compensation|pay range|work schedule|travel|sql|python|dax|power bi|tableau|spark|etl)\b",
    re.I,
)
RAW_PATTERNS = {
    "culture": (
        r"join (?:our|a) (?:dynamic|collaborative|supportive|growing) team(?: that values "
        r"(?:clear communication and continuous improvement|learning and collaboration|teamwork and collaboration))?",
        r"we (?:foster|value|promote) (?:a culture of )?(?:teamwork, (?:respect|learning),? and collaboration"
        r"|learning and collaboration|inclusion and collaboration)",
        r"you will partner with stakeholders, contribute to cross[- ]functional initiatives,? and share progress on key priorities",
        r"the successful candidate will organize competing priorities and build strong working relationships",
    ),
    "benefits": (
        r"we offer professional development opportunities, regular feedback,? and a supportive working environment",
        r"we offer training opportunities, regular feedback,? and flexible benefits",
        r"enjoy (?:a |our )?(?:collaborative culture and professional development opportunities|supportive working environment)",
    ),
    "equal_opportunity": (
        r"we are (?:an? )?equal[- ]opportunity employer",
        r"we welcome applications from candidates of all backgrounds",
    ),
    "application_instructions": (
        r"(?:interested candidates|applicants) (?:can|may|should) apply(?: online)? (?:through|via) (?:our |the )?(?:careers portal|link below)",
        r"please (?:apply online|submit your application)(?: online)? (?:through|via|using) (?:our |the )?(?:careers portal|link below)",
        r"only shortlisted (?:candidates|applicants) will be (?:contacted|notified)",
        r"thank you for your interest in (?:our company|this role|this opportunity)",
    ),
}
PATTERNS = {reason: tuple(re.compile(pattern) for pattern in entries) for reason, entries in RAW_PATTERNS.items()}


@dataclass(frozen=True)
class RemovedSpan:
    start: int
    end: int
    quote: str
    reason: str


@dataclass(frozen=True)
class Cleanup:
    text: str
    removed: tuple[RemovedSpan, ...]


def sentence_ranges(source: str):
    offset = 0
    for line in source.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        start = 0
        for ending in SENTENCE_END.finditer(body):
            end = ending.end()
            if ABBREVIATION.search(body[start:end]):
                continue
            yield offset + start, offset + end
            start = end
        if start < len(body):
            yield offset + start, offset + len(body)
        offset += len(line)


def remove_boilerplate(source: str) -> Cleanup:
    removed = []
    for start, end in sentence_ranges(source):
        original = source[start:end]
        quote = original.strip()
        text = " ".join(normalize("NFKC", quote).casefold().strip(" •–—-*.!?").split())
        if not text or PROTECTED.search(text):
            continue
        reason = next((kind for kind, entries in PATTERNS.items() if any(pattern.fullmatch(text) for pattern in entries)), None)
        if reason:
            first = start + len(original) - len(original.lstrip())
            removed.append(RemovedSpan(first, first + len(quote), quote, reason))
    if not removed:
        return Cleanup(source, ())
    parts = []
    cursor = 0
    for item in removed:
        parts.append(source[cursor:item.start])
        cursor = item.end
    parts.append(source[cursor:])
    return Cleanup("".join(parts).strip(), tuple(removed))
