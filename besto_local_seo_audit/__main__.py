"""CLI entrypoint for `python -m besto_local_seo_audit`."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from . import __version__
from .audit import (
    AuditError,
    DEFAULT_TIMEOUT,
    Fetcher,
    audit_url,
    default_fetcher,
    format_json,
    format_text,
    validate_user_agent,
)


def _parse_user_agent(value: str) -> str:
    try:
        return validate_user_agent(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="besto-local-seo-audit",
        description=(
            "Free, zero-dependency Local SEO CLI audit for on-page tags, "
            "LocalBusiness JSON-LD, image alt coverage, crawlability, "
            "Google Maps/review links, and NAP signals."
        ),
    )
    parser.add_argument(
        "url",
        help="Full target URL to audit (e.g. https://example.com)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Output machine-readable JSON report.",
    )
    parser.add_argument(
        "--urdu",
        action="store_true",
        help="Display labels and check messages in Roman Urdu.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"HTTP timeout in seconds (default: {DEFAULT_TIMEOUT}).",
    )
    parser.add_argument(
        "--user-agent",
        type=_parse_user_agent,
        default=None,
        help=(
            "Custom User-Agent header to send with every HTTP request "
            "(main page, robots.txt, and sitemap). "
            "Defaults to the built-in User-Agent when omitted."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"besto-local-seo-audit {__version__}",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    fetcher: Fetcher = default_fetcher,
) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        report = audit_url(
            args.url,
            timeout=args.timeout,
            fetcher=fetcher,
            user_agent=args.user_agent,
        )
    except AuditError as exc:
        if args.as_json:
            err_payload = {
                "tool": "besto-local-seo-audit",
                "version": __version__,
                "schema_version": "1",
                "error": True,
                "error_code": exc.code,
                "message": str(exc),
            }
            print(json.dumps(err_payload, indent=2, ensure_ascii=False))
        else:
            prefix = "Khata (Error)" if args.urdu else "Error"
            print(f"{prefix} [{exc.code}]: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(format_json(report, urdu=args.urdu))
    else:
        print(format_text(report, urdu=args.urdu))
    return 0


def cli() -> None:
    raise SystemExit(main())


if __name__ == "__main__":
    cli()
