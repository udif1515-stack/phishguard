import json
import socket
from pathlib import Path

import pytest

from app.detector import scan_email, scan_file
from app.detector.models import Check, Rule
from app.detector.scoring import risk_level, score_checks

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


@pytest.mark.parametrize("score, expected", [
    (0, "Low"), (15, "Low"), (16, "Medium"), (39, "Medium"),
    (40, "High"), (69, "High"), (70, "Critical"), (100, "Critical"),
])
def test_risk_boundaries(score, expected):
    assert risk_level(score) == expected


def test_repeated_findings_award_points_once():
    checks = [Check(Rule.IP, "First address"), Check(Rule.IP, "Second address"), Check(Rule.IP)]
    result = score_checks(checks)
    assert result["risk_score"] == 10
    assert len(result["indicators"]) == 1
    assert result["checks_performed"] == ["IP-based URL"]


def test_all_rules_with_duplicates():
    result = scan_email("""From: sender@acne.example
Subject: Urgent! Act now!
Content-Type: multipart/mixed; boundary=demo

--demo
Content-Type: text/html

<p>Enter your password immediately. Please send your password!</p>
<a href="https://192.0.2.1">example.org</a>
<a href="http://[2001:db8::1]">example.org</a>
<a href="https://lab.invalid/">More information</a>
--demo
Content-Disposition: attachment; filename="placeholder.exe"

Text only.
--demo
Content-Type: application/x-msdownload

Text only.
--demo--
""", "eml")
    assert result["risk_score"] == 100
    assert result["risk_level"] == "Critical"
    assert {item["rule"]: item["points"] for item in result["indicators"]} == {
        "Sender domain impersonation": 25,
        "Executable attachment": 20,
        "Urgent wording": 15,
        "Password request": 15,
        "Link destination mismatch": 10,
        "IP-based URL": 10,
        "Unusual domain extension": 5,
    }
    assert all(item["category"] and item["explanation"] for item in result["indicators"])
    assert len(result["checks_performed"]) == 7
    assert not result["checks_unavailable"]


@pytest.mark.parametrize("name, score, level", [
    ("legitimate.txt", 0, "Low"),
    ("low_risk.txt", 20, "Medium"),
    ("impersonation.txt", 25, "Medium"),
    ("password_request.txt", 15, "Low"),
    ("ip_url.txt", 10, "Low"),
    ("link_mismatch.eml", 10, "Low"),
    ("attachment.eml", 20, "Medium"),
    ("high_risk.eml", 65, "High"),
])
def test_sample(name, score, level, monkeypatch):
    def reject_network(*args, **kwargs):
        pytest.fail("A local scan tried to use the network")

    monkeypatch.setattr(socket, "getaddrinfo", reject_network)
    monkeypatch.setattr(socket, "socket", reject_network)
    result = scan_file(SAMPLES / name)
    assert json.loads(json.dumps(result)) == result
    assert result["risk_score"] == score
    assert result["risk_level"] == level
    assert result["duration_ms"] >= 0
    assert len(result["checks_performed"]) + len(result["checks_unavailable"]) == 7
