import json
import sys
from pathlib import Path

from docx import Document

ROOT = Path(__file__).resolve().parent


def write_resume(path: Path):
    data = json.loads((ROOT / "synthetic_cases.json").read_text(encoding="utf-8"))
    document = Document()
    section = ""
    for fact in data["profile"]:
        if fact["section"] != section and fact["section"] != "contact":
            label = {"experience": "Experience", "project": "Projects", "skill": "Skills"}[fact["section"]]
            document.add_heading(label, level=1)
        section = fact["section"]
        document.add_paragraph(fact["text"])
    document.save(path)


if __name__ == "__main__":
    write_resume(Path(sys.argv[1]))
