import re
from io import BytesIO
from pathlib import Path
from uuid import UUID
from zipfile import ZipFile

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.table import Table
from pypdf import PdfReader

from .models import Fact, Profile, Section

MAX_UPLOAD = 8 * 1024 * 1024
MAX_LINES = 300
MAX_TEXT = 40_000

HEADINGS = {
    Section.SUMMARY: ("summary", "profile", "professional summary", "个人简介", "自我评价"),
    Section.EXPERIENCE: ("experience", "work experience", "professional experience", "employment", "工作经历", "实习经历"),
    Section.PROJECT: ("projects", "selected projects", "项目经历", "项目"),
    Section.EDUCATION: ("education", "教育经历", "教育背景"),
    Section.SKILL: ("skills", "technical skills", "technologies", "技能", "专业技能"),
    Section.OTHER: ("certifications", "awards", "publications", "证书", "荣誉"),
    Section.CONTACT: ("contact", "个人信息", "联系方式"),
}
SECTION_TITLES = {
    Section.SUMMARY: "Summary",
    Section.EXPERIENCE: "Experience",
    Section.PROJECT: "Projects",
    Section.EDUCATION: "Education",
    Section.SKILL: "Skills",
}


def read_lines(filename: str, data: bytes) -> list[str]:
    extension = Path(filename).suffix.lower()
    if extension not in {".pdf", ".docx"}:
        raise ValueError("Upload a PDF or a Word .docx file.")
    if len(data) > MAX_UPLOAD:
        raise ValueError("Resume files must be 8 MB or smaller.")
    try:
        if extension == ".pdf":
            reader = PdfReader(BytesIO(data))
            if reader.is_encrypted or len(reader.pages) > 30:
                raise ValueError("Use an unlocked PDF with no more than 30 pages.")
            chunks = [page.extract_text() or "" for page in reader.pages]
        else:
            with ZipFile(BytesIO(data)) as archive:
                if sum(entry.file_size for entry in archive.infolist()) > 32 * 1024 * 1024:
                    raise ValueError("The expanded Word file is too large.")
            document = Document(BytesIO(data))
            chunks = []
            for block in document.iter_inner_content():
                if isinstance(block, Table):
                    for row in block.rows:
                        seen = set()
                        for cell in row.cells:
                            if cell._tc not in seen:
                                chunks.append(cell.text)
                                seen.add(cell._tc)
                else:
                    chunks.append(block.text)
    except ValueError:
        raise
    except Exception as error:
        raise ValueError("The resume could not be opened. Check that the file is valid and unlocked.") from error

    lines = [line.strip() for chunk in chunks for line in chunk.splitlines() if line.strip()]
    if not lines:
        raise ValueError("No selectable text found. Use a text-based PDF or an editable Word file.")
    if len(lines) > MAX_LINES or sum(map(len, lines)) > MAX_TEXT or any(len(line) > 4_000 for line in lines):
        raise ValueError("The resume text is too long. Upload a shorter version.")
    return lines


def draft_facts(lines: list[str], hints: dict[int, Section]) -> list[Fact]:
    section = Section.CONTACT
    facts = []
    for index, line in enumerate(lines):
        heading = next(
            (key for key, names in HEADINGS.items() if line.lower().rstrip(":：") in names), None
        )
        if heading is not None:
            section = heading
            continue
        inline = re.match(r"^([^:：]+)[:：]\s*(.+)$", line)
        inline_section = next((
            key for key, names in HEADINGS.items() if inline and inline[1].strip().lower() in names
        ), None)
        facts.append(Fact(section=inline_section or hints.get(index, section), text=line))
    if not facts:
        raise ValueError("No resume entries were found. Add at least one entry before uploading.")
    return facts


def render_resume(profile: Profile, selected: set[UUID], emphasis: str = "balanced") -> BytesIO:
    document = Document()
    margins = document.sections[0]
    margins.top_margin = margins.bottom_margin = Inches(0.65)
    margins.left_margin = margins.right_margin = Inches(0.8)
    document.styles["Normal"].font.name = "Calibri"
    document.styles["Normal"].font.size = Pt(11)
    document.styles["Normal"].paragraph_format.space_after = Pt(5)
    document.styles["Heading 1"].font.color.rgb = RGBColor.from_string("253457")
    document.core_properties.title = "Resume"
    document.core_properties.author = ""
    document.core_properties.last_modified_by = ""

    contacts = [fact for fact in profile.facts if fact.section == Section.CONTACT]
    for index, fact in enumerate(contacts):
        document.add_paragraph(fact.text, style="Title" if index == 0 else None)

    facts = [fact for fact in profile.facts if fact.section != Section.CONTACT]
    previous = None
    for fact in facts:
        if fact.section != previous and fact.section in SECTION_TITLES:
            document.add_heading(SECTION_TITLES[fact.section], level=1)
        paragraph = document.add_paragraph()
        run = paragraph.add_run(fact.text)
        if fact.section in {Section.SKILL, Section.EXPERIENCE, Section.PROJECT} and (fact.id in selected or fact.section == emphasis):
            run.bold = True
        previous = fact.section
    result = BytesIO()
    document.save(result)
    result.seek(0)
    return result
