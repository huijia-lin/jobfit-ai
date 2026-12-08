"""Evaluate exact span retention and removal against synthetic labels."""

from collections import Counter
from json import loads
from pathlib import Path

from .posting_cleanup import remove_boilerplate

CASES = Path(__file__).with_name("job_boilerplate_cases.json")


def audit_cleaner() -> dict:
    fixture = loads(CASES.read_text(encoding="utf-8"))
    if fixture["version"] != 1:
        raise ValueError("Unsupported boilerplate fixture version.")
    correctly_removed = false_removals = missed_noise = kept_quotes = lost_quotes = 0
    examples = []
    for case in fixture["cases"]:
        result = remove_boilerplate(case["text"])
        actual = Counter(item.quote for item in result.removed)
        expected = Counter(case["noise"])
        correctly_removed += (actual & expected).total()
        false_removals += (actual - expected).total()
        missed = list((expected - actual).elements())
        missed_noise += len(missed)
        kept_quotes += sum(quote in result.text for quote in case["keep"])
        lost = [quote for quote in case["keep"] if quote not in result.text]
        lost_quotes += len(lost)
        for span in result.removed:
            if case["text"][span.start:span.end] != span.quote:
                raise ValueError("Removed boilerplate did not match the original source span.")
        if missed or lost or actual - expected:
            examples.append({"id": case["id"], "missed_noise": missed, "lost_quotes": lost,
                             "false_removals": list((actual - expected).elements())})
    return {"cases": len(fixture["cases"]), "removed_noise": correctly_removed,
            "missed_noise": missed_noise, "false_removals": false_removals,
            "kept_quotes": kept_quotes, "lost_quotes": lost_quotes, "examples": examples}
