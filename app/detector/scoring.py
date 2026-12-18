"""One award per rule, independent of the number of occurrences."""

from collections.abc import Iterable

from .models import Check, Rule


def risk_level(score: int) -> str:
    if not 0 <= score <= 100:
        raise ValueError("Score must be between 0 and 100.")
    if score <= 15:
        return "Low"
    if score <= 39:
        return "Medium"
    if score <= 69:
        return "High"
    return "Critical"


def score_checks(checks: Iterable[Check]) -> dict:
    findings = {}
    performed = set()
    missing = {}
    for check in checks:
        if check.unavailable:
            missing[check.rule] = check.unavailable
            continue
        performed.add(check.rule)
        if check.finding:
            findings.setdefault(check.rule, check.finding)

    indicators = [
        {
            "rule": rule.label,
            "category": rule.category,
            "points": rule.points,
            "explanation": findings[rule],
        }
        for rule in Rule if rule in findings
    ]
    score = sum(item["points"] for item in indicators)
    return {
        "risk_score": score,
        "risk_level": risk_level(score),
        "assessment": "Heuristic risk assessment. The score does not measure probability or establish safety.",
        "indicators": indicators,
        "checks_performed": [rule.label for rule in Rule if rule in performed],
        "checks_unavailable": {
            rule.label: missing[rule] for rule in Rule if rule in missing and rule not in performed
        },
    }
