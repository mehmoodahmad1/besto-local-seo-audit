"""Besto Local SEO Audit — zero-dependency Python CLI for Local SEO checks."""

from .audit import (
    AuditError,
    AuditFetchError,
    AuditReport,
    AuditTimeoutError,
    CheckResult,
    FetchResponse,
    InvalidURLError,
    NonHTMLError,
    audit_html,
    audit_url,
    format_json,
    format_text,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "AuditError",
    "AuditFetchError",
    "AuditReport",
    "AuditTimeoutError",
    "CheckResult",
    "FetchResponse",
    "InvalidURLError",
    "NonHTMLError",
    "audit_html",
    "audit_url",
    "format_json",
    "format_text",
]