"""Run the deterministic screening benchmark against hand-labeled synthetic jobs."""

import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from jobfit.analysis_service import JobAnalyzer
from jobfit.markets import MarketPreferences
from jobfit.matching import sponsorship
from jobfit.models import Evidence, Job, Profile, ScreeningPolicy
from jobfit.screening import LOCAL_PROMPT_VERSION, screen

CORPUS = Path(__file__).with_name("screening_cases.json")


def benchmark():
    corpus = json.loads(CORPUS.read_text(encoding="utf-8"))
    facts = [Evidence(id=uuid5(NAMESPACE_URL, f"jobfit.synthetic.screening/{index}"), **fact)
             for index, fact in enumerate(corpus["profile"])]
    evidence_ids = {fact.id for fact in facts}
    cases = corpus["cases"]
    totals = dict(quote_type_tp=0, quote_type_fp=0, quote_type_fn=0, evidence_valid=0, evidence_total=0,
                  eligibility_correct=0, sponsorship_correct=0, decision_correct=0, score_correct=0, repeat_identical=0)
    failures = []
    for case in cases:
        profile = Profile(revision=uuid5(NAMESPACE_URL, case["id"]), facts=facts,
                          needs_sponsorship=case.get("sponsorship_need", "no"))
        job = Job(title="Synthetic Reporting Analyst", description=case["description"])
        prefs = MarketPreferences(**case.get("preferences", {}))

        def evaluate():
            return screen(job, profile, JobAnalyzer.local_findings(job, profile), sponsorship(job.description),
                          ScreeningPolicy(), prefs, model="local", prompt=LOCAL_PROMPT_VERSION)

        result = evaluate()
        observed = {(item.quote, item.importance) for item in result.requirements}
        expected = {tuple(pair) for pair in case["requirements"]}
        totals["quote_type_tp"] += len(observed & expected)
        totals["quote_type_fp"] += len(observed - expected)
        totals["quote_type_fn"] += len(expected - observed)
        if observed != expected:
            failures.append({"case": case["id"], "unexpected": sorted(observed - expected), "missing": sorted(expected - observed)})
        for item in result.requirements:
            totals["evidence_total"] += 1
            valid = item.quote in job.description and set(item.evidence_ids).issubset(evidence_ids)
            totals["evidence_valid"] += valid
            if not valid:
                failures.append({"case": case["id"], "invalid_evidence": item.id})
        for name, observed_value, expected_value in (
            ("eligibility", result.eligibility, case["eligibility"]),
            ("sponsorship", result.sponsorship, case["sponsorship"]),
            ("decision", result.recommendation, case["recommendation"]),
            ("score", result.score, case["score"]),
            ("repeat_identical", evaluate() == result, True),
        ):
            key = name if name == "repeat_identical" else f"{name}_correct"
            totals[key] += observed_value == expected_value
            if observed_value != expected_value:
                failures.append({"case": case["id"], "metric": name, "expected": expected_value, "observed": observed_value})
    return {"cases": len(cases), **totals, "failures": failures}


if __name__ == "__main__":
    report = benchmark()
    print(json.dumps(report, indent=2))
    raise SystemExit(bool(report["failures"]))
