"""Core HTML parser, Local SEO checks, scoring engine, and output formatters."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser
import json
import re
import socket
from typing import Any, Callable
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = (
    "BestoLocalSEOAudit/0.1 "
    "(+https://github.com/mehmoodahmad1/besto-local-seo-audit)"
)
DEFAULT_TIMEOUT = 10.0

LOCAL_ENTITY_EXACT = {
    "localbusiness",
    "organization",
    "corporation",
    "onlinebusiness",
    "professionalservice",
    "dentist",
    "medicalbusiness",
    "medicalclinic",
    "physician",
    "hospital",
    "pharmacy",
    "store",
    "restaurant",
    "foodestablishment",
    "legalservice",
    "realestateagent",
    "autorepair",
    "homeandconstructionbusiness",
    "financialservice",
    "healthandbeautybusiness",
    "lodgingbusiness",
    "sportsactivitylocation",
    "marketingagency",
    "advertisingagency",
}

LOCAL_ENTITY_SUFFIXES = (
    "business",
    "organization",
    "store",
    "clinic",
    "agency",
    "service",
    "shop",
)

IGNORED_TEXT_TAGS = {"script", "style", "noscript", "template", "svg"}

MAPS_URL_PATTERNS = (
    re.compile(r"https?://(?:www\.)?google\.[^/\s]+/maps", re.IGNORECASE),
    re.compile(r"https?://maps\.google\.[^/\s]+", re.IGNORECASE),
    re.compile(r"https?://goo\.gl/maps/", re.IGNORECASE),
    re.compile(r"https?://maps\.app\.goo\.gl/", re.IGNORECASE),
    re.compile(r"https?://g\.page/(?!r/[^/\s]+/review)[^\s\"']+", re.IGNORECASE),
    re.compile(r"[?&]cid=\d+", re.IGNORECASE),
)

REVIEW_URL_PATTERNS = (
    re.compile(r"https?://g\.page/r/[^/\s\"']+/review", re.IGNORECASE),
    re.compile(r"https?://search\.google\.com/local/writereview", re.IGNORECASE),
    re.compile(r"https?://(?:www\.)?google\.[^/\s]+/maps/[^\s\"']*review", re.IGNORECASE),
)

PHONE_PATTERNS = (
    re.compile(r"(?:\+92|0092)[\s\-.]?\d{2,3}[\s\-.]?\d{6,8}\b"),
    re.compile(r"\b03\d{2}[\s\-.]?\d{7}\b"),
    re.compile(
        r"\+\d{1,3}[\s\-.]?(?:\(\d{1,4}\)[\s\-.]?)?\d{2,4}[\s\-.]?\d{3,4}[\s\-.]?\d{3,4}\b"
    ),
    re.compile(r"(?:\(\d{3}\)|\b\d{3})[\s\-.]\d{3}[\s\-.]\d{4}\b"),
)

EMAIL_PATTERN = re.compile(
    r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"
)
NON_EMAIL_TLDS = {"png", "jpg", "jpeg", "webp", "svg", "gif", "css", "js", "ico"}

ADDRESS_KEYWORDS = (
    "street",
    "st.",
    "road",
    "rd.",
    "avenue",
    "ave",
    "boulevard",
    "blvd",
    "block",
    "sector",
    "phase",
    "chowk",
    "colony",
    "town",
    "plaza",
    "floor",
    "suite",
    "lahore",
    "karachi",
    "islamabad",
    "rawalpindi",
    "faisalabad",
    "dubai",
    "london",
    "pakistan",
)


class AuditError(Exception):
    """Base error for Besto Local SEO Audit."""

    code: str = "audit_error"


class InvalidURLError(AuditError):
    """Raised when the user passes a malformed or non-HTTP(S) URL."""

    code = "invalid_url"


class AuditTimeoutError(AuditError):
    """Raised when fetching the target URL times out."""

    code = "timeout"


class NonHTMLError(AuditError):
    """Raised when the target URL does not serve HTML."""

    code = "non_html"


class AuditFetchError(AuditError):
    """Raised on network failures or non-200 HTTP responses for the target URL."""

    code = "fetch_error"


@dataclass
class FetchResponse:
    """Minimal HTTP response abstraction (easy to mock in unit tests)."""

    url: str
    status: int
    body: str
    content_type: str = "text/html; charset=utf-8"
    error: str | None = None


@dataclass
class CheckResult:
    """Single Local SEO audit check result."""

    id: str
    category: str
    status: str  # "pass" | "warn" | "fail"
    score: int
    max_score: int
    message: str
    message_ur: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class AuditReport:
    """Complete Local SEO audit report for one URL."""

    url: str
    final_url: str
    score: int
    max_score: int
    grade: str
    summary: dict[str, int]
    checks: list[CheckResult]


Fetcher = Callable[[str, float], FetchResponse]


def validate_url(raw_url: str) -> str:
    """Validate that input is a well-formed HTTP/HTTPS URL with a hostname."""
    cleaned = raw_url.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        raise InvalidURLError(
            f"Invalid URL '{raw_url}'. Provide a full http:// or https:// URL without spaces."
        )
    parts = urllib.parse.urlsplit(cleaned)
    if parts.scheme.lower() not in ("http", "https"):
        raise InvalidURLError(
            f"Unsupported URL scheme '{parts.scheme or 'none'}'. Use http:// or https://."
        )
    if not parts.hostname or "." not in parts.hostname and parts.hostname != "localhost":
        raise InvalidURLError(
            f"Invalid hostname in URL '{raw_url}'. Example: https://example.com"
        )
    return cleaned


def validate_user_agent(value: str) -> str:
    if "\r" in value or "\n" in value:
        raise ValueError("User-Agent must not contain CR or LF characters.")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("User-Agent must not be empty.")
    return cleaned


def make_fetcher(user_agent: str) -> Fetcher:
    cleaned_user_agent = validate_user_agent(user_agent)

    def fetcher(url: str, timeout: float = DEFAULT_TIMEOUT) -> FetchResponse:
        return default_fetcher(url, timeout, user_agent=cleaned_user_agent)

    return fetcher


def default_fetcher(
    url: str,
    timeout: float = DEFAULT_TIMEOUT,
    user_agent: str = USER_AGENT,
) -> FetchResponse:
    """Fetch a URL using only Python stdlib urllib."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": user_agent,
            "Accept": "text/html,application/xhtml+xml,text/plain,application/xml;q=0.9,*/*;q=0.8",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", resp.getcode())
            content_type = resp.headers.get("Content-Type", "")
            charset = resp.headers.get_content_charset() or "utf-8"
            raw = resp.read()
            text = raw.decode(charset, errors="replace")
            return FetchResponse(
                url=resp.geturl(),
                status=int(status),
                body=text,
                content_type=content_type,
            )
    except urllib.error.HTTPError as exc:
        content_type = exc.headers.get("Content-Type", "") if exc.headers else ""
        try:
            raw = exc.read()
            body = raw.decode("utf-8", errors="replace")
        except Exception:
            body = ""
        return FetchResponse(
            url=exc.geturl() if hasattr(exc, "geturl") else url,
            status=int(exc.code),
            body=body,
            content_type=content_type,
            error=f"HTTP {exc.code} {exc.reason}",
        )
    except (TimeoutError, socket.timeout) as exc:
        raise AuditTimeoutError(
            f"Request timed out after {timeout:.1f}s for {url}"
        ) from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            raise AuditTimeoutError(
                f"Request timed out after {timeout:.1f}s for {url}"
            ) from exc
        raise AuditFetchError(f"Network error fetching {url}: {exc.reason}") from exc


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


class _PageHTMLParser(HTMLParser):
    """Stdlib HTMLParser extracting SEO, JSON-LD, images, links, and NAP signals."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.meta_descriptions: list[str] = []
        self.h1_list: list[str] = []
        self.jsonld_raw: list[str] = []
        self.images: list[dict[str, Any]] = []
        self.links: list[str] = []
        self.iframe_srcs: list[str] = []
        self.address_blocks: list[str] = []
        self.visible_text_parts: list[str] = []

        self._in_title = False
        self._in_h1 = False
        self._current_h1: list[str] = []
        self._in_jsonld = False
        self._current_jsonld: list[str] = []
        self._in_address = False
        self._current_address: list[str] = []
        self._ignored_depth = 0
        self.canonical_urls: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): v for k, v in attrs}

        if t == "title":
            self._in_title = True
        elif t == "meta":
            if (attr_map.get("name") or "").strip().lower() == "description":
                content = attr_map.get("content")
                if content is not None:
                    self.meta_descriptions.append(_normalize_ws(content))
        elif t == "h1":
            self._in_h1 = True
            self._current_h1 = []
        elif t == "script":
            self._ignored_depth += 1
            script_type = (attr_map.get("type") or "").lower()
            if "application/ld+json" in script_type:
                self._in_jsonld = True
                self._current_jsonld = []
        elif t in IGNORED_TEXT_TAGS:
            self._ignored_depth += 1
        elif t == "img":
            has_alt_attr = "alt" in attr_map
            alt_val = _normalize_ws(attr_map.get("alt") or "")
            self.images.append(
                {
                    "src": (attr_map.get("src") or "").strip(),
                    "has_alt_attr": has_alt_attr,
                    "alt": alt_val,
                }
            )
        elif t == "a":
            href = (attr_map.get("href") or "").strip()
            if href:
                self.links.append(href)
        elif t == "iframe":
            src = (attr_map.get("src") or "").strip()
            if src:
                self.iframe_srcs.append(src)
        elif t == "link":
            rel_tokens = (attr_map.get("rel") or "").lower().split()
            href = (attr_map.get("href") or "").strip()
            if "canonical" in rel_tokens and href:
                self.canonical_urls.append(href)
        elif t == "address":
            self._in_address = True
            self._current_address = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self._in_title = False
        elif t == "h1" and self._in_h1:
            self._in_h1 = False
            text = _normalize_ws("".join(self._current_h1))
            if text:
                self.h1_list.append(text)
            self._current_h1 = []
        elif t == "script":
            if self._in_jsonld:
                raw = "".join(self._current_jsonld).strip()
                if raw:
                    self.jsonld_raw.append(raw)
                self._in_jsonld = False
                self._current_jsonld = []
            if self._ignored_depth > 0:
                self._ignored_depth -= 1
        elif t in IGNORED_TEXT_TAGS:
            if self._ignored_depth > 0:
                self._ignored_depth -= 1
        elif t == "address" and self._in_address:
            self._in_address = False
            addr = _normalize_ws("".join(self._current_address))
            if addr:
                self.address_blocks.append(addr)
            self._current_address = []

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data)
        if self._in_h1:
            self._current_h1.append(data)
        if self._in_jsonld:
            self._current_jsonld.append(data)
        if self._in_address:
            self._current_address.append(data)
        if self._ignored_depth == 0:
            self.visible_text_parts.append(data)


def _is_local_or_org_type(raw_type: Any) -> bool:
    types = raw_type if isinstance(raw_type, list) else [raw_type]
    for item in types:
        if not isinstance(item, str):
            continue
        clean = item.strip().rsplit("/", 1)[-1].lower()
        if clean in LOCAL_ENTITY_EXACT or clean.endswith(LOCAL_ENTITY_SUFFIXES):
            return True
    return False


def _flatten_jsonld_nodes(payload: Any) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    if isinstance(payload, list):
        for item in payload:
            nodes.extend(_flatten_jsonld_nodes(item))
    elif isinstance(payload, dict):
        if "@graph" in payload and isinstance(payload["@graph"], list):
            for item in payload["@graph"]:
                nodes.extend(_flatten_jsonld_nodes(item))
        if "@type" in payload:
            nodes.append(payload)
    return nodes


def _has_address_value(addr: Any) -> bool:
    if isinstance(addr, str):
        return bool(addr.strip())
    if isinstance(addr, dict):
        keys = (
            "streetAddress",
            "addressLocality",
            "addressRegion",
            "postalCode",
            "addressCountry",
        )
        return any(isinstance(addr.get(k), str) and addr[k].strip() for k in keys)
    if isinstance(addr, list):
        return any(_has_address_value(item) for item in addr)
    return False


def _has_opening_hours(node: dict[str, Any]) -> bool:
    oh = node.get("openingHours")
    if isinstance(oh, str) and oh.strip():
        return True
    if isinstance(oh, list) and any(isinstance(x, str) and x.strip() for x in oh):
        return True
    ohs = node.get("openingHoursSpecification")
    if isinstance(ohs, dict) and bool(ohs):
        return True
    if isinstance(ohs, list) and any(isinstance(x, dict) and bool(x) for x in ohs):
        return True
    return False


def _check_title(parser: _PageHTMLParser) -> CheckResult:
    title = _normalize_ws("".join(parser.title_parts))
    length = len(title)
    if not title:
        return CheckResult(
            id="title",
            category="On-Page",
            status="fail",
            score=0,
            max_score=10,
            message="Missing <title> tag.",
            message_ur="<title> tag mojood nahi hai.",
            details={"present": False, "length": 0, "text": ""},
        )
    if 30 <= length <= 60:
        return CheckResult(
            id="title",
            category="On-Page",
            status="pass",
            score=10,
            max_score=10,
            message=f"Title present and optimal length ({length} chars).",
            message_ur=f"Title mojood aur behtareen lambai mein hai ({length} haroof).",
            details={"present": True, "length": length, "text": title},
        )
    return CheckResult(
        id="title",
        category="On-Page",
        status="warn",
        score=5,
        max_score=10,
        message=f"Title present ({length} chars); ideal range is 30-60 chars.",
        message_ur=f"Title mojood hai ({length} haroof); behtareen had 30-60 haroof hai.",
        details={"present": True, "length": length, "text": title},
    )


def _check_meta_description(parser: _PageHTMLParser) -> CheckResult:
    desc = next((d for d in parser.meta_descriptions if d), "")
    length = len(desc)
    if not desc:
        return CheckResult(
            id="meta_description",
            category="On-Page",
            status="fail",
            score=0,
            max_score=8,
            message="Missing meta description.",
            message_ur="Meta description mojood nahi hai.",
            details={"present": False, "length": 0, "text": ""},
        )
    if 110 <= length <= 160:
        return CheckResult(
            id="meta_description",
            category="On-Page",
            status="pass",
            score=8,
            max_score=8,
            message=f"Meta description present and optimal length ({length} chars).",
            message_ur=f"Meta description mojood aur sahi lambai mein hai ({length} haroof).",
            details={"present": True, "length": length, "text": desc},
        )
    return CheckResult(
        id="meta_description",
        category="On-Page",
        status="warn",
        score=4,
        max_score=8,
        message=f"Meta description present ({length} chars); ideal range is 110-160 chars.",
        message_ur=f"Meta description mojood hai ({length} haroof); behtareen had 110-160 haroof hai.",
        details={"present": True, "length": length, "text": desc},
    )


def _check_h1(parser: _PageHTMLParser) -> CheckResult:
    count = len(parser.h1_list)
    if count == 1:
        return CheckResult(
            id="h1",
            category="On-Page",
            status="pass",
            score=7,
            max_score=7,
            message=f"Single H1 found: '{parser.h1_list[0][:70]}'.",
            message_ur=f"Aik sahi H1 mojood hai: '{parser.h1_list[0][:70]}'.",
            details={"count": count, "texts": parser.h1_list},
        )
    if count > 1:
        return CheckResult(
            id="h1",
            category="On-Page",
            status="warn",
            score=4,
            max_score=7,
            message=f"Multiple H1 tags found ({count}); use one primary H1 per page.",
            message_ur=f"Aik se zyada H1 tags ({count}) milay; har page par aik H1 rakhein.",
            details={"count": count, "texts": parser.h1_list},
        )
    return CheckResult(
        id="h1",
        category="On-Page",
        status="fail",
        score=0,
        max_score=7,
        message="No non-empty <h1> tag found.",
        message_ur="Koi <h1> heading nahi mili.",
        details={"count": 0, "texts": []},
    )


def _check_jsonld(parser: _PageHTMLParser) -> tuple[CheckResult, list[str]]:
    parsed_nodes: list[dict[str, Any]] = []
    invalid_blocks = 0
    schema_urls: list[str] = []

    for raw in parser.jsonld_raw:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            invalid_blocks += 1
            continue
        parsed_nodes.extend(_flatten_jsonld_nodes(data))

    matched_nodes = [
        n for n in parsed_nodes if _is_local_or_org_type(n.get("@type"))
    ]

    for node in matched_nodes:
        has_map = node.get("hasMap")
        if isinstance(has_map, str):
            schema_urls.append(has_map)
        same_as = node.get("sameAs")
        if isinstance(same_as, str):
            schema_urls.append(same_as)
        elif isinstance(same_as, list):
            schema_urls.extend(x for x in same_as if isinstance(x, str))

    if not matched_nodes:
        return (
            CheckResult(
                id="jsonld_local_entity",
                category="Schema",
                status="fail",
                score=0,
                max_score=15,
                message="No LocalBusiness or Organization JSON-LD detected.",
                message_ur="LocalBusiness ya Organization JSON-LD schema nahi mila.",
                details={
                    "found": False,
                    "types": [],
                    "fields": {
                        "name": False,
                        "address": False,
                        "telephone": False,
                        "openingHours": False,
                    },
                    "invalid_jsonld_blocks": invalid_blocks,
                },
            ),
            schema_urls,
        )

    types_found: list[str] = []
    for n in matched_nodes:
        raw_t = n.get("@type")
        if isinstance(raw_t, list):
            types_found.extend(str(x) for x in raw_t)
        elif raw_t:
            types_found.append(str(raw_t))
    types_found = sorted(set(types_found))

    fields = {
        "name": any(isinstance(n.get("name"), str) and n["name"].strip() for n in matched_nodes),
        "address": any(_has_address_value(n.get("address")) for n in matched_nodes),
        "telephone": any(
            isinstance(n.get("telephone"), str) and n["telephone"].strip()
            for n in matched_nodes
        ),
        "openingHours": any(_has_opening_hours(n) for n in matched_nodes),
    }

    present_count = sum(1 for v in fields.values() if v)
    score = 3 + (present_count * 3)
    missing_fields = [k for k, v in fields.items() if not v]

    if present_count == 4:
        status = "pass"
        msg = f"LocalBusiness/Organization JSON-LD complete ({', '.join(types_found)})."
        msg_ur = f"LocalBusiness/Organization JSON-LD mukammal hai ({', '.join(types_found)})."
    else:
        status = "warn"
        msg = (
            f"Detected {', '.join(types_found)} JSON-LD, missing: "
            f"{', '.join(missing_fields)}."
        )
        msg_ur = (
            f"{', '.join(types_found)} JSON-LD mila, yeh fields missing hain: "
            f"{', '.join(missing_fields)}."
        )

    return (
        CheckResult(
            id="jsonld_local_entity",
            category="Schema",
            status=status,
            score=score,
            max_score=15,
            message=msg,
            message_ur=msg_ur,
            details={
                "found": True,
                "types": types_found,
                "fields": fields,
                "missing_fields": missing_fields,
                "invalid_jsonld_blocks": invalid_blocks,
            },
        ),
        schema_urls,
    )


def _normalize_url_for_compare(url: str) -> tuple[str, str, str, str]:
    parts = urllib.parse.urlsplit(url)
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if parts.port and not ((scheme == "https" and parts.port == 443) or (scheme == "http" and parts.port == 80)):
        host = f"{host}:{parts.port}"
    path = parts.path or "/"
    if len(path) > 1:
        path = path.rstrip("/") or "/"
    return (scheme, host, path, parts.query)


def _check_canonical(parser: _PageHTMLParser, page_url: str) -> CheckResult:
    max_score = 5
    if not parser.canonical_urls:
        return CheckResult(
            id="canonical",
            category="On-Page",
            status="fail",
            score=0,
            max_score=max_score,
            message="No canonical link tag found.",
            message_ur="Canonical link tag nahi mila.",
            details={"canonical_urls": [], "page_url": page_url},
        )
    resolved = [urllib.parse.urljoin(page_url, href) for href in parser.canonical_urls]
    canonical_url = resolved[0]
    details = {"canonical_url": canonical_url, "canonical_urls": resolved, "page_url": page_url}
    if len(resolved) > 1:
        return CheckResult(
            id="canonical",
            category="On-Page",
            status="warn",
            score=2,
            max_score=max_score,
            message=f"Multiple canonical tags found ({len(resolved)}); first is {canonical_url}.",
            message_ur=f"Multiple canonical tags mile ({len(resolved)}); pehla {canonical_url} hai.",
            details=details,
        )
    if _normalize_url_for_compare(canonical_url) != _normalize_url_for_compare(page_url):
        return CheckResult(
            id="canonical",
            category="On-Page",
            status="warn",
            score=2,
            max_score=max_score,
            message=f"Canonical URL {canonical_url} does not match the audited URL {page_url}.",
            message_ur=f"Canonical URL {canonical_url} audited URL {page_url} se match nahi karta.",
            details=details,
        )
    return CheckResult(
        id="canonical",
        category="On-Page",
        status="pass",
        score=max_score,
        max_score=max_score,
        message=f"Canonical URL matches the audited URL: {canonical_url}.",
        message_ur=f"Canonical URL audited URL se match karta hai: {canonical_url}.",
        details=details,
    )


def _check_images(parser: _PageHTMLParser) -> CheckResult:
    total = len(parser.images)
    if total == 0:
        return CheckResult(
            id="image_alt",
            category="Images",
            status="warn",
            score=5,
            max_score=10,
            message="No <img> elements found on page.",
            message_ur="Page par koi <img> tag nahi mila.",
            details={"total": 0, "with_alt": 0, "missing": 0, "coverage_pct": 0.0},
        )

    with_alt = sum(1 for img in parser.images if img["alt"])
    missing = total - with_alt
    coverage = round((with_alt / total) * 100.0, 1)

    if missing == 0:
        status, score = "pass", 10
        msg = f"All {total} images have alt text (100.0%)."
        msg_ur = f"Tamam {total} tasweeron mein alt text mojood hai (100.0%)."
    elif coverage >= 80.0:
        status, score = "warn", 6
        msg = f"{with_alt}/{total} images have alt text ({coverage}%); {missing} missing."
        msg_ur = f"{with_alt}/{total} tasweeron mein alt text hai ({coverage}%); {missing} mein missing."
    else:
        status = "fail"
        score = 3 if with_alt > 0 else 0
        msg = f"Low image alt coverage: {with_alt}/{total} ({coverage}%); {missing} missing."
        msg_ur = f"Image alt coverage kam hai: {with_alt}/{total} ({coverage}%); {missing} missing."

    return CheckResult(
        id="image_alt",
        category="Images",
        status=status,
        score=score,
        max_score=10,
        message=msg,
        message_ur=msg_ur,
        details={
            "total": total,
            "with_alt": with_alt,
            "missing": missing,
            "coverage_pct": coverage,
        },
    )


def _check_robots_and_sitemap(
    origin: str,
    timeout: float,
    fetcher: Fetcher,
) -> tuple[CheckResult, CheckResult]:
    robots_url = f"{origin}/robots.txt"
    robots_status = 0
    sitemap_refs: list[str] = []
    robots_error: str | None = None

    try:
        robots_resp = fetcher(robots_url, timeout)
        robots_status = robots_resp.status
        robots_error = robots_resp.error
        if robots_status == 200:
            for line in robots_resp.body.splitlines():
                stripped = line.strip()
                if stripped.lower().startswith("sitemap:"):
                    ref = stripped.split(":", 1)[1].strip()
                    if ref:
                        sitemap_refs.append(ref)
    except AuditError as exc:
        robots_error = str(exc)

    if robots_status == 200 and sitemap_refs:
        robots_check = CheckResult(
            id="robots_txt",
            category="Crawlability",
            status="pass",
            score=8,
            max_score=8,
            message=f"robots.txt returned HTTP 200 with {len(sitemap_refs)} Sitemap directive(s).",
            message_ur=f"robots.txt HTTP 200 par live hai aur {len(sitemap_refs)} Sitemap reference mojood hai.",
            details={
                "url": robots_url,
                "status": robots_status,
                "sitemaps_referenced": sitemap_refs,
            },
        )
    elif robots_status == 200:
        robots_check = CheckResult(
            id="robots_txt",
            category="Crawlability",
            status="warn",
            score=4,
            max_score=8,
            message="robots.txt returned HTTP 200 but has no Sitemap directive.",
            message_ur="robots.txt HTTP 200 par hai lekin Sitemap line mojood nahi.",
            details={
                "url": robots_url,
                "status": robots_status,
                "sitemaps_referenced": [],
            },
        )
    else:
        robots_check = CheckResult(
            id="robots_txt",
            category="Crawlability",
            status="fail",
            score=0,
            max_score=8,
            message=f"robots.txt unreachable (status {robots_status or 'error'}).",
            message_ur=f"robots.txt dastiyab nahi (status {robots_status or 'error'}).",
            details={
                "url": robots_url,
                "status": robots_status,
                "sitemaps_referenced": [],
                "error": robots_error,
            },
        )

    sitemap_url = f"{origin}/sitemap.xml"
    sitemap_status = 0
    sitemap_error: str | None = None
    checked_url = sitemap_url

    try:
        sm_resp = fetcher(sitemap_url, timeout)
        sitemap_status = sm_resp.status
        sitemap_error = sm_resp.error
    except AuditError as exc:
        sitemap_error = str(exc)

    fallback_status = 0
    fallback_url: str | None = None
    if sitemap_status != 200 and sitemap_refs:
        candidate = sitemap_refs[0]
        if candidate.rstrip("/") != sitemap_url.rstrip("/"):
            fallback_url = candidate
            try:
                fb_resp = fetcher(candidate, timeout)
                fallback_status = fb_resp.status
                if fallback_status == 200:
                    checked_url = candidate
            except AuditError:
                fallback_status = 0

    if sitemap_status == 200:
        sitemap_check = CheckResult(
            id="sitemap_xml",
            category="Crawlability",
            status="pass",
            score=7,
            max_score=7,
            message="sitemap.xml returned HTTP 200.",
            message_ur="sitemap.xml HTTP 200 par live hai.",
            details={
                "url": sitemap_url,
                "status": sitemap_status,
                "checked_url": checked_url,
            },
        )
    elif fallback_status == 200 and fallback_url:
        sitemap_check = CheckResult(
            id="sitemap_xml",
            category="Crawlability",
            status="warn",
            score=5,
            max_score=7,
            message=f"/sitemap.xml returned {sitemap_status}, but robots-referenced sitemap ({fallback_url}) returned HTTP 200.",
            message_ur=f"/sitemap.xml par {sitemap_status} mila, magar robots.txt wala sitemap ({fallback_url}) HTTP 200 par live hai.",
            details={
                "url": sitemap_url,
                "status": sitemap_status,
                "fallback_url": fallback_url,
                "fallback_status": fallback_status,
            },
        )
    else:
        sitemap_check = CheckResult(
            id="sitemap_xml",
            category="Crawlability",
            status="fail",
            score=0,
            max_score=7,
            message=f"sitemap.xml unreachable (status {sitemap_status or 'error'}).",
            message_ur=f"sitemap.xml dastiyab nahi (status {sitemap_status or 'error'}).",
            details={
                "url": sitemap_url,
                "status": sitemap_status,
                "error": sitemap_error,
            },
        )

    return robots_check, sitemap_check


def _check_maps_and_reviews(
    parser: _PageHTMLParser,
    extra_urls: list[str],
) -> CheckResult:
    candidates = parser.links + parser.iframe_srcs + extra_urls
    maps_links: list[str] = []
    review_links: list[str] = []

    for href in candidates:
        if any(p.search(href) for p in REVIEW_URL_PATTERNS):
            if href not in review_links:
                review_links.append(href)
        if any(p.search(href) for p in MAPS_URL_PATTERNS):
            if href not in maps_links:
                maps_links.append(href)

    has_maps = bool(maps_links)
    has_reviews = bool(review_links)

    if has_maps and has_reviews:
        status, score = "pass", 15
        msg = f"Google Maps/GBP ({len(maps_links)}) and direct review link ({len(review_links)}) detected."
        msg_ur = f"Google Maps/GBP ({len(maps_links)}) aur direct review link ({len(review_links)}) dono mil gaye."
    elif has_maps:
        status, score = "warn", 10
        msg = f"Google Maps/GBP link detected ({len(maps_links)}), but no direct Google review link found."
        msg_ur = f"Google Maps/GBP link mila ({len(maps_links)}), lekin direct Google review link nahi mila."
    elif has_reviews:
        status, score = "warn", 5
        msg = "Direct review link detected, but no Google Maps/GBP profile or embed link found."
        msg_ur = "Direct review link mila, magar Google Maps/GBP profile ya embed link nahi mila."
    else:
        status, score = "fail", 0
        msg = "No Google Maps/GBP or Google review links detected."
        msg_ur = "Koi Google Maps/GBP ya Google review link nahi mila."

    return CheckResult(
        id="maps_gbp_reviews",
        category="Local Signals",
        status=status,
        score=score,
        max_score=15,
        message=msg,
        message_ur=msg_ur,
        details={
            "maps_links": maps_links[:5],
            "review_links": review_links[:5],
        },
    )


def _check_nap(parser: _PageHTMLParser) -> CheckResult:
    visible_text = _normalize_ws(" ".join(parser.visible_text_parts))

    phones: list[str] = []
    for href in parser.links:
        if href.lower().startswith("tel:"):
            val = urllib.parse.unquote(href[4:]).strip()
            if val and val not in phones:
                phones.append(val)
    for pattern in PHONE_PATTERNS:
        for match in pattern.findall(visible_text):
            val = _normalize_ws(match)
            if val and val not in phones:
                phones.append(val)

    emails: list[str] = []
    for href in parser.links:
        if href.lower().startswith("mailto:"):
            val = urllib.parse.unquote(href[7:]).split("?", 1)[0].strip()
            if val and val not in emails:
                emails.append(val)
    for match in EMAIL_PATTERN.findall(visible_text):
        tld = match.rsplit(".", 1)[-1].lower()
        if tld not in NON_EMAIL_TLDS and match not in emails:
            emails.append(match)

    lower_text = visible_text.lower()
    matched_keywords = sorted(
        {
            kw
            for kw in ADDRESS_KEYWORDS
            if re.search(rf"(?<!\w){re.escape(kw)}(?!\w)", lower_text)
        }
    )
    has_address = bool(parser.address_blocks) or len(matched_keywords) >= 2

    score = 0
    if phones:
        score += 6
    if emails:
        score += 4
    if has_address:
        score += 5

    missing: list[str] = []
    if not phones:
        missing.append("phone")
    if not emails:
        missing.append("email")
    if not has_address:
        missing.append("address")

    if not missing:
        status = "pass"
        msg = "Phone, email, and address NAP signals all detected."
        msg_ur = "Phone, email aur address (NAP) teeno signals mojood hain."
    elif score > 0:
        status = "warn"
        msg = f"Partial NAP signals found; missing: {', '.join(missing)}."
        msg_ur = f"Adhooray NAP signals milay; missing: {', '.join(missing)}."
    else:
        status = "fail"
        msg = "No phone, email, or address NAP signals detected."
        msg_ur = "Koi phone, email ya address (NAP) signal nahi mila."

    return CheckResult(
        id="nap_signals",
        category="Local Signals",
        status=status,
        score=score,
        max_score=15,
        message=msg,
        message_ur=msg_ur,
        details={
            "phones": phones[:5],
            "emails": emails[:5],
            "address_tags": parser.address_blocks[:3],
            "address_keywords": matched_keywords[:10],
        },
    )


def _compute_grade(score: int) -> str:
    if score >= 90:
        return "A"
    if score >= 75:
        return "B"
    if score >= 60:
        return "C"
    if score >= 40:
        return "D"
    return "F"


def audit_html(
    html: str,
    url: str,
    *,
    final_url: str | None = None,
    robots_check: CheckResult | None = None,
    sitemap_check: CheckResult | None = None,
) -> AuditReport:
    """Run all HTML-based Local SEO checks (plus optional pre-computed crawl checks)."""
    parser = _PageHTMLParser()
    parser.feed(html)
    parser.close()

    checks: list[CheckResult] = [
        _check_title(parser),
        _check_meta_description(parser),
        _check_h1(parser),
        _check_canonical(parser, final_url or url),
    ]
    jsonld_check, schema_urls = _check_jsonld(parser)
    checks.append(jsonld_check)
    checks.append(_check_images(parser))

    if robots_check is not None:
        checks.append(robots_check)
    if sitemap_check is not None:
        checks.append(sitemap_check)

    checks.append(_check_maps_and_reviews(parser, schema_urls))
    checks.append(_check_nap(parser))

    total_score = sum(c.score for c in checks)
    max_score = sum(c.max_score for c in checks)
    scaled_score = round((total_score / max_score) * 100) if max_score else 0

    summary = {
        "pass": sum(1 for c in checks if c.status == "pass"),
        "warn": sum(1 for c in checks if c.status == "warn"),
        "fail": sum(1 for c in checks if c.status == "fail"),
    }

    return AuditReport(
        url=url,
        final_url=final_url or url,
        score=total_score if max_score == 100 else scaled_score,
        max_score=max_score,
        grade=_compute_grade(total_score if max_score == 100 else scaled_score),
        summary=summary,
        checks=checks,
    )


def audit_url(
    raw_url: str,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    fetcher: Fetcher = default_fetcher,
    user_agent: str | None = None,
) -> AuditReport:
    """Validate, fetch, and run the complete 100-point Local SEO audit on a URL."""
    url = validate_url(raw_url)
    if user_agent is not None:
        try:
            cleaned_user_agent = validate_user_agent(user_agent)
        except ValueError as exc:
            raise AuditError(str(exc)) from exc
        if fetcher is default_fetcher:
            fetcher = make_fetcher(cleaned_user_agent)
    response = fetcher(url, timeout)

    if response.status != 200:
        raise AuditFetchError(
            f"Target URL returned HTTP {response.status} ({response.error or 'non-200 response'})."
        )

    media_type = response.content_type.split(";", 1)[0].strip().lower()
    if media_type and media_type not in ("text/html", "application/xhtml+xml"):
        raise NonHTMLError(
            f"Expected HTML content, received Content-Type '{media_type}' from {response.url}."
        )

    parts = urllib.parse.urlsplit(response.url)
    origin = f"{parts.scheme}://{parts.netloc}"
    robots_check, sitemap_check = _check_robots_and_sitemap(origin, timeout, fetcher)

    return audit_html(
        response.body,
        url=url,
        final_url=response.url,
        robots_check=robots_check,
        sitemap_check=sitemap_check,
    )


def format_text(report: AuditReport, *, urdu: bool = False) -> str:
    """Render a clean, human-readable terminal report (English or Roman Urdu)."""
    status_labels = (
        {"pass": "PAAS", "warn": "KHABARDAR", "fail": "FAIL"}
        if urdu
        else {"pass": "PASS", "warn": "WARN", "fail": "FAIL"}
    )
    lines: list[str] = []
    if urdu:
        lines.append("============================================================")
        lines.append("  Besto Local SEO Audit v0.1 (Roman Urdu Report)")
        lines.append("============================================================")
        lines.append(f"URL:        {report.final_url}")
        lines.append(f"Kul Score:  {report.score}/{report.max_score} (Grade {report.grade})")
        lines.append(
            f"Khulasa:    {report.summary['pass']} paas | "
            f"{report.summary['warn']} khabardar | {report.summary['fail']} fail"
        )
        lines.append("------------------------------------------------------------")
    else:
        lines.append("============================================================")
        lines.append("  Besto Local SEO Audit v0.1")
        lines.append("============================================================")
        lines.append(f"URL:      {report.final_url}")
        lines.append(f"Score:    {report.score}/{report.max_score} (Grade {report.grade})")
        lines.append(
            f"Summary:  {report.summary['pass']} pass | "
            f"{report.summary['warn']} warn | {report.summary['fail']} fail"
        )
        lines.append("------------------------------------------------------------")

    for chk in report.checks:
        tag = status_labels.get(chk.status, chk.status.upper())
        msg = chk.message_ur if urdu else chk.message
        lines.append(f"[{tag:<9}] ({chk.score:>2}/{chk.max_score:<2}) {chk.id}: {msg}")

    lines.append("============================================================")
    return "\n".join(lines)


def format_json(report: AuditReport, *, urdu: bool = False) -> str:
    """Render machine-readable JSON output."""
    payload: dict[str, Any] = {
        "tool": "besto-local-seo-audit",
        "version": "0.1.0",
        "schema_version": "1",
        "language": "ur" if urdu else "en",
        "url": report.url,
        "final_url": report.final_url,
        "score": report.score,
        "max_score": report.max_score,
        "grade": report.grade,
        "summary": report.summary,
        "checks": [
            {
                **asdict(chk),
                "display_message": chk.message_ur if urdu else chk.message,
            }
            for chk in report.checks
        ],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)
