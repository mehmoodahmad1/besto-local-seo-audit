"""Offline unit tests for Besto Local SEO Audit using inline HTML fixtures."""

from __future__ import annotations

import io
import json
import unittest
import urllib.request
from contextlib import redirect_stderr, redirect_stdout
from email.message import Message
from unittest import mock

from besto_local_seo_audit.__main__ import main
from besto_local_seo_audit.audit import (
    AuditFetchError,
    AuditTimeoutError,
    FetchResponse,
    InvalidURLError,
    NonHTMLError,
    USER_AGENT,
    audit_html,
    audit_url,
    format_json,
)

PERFECT_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <link rel="canonical" href="https://example.com/">
  <title>Local SEO Agency in Lahore | Besto Technologies</title>
  <meta name="description" content="Besto Technologies provides technical SEO, Google Maps 3-Pack Local SEO, and web engineering in Lahore since July 2012 with transparent PKR pricing.">
  <script type="application/ld+json">
  {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@type": "LocalBusiness",
        "name": "Besto Technologies",
        "telephone": "+92 304 5049831",
        "openingHours": "Mo-Sa 09:00-21:00",
        "address": {
          "@type": "PostalAddress",
          "streetAddress": "109 Madain Street, Imamia Colony",
          "addressLocality": "Lahore",
          "postalCode": "54000",
          "addressCountry": "PK"
        }
      }
    ]
  }
  </script>
</head>
<body>
  <main>
    <h1>Local SEO &amp; Google Maps Engineering in Lahore</h1>
    <img src="/hero.webp" alt="Lahore technical SEO overview">
    <img src="/team.webp" alt="Besto Technologies Imamia Colony desk">
    <address>109 Madain Street, Hussnain Chowk, Imamia Colony, Lahore 54000, Pakistan</address>
    <p>Call us at <a href="tel:+923045049831">+92 304 5049831</a> or email <a href="mailto:sales@bestotechnologies.com">sales@bestotechnologies.com</a>.</p>
    <a href="https://maps.google.com/maps?cid=18401296878792640246">View Google Maps</a>
    <a href="https://g.page/r/CfaG8FoEil7_EBM/review">Leave a Google Review</a>
  </main>
</body>
</html>
"""

WEAK_HTML = """<!doctype html>
<html>
<head>
  <title>Home</title>
  <script type="application/ld+json">{ invalid json </script>
</head>
<body>
  <p>Updated on 2026-12-30 with no contact info or headings.</p>
  <img src="/a.png">
  <img src="/b.png" alt="">
  <img src="/c.png" alt="Valid alt">
</body>
</html>
"""

PARTIAL_HTML = """<!doctype html>
<html>
<head>
  <title>SEO Agency Lahore — Comprehensive Technical Services Since 2012 For Every Business</title>
  <meta name="description" content="Too short meta.">
  <script type="application/ld+json">
  {
    "@context": "https://schema.org",
    "@type": "Organization",
    "name": "Sample Corp"
  }
  </script>
</head>
<body>
  <h1>First Heading</h1>
  <h1>Second Heading</h1>
  <iframe src="https://www.google.com/maps/embed?pb=!1m18"></iframe>
  <p>Phone: 0304-5049831</p>
</body>
</html>
"""


def make_mock_fetcher(routes: dict[str, FetchResponse | Exception]):
    def _fetcher(url: str, timeout: float = 10.0) -> FetchResponse:
        if url not in routes:
            return FetchResponse(url=url, status=404, body="Not Found", content_type="text/plain")
        item = routes[url]
        if isinstance(item, Exception):
            raise item
        return item

    return _fetcher


class TestBestoLocalSEOAudit(unittest.TestCase):
    def test_perfect_page_scores_100(self) -> None:
        fetcher = make_mock_fetcher(
            {
                "https://example.com": FetchResponse(
                    url="https://example.com/", status=200, body=PERFECT_HTML
                ),
                "https://example.com/robots.txt": FetchResponse(
                    url="https://example.com/robots.txt",
                    status=200,
                    body="User-agent: *\nAllow: /\nSitemap: https://example.com/sitemap.xml\n",
                    content_type="text/plain",
                ),
                "https://example.com/sitemap.xml": FetchResponse(
                    url="https://example.com/sitemap.xml",
                    status=200,
                    body="<urlset></urlset>",
                    content_type="application/xml",
                ),
            }
        )
        report = audit_url("https://example.com", fetcher=fetcher)
        self.assertEqual(report.score, 100)
        self.assertEqual(report.max_score, 100)
        self.assertEqual(report.grade, "A")
        self.assertEqual(report.summary, {"pass": 10, "warn": 0, "fail": 0})

    def test_weak_page_flags_missing_elements_and_ignores_dates_as_phones(self) -> None:
        fetcher = make_mock_fetcher(
            {
                "https://weak.example": FetchResponse(
                    url="https://weak.example/", status=200, body=WEAK_HTML
                ),
            }
        )
        report = audit_url("https://weak.example", fetcher=fetcher)
        by_id = {c.id: c for c in report.checks}

        self.assertEqual(by_id["title"].status, "warn")
        self.assertEqual(by_id["meta_description"].status, "fail")
        self.assertEqual(by_id["h1"].status, "fail")
        self.assertEqual(by_id["jsonld_local_entity"].status, "fail")
        self.assertEqual(by_id["jsonld_local_entity"].details["invalid_jsonld_blocks"], 1)
        self.assertEqual(by_id["image_alt"].status, "fail")
        self.assertEqual(by_id["image_alt"].details["total"], 3)
        self.assertEqual(by_id["image_alt"].details["missing"], 2)
        self.assertEqual(by_id["robots_txt"].status, "fail")
        self.assertEqual(by_id["sitemap_xml"].status, "fail")
        self.assertEqual(by_id["maps_gbp_reviews"].status, "fail")
        self.assertEqual(by_id["nap_signals"].status, "fail")
        self.assertEqual(by_id["nap_signals"].details["phones"], [])

    def test_partial_page_and_robots_sitemap_index_fallback(self) -> None:
        fetcher = make_mock_fetcher(
            {
                "https://partial.example": FetchResponse(
                    url="https://partial.example/", status=200, body=PARTIAL_HTML
                ),
                "https://partial.example/robots.txt": FetchResponse(
                    url="https://partial.example/robots.txt",
                    status=200,
                    body="User-agent: *\nSitemap: https://partial.example/sitemap-index.xml\n",
                    content_type="text/plain",
                ),
                "https://partial.example/sitemap-index.xml": FetchResponse(
                    url="https://partial.example/sitemap-index.xml",
                    status=200,
                    body="<sitemapindex></sitemapindex>",
                    content_type="application/xml",
                ),
            }
        )
        report = audit_url("https://partial.example", fetcher=fetcher)
        by_id = {c.id: c for c in report.checks}

        self.assertEqual(by_id["h1"].status, "warn")
        self.assertEqual(by_id["h1"].details["count"], 2)
        self.assertEqual(by_id["jsonld_local_entity"].status, "warn")
        self.assertEqual(by_id["jsonld_local_entity"].score, 6)
        self.assertEqual(by_id["sitemap_xml"].status, "warn")
        self.assertEqual(by_id["sitemap_xml"].score, 5)
        self.assertEqual(by_id["maps_gbp_reviews"].status, "warn")
        self.assertEqual(by_id["maps_gbp_reviews"].score, 10)
        self.assertEqual(by_id["nap_signals"].status, "warn")
        self.assertIn("0304-5049831", by_id["nap_signals"].details["phones"])

    def test_error_handling_invalid_url_timeout_non_html_http_error(self) -> None:
        with self.assertRaises(InvalidURLError):
            audit_url("not-a-valid-url", fetcher=make_mock_fetcher({}))

        with self.assertRaises(InvalidURLError):
            audit_url("ftp://example.com", fetcher=make_mock_fetcher({}))

        timeout_fetcher = make_mock_fetcher(
            {"https://slow.example": AuditTimeoutError("Request timed out")}
        )
        with self.assertRaises(AuditTimeoutError):
            audit_url("https://slow.example", fetcher=timeout_fetcher)

        pdf_fetcher = make_mock_fetcher(
            {
                "https://docs.example/file.pdf": FetchResponse(
                    url="https://docs.example/file.pdf",
                    status=200,
                    body="%PDF-1.7",
                    content_type="application/pdf",
                )
            }
        )
        with self.assertRaises(NonHTMLError):
            audit_url("https://docs.example/file.pdf", fetcher=pdf_fetcher)

        err_fetcher = make_mock_fetcher(
            {
                "https://broken.example": FetchResponse(
                    url="https://broken.example",
                    status=500,
                    body="Server Error",
                    content_type="text/html",
                    error="HTTP 500 Internal Server Error",
                )
            }
        )
        with self.assertRaises(AuditFetchError):
            audit_url("https://broken.example", fetcher=err_fetcher)

    def test_cli_json_and_urdu_flags(self) -> None:
        fetcher = make_mock_fetcher(
            {
                "https://example.com": FetchResponse(
                    url="https://example.com/", status=200, body=PERFECT_HTML
                ),
                "https://example.com/robots.txt": FetchResponse(
                    url="https://example.com/robots.txt",
                    status=200,
                    body="User-agent: *\nSitemap: https://example.com/sitemap.xml\n",
                    content_type="text/plain",
                ),
                "https://example.com/sitemap.xml": FetchResponse(
                    url="https://example.com/sitemap.xml",
                    status=200,
                    body="<urlset></urlset>",
                    content_type="application/xml",
                ),
            }
        )

        # --json mode
        buf = io.StringIO()
        with redirect_stdout(buf):
            exit_code = main(["https://example.com", "--json"], fetcher=fetcher)
        self.assertEqual(exit_code, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["score"], 100)
        self.assertEqual(parsed["language"], "en")
        self.assertEqual(len(parsed["checks"]), 10)

        # --urdu human-readable mode
        buf_ur = io.StringIO()
        with redirect_stdout(buf_ur):
            exit_code_ur = main(["https://example.com", "--urdu"], fetcher=fetcher)
        self.assertEqual(exit_code_ur, 0)
        out_ur = buf_ur.getvalue()
        self.assertIn("Kul Score:  100/100", out_ur)
        self.assertIn("[PAAS", out_ur)

        # CLI error in --json mode returns exit code 1 + valid JSON
        err_buf = io.StringIO()
        with redirect_stdout(err_buf):
            err_code = main(["invalid-url", "--json"], fetcher=fetcher)
        self.assertEqual(err_code, 1)
        err_data = json.loads(err_buf.getvalue())
        self.assertTrue(err_data["error"])
        self.assertEqual(err_data["error_code"], "invalid_url")

        # CLI error in plain text mode prints to stderr
        stderr_buf = io.StringIO()
        with redirect_stderr(stderr_buf):
            err_code_text = main(["invalid-url", "--urdu"], fetcher=fetcher)
        self.assertEqual(err_code_text, 1)
        self.assertIn("Khata (Error) [invalid_url]", stderr_buf.getvalue())


class CanonicalCheckTests(unittest.TestCase):
    def _canonical(self, html: str, url: str = "https://example.com/page"):
        report = audit_html(html, url)
        return next(c for c in report.checks if c.id == "canonical")

    def test_missing_canonical_fails(self) -> None:
        check = self._canonical("<html><head><title>Example Page Title Here</title></head></html>")
        self.assertEqual(check.status, "fail")
        self.assertEqual(check.score, 0)
        self.assertEqual(check.max_score, 5)

    def test_matching_canonical_passes(self) -> None:
        html = '<html><head><link rel="canonical" href="https://example.com/page"></head></html>'
        check = self._canonical(html)
        self.assertEqual(check.status, "pass")
        self.assertEqual(check.score, 5)
        self.assertEqual(check.details["canonical_url"], "https://example.com/page")

    def test_mismatched_canonical_warns_with_both_urls(self) -> None:
        html = '<html><head><link rel="canonical" href="https://example.com/other"></head></html>'
        check = self._canonical(html)
        self.assertEqual(check.status, "warn")
        self.assertEqual(check.score, 2)
        self.assertIn("https://example.com/other", check.message)
        self.assertIn("https://example.com/page", check.message)

    def test_relative_canonical_resolves(self) -> None:
        html = '<html><head><link rel="canonical" href="/page"></head></html>'
        check = self._canonical(html)
        self.assertEqual(check.status, "pass")
        self.assertEqual(check.details["canonical_url"], "https://example.com/page")

    def test_multiple_canonicals_warn(self) -> None:
        html = (
            '<html><head><link rel="canonical" href="https://example.com/page">'
            '<link rel="canonical" href="https://example.com/page"></head></html>'
        )
        check = self._canonical(html)
        self.assertEqual(check.status, "warn")
        self.assertEqual(len(check.details["canonical_urls"]), 2)


if __name__ == "__main__":
    unittest.main()


class JsonSchemaDocumentationTests(unittest.TestCase):
    def test_json_output_documented_schema_fields(self):
        result = audit_html(
            PERFECT_HTML,
            url="https://example.com/",
            final_url="https://example.com/",
        )
        payload = json.loads(format_json(result))
        self.assertEqual(
            list(payload.keys()),
            [
                "tool",
                "version",
                "schema_version",
                "language",
                "url",
                "final_url",
                "score",
                "max_score",
                "grade",
                "summary",
                "checks",
            ],
        )
        self.assertEqual(payload["tool"], "besto-local-seo-audit")
        self.assertEqual(payload["version"], "0.1.0")
        self.assertEqual(payload["schema_version"], "1")
        self.assertIn(payload["language"], {"en", "ur"})
        self.assertEqual(set(payload["summary"].keys()), {"pass", "warn", "fail"})
        self.assertTrue(payload["checks"])
        for check in payload["checks"]:
            self.assertEqual(
                set(check.keys()),
                {
                    "id",
                    "category",
                    "status",
                    "score",
                    "max_score",
                    "message",
                    "message_ur",
                    "details",
                    "display_message",
                },
            )
            self.assertIn(check["status"], {"pass", "warn", "fail"})
            self.assertIsInstance(check["details"], dict)

    def test_json_error_shape_and_exit_code(self):
        from unittest import mock

        from besto_local_seo_audit import __main__ as cli_main
        from besto_local_seo_audit.audit import AuditError

        err = AuditError("Invalid URL")
        err.code = "invalid_url"
        stdout_buf = io.StringIO()
        with mock.patch.object(cli_main, "audit_url", side_effect=err):
            with redirect_stdout(stdout_buf):
                exit_code = cli_main.main(["https://example.com", "--json"])
        self.assertEqual(exit_code, 1)
        payload = json.loads(stdout_buf.getvalue())
        self.assertEqual(
            set(payload.keys()),
            {"tool", "version", "schema_version", "error", "error_code", "message"},
        )
        self.assertEqual(payload["tool"], "besto-local-seo-audit")
        self.assertEqual(payload["version"], "0.1.0")
        self.assertEqual(payload["schema_version"], "1")
        self.assertIs(payload["error"], True)
        self.assertEqual(payload["error_code"], "invalid_url")
        self.assertEqual(payload["message"], "Invalid URL")


class UserAgentTests(unittest.TestCase):
    def _make_fake_urlopen(self, captured_requests: list[urllib.request.Request]):
        class _FakeResponse:
            def __init__(self, body: bytes, url: str, content_type: str) -> None:
                self._body = body
                self._url = url
                self.status = 200
                self.headers = Message()
                self.headers["Content-Type"] = content_type

            def getcode(self) -> int:
                return self.status

            def geturl(self) -> str:
                return self._url

            def read(self) -> bytes:
                return self._body

            def __enter__(self) -> "_FakeResponse":
                return self

            def __exit__(self, exc_type, exc, tb) -> bool:
                return False

        def _fake_urlopen(request: urllib.request.Request, timeout: float):
            captured_requests.append(request)
            req_url = request.full_url
            if req_url.endswith("/robots.txt"):
                return _FakeResponse(
                    b"User-agent: *\nAllow: /\n",
                    req_url,
                    "text/plain; charset=utf-8",
                )
            if req_url.endswith("/sitemap.xml"):
                return _FakeResponse(
                    b"<?xml version='1.0'?>"
                    b"<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'></urlset>",
                    req_url,
                    "application/xml; charset=utf-8",
                )
            return _FakeResponse(
                PERFECT_HTML.encode("utf-8"),
                req_url,
                "text/html; charset=utf-8",
            )

        return _fake_urlopen

    def test_user_agent_default_header_sent(self) -> None:
        captured: list[urllib.request.Request] = []
        stdout_buf = io.StringIO()
        with mock.patch(
            "urllib.request.urlopen", side_effect=self._make_fake_urlopen(captured)
        ):
            with redirect_stdout(stdout_buf):
                exit_code = main(["https://example.com", "--json"])
        self.assertEqual(exit_code, 0)
        self.assertGreaterEqual(len(captured), 2)
        for req in captured:
            self.assertEqual(req.get_header("User-agent"), USER_AGENT)

    def test_user_agent_custom_header_sent(self) -> None:
        captured: list[urllib.request.Request] = []
        stdout_buf = io.StringIO()
        with mock.patch(
            "urllib.request.urlopen", side_effect=self._make_fake_urlopen(captured)
        ):
            with redirect_stdout(stdout_buf):
                exit_code = main(
                    ["https://example.com", "--json", "--user-agent", "MyBot/1.0"]
                )
        self.assertEqual(exit_code, 0)
        self.assertGreaterEqual(len(captured), 3)
        urls = [req.full_url for req in captured]
        self.assertTrue(any(u.endswith("/robots.txt") for u in urls))
        self.assertTrue(any(u.endswith("/sitemap.xml") for u in urls))
        for req in captured:
            self.assertEqual(req.get_header("User-agent"), "MyBot/1.0")

    def test_user_agent_empty_rejected(self) -> None:
        stderr_buf = io.StringIO()
        with redirect_stderr(stderr_buf):
            with self.assertRaises(SystemExit) as ctx:
                main(["https://example.com", "--user-agent", "   "])
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("User-Agent must not be empty.", stderr_buf.getvalue())

    def test_user_agent_crlf_rejected(self) -> None:
        stderr_buf = io.StringIO()
        with redirect_stderr(stderr_buf):
            with self.assertRaises(SystemExit) as ctx:
                main(
                    [
                        "https://example.com",
                        "--user-agent",
                        "MyBot/1.0\r\nX-Injected: 1",
                    ]
                )
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn(
            "User-Agent must not contain CR or LF characters.",
            stderr_buf.getvalue(),
        )

    def test_help_mentions_user_agent(self) -> None:
        stdout_buf = io.StringIO()
        with redirect_stdout(stdout_buf):
            with self.assertRaises(SystemExit) as ctx:
                main(["--help"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("--user-agent", stdout_buf.getvalue())

    def test_json_includes_schema_version(self) -> None:
        report = audit_html(PERFECT_HTML, url="https://example.com/")
        data = json.loads(format_json(report))
        self.assertEqual(data["schema_version"], "1")
        keys = list(data.keys())
        self.assertEqual(keys.index("schema_version"), keys.index("version") + 1)

        stdout_buf = io.StringIO()
        with redirect_stdout(stdout_buf):
            exit_code = main(["not-a-url", "--json"])
        self.assertEqual(exit_code, 1)
        err_data = json.loads(stdout_buf.getvalue())
        self.assertEqual(err_data["schema_version"], "1")
        err_keys = list(err_data.keys())
        self.assertEqual(
            err_keys.index("schema_version"), err_keys.index("version") + 1
        )
