"""Local, static email risk assessment."""

from .email_parser import ScanError, parse_email
from .engine import scan_email, scan_file
from .models import Config

__all__ = ["Config", "ScanError", "parse_email", "scan_email", "scan_file"]
