import pytest

from app.detector import Config, scan_email


@pytest.mark.parametrize("metadata", [
    'Content-Disposition: attachment; filename="invoice.pdf.EXE"',
    'Content-Type: application/octet-stream; name="test.cmd"',
    'Content-Disposition: inline; filename="test.ps1"',
    'Content-Type: application/x-msdownload',
    'Content-Type: application/x-executable\nContent-Disposition: attachment; filename="notes.txt"',
])
def test_executable_metadata(metadata):
    result = scan_email(f"{metadata}\n\nPlaceholder only.", "eml")
    assert result["risk_score"] == 20
    assert result["indicators"][0]["category"] == "Attachment"


@pytest.mark.parametrize("filename", ["plan.pdf", "demo.exe.txt", "executive.docx", "myjs"])
def test_ordinary_attachment(filename):
    raw = f'Content-Disposition: attachment; filename="{filename}"\n\nEnter your password'
    assert scan_email(raw, "eml")["risk_score"] == 0


@pytest.mark.parametrize("domain, points", [
    ("ACME.EXAMPLE", 0), ("news.uk.acme.example", 0), ("notacme.example", 0),
    ("acme.example.training.test", 25), ("mail.acme.example.training.test", 25),
    ("acne.example", 25), ("acm.example", 25), ("acmee.example", 25),
    ("mail.amce.example", 25), ("acme.example.org", 0),
])
def test_sender_label_boundaries_and_edits(domain, points):
    result = scan_email(f"From: Person <sender@{domain}>\n\nHello")
    assert result["risk_score"] == points


def test_configuration_overrides():
    data = "From: Person <sender@d3mo.test>\n\nhttps://team.example/"
    assert scan_email(data)["risk_score"] == 0
    config = Config(legitimate_domains=("Demo.Test.",), unusual_tlds=(".EXAMPLE",))
    assert scan_email(data, config=config)["risk_score"] == 30


@pytest.mark.parametrize("body", [
    "Send us your password.", "Please reply with your current password.",
    "Please reply to this email with your password.", "Provide your username and password.",
    "What is your password?", "We need your password.", "Enter\n your password",
    "<p>Provide <strong>your</strong> account password.</p>",
])
def test_password_requests(body):
    assert scan_email(body)["risk_score"] == 15


@pytest.mark.parametrize("body", [
    "Your password was changed.", "Password reset instructions",
    "Do not share your password.", "Never send us your password.",
    "We won't ask you to provide your password.", "Don’t enter your password.",
    "Please reset your password.", "This is our password policy.",
    "Please provide your password reset code.", "This is not urgent.",
    "<script>Send us your password</script><p>Minutes</p><style>Urgent</style>",
])
def test_password_false_positives(body):
    assert scan_email(body)["risk_score"] == 0


@pytest.mark.parametrize("body", [
    "Act now!", "Final warning", "Complete this within 24 hours.",
    "Your account will be suspended.", "Subject: Urgent\n\nHello",
])
def test_pressure(body):
    assert scan_email(body)["risk_score"] == 15


@pytest.mark.parametrize("label, destination, points", [
    ("View document", "https://example.org/", 0),
    ("report.pdf", "https://example.org/", 0),
    ("Open example.org now", "https://example.net/", 0),
    ("example.org", "https://www.EXAMPLE.org/path", 0),
    ("https://example.org/a", "https://example.org/b", 0),
    ("<b>example.org</b>", "//example.net/report", 10),
    ("example.org", "https://example.org.other.test", 10),
    ("https://example.org", "https://example.org@example.net/", 10),
    ("example.org", "mailto:person@example.net", 0),
])
def test_html_mismatch(label, destination, points):
    result = scan_email(f'<a href="{destination}">{label}</a>')
    assert result["risk_score"] == points


@pytest.mark.parametrize("url, points", [
    ("http://192.0.2.1:8080/path", 10),
    ("https://[2001:db8::1]", 10),
    ("Subject: Review http://192.0.2.1", 10),
    ('<a href="//[2001:db8::2]/">File</a>', 10),
    ("https://example.org/path/192.0.2.1", 0),
    ("https://192.0.2.1.example.org", 0),
    ("https://192.0.2.1@example.org", 0),
    ("https://assets.invalid/path", 5),
    ("https://invalid.example.org/file.invalid", 0),
])
def test_host_checks(url, points):
    assert scan_email(url)["risk_score"] == points
