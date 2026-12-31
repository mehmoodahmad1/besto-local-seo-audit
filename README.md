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
