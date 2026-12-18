"""Compare complete DNS labels against configured domains."""

from .models import Check, Config, ParsedEmail, Rule
from .url_analyzer import normalize_host


def _one_edit(left: str, right: str) -> bool:
    """Allow a substitution, adjacent transposition, insertion or deletion."""
    if len(left) > len(right):
        left, right = right, left
    if len(right) - len(left) > 1:
        return False
    for i, (a, b) in enumerate(zip(left, right)):
        if a == b:
            continue
        if len(left) < len(right):
            return left[i:] == right[i + 1:]
        substitution = left[i + 1:] == right[i + 1:]
        transposition = (
            left[i:i + 2][::-1] == right[i:i + 2]
            and left[i + 2:] == right[i + 2:]
        )
        return substitution or transposition
    return len(left) != len(right)


def _resembles(host: str, domain: str) -> bool:
    labels = host.split(".")
    expected = domain.split(".")
    # A trusted name followed by additional labels belongs to another domain.
    for i in range(len(labels) - len(expected)):
        if labels[i:i + len(expected)] == expected:
            return True
    suffix = ".".join(labels[-len(expected):])
    return _one_edit(suffix, domain)


def analyze(message: ParsedEmail, config: Config) -> Check:
    host = normalize_host((message.sender_address or "").rpartition("@")[2])
    domains = [host_name for name in config.legitimate_domains if (host_name := normalize_host(name))]
    if not host:
        return Check(Rule.IMPERSONATION, unavailable="No usable sender domain.")
    if not domains:
        return Check(Rule.IMPERSONATION, unavailable="No reference domains configured.")
    if any(host == domain or host.endswith("." + domain) for domain in domains):
        return Check(Rule.IMPERSONATION)
    for domain in domains:
        if _resembles(host, domain):
            return Check(Rule.IMPERSONATION, f"The From domain resembles {domain} but is outside it.")
    return Check(Rule.IMPERSONATION)
