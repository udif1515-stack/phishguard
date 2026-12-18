"""Bounded, local extraction from message bytes or pasted text."""

import re
from email import policy
from email.errors import MessageError
from email.message import EmailMessage
from email.parser import BytesParser
from html.parser import HTMLParser

from .models import Attachment, Link, ParsedEmail

MAX_BYTES = 1_048_576
MAX_PARTS = 64
MAX_HEADER = 4096
MAX_HEADERS = 512
MAX_TAGS = 2000
MAX_URLS = 250
MAX_URL_LENGTH = 2048
WEB_URL = re.compile(r"""(?i)\b(?:https?://|www\.)[^\s<>"']+""")
HEADER = re.compile(rb"^[A-Za-z0-9-]+:")
TEXT_HEADER = re.compile(r"^(from|subject|to|date|cc|reply-to):", re.I)
HTML_HINT = re.compile(r"<(?:html|body|a|p|div|table|span|br|h[1-6])(?:\s|/?>)", re.I)


class ScanError(ValueError):
    """A message cannot be scanned within the supported limits."""


class MessageTooLarge(ScanError):
    """The encoded message exceeds the byte limit."""


def _add_url(result: ParsedEmail, url: str) -> None:
    if len(result.urls) >= MAX_URLS or len(url) > MAX_URL_LENGTH:
        raise ScanError("Message exceeds URL count or length limits.")
    result.urls.append(url)


class _Markup(HTMLParser):
    def __init__(self, result: ParsedEmail):
        super().__init__()
        self.result = result
        self.text: list[str] = []
        self.hidden = False
        self.href = ""
        self.start = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden = True
        elif tag == "a":
            self._finish_link()
            self.href = (dict(attrs).get("href") or "").strip()
            self.start = len(self.text)
            if self.href:
                _add_url(self.result, self.href)
        elif tag in ("br", "p", "div", "li", "tr"):
            self.text.append(" ")

    def handle_data(self, data):
        if not self.hidden:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = False
        elif tag == "a":
            self._finish_link()
        elif tag in ("p", "div", "li", "td"):
            self.text.append(" ")

    def _finish_link(self):
        if self.href:
            label = "".join(self.text[self.start:]).strip()
            self.result.links.append(Link(label, self.href))
            self.href = ""

    def close(self):
        super().close()
        self._finish_link()
        self.result.html_text = "".join(self.text)


def _extract_links(result: ParsedEmail) -> None:
    if result.html:
        if result.html.count("<") > MAX_TAGS:
            raise ScanError("Too many HTML markup tokens.")
        parser = _Markup(result)
        parser.feed(result.html)
        parser.close()
    for text in (result.subject, result.plain_text, result.html_text):
        for match in WEB_URL.finditer(text):
            url = match.group().rstrip(".,;:!?)")
            if url.endswith("]") and "[" not in url:
                url = url[:-1]
            _add_url(result, url)
    result.urls = list(dict.fromkeys(result.urls))


def _check_headers(data: bytes) -> None:
    # Bound folded headers before the email library tries to decode them.
    size = 0
    count = 0
    for line in data.splitlines():
        if HEADER.match(line):
            count += 1
            if count > MAX_HEADERS:
                raise ScanError("Too many header-like fields.")
            size = len(line)
        elif size and line.startswith((b" ", b"\t")):
            size += len(line)
        else:
            size = 0
        if size > MAX_HEADER:
            raise ScanError("Header field exceeds 4096 bytes.")


def _parse_mime(data: bytes) -> EmailMessage:
    _check_headers(data)
    count = 0

    def new_part(**kwargs):
        nonlocal count
        count += 1
        if count > MAX_PARTS:
            raise ScanError("Too many MIME parts, including nested messages.")
        return EmailMessage(**kwargs)

    return BytesParser(_class=new_part, policy=policy.default).parsebytes(data)


def _headers(message: EmailMessage, result: ParsedEmail) -> None:
    result.subject = str(message.get("Subject", ""))
    try:
        senders = message.get_all("From", [])
        if len(senders) != 1 or len(senders[0].addresses) != 1:
            return
        address = senders[0].addresses[0]
        if address.domain and address.username:
            result.sender_address = address.addr_spec
            result.display_name = address.display_name or None
    except (ValueError, IndexError, MessageError, RecursionError):
        result.warnings.append("Malformed sender header.")


def _parse_text(data: bytes, result: ParsedEmail) -> None:
    lines = data.decode("utf-8-sig", errors="replace").lstrip().splitlines()
    headers = []
    for line in lines:
        if not TEXT_HEADER.match(line):
            break
        headers.append(line)
    if headers:
        _headers(_parse_mime("\n".join(headers).encode()), result)
    body = "\n".join(lines[len(headers):]).strip()
    if HTML_HINT.search(body):
        result.html = body
    else:
        result.plain_text = body


def _read_part(part: EmailMessage, result: ParsedEmail) -> None:
    filename = part.get_filename()
    mime_type = part.get_content_type().lower()
    if filename or part.get_content_disposition() == "attachment" or (
        not part.is_multipart() and part.get_content_maintype() not in {"text", "multipart"}
    ):
        name = (filename or "").rstrip(" .").lower()
        extension = "." + name.rsplit(".", 1)[1] if "." in name else ""
        result.attachments.append(Attachment(filename, mime_type, extension))
        if not filename and (not part.get("Content-Type") or mime_type == "application/octet-stream"):
            result.attachment_metadata_available = False
    elif part.is_multipart():
        for child in part.iter_parts():
            _read_part(child, result)
    elif mime_type in ("text/plain", "text/html"):
        payload = part.get_payload(decode=True) or b""
        try:
            body = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        except (LookupError, UnicodeError, ValueError):
            result.warnings.append("Unknown body encoding. Used UTF-8 replacement decoding.")
            body = payload.decode("utf-8", errors="replace")
        if mime_type == "text/html" or (not part.get("Content-Type") and HTML_HINT.search(body)):
            result.html += body + "\n"
        else:
            result.plain_text += body + "\n"
    if part.defects:
        result.attachment_metadata_available = False
        result.warnings.append("Malformed MIME structure. Some fields may be missing.")


def parse_email(data: bytes | str, format: str = "txt") -> ParsedEmail:
    if format not in {"txt", "eml"}:
        raise ScanError("Expected txt or eml input.")
    if len(data) > MAX_BYTES:
        raise MessageTooLarge("Message exceeds 1 MiB.")
    if isinstance(data, str):
        data = data.encode("utf-8", errors="replace")
    if len(data) > MAX_BYTES:
        raise MessageTooLarge("Message exceeds 1 MiB.")

    result = ParsedEmail()
    try:
        if format == "eml":
            message = _parse_mime(data)
            if not message.keys():
                raise ScanError("Expected an EML message with headers.")
            _headers(message, result)
            result.attachment_metadata_available = True
            _read_part(message, result)
        else:
            _parse_text(data, result)
        _extract_links(result)
    except ScanError:
        raise
    except (MessageError, ValueError, IndexError, KeyError, RecursionError,
            AssertionError, TypeError, OverflowError) as error:
        raise ScanError("Malformed message. Unable to extract fields reliably.") from error
    return result
