"""Data shared by the parser, analyzers and scoring engine."""

from dataclasses import dataclass, field
from enum import Enum


@dataclass(frozen=True)
class Config:
    legitimate_domains: tuple[str, ...] = (
        "acme.example", "example.com", "example.org", "example.net",
    )
    unusual_tlds: tuple[str, ...] = ("xyz", "top", "zip", "click", "invalid")


@dataclass(frozen=True)
class Attachment:
    filename: str | None
    mime_type: str
    extension: str


@dataclass(frozen=True)
class Link:
    text: str
    destination: str


@dataclass
class ParsedEmail:
    sender_address: str | None = None
    display_name: str | None = None
    subject: str = ""
    plain_text: str = ""
    html: str = ""
    html_text: str = ""
    urls: list[str] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    attachments: list[Attachment] = field(default_factory=list)
    attachment_metadata_available: bool = False
    warnings: list[str] = field(default_factory=list)


class Rule(Enum):
    IMPERSONATION = ("Sender domain impersonation", "Sender", 25)
    EXECUTABLE = ("Executable attachment", "Attachment", 20)
    URGENT = ("Urgent wording", "Content", 15)
    PASSWORD = ("Password request", "Content", 15)
    MISMATCH = ("Link destination mismatch", "URL", 10)
    IP = ("IP-based URL", "URL", 10)
    TLD = ("Unusual domain extension", "URL", 5)

    def __init__(self, label: str, category: str, points: int):
        self.label = label
        self.category = category
        self.points = points


@dataclass(frozen=True)
class Check:
    rule: Rule
    finding: str | None = None
    unavailable: str | None = None
