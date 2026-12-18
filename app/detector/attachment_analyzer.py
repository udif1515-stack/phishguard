"""Inspect file metadata without opening or decoding attachments."""

from .models import Check, ParsedEmail, Rule

EXECUTABLE_EXTENSIONS = {
    ".exe", ".com", ".bat", ".cmd", ".msi", ".scr", ".ps1", ".vbs",
    ".js", ".jse", ".wsf", ".hta", ".jar", ".sh", ".dll", ".lnk",
}
EXECUTABLE_TYPES = {
    "application/x-msdownload", "application/x-msdos-program",
    "application/x-dosexec", "application/x-executable", "application/x-msi", "application/x-exe",
    "application/vnd.microsoft.portable-executable", "application/x-sh",
    "application/x-bat", "application/javascript", "application/x-javascript",
    "application/java-archive", "application/x-ms-application",
}


def analyze(message: ParsedEmail) -> Check:
    for item in message.attachments:
        if item.extension in EXECUTABLE_EXTENSIONS:
            return Check(Rule.EXECUTABLE, f"An attachment has a {item.extension} filename suffix.")
        if item.mime_type in EXECUTABLE_TYPES:
            return Check(Rule.EXECUTABLE, f"An attachment declares {item.mime_type}.")
    if not message.attachment_metadata_available:
        return Check(Rule.EXECUTABLE, unavailable="No complete MIME attachment metadata.")
    return Check(Rule.EXECUTABLE)
