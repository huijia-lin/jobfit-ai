import re
from collections.abc import Callable

from .models import Analysis, Evidence, EvidenceMatches, Finding, Job, Profile, Requirement, Requirements, Section, Sponsorship

MATCHER_VERSION = "matching-v5"

TOOLS = (
    "Python", "SQL", "Java", "JavaScript", "TypeScript", "React", "Node.js", "C++", "C#",
    "Go", "Rust", "HTML", "CSS", "FastAPI", "Django", "Flask", "AWS", "Azure", "GCP",
    "Docker", "Kubernetes", "Terraform", "Linux", "Git", "CI/CD", "REST", "GraphQL",
    "PostgreSQL", "SQLite", "MongoDB", "Redis", "Snowflake", "Databricks", "Spark",
    "Pandas", "NumPy", "Tableau", "Power BI", "DAX", "Excel", "dbt", "Airflow", "PyTorch", "TensorFlow",
    "Figma", "Salesforce",
)
TOOL_ALIASES = {"PostgreSQL": ("Postgres",), "JavaScript": ("JS",), "Go": ("Golang",), "Node.js": ("NodeJS",)}
SKILLS = (
    *TOOLS, "ETL", "data warehousing", "machine learning", "data analysis", "data modeling",
    "A/B testing", "statistics", "user research", "project management",
    "Agile", "Scrum", "SEO", "financial modeling",
)
REQUIRED = re.compile(r"\b(?:must|required|minimum|mandatory|at least|essential)\b|必须|必需|至少|硬性", re.I)
OPTIONAL = re.compile(r"\b(?:preferred|nice[- ]to[- ]have|optional|a plus|bonus|advantageous|desirable|"
                      r"an advantage|not required)\b|优先|加分|非必", re.I)
CLEARANCE_NOT_REQUIRED = re.compile(
    r"\b(?:no (?:active )?(?:security )?clearance (?:is )?required|"
    r"(?:does not|do not) require (?:an? )?(?:active )?(?:security )?clearance)\b", re.I,
)
APPLICATION_INSTRUCTIONS = re.compile(
    r"\b(?:apply now|how to apply|please apply|applying directly|submit your (?:application|resume|cv)|"
    r"upload your (?:resume|cv)|(?:please )?contact .+ for (?:details|information)|"
    r"only shortlisted (?:candidates|applicants)|confidential (?:chat|discussion))\b"
    r"|投递方式|申请方式|点击申请|仅通知入围", re.I,
)
COMPLEX_CONDITION = re.compile(
    r"\b(?:years?|degree|bachelor|master|phd|clearance|certificat\w*|licen[cs]e|"
    r"citizen\w*|work authori[sz]ation|authorized to work|right to work|"
    r"on[ -]?site|in.office|hybrid|relocat\w*|travel|weekends?|shifts?|background check|fluent|"
    r"proficiency level|either|or|one of)\b|年经验|本科|硕士|博士|工作许可|到岗|出差|背景调查",
    re.I,
)
VISA_MENTION = re.compile(r"\b(?:sponsor(?:s|ed|ing|ship)?|h-?1b|work visa)\b|签证赞助|签证担保|工作签证", re.I)
WORK_VISA = re.compile(
    r"\b(?:visa|immigration|h-?1b|employment|work authori[sz]ation|sponsor(?:ship|ed|ing)?)\b|签证",
    re.I,
)
NON_VISA = re.compile(r"\b(?:event|conference|charity|marketing|advertising|community)\b.{0,25}\bsponsor", re.I)
DENIAL = re.compile(
    r"\b(?:no|without|does not|do not|cannot|can.t|will not|won.t|unable to|not able to)"
    r"\s+(?:(?:offer|provide|support|employment|work|visa|immigration|require|requiring|"
    r"for|a|an|any|need|the|now|or|future|in|h-?1b)\s+){0,7}sponsor\w*"
    r"|\bsponsor\w*\b.{0,20}\b(?:not available|not offered|not provided|not supported|unavailable)\b"
    r"|\bnot (?:currently )?eligible for (?:visa |employment )?sponsorship\b"
    r"|\b(?:visa|work visa|h-?1b) sponsorship\s*:\s*no\b"
    r"|不(?:支持|提供|办理).{0,8}(?:签证赞助|签证担保|工作签证)",
    re.I,
)
SUPPORT = re.compile(
    r"\b(?:we|employer|company)\s+(?:offer|offers|provide|provides|will (?:offer|provide|sponsor)|"
    r"can sponsor|sponsor|sponsors)\b.{0,40}\b(?:sponsor\w*|(?:work )?visa|h-?1b)\b"
    r"|\b(?:visa|work visa|h-?1b|immigration|employment) sponsorship (?:is )?(?:available|provided|offered)\b"
    r"|\b(?:visa|work visa|h-?1b) sponsorship\s*:\s*yes\b"
    r"|(?:提供|支持).{0,8}(?:签证赞助|签证担保|工作签证)",
    re.I,
)
CONDITIONAL = re.compile(r"\b(?:may|might|could|if|unless|depending|case.by.case|subject to|consider\w*|"
                         r"certain|except|eligible|some roles|other (?:roles|positions))\b|可能|视情况|部分岗位", re.I)
MUST_NOT_NEED_VISA = re.compile(r"\bmust not (?:require|need)\b.{0,25}\bsponsor\w*", re.I)
NEGATIVE_EVIDENCE = re.compile(
    r"\b(?:no|not|never|without|lack\w*|unfamiliar|learning|beginner|Interested in|seeking|planning to|"
    r"exposure to|limited|didn.t|haven.t|isn.t)\b|不熟悉|未使用|没用过|正在学习|计划学习|无经验", re.I,
)
GENERIC_LABELS = {"experience", "skills", "knowledge", "proficiency", "qualifications", "required"}
SKILL_SECTIONS = {Section.EXPERIENCE, Section.PROJECT, Section.SKILL}
EVIDENCE_SECTIONS = SKILL_SECTIONS | {Section.EDUCATION}
SemanticMatcher = Callable[[list[Finding], list[Evidence]], EvidenceMatches]


def contains(text: str, phrase: str) -> bool:
    term = r"\s+".join(re.escape(word) for word in phrase.split())
    return bool(term and re.search(rf"(?<![\w+#]){term}(?![\w+#])", text, flags=re.I))


def clauses(description: str) -> list[str]:
    boundary = r"\n+|(?<!\bU\.S\.)(?<!\bU\.K\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<=[.!?。！？])\s+|(?<=[。！？])"
    return [piece.strip() for piece in re.split(boundary, description, flags=re.I) if piece.strip()]


def requirement_lines(description: str):
    required_section = False
    preferred_section = False
    excluded_section = False
    for line in clauses(description):
        if APPLICATION_INSTRUCTIONS.search(line):
            required_section = False
            preferred_section = False
            continue
        heading = line.strip(" #:\t：").lower()
        if re.match(r"^(?:location|job location|company|employer|salary(?: range)?|base salary|pay range|"
                    r"compensation|job (?:id|type|number)|requisition(?: id| number)?|employment type|"
                    r"work arrangement|work model)\s*[:：]", heading, re.I):
            continue
        if heading in {"requirements", "minimum qualifications", "minimum requirements", "required qualifications",
                       "required skills", "qualifications", "what you need", "must have", "必须条件", "岗位要求", "任职要求"}:
            required_section = True
            preferred_section = False
            excluded_section = False
            continue
        if heading in {"preferred qualifications", "preferred skills", "nice to have", "加分项"}:
            required_section = False
            preferred_section = True
            excluded_section = False
            continue
        if heading in {"responsibilities", "benefits", "about us", "what you'll do", "岗位职责"}:
            required_section = False
            preferred_section = False
            excluded_section = heading in {"benefits", "about us"}
            continue
        if excluded_section:
            continue
        for item in re.split(r"[;；]|[,，]\s+(?:but|whereas)\s+", line, flags=re.I):
            item = item.strip()
            if item and not CLEARANCE_NOT_REQUIRED.search(item):
                explicit_required = bool(REQUIRED.search(item))
                preferred = bool(OPTIONAL.search(item)) or (preferred_section and not explicit_required)
                hard = (required_section or explicit_required) and not preferred
                yield item, hard, preferred


def mock_requirements(description: str) -> Requirements:
    items = []
    for line, hard, _preferred in requirement_lines(description):
        if OPTIONAL.search(line) and "not required" in line.lower():
            continue
        if hard and not VISA_MENTION.search(line):
            items.append(Requirement(label="Mandatory condition", quote=line, kind="hard_condition"))
        if not VISA_MENTION.search(line):
            first_size = len(items)
            items.extend(
                Requirement(label=skill, quote=line, kind="skill") for skill in SKILLS if contains(line, skill)
                and (skill != "Go" or re.search(r"\b(?:Go|golang)\b", line))
            )
            if len(items) > first_size and hard and not COMPLEX_CONDITION.search(line):
                items.pop(first_size - 1)
    return Requirements(items=items)


def sponsorship(description: str) -> Sponsorship:
    positives, negatives, ambiguous = [], [], []
    for line in clauses(description):
        if not VISA_MENTION.search(line) or not WORK_VISA.search(line) or NON_VISA.search(line):
            continue
        condition = CONDITIONAL.search(re.sub(r"\bnot (?:currently )?eligible for\b", "", line, flags=re.I))
        if not condition and MUST_NOT_NEED_VISA.search(line):
            negatives.append(line)
        elif condition or re.search(r"\b(?:not require|do not need|no need)\b", line, re.I):
            ambiguous.append(line)
        elif DENIAL.search(line):
            negatives.append(line)
        elif SUPPORT.search(line) and not re.search(r"\b(?:no|not|never|without)\b", line, re.I):
            positives.append(line)
        else:
            ambiguous.append(line)
    if positives and not negatives and not ambiguous:
        return Sponsorship(status="supported", quotes=positives[:4])
    if negatives and not positives and not ambiguous:
        return Sponsorship(status="not_supported", quotes=negatives[:4])
    return Sponsorship(status="unknown", quotes=(positives + negatives + ambiguous)[:4])


def source_findings(description: str, requirements: Requirements, *, structured: bool) -> list[Finding]:
    line_info = {line: (hard, preferred) for line, hard, preferred in requirement_lines(description)}
    selected = {}
    for item in requirements.items[:60]:
        label = item.label.strip()
        quote = item.quote.strip()
        if not quote or len(quote) > 2_000 or quote not in description:
            continue
        source = quote if quote in line_info else next((line for line in line_info if quote in line), None)
        if not source or VISA_MENTION.search(source) or re.search(r"\bnot required\b", source, re.I):
            continue
        local_hard, local_preferred = line_info[source]
        hard = not local_preferred and (local_hard or item.importance == "required")
        condition = item.kind == "hard_condition" or (
            structured and hard and bool(COMPLEX_CONDITION.search(source))
        )
        sourced_label = 2 <= len(label) <= 80 and label.lower() not in GENERIC_LABELS and contains(quote, label)
        if condition:
            if not hard:
                continue
            label = label if sourced_label else "Mandatory condition"
            key = ("condition", source)
        else:
            if not sourced_label:
                continue
            key = ("skill", label.casefold())
            hard = hard and not COMPLEX_CONDITION.search(source)
        if key not in selected or (hard and not selected[key].hard):
            selected[key] = Finding(
                label=label, job_quote=source, hard=hard,
                status="review" if condition else "gap", evidence=[],
                importance="preferred" if local_preferred or (not hard and item.importance == "preferred")
                else "mandatory" if local_hard or hard else "unclear",
            )
    return list(selected.values())


def link_evidence(findings: list[Finding], profile: Profile, semantic_matcher: SemanticMatcher | None):
    sections = EVIDENCE_SECTIONS if semantic_matcher else SKILL_SECTIONS
    candidates = [
        fact for fact in profile.facts if fact.section in sections and not NEGATIVE_EVIDENCE.search(fact.text)
    ]
    if not candidates or not findings:
        return
    if semantic_matcher is None:
        for finding in findings:
            if finding.status == "gap":
                finding.evidence = [fact for fact in candidates if contains(fact.text, finding.label)][:3]
                if finding.evidence:
                    finding.status = "matched"
        return

    for link in semantic_matcher(findings, candidates).items[:120]:
        if not 0 <= link.requirement_index < len(findings):
            continue
        finding = findings[link.requirement_index]
        explicit_tools = [tool for tool in TOOLS if contains(finding.label, tool)] if finding.status != "review" else []
        used = {fact.id for fact in finding.evidence}
        for citation in link.citations[:3]:
            if len(finding.evidence) >= 3 or not 0 <= citation.evidence_index < len(candidates):
                continue
            fact = candidates[citation.evidence_index]
            quote = citation.quote.strip()
            if len(quote) < 2 or quote not in fact.text or fact.id in used:
                continue
            if any(not any(contains(fact.text, alias) for alias in (tool, *TOOL_ALIASES.get(tool, ()))) for tool in explicit_tools):
                continue
            finding.evidence.append(fact)
            used.add(fact.id)
            if finding.status == "gap":
                finding.status = "matched"


def analyze(job: Job, profile: Profile, requirements: Requirements, semantic_matcher: SemanticMatcher | None = None) -> Analysis:
    visa = sponsorship(job.description)
    findings = source_findings(job.description, requirements, structured=semantic_matcher is not None)
    link_evidence(findings, profile, semantic_matcher)

    scored = [finding for finding in findings if finding.status != "review"]
    total = len(scored)
    matched = sum(finding.status == "matched" for finding in scored)
    score = round(100 * matched / total) if total else None
    reasons = [
        f"Confirmed profile evidence covers {matched} of {total} identified skills."
        if total else "There are no identifiable skills to score in this description."
    ]
    priority = "S" if score is not None and score >= 90 else "A" if score is not None and score >= 70 else (
        "C" if score is not None and score < 40 else "B"
    )
    if any(finding.status == "review" for finding in findings):
        reasons.append("Verify the listed mandatory conditions before applying.")
        priority = min(priority, "B", key="CBAS".index)
    if any(finding.hard and finding.status == "gap" for finding in findings):
        reasons.append("At least one required skill has no confirmed profile evidence.")
        priority = "C"
    if profile.needs_sponsorship != "no":
        if visa.status == "not_supported":
            reasons.append("The posting explicitly excludes sponsorship.")
            priority = "C" if profile.needs_sponsorship == "yes" else min(priority, "B", key="CBAS".index)
        elif visa.status == "unknown":
            reasons.append("Confirm sponsorship availability with the employer.")
            priority = min(priority, "B", key="CBAS".index)
    return Analysis(
        profile_revision=profile.revision, score=score, priority=priority, reasons=reasons,
        sponsorship=visa, findings=findings,
    )
