import pytest

from app.detector import ScanError, parse_email, scan_email
from app.detector.email_parser import (
    MAX_BYTES, MAX_HEADER, MAX_HEADERS, MAX_PARTS, MAX_TAGS, MAX_URLS,
)
from app.detector.models import Attachment, Link


def test_txt_with_optional_headers_and_no_blank_separator():
    message = parse_email(b"\xef\xbb\xbfFrom: Ravi <ravi@example.org>\r\nSubject: Plans\r\nHello")
    assert message.sender_address == "ravi@example.org"
    assert message.display_name == "Ravi"
    assert message.subject == "Plans"
    assert message.plain_text == "Hello"
    assert not message.attachment_metadata_available


def test_multipart_decoding_and_attachment_isolation():
    message = parse_email(b"""From: =?utf-8?q?Zo=C3=AB?= <zoe@example.org>
Subject: =?utf-8?q?Caf=C3=A9?=
MIME-Version: 1.0
Content-Type: multipart/mixed; boundary=outer

--outer
Content-Type: multipart/alternative; boundary=inner

--inner
Content-Type: text/plain; charset=utf-8
Content-Transfer-Encoding: base64

SGVsbG8=
--inner
Content-Type: text/html
Content-Transfer-Encoding: quoted-printable

<p><a href=3D"https://example.org/path?a=3D1&amp;b=3D2"><b>See</b> more</a></p>
--inner--
--outer
Content-Type: text/plain
Content-Disposition: attachment;
 filename*=utf-8''notes%20one.TXT

Enter your password immediately. https://192.0.2.1
--outer--
""", "eml")
    assert message.display_name == "Zoë"
    assert message.subject == "Café"
    assert message.plain_text.strip() == "Hello"
    assert "<p>" in message.html
    assert message.html_text.strip() == "See more"
    assert message.urls == ["https://example.org/path?a=1&b=2"]
    assert message.links == [Link("See more", message.urls[0])]
    assert message.attachments == [Attachment("notes one.TXT", "text/plain", ".txt")]
    assert message.attachment_metadata_available


def test_pasted_text_with_no_metadata():
    result = scan_email("Our meeting starts at noon.")
    assert result["risk_score"] == 0
    assert set(result["checks_unavailable"]) == {
        "Executable attachment", "Sender domain impersonation", "Link destination mismatch",
    }
    assert set(result["checks_performed"]) == {
        "Password request", "IP-based URL", "Unusual domain extension", "Urgent wording",
    }


def test_empty_message_cannot_support_any_check():
    result = scan_email("")
    assert len(result["checks_unavailable"]) == 7
    assert result["checks_performed"] == []
    assert "heuristic" in result["assessment"].lower()


def test_unknown_charset_and_invalid_bytes():
    result = scan_email(b"Content-Type: text/plain; charset=missing-charset\n\n\xffAct now!", "eml")
    assert result["risk_score"] == 15
    assert result["warnings"]


def test_malformed_mime_reports_incomplete_metadata():
    result = scan_email(b"Content-Type: multipart/mixed; boundary=lost\n\nbroken", "eml")
    assert "Executable attachment" in result["checks_unavailable"]
    assert result["warnings"]


def test_attachment_with_no_filename_or_specific_type():
    result = scan_email("Content-Disposition: attachment\n\nPlaceholder", "eml")
    assert "Executable attachment" in result["checks_unavailable"]


@pytest.mark.parametrize("sender", ["broken", "broken@", "", "abc@example.org, b@example.net"])
def test_unusable_sender(sender):
    result = scan_email(f"From: {sender}\n\nPlease provide your password.", "eml")
    assert "Sender domain impersonation" in result["checks_unavailable"]
    assert result["risk_score"] == 15


def test_malformed_url_and_unclosed_markup():
    result = scan_email('<a href="http://[broken">example.org')
    assert result["risk_score"] == 0


def test_eml_with_html_but_no_declared_content_type():
    result = scan_email('Subject: Demo\n\n<a href="https://example.org">example.net</a>', "eml")
    assert result["risk_score"] == 10


@pytest.mark.parametrize("data, kind", [
    (b"x" * (MAX_BYTES + 1), "txt"),
    ("é" * (MAX_BYTES // 2 + 1), "txt"),
    ("Subject: short\n " + "x" * MAX_HEADER, "eml"),
    ("X-Field: value\n" * (MAX_HEADERS + 1), "eml"),
    ("Content-Type: message/rfc822\n\n" * MAX_PARTS, "eml"),
    ("<p>" * (MAX_TAGS + 1), "txt"),
    ("https://example.org " * (MAX_URLS + 1), "txt"),
    ("https://example.org/" + "x" * 2048, "txt"),
    ("hello", "pdf"),
])
def test_reject_unsupported_or_excessive_input(data, kind):
    with pytest.raises(ScanError):
        parse_email(data, kind)
