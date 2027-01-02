# besto-local-seo-audit

Free, zero-dependency open-source Python CLI for Local SEO, LocalBusiness/Organization JSON-LD, image alt coverage, crawlability, Google Maps/GBP review links, and NAP audits.

Repository: https://github.com/mehmoodahmad1/besto-local-seo-audit

## Installation

Requires **Python 3.10+**. Zero third-party dependencies (100% Python standard library) and zero paid APIs.

~~~bash
git clone https://github.com/mehmoodahmad1/besto-local-seo-audit.git
cd besto-local-seo-audit
pip install -e .
~~~

## Usage

Run directly as a Python module or via the installed CLI command:

~~~bash
# Standard human-readable audit (score out of 100)
python -m besto_local_seo_audit https://example.com

# Machine-readable JSON output
python -m besto_local_seo_audit https://example.com --json

# Roman Urdu labels and messages (terminal-safe across Windows, macOS, and Linux)
python -m besto_local_seo_audit https://example.com --urdu

# Combine JSON + Roman Urdu and custom timeout
python -m besto_local_seo_audit https://example.com --json --urdu --timeout 15

# Or use the installed console command
besto-local-seo-audit https://example.com
~~~

- `--user-agent <value>`: Send a custom `User-Agent` header on all HTTP requests made during the audit (main page, `robots.txt`, and `sitemap.xml`). When omitted, the built-in default `User-Agent` is used. Empty/whitespace values and CR/LF characters are rejected with exit code `2`.

```bash
python -m besto_local_seo_audit https://example.com --user-agent "MyBot/1.0"
```

## Exit Codes

| Code | Meaning |
| ---: | --- |
| `0` | The audit completed successfully, regardless of the score or whether individual checks passed, warned, or failed. `--help` and `--version` also exit with `0`. |
| `1` | The audit could not be completed, for example because the URL is invalid, the main page returns HTTP 400 or above, the response is not HTML, or a network error occurs. |
| `2` | Invalid command-line usage, such as a missing URL or an unknown option. |

A low score does not by itself cause a non-zero exit code. Scripts that need a quality threshold should read the `score` field from the JSON output and apply their own threshold.

## JSON Output Schema

Use `--json` to print a single JSON object to stdout. A successful audit has these top-level fields, in this order:

| Field | Type | Description |
| --- | --- | --- |
| `tool` | string | Always `"besto-local-seo-audit"`. |
| `version` | string | Tool version, currently `"0.1.0"`. |
| `schema_version` | string | JSON schema revision, currently `"1"`. |
| `language` | string | `"en"` by default, or `"ur"` with `--urdu`. |
| `url` | string | The URL supplied on the command line. |
| `final_url` | string | The final URL after any redirects. |
| `score` | integer | Total score. |
| `max_score` | integer | Maximum possible score, currently `100`. |
| `grade` | string | Letter grade derived from `score`. |
| `summary` | object | Counts of checks by status; see below. |
| `checks` | array | One object per check; see below. |

The `summary` object contains:

| Field | Type | Description |
| --- | --- | --- |
| `pass` | integer | Number of checks with status `"pass"`. |
| `warn` | integer | Number of checks with status `"warn"`. |
| `fail` | integer | Number of checks with status `"fail"`. |

Each item in `checks` contains:

| Field | Type | Description |
| --- | --- | --- |
| `id` | string | Stable check identifier, such as `"title"` or `"image_alt"`. |
| `category` | string | Check category. |
| `status` | string | One of `"pass"`, `"warn"`, or `"fail"`. |
| `score` | integer | Points earned by this check. |
| `max_score` | integer | Maximum points available for this check. |
| `message` | string | English explanation of the result. |
| `message_ur` | string | Roman Urdu explanation of the result. |
| `details` | object | Check-specific evidence. Its contents vary by check, so consumers should not assume a fixed set of keys. |
| `display_message` | string | The message selected for display in the active language. |

Consumers should tolerate additional fields in future versions.

#### Error payload (`--json` + `AuditError`, exit code `1`)

Written to `stdout`:

~~~json
{
  "tool": "besto-local-seo-audit",
  "version": "0.1.0",
  "schema_version": "1",
  "error": true,
  "error_code": "invalid_url",
  "message": "Invalid URL"
}
~~~

| Field | Type | Description |
| --- | --- | --- |
| `tool` | string | Always `"besto-local-seo-audit"`. |
| `version` | string | CLI version (currently `"0.1.0"`). |
| `schema_version` | string | JSON schema revision, currently `"1"`. |
| `error` | boolean | Always `true` on error. |
| `error_code` | string | Machine-readable error category: `invalid_url` (invalid URL), `timeout` (request timed out), `non_html` (main page not HTML), `fetch_error` (could not fetch main page, including HTTP >= 400 or network error), or `audit_error` (other audit failure). |
| `message` | string | Human-readable error message. |

Without `--json`, the same error is printed to stderr prefixed with `Error:` and the exit code is still `1`.

## What It Checks (100-Point Breakdown)

| Category | Check | Max Points | Pass Criteria |
|---|---|---:|---|
| On-Page | `title` | 10 | Present, 30-60 characters |
| On-Page | `meta_description` | 8 | Present, 110-160 characters |
| On-Page | `h1` | 7 | Exactly one non-empty `<h1>` |
| On-Page | `canonical` | 5 | Single `<link rel="canonical">` matching the audited URL (missing = fail; mismatch or multiple = warning) |
| Schema | `jsonld_local_entity` | 15 | `LocalBusiness` or `Organization` JSON-LD with `name`, `address`, `telephone`, `openingHours` |
| Images | `image_alt` | 10 | 100% of `<img>` tags have non-empty `alt` text |
| Crawlability | `robots_txt` | 8 | `/robots.txt` returns HTTP 200 with a `Sitemap:` directive |
| Crawlability | `sitemap_xml` | 7 | `/sitemap.xml` returns HTTP 200 (falls back to robots-referenced sitemap with a warning) |
| Local Signals | `maps_gbp_reviews` | 15 | Google Maps/GBP link or embed + direct Google review link |
| Local Signals | `nap_signals` | 15 | Phone (`tel:` or pattern), email (`mailto:` or pattern), and address signals |

## Running Tests (Offline, Zero Network)

~~~bash
python -m unittest discover -s tests -v
~~~

## License

MIT License - built by Besto Technologies (https://bestotechnologies.com/).
