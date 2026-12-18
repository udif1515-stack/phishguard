"""Run with python -m app.detector PATH."""

import argparse

from .engine import scan_file
from .email_parser import ScanError


def main() -> None:
    parser = argparse.ArgumentParser(description="Assess a local TXT or EML email.")
    parser.add_argument("file", help="Path to the email file")
    args = parser.parse_args()
    try:
        result = scan_file(args.file)
    except (ScanError, OSError) as error:
        parser.error(str(error))

    print(f"Risk: {result['risk_score']}/100 ({result['risk_level']})")
    print(result["assessment"])
    print("Detected indicators:")
    if not result["indicators"]:
        print("  None detected by the available checks.")
    for item in result["indicators"]:
        print(f"  +{item['points']} {item['rule']} [{item['category']}] - {item['explanation']}")
    for rule, reason in result["checks_unavailable"].items():
        print(f"Unavailable: {rule} - {reason}")
    for warning in result["warnings"]:
        print(f"Warning: {warning}")
    print(f"Processing time: {result['duration_ms']:.3f} ms")


if __name__ == "__main__":
    main()
