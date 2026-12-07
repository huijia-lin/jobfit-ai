import re
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from .models import Currency, Job, Model, Salary, Short, Text

MarketKey = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")]
CountryCode = Annotated[str, StringConstraints(to_upper=True, pattern=r"^[A-Za-z]{2}$")]


class MarketPreferences(Model):
    categories: list[Short] = Field(default_factory=list, max_length=20)
    expected_salary: Salary | None = None
    salary_currency: Currency | None = None
    salary_period: Literal["annual", "monthly", "hourly"] | None = None
    authorization: Literal["authorized", "approved_pending", "future", "not_authorized", "unknown"] = "unknown"
    authorization_note: Short | None = None
    citizenship: Literal["yes", "no", "unknown"] = "unknown"
    permanent_residency: Literal["yes", "no", "unknown"] = "unknown"
    local_presence: Literal["yes", "no", "unknown"] = "unknown"
    can_work_onsite: Literal["yes", "no", "unknown"] = "unknown"
    security_clearance: Literal["unknown", "none", "confidential", "secret", "top_secret", "other_active"] = "unknown"
    licenses: list[Short] = Field(default_factory=list, max_length=20)
    missing_licenses: list[Short] = Field(default_factory=list, max_length=20)
    fluent_languages: list[Short] = Field(default_factory=list, max_length=20)
    unavailable_languages: list[Short] = Field(default_factory=list, max_length=20)
    sponsorship: Literal["yes", "no", "unsure"] | None = None
    preferred_locations: list[Short] = Field(default_factory=list, max_length=20)
    languages: list[Short] = Field(default_factory=list, max_length=20)
    availability: Short | None = None
    daily_target: int | None = Field(default=None, ge=0, le=500)
    resume_emphasis: Literal["balanced", "experience", "project", "skill"] = "balanced"


class Market(Model):
    id: MarketKey
    name: Text
    country_code: CountryCode
    aliases: list[Short] = Field(default_factory=list, max_length=30)
    preferences: MarketPreferences = Field(default_factory=MarketPreferences)

    @model_validator(mode="after")
    def valid_labels(self):
        if len(self.name) > 100 or any(not alias for alias in self.aliases):
            raise ValueError("Market names must be short and aliases must be non-empty.")
        return self


DEFAULT_MARKETS = (
    Market(id="us", name="United States", country_code="US", aliases=["USA", "United States of America", "U.S.", "美国"]),
    Market(id="hk", name="Hong Kong", country_code="HK", aliases=["Hong Kong SAR", "HKSAR", "香港"]),
)
US_POSTAL = re.compile(r",\s*(?:AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|"
                       r"LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|"
                       r"RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC)(?:\s+\d{5}(?:-\d{4})?)?(?:,|$)")
REMOTE_MARKER = re.compile(r"\b(?:remote|hybrid|on.site|multiple|anywhere|various)\b", re.I)
REMOTE_COUNTRY = re.compile(
    r"(?:[-–—(,/:]|(?i:\b(?:remote|hybrid|on[- ]?site|and|or)\b))\s*([A-Z]{2})"
    r"(?=\s*(?:[,)/;]|$)|\s+(?i:and|or|only)\b)"
)
AUTHORIZATION = re.compile(r"authori[sz](?:ation|ed) to work|right to work|work permit|工作许可|工作资格", re.I)
LANGUAGE = re.compile(r"\b(?:language(?:s)? requirements?|fluency in|fluent in|proficiency in|"
                      r"(?:English|Cantonese|Mandarin|French|Spanish|German|Japanese) (?:fluency|required|proficiency))\b|语言要求|流利", re.I)
LANGUAGES = {
    "English": ("English", "英语", "英文"),
    "Cantonese": ("Cantonese", "粤语", "廣東話", "粵語"),
    "Mandarin": ("Mandarin", "普通话", "普通話", "国语"),
    "French": ("French", "法语"), "Spanish": ("Spanish", "西班牙语"),
    "German": ("German", "德语"), "Japanese": ("Japanese", "日语"),
}


def locate_market[Input: Job](job: Input, markets: list[Market]) -> Input:
    location = job.location or ""
    market = next((item for item in markets if item.id == job.market_id), None)
    if not market and not job.market_confirmed:
        matches = []
        remote_codes = set(REMOTE_COUNTRY.findall(location)) if REMOTE_MARKER.search(location) else set()
        for item in markets:
            labels = [item.name, *item.aliases]
            if job.country_code == item.country_code:
                matches.append(item)
            elif not job.country_code and location and (
                any(re.search(rf"(?<!\w){re.escape(label)}(?!\w)", location, re.I) for label in labels)
                or bool(re.search(rf"(?:^|[,(]\s*){item.country_code}(?:\s*\)|$)", location))
                or (item.country_code in remote_codes and not US_POSTAL.search(", " + item.country_code))
                or (item.country_code == "US" and bool(US_POSTAL.search(location)))
            ):
                matches.append(item)
        if len(matches) == 1 and (job.country_code or len(remote_codes) <= 1):
            market = matches[0]
    updates = {}
    if market:
        updates.update(market_id=market.id, country_code=market.country_code,
                       region="us" if market.country_code == "US" else "international")
    elif job.country_code:
        updates["region"] = "us" if job.country_code == "US" else "international"
    if not job.market_confirmed and location and not REMOTE_MARKER.search(location):
        parts = [part.strip() for part in location.split(",") if part.strip()]
        if market and len(parts) >= 2 and not job.city:
            updates["city"] = parts[0]
        if market and len(parts) >= 2 and not job.admin_region:
            second = parts[1]
            if second.casefold() not in {value.casefold() for value in (market.name, market.country_code, *market.aliases)}:
                updates["admin_region"] = second
    for key, matcher in {"work_authorization": AUTHORIZATION, "language_requirements": LANGUAGE}.items():
        if not getattr(job, key):
            evidence = [line.strip() for line in job.description.splitlines() if matcher.search(line) and len(line.strip()) <= 1_000]
            if evidence:
                updates[key] = "\n".join(evidence[:3])
    return job.model_copy(update=updates)


def market_reasons(job: Job, prefs: MarketPreferences) -> tuple[list[str], bool]:
    reasons = []
    verify_eligibility = False
    if job.work_authorization and prefs.authorization != "authorized":
        reasons.append("Verify work authorization for this market against the quoted posting requirements.")
        verify_eligibility = True
    if job.language_requirements:
        named = [
            name for name, aliases in LANGUAGES.items()
            if any(re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", job.language_requirements, re.I) for alias in aliases)
        ]
        declared = " ".join(prefs.languages)
        missing = [
            name for name in named
            if not any(re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", declared, re.I) for alias in LANGUAGES[name])
        ]
        if missing:
            reasons.append(f"Confirm the posting’s language expectations for {', '.join(missing)} against your market preferences.")
        else:
            reasons.append("Verify the proficiency level requested by the posting.")
    if prefs.expected_salary is not None and job.salary_max is not None and (
        prefs.salary_currency and prefs.salary_period
        and prefs.salary_currency == job.salary_currency and prefs.salary_period == job.salary_period
        and Decimal(job.salary_max) < prefs.expected_salary
    ):
        reasons.append("The listed maximum salary is below your target for this market.")
    return reasons, verify_eligibility
