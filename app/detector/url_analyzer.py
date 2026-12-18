"""Compare HTTP(S) hosts locally. No DNS, redirects or HTTP requests."""

import re
from ipaddress import ip_address
from urllib.parse import urlsplit

from .models import Check, Config, ParsedEmail, Rule

LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
FILE_LABELS = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".txt", ".png", ".jpg")


def _is_ip(host: str) -> bool:
    try:
        ip_address(host)
        return True
    except ValueError:
        return False


def normalize_host(value: str) -> str:
    host = value.strip().lower().removesuffix(".")
    if not host or len(host) > 253:
        return ""
    if _is_ip(host):
        return str(ip_address(host))
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        return ""
    if "." in host and all(LABEL.fullmatch(label) for label in host.split(".")):
        return host
    return ""


def _host(value: str, *, displayed: bool = False) -> str:
    value = value.strip()
    if not value or len(value) > 2048 or any(ch.isspace() for ch in value):
        return ""
    if not value.lower().startswith(("http://", "https://", "//")):
        if displayed and value.lower().endswith(FILE_LABELS) and value.count(".") == 1:
            return ""
        if not displayed and not value.lower().startswith("www."):
            return ""
        value = "//" + value
    try:
        parts = urlsplit(value)
        if displayed and parts.username is not None:
            return ""
        return normalize_host(parts.hostname or "")
    except ValueError:
        return ""


def analyze(message: ParsedEmail, config: Config) -> list[Check]:
    hosts = {host for url in message.urls if (host := _host(url))}
    tlds = {tld.lower().lstrip(".") for tld in config.unusual_tlds}
    mismatch = Check(Rule.MISMATCH)
    if not message.html:
        mismatch = Check(Rule.MISMATCH, unavailable="No HTML link markup.")
    for link in message.links:
        shown = _host(link.text, displayed=True)
        target = _host(link.destination)
        if shown and target and shown.removeprefix("www.") != target.removeprefix("www."):
            mismatch = Check(Rule.MISMATCH, "A link displays a different host from its destination.")
            break

    if not (message.plain_text.strip() or message.html_text.strip() or hosts):
        return [
            mismatch,
            Check(Rule.IP, unavailable="No usable message body or link."),
            Check(Rule.TLD, unavailable="No usable message body or link."),
        ]
    has_ip = any(_is_ip(host) for host in hosts)
    unusual = any(host.rsplit(".", 1)[-1] in tlds for host in hosts if not _is_ip(host))
    return [
        mismatch,
        Check(Rule.IP, "A URL uses a literal IP address as its host." if has_ip else None),
        Check(Rule.TLD, "A URL uses a configured unusual domain extension." if unusual else None),
    ]
