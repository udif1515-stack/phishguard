"""Local scan entry points shared by the CLI and Flask API."""

from pathlib import Path
from time import perf_counter
from typing import BinaryIO

from . import attachment_analyzer, content_analyzer, sender_analyzer, url_analyzer
from .email_parser import MAX_BYTES, MessageTooLarge, ScanError, parse_email
from .models import Config
from .scoring import score_checks


class UnsupportedFileType(ScanError):
    """The filename does not select a supported parser."""


class EmptyMessage(ScanError):
    """The supplied input has no message content."""


def validate_message(data: bytes) -> None:
    """Validate submitted files and web text before attempting a scan."""
    if len(data) > MAX_BYTES:
        raise MessageTooLarge("Message exceeds 1 MiB.")
    if not data.decode("utf-8-sig", errors="replace").strip():
        raise EmptyMessage("The message is empty.")
    if b"\x00" in data:
        raise ScanError("Expected a text message without null bytes.")


def scan_email(data: bytes | str, format: str = "txt", config: Config = Config()) -> dict:
    started = perf_counter()
    message = parse_email(data, format)
    checks = [
        attachment_analyzer.analyze(message),
        sender_analyzer.analyze(message, config),
        *content_analyzer.analyze(message),
        *url_analyzer.analyze(message, config),
    ]
    result = score_checks(checks)
    result["warnings"] = list(dict.fromkeys(message.warnings))
    result["duration_ms"] = round((perf_counter() - started) * 1000, 3)
    return result


def scan_file(
    path: str | Path, config: Config = Config(), *, stream: BinaryIO | None = None
) -> dict:
    """With an upload stream, use the name only to select the parser."""
    path = Path(path)
    extension = path.suffix.lower()
    if extension not in {".txt", ".eml"}:
        raise UnsupportedFileType("Choose a .txt or .eml file.")
    if stream is not None:
        data = stream.read(MAX_BYTES + 1)
    else:
        if not path.is_file():
            raise ScanError("Expected a readable local file.")
        with path.open("rb") as source:
            data = source.read(MAX_BYTES + 1)
    validate_message(data)
    return scan_email(data, extension[1:], config)
