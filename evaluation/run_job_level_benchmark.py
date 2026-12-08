"""Replay scripted level evidence, scope and abstention cases."""

from collections import Counter
from json import dumps, loads
from pathlib import Path

from jobfit.job_levels import JobLevel, classify_level

CASES = Path(__file__).with_name("job_level_cases.json")


def benchmark():
    fixture = loads(CASES.read_text(encoding="utf-8"))
    if fixture["version"] != 1:
        raise ValueError("Unsupported job level benchmark format.")
    by_source = Counter()
    failures = []
    for case in fixture["cases"]:
        title, description = case["title"], case.get("description", "")
        override = JobLevel(case["override"]) if "override" in case else None
        result = classify_level(title, description, override)
        by_source[result.source] += 1
        actual = result.id, result.source, result.track
        expected = case["level"], case["source"], case.get("track", "unknown")
        evidence_valid = (all(quote == title or quote in description for quote in result.evidence)
                          and all(quote in description for quote in result.track_evidence)
                          and (result.source != "scope" or len(result.evidence) == 2))
        if actual != expected or not evidence_valid:
            failures.append({"id": case["id"], "expected": expected, "actual": actual, "evidence_valid": evidence_valid})
    return {"cases": len(fixture["cases"]), "by_source": dict(by_source), "failures": failures}


if __name__ == "__main__":
    results = benchmark()
    print(dumps(results, indent=2))
    raise SystemExit(bool(results["failures"]))
