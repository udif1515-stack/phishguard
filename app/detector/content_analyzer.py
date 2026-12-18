"""English phrase rules for the subject and readable body text."""

import re

from .models import Check, ParsedEmail, Rule

PASSWORD_REQUEST = re.compile(
    r"\b(?:enter|provide|send|share|submit|supply|confirm|verify|type|disclose|"
    r"re-enter|reenter|give|tell|email|forward|"
    r"(?:reply|respond)(?: to this (?:email|message))? with)"
    r" (?:(?:us|me|them) )?(?:(?:your|the|a) )?(?:username and (?:your )?)?"
    r"(?:(?:current|new|account|email|login|existing|old) ){0,2}passwords?\b"
    r"|\bwhat(?:'s| is) your (?:current )?password\b"
    r"|\bwe (?:need|require) your password\b",
    re.IGNORECASE,
)
PASSWORD_MODIFIER = re.compile(r" (?:reset|policy|hint|manager|requirements?|expiry)\b", re.I)
NEGATED = re.compile(
    r"\b(?:never|not|don't|won't|shouldn't|cannot|avoid|refuse to|no need to)"
    r"(?:\s+[\w'-]+){0,6}\s*$", re.IGNORECASE,
)
URGENT = re.compile(
    r"\b(?:urgent(?:ly)?|immediately|act now|right away|final (?:notice|warning)|"
    r"immediate (?:action|attention|response)|as soon as possible|"
    r"within (?:the next )?\d{1,3} (?:minutes?|hours?)|"
    r"(?:account|access) (?:will be |is about to be )(?:suspended|disabled|locked))\b",
    re.IGNORECASE,
)


def _matches(pattern: re.Pattern, text: str, exclude_suffix: re.Pattern | None = None) -> bool:
    for match in pattern.finditer(text):
        if exclude_suffix and exclude_suffix.match(text, match.end()):
            continue
        context = text[max(0, match.start() - 80):match.start()]
        if not NEGATED.search(context):
            return True
    return False


def analyze(message: ParsedEmail) -> list[Check]:
    fields = [message.subject, message.plain_text, message.html_text]
    texts = [" ".join(field.replace("’", "'").split()) for field in fields if field.strip()]
    if not texts:
        return [
            Check(rule, unavailable="No readable subject or body.")
            for rule in (Rule.PASSWORD, Rule.URGENT)
        ]
    password = any(_matches(PASSWORD_REQUEST, text, PASSWORD_MODIFIER) for text in texts)
    urgent = any(_matches(URGENT, text) for text in texts)
    return [
        Check(Rule.PASSWORD, "The message asks for a password." if password else None),
        Check(Rule.URGENT, "The message uses time pressure or urgent language." if urgent else None),
    ]
