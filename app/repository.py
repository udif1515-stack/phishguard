"""Persist only fixed rule metadata and numeric assessment results."""

from datetime import UTC

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .detector.models import Rule
from .models import Indicator, Scan

DESCRIPTIONS = {
    Rule.IMPERSONATION: "The sender domain resembles a trusted domain but is outside it.",
    Rule.EXECUTABLE: "An attachment has a potentially executable extension or MIME type.",
    Rule.URGENT: "The message uses urgency or time pressure.",
    Rule.PASSWORD: "The message requests a password.",
    Rule.MISMATCH: "A displayed link and its destination use different hosts.",
    Rule.IP: "A link uses an IP address as its host.",
    Rule.TLD: "A link uses an unusual domain extension.",
}
RULES = {rule.label: rule for rule in Rule}
LEVELS = ("Low", "Medium", "High", "Critical")


def save_scan(engine, input_type, result):
    scan = Scan(
        input_type=input_type,
        risk_score=result["risk_score"],
        risk_level=result["risk_level"],
        processing_time_ms=result["duration_ms"],
    )
    # Never copy the live explanation, which may depend on the email.
    for finding in result["indicators"]:
        rule = RULES[finding["rule"]]
        scan.indicators.append(Indicator(
            rule_id=rule.name, category=rule.category,
            description=DESCRIPTIONS[rule], points=rule.points,
        ))
    with Session(engine) as session, session.begin():
        session.add(scan)
        session.flush()
        scan_id = scan.id
    return scan_id


def _summary(scan):
    created = scan.created_at
    # SQLite returns naive timestamps. All writes originate in UTC.
    if created.tzinfo is None:
        created = created.replace(tzinfo=UTC)
    return {
        "id": scan.id,
        "created_at": created.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "input_type": scan.input_type,
        "risk_score": scan.risk_score,
        "risk_level": scan.risk_level,
        "processing_time_ms": scan.processing_time_ms,
    }


def history(engine, page, per_page):
    query = (select(Scan).order_by(Scan.created_at.desc(), Scan.id.desc())
             .offset((page - 1) * per_page).limit(per_page))
    with Session(engine) as session:
        return {
            "page": page,
            "per_page": per_page,
            "total": session.scalar(select(func.count(Scan.id))),
            "scans": [_summary(scan) for scan in session.scalars(query)],
        }


def get_scan(engine, scan_id):
    with Session(engine) as session:
        scan = session.get(Scan, scan_id)
        if scan is None:
            return None
        return {
            **_summary(scan),
            "indicators": [
                {
                    "rule_id": item.rule_id,
                    "rule": Rule[item.rule_id].label,
                    "category": item.category,
                    "description": item.description,
                    "points": item.points,
                } for item in scan.indicators
            ],
        }


def stats(engine):
    counts = [func.count().filter(Scan.risk_level == level) for level in LEVELS]
    with Session(engine) as session:
        total, average, *values = session.execute(
            select(func.count(Scan.id), func.avg(Scan.processing_time_ms), *counts)
        ).one()
    return {
        "total_scans": total,
        "risk_counts": dict(zip(LEVELS, values)),
        "average_processing_time_ms": round(average, 3) if average is not None else None,
    }
