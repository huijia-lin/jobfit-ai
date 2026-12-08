"""Local, versioned title taxonomy with a conservative description fallback."""

import re
import unicodedata
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel

TAXONOMY_VERSION = "job-family-v1"


class JobFamily(StrEnum):
    DATA_ANALYTICS = "data_analytics"
    BUSINESS_INTELLIGENCE = "business_intelligence"
    ANALYTICS_ENGINEERING = "analytics_engineering"
    DATA_ENGINEERING = "data_engineering"
    DATA_SCIENCE = "data_science"
    PRODUCT_ANALYTICS = "product_analytics"
    MACHINE_LEARNING = "machine_learning"
    BUSINESS_ANALYSIS = "business_analysis"
    UNKNOWN = "unknown"


LABELS = {
    JobFamily.DATA_ANALYTICS: "Data Analytics",
    JobFamily.BUSINESS_INTELLIGENCE: "Business Intelligence",
    JobFamily.ANALYTICS_ENGINEERING: "Analytics Engineering",
    JobFamily.DATA_ENGINEERING: "Data Engineering",
    JobFamily.DATA_SCIENCE: "Data Science",
    JobFamily.PRODUCT_ANALYTICS: "Product Analytics",
    JobFamily.MACHINE_LEARNING: "Machine Learning",
    JobFamily.BUSINESS_ANALYSIS: "Business Analysis",
    JobFamily.UNKNOWN: "Unknown",
}


class FamilyClassification(BaseModel):
    id: JobFamily
    label: str
    source: Literal["title", "description", "manual", "unknown"]
    taxonomy_version: str
    evidence: tuple[str, ...] = ()


class FamilyOption(BaseModel):
    id: JobFamily
    label: str


TITLE_ALIASES = {
    JobFamily.DATA_ANALYTICS: (
        "data analyst", "data analytics analyst", "data insight analyst", "data insights analyst",
        "data reporting analyst", "analytics analyst",
    ),
    JobFamily.BUSINESS_INTELLIGENCE: (
        "bi analyst", "business intelligence analyst", "business intelligence data analyst", "bi developer",
        "business intelligence developer", "power bi developer", "tableau developer",
    ),
    JobFamily.ANALYTICS_ENGINEERING: (
        "analytics engineer", "analytics engineering developer", "dbt developer", "bi analytics engineer",
    ),
    JobFamily.DATA_ENGINEERING: (
        "data engineer", "data platform engineer", "big data engineer", "etl developer", "data pipeline engineer",
    ),
    JobFamily.DATA_SCIENCE: (
        "data scientist", "applied data scientist", "decision scientist", "data science analyst",
    ),
    JobFamily.PRODUCT_ANALYTICS: (
        "product analyst", "product data analyst", "product analytics analyst",
        "product insights analyst", "product growth analyst",
    ),
    JobFamily.MACHINE_LEARNING: (
        "machine learning engineer", "ml engineer", "applied machine learning scientist", "mlops engineer",
    ),
    JobFamily.BUSINESS_ANALYSIS: (
        "business systems analyst", "business process analyst", "requirements analyst",
    ),
}
ALIASES = {alias: family for family, aliases in TITLE_ALIASES.items() for alias in aliases}
AMBIGUOUS_TITLES = frozenset({
    "analyst", "business analyst", "business data analyst", "technical analyst", "technical business analyst",
    "reporting analyst", "insights analyst", "research analyst", "analytics specialist", "data specialist",
})
# Remove common rank labels only for the alias lookup. This step does not classify seniority.
RANK_PREFIXES = {"junior", "jr", "senior", "sr", "staff", "principal", "lead", "associate"}
RANK_SUFFIXES = {"i", "ii", "iii", "iv", "v", "1", "2", "3", "4"}
TOKENS = re.compile(r"[^\W_]+", re.UNICODE)
DUTY = re.compile(r"[^\n\r;.!?]+[.!?;]?")
RESPONSIBILITY_HEADING = re.compile(r"^(?:(?:key )?responsibilities|duties|what you['’]ll do)\s*:\s*", re.I)
RESPONSIBILITY_PREFIX = re.compile(r"^(?:you will\s+|you['’]ll\s+|responsible for\s+)", re.I)
OPTIONAL_OR_NEGATIVE = re.compile(
    r"\b(?:not|never|optional|preferred|desirable|bonus|advantageous|a plus|nice\s+to\s+have)\b", re.I,
)
DUTY_EXPRESSIONS = {
    JobFamily.DATA_ANALYTICS: (
        r"(?:analy[sz]e|investigate|explain)\b.{0,65}\b(?:trends|anomalies|performance drivers|patterns)\b",
        r"(?:write|run|build|develop)\b.{0,65}\b(?:sql queries|ad hoc analyses|ad hoc reports)\b",
    ),
    JobFamily.BUSINESS_INTELLIGENCE: (
        r"(?:build|develop|maintain|design)\b.{0,65}\b(?:power bi|tableau|looker)\b.{0,35}\b(?:dashboards|reports)\b",
        r"(?:define|build|create|maintain|standardize)\b.{0,60}\b(?:dax measures|bi semantic layer|semantic models|bi metrics)\b",
    ),
    JobFamily.ANALYTICS_ENGINEERING: (
        r"(?:develop|maintain|build|write)\b.{0,55}\bdbt\b.{0,32}\b(?:models|transformations)\b",
        r"(?:own|test|document|build|maintain)\b.{0,65}\b(?:analytics data models|dimensional marts|governed metrics)\b",
    ),
    JobFamily.DATA_ENGINEERING: (
        r"(?:build|design|operate|maintain)\b.{0,65}\b(?:data pipelines|data ingestion|streaming ingestion|etl pipelines)\b",
        r"(?:orchestrate|operate|maintain|design|own)\b.{0,65}\b(?:data workflows|data lakes?|lakehouse|spark jobs)\b",
    ),
    JobFamily.DATA_SCIENCE: (
        r"(?:train|fit|develop|build)\b.{0,65}\b(?:predictive models|statistical models|forecasting models)\b",
        r"(?:evaluate|validate|backtest|compare)\b.{0,65}\b(?:predictive models|model performance|out-of-sample predictions|forecast accuracy)\b",
    ),
    JobFamily.PRODUCT_ANALYTICS: (
        r"(?:analy[sz]e|measure|monitor|investigate)\b.{0,65}\b(?:conversion funnels|retention cohorts|product adoption|user activation)\b",
        r"(?:design|run|analy[sz]e|evaluate)\b.{0,65}\b(?:a/b tests|product experiments|onboarding experiments)\b",
    ),
    JobFamily.MACHINE_LEARNING: (
        r"(?:deploy|serve|monitor|maintain)\b.{0,65}\b(?:machine learning models|ml models|model inference)\b",
        r"(?:build|maintain|design|operate)\b.{0,65}\b(?:ml training pipelines|inference pipelines|model serving|mlops infrastructure)\b",
    ),
    JobFamily.BUSINESS_ANALYSIS: (
        r"(?:gather|elicit|document|translate)\b.{0,65}\b(?:business requirements|functional requirements)\b",
        r"(?:map|document|write|define|create|facilitate)\b.{0,65}\b(?:business processes|process maps|acceptance criteria|user acceptance tests)\b",
    ),
}
DUTY_PATTERNS = {family: tuple(re.compile(expression, re.I) for expression in expressions)
                 for family, expressions in DUTY_EXPRESSIONS.items()}


def title_tokens(title: str) -> list[str]:
    return TOKENS.findall(unicodedata.normalize("NFKC", title).casefold())


def title_key(title: str) -> str:
    tokens = title_tokens(title)
    while tokens and tokens[0] in RANK_PREFIXES:
        tokens.pop(0)
    if tokens and tokens[-1] in RANK_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def duty_evidence(description: str) -> dict[JobFamily, tuple[str, str]]:
    candidates = []
    for match in DUTY.finditer(description):
        quote = match.group().strip(" \t•–—-*")
        if not quote or len(quote) > 350 or OPTIONAL_OR_NEGATIVE.search(quote):
            continue
        body = RESPONSIBILITY_HEADING.sub("", quote)
        candidates.append((quote, RESPONSIBILITY_PREFIX.sub("", body)))
    evidence = {}
    for family, (first, second) in DUTY_PATTERNS.items():
        matching_first = [quote for quote, normalized in candidates if first.match(normalized)]
        matching_second = [quote for quote, normalized in candidates if second.match(normalized)]
        pair = next(((left, right) for left in matching_first for right in matching_second if left != right), None)
        if pair:
            evidence[family] = pair
    return evidence


def classify_family(title: str, description: str, override: JobFamily | None = None) -> FamilyClassification:
    if override is not None:
        return FamilyClassification(id=override, label=LABELS[override], source="manual", taxonomy_version=TAXONOMY_VERSION)
    key = title_key(title)
    if family := ALIASES.get(key):
        return FamilyClassification(id=family, label=LABELS[family], source="title",
                                    taxonomy_version=TAXONOMY_VERSION, evidence=(title,))
    if key in AMBIGUOUS_TITLES:
        evidence = duty_evidence(description)
        if len(evidence) == 1:
            family, quotes = next(iter(evidence.items()))
            return FamilyClassification(id=family, label=LABELS[family], source="description",
                                        taxonomy_version=TAXONOMY_VERSION, evidence=quotes)
    return FamilyClassification(id=JobFamily.UNKNOWN, label=LABELS[JobFamily.UNKNOWN], source="unknown",
                                taxonomy_version=TAXONOMY_VERSION)
