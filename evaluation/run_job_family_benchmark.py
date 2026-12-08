"""Replay synthetic job family cases and verify exact classification evidence."""

from collections import Counter
from json import dumps, loads
from pathlib import Path

from jobfit.job_families import JobFamily, classify_family

CASES = Path(__file__).with_name("job_family_cases.json")


def benchmark():
    fixture = loads(CASES.read_text(encoding="utf-8"))
    if fixture["version"] != 1:
        raise ValueError("Unsupported job family benchmark format.")
    sources = Counter()
    abstentions = 0
    failures = []
    for case in fixture["cases"]:
        title, description = case["title"], case.get("description", "")
        override = JobFamily(case["override"]) if "override" in case else None
        result = classify_family(title, description, override)
        sources[result.source] += 1
        abstentions += result.source == "unknown"
        expected = case["family"], case["source"]
        evidence_valid = {
            "title": result.evidence == (title,),
            "description": len(result.evidence) == 2 and all(quote in description for quote in result.evidence),
            "manual": not result.evidence,
            "unknown": not result.evidence,
        }[result.source]
        if (result.id, result.source) != expected or not evidence_valid:
            failures.append({"case": case["id"], "expected": expected, "family": result.id,
                             "source": result.source, "valid_evidence": evidence_valid})
    return {"cases": len(fixture["cases"]), "by_source": dict(sources), "automatic_abstentions": abstentions,
            "failures": failures}


if __name__ == "__main__":
    results = benchmark()
    print(dumps(results, indent=2))
    raise SystemExit(bool(results["failures"]))
