---
type: Integration Reference
title: Catalog parsers
description: Per-platform catalog parsers (Coursedog for TCC, Acalog for Olympic, Green River and Pierce, SmartCatalog for Clover Park, Drupal for Bates, legacy PDF for tcc-pdf), the parser contract, the PARSERS registry, Acalog challenge and delay behavior, and how to add a college.
tags: [scraping, parsers, coursedog, acalog, smartcatalog, drupal, registry]
openwiki:
  roles: [integration]
  change_kinds: [parser, registry, config]
  source_paths: [parsers/__init__.py, parsers/base.py, parsers/coursedog.py, parsers/acalog.py, parsers/smartcatalog.py, parsers/drupal.py, parsers/tcc.py, build_dataset.py, retain_unpublished.py]
  symbols: [PARSERS, parse, make_record, report_parse_coverage, ChallengeError, CoursedogError, CREDITS_TEXT_RE]
  validation_commands: ["python build_dataset.py <inst>", "python validate_dataset.py"]
verified:
  - by: openwiki/0.7.2
    at: 2026-12-07T08:19:51.609Z
sources:
  - id: openwiki-source-8855eb9573477e7873e7897f
    resource: repo://build_dataset.py
  - id: openwiki-source-f4028df2e6cbc977a8a316e1
    resource: repo://build_html.py
  - id: openwiki-source-7eaaa235bf0652bc0caf3431
    resource: repo://parsers/__init__.py
  - id: openwiki-source-fa077e949cf33d672aa2aec6
    resource: repo://parsers/acalog.py
  - id: openwiki-source-e271602d49b20b66113c925b
    resource: repo://parsers/base.py
  - id: openwiki-source-de00ed25d73e0bb6d8457a16
    resource: repo://parsers/coursedog.py
  - id: openwiki-source-b73bba2e73653f2e90a6db4e
    resource: repo://parsers/drupal.py
  - id: openwiki-source-19b637b1f4b684974f7fa389
    resource: repo://parsers/smartcatalog.py
  - id: openwiki-source-d973ba1632cabb828cb8d7e9
    resource: repo://parsers/tcc.py
  - id: openwiki-source-48372eeddd0e1a50f37886dc
    resource: repo://retain_unpublished.py
  - id: openwiki-source-8a25f1c7ae14d347dd968bf1
    resource: repo://run_acalog_overnight.sh
  - id: openwiki-source-374b3cc49daeedc423bd4b75
    resource: repo://validate_dataset.py
generated: { by: "openwiki/0.7.2", at: "2026-12-07T08:19:51.609Z" }
---

# Catalog parsers

Consult this page when a college's data looks wrong, a catalog site changes, or a new college is added. Every parser module exposes `parse(config: dict) -> Iterator[dict]`, yielding records built with `base.make_record`. The record shape is defined in the [data model](../architecture/data-model.md) and is not repeated here. `build_dataset.run_one` looks the parser up in `parsers.PARSERS` and calls it with `INSTITUTIONS[inst]["config"]` ([pipeline](../architecture/pipeline-overview.md)).

The wiki does not reproduce scraped catalog contents or college staff contacts. Parser code carries a user-agent string with a contact address; that value is intentionally not copied here.

## Registry and dispatch

`parsers/__init__.py` defines `PARSERS`, a mapping from a registry key to a parser function. The `parser` field of each `INSTITUTIONS` entry in `build_dataset.py` is a registry key, not a college id.

| Registry key | Parser function | Used by `INSTITUTIONS` entry | Platform |
|---|---|---|---|
| `tcc` | `coursedog.parse` | `tcc` | Coursedog JSON search API plus CSV export; live |
| `tcc-pdf` | `tcc.parse` | none | archived two-column PDF text; legacy |
| `olympic` | `acalog.parse` | `olympic` | Acalog (`content.php`) |
| `greenriver` | `acalog.parse` | `greenriver` | Acalog |
| `pierce` | `acalog.parse` | `pierce` | Acalog |
| `cloverpark` | `smartcatalog.parse` | `cloverpark` | SmartCatalog |
| `bates` | `drupal.parse` | `bates` | custom Drupal site; unversioned |

The registry comment records that TCC has read its Coursedog catalog live since 2026-09-02. `tcc-pdf` stays registered so older scrapes can be reproduced, but no `INSTITUTIONS` entry selects it.

```mermaid
flowchart TD
    A["build_dataset.main selects institutions"] --> B["run_one looks up cfg parser in PARSERS"]
    B -->|missing key| C["log and skip institution"]
    B -->|found| D["parser parse(config) yields records"]
    D -->|exception| E["institution marked FAILED, files untouched"]
    D -->|records| F["collapse guard vs prior file"]
    F -->|below COLLAPSE_THRESHOLD| E
    F -->|ok| G["write catalogs and archive files"]
```

Caption: how one institution's parser run is dispatched and gated before its output replaces the previous file.

## Parser contract and shared helpers (`parsers/base.py`)

- `make_record` normalizes the code (whitespace removed, uppercased), derives `is_common_course` and `common_code` from `PREFIX&NUMBER` codes, decodes HTML entities through `normalize_text`, and defaults `uploaded_at` to today.
- `parse_credit_string` converts `"5"` to 5.0, `"1-3"` to `{min, max}`, and `"Variable"` to None.
- `parse_contact_hours` reads an explicit `"<Type> Contact Hours N"` table. A type declared with 0 hours is treated as absent by `infer_components_from_text`. Without such a table, `infer_components_from_text` falls back to scanning for component keywords.
- `derive_credits_from_contact_hours` converts a contact-hour table into a credit value using the WA quarter-credit ratios. Its result is derived rather than published, so callers must attach `CREDITS_DERIVED_FLAG`. Credit semantics are described in [credit values](../domain/credit-values.md).
- `report_parse_coverage(parser, inst, enumerated, yielded, unparsed)` prints `yielded/enumerated`. Zero enumerated courses prints a warning that the run is almost certainly a blocked crawl and should not be published. Unparsed pages print a warning with a sample of URLs. The Coursedog, Acalog, SmartCatalog and Drupal parsers call it. The legacy `tcc.py` does not.
- `dedupe` keeps one record per `(institution, code)`, preferring the longest description.

## Coursedog (`parsers/coursedog.py`, TCC)

This is the live TCC path. `parse` pages through `GET app.coursedog.com/api/v1/cm/{school}/courses/search/$filters` with `catalogId`, `effectiveDatesRange`, and `orderBy=code`. The API answers 401 unless the request carries `Origin` and `Referer` headers from the catalog host; `_fetch_page` converts HTTP errors into `CoursedogError`, with a hint that a 404 usually means a stale `catalog_id`.

- Only records with `status == "Active"` are yielded.
- Most JSON records lack usable credits, so `_fetch_credits_csv` POSTs the catalog's own CSV export with the same Active filter and `orderBy=code`. The export has no code column, so rows are joined to active records by position.
- The join is checked before any credit is used. `parse` raises `CoursedogError` if the CSV row count differs from the active count, or if any description differs in its first 120 normalized characters.
- `_resolve_credits` precedence: JSON `creditHours` (the only source of a min/max range) first; then a prior-scrape range from `credits_fallback_path` if its minimum equals the CSV figure; then the CSV's single figure.
- `_prerequisites` walks nested requisite rules, reading course codes from `value.values[].value` as well as plain string values.
- Configuration: `catalog_id` changes every catalog year and must be re-read from the catalog's own network requests (comment in `build_dataset.INSTITUTIONS["tcc"]`). `effective_date` is sent as `effectiveDatesRange` and selects which catalog edition the API returns, so it must change together with `catalog_id`. `catalog_year` is only the label stamped on records.

## Acalog (`parsers/acalog.py`, Olympic, Green River, Pierce)

Enumeration walks `content.php?catoid=…&navoid=…&filter[cpage]=N` until a page yields no new `coid`. Each course is then read from `preview_course_nopop.php?catoid=…&coid=…`. `parse` reads `catoid`, `course_navoid`, `base_url`, `catalog_year`, and `request_delay` from config.

**Challenge detection.** `_fetch` raises `ChallengeError` when the response status is not 200 or the body is empty. The catalog answers an automated-looking client with HTTP 202 and an empty body, and `urlopen` does not raise on 202, so the explicit check is what prevents an empty page from being read as an empty catalog. HTTP 4xx or 5xx responses raise `HTTPError` from `urlopen` itself, which the callers treat as an ordinary fetch error.

**Listing failures abort.** `_list_coids` retries a challenged listing page up to `challenge_retries` (3) times, sleeping `delay * (attempt + 1)` between attempts. If a page still cannot be fetched, it raises `ChallengeError` rather than returning the partial list, so the catalog is never truncated silently.

**Detail failures do not abort.** In `parse`, each detail page gets up to three attempts. A challenged attempt sleeps `delay` seconds, and a page that still fails is appended to `unparsed`. The run continues and `report_parse_coverage` reports the gap. Only the build-level collapse guard (below) can stop such a partial result from replacing the previous file.

**Delay.** `build_dataset.INSTITUTIONS` sets `request_delay` for the three Acalog colleges to `float(os.environ.get("ACALOG_DELAY", "120"))`, so the default is 120 seconds between requests. The comment there records that the earlier 0.50 s rate was used until 2026-09-02, when the challenge began, and that the robots.txt `crawl-delay: 120` is now honored. The parser's own fallback, 0.10 s, applies only when a config omits `request_delay`. At 120 seconds per detail page, a full Acalog pass takes days; see [catalog refresh](../operations/catalog-refresh.md).

**Credits, in order.** `CREDITS_RE` reads the `<strong>` label/value pair (Olympic, Pierce). If it does not match, `CREDITS_TEXT_RE` reads plain text (Green River; its absence once left all 1,378 courses without credits). If neither matches, `derive_credits_from_contact_hours` supplies a value (Pierce publishes only contact hours). Derived credits set `credits_derived`, and the record receives `review_flags = [CREDITS_DERIVED_FLAG]`.

Component hours are read from the description tail (`N hours Lecture`, `N hours Lab`, …). If none are found, `infer_components_from_text` runs over the detail body. Department is the course-code prefix.

## SmartCatalog (`parsers/smartcatalog.py`, Clover Park)

`_list_course_urls` runs a breadth-first walk from `catalog_path` (for example `/en/2026-2027/catalog/courses`). A link whose path has three or more segments below the catalog path is a course page; links with one or two segments are listing pages and are queued. The walk skips a listing page that fails to fetch and prints a message, so the enumeration can be silently smaller than the real catalog. `report_parse_coverage` catches only a zero enumeration.

Each detail page provides the code and title in `<h1><span>…</span>…</h1>`, the description in `div.desc`, credits in `div.credits`, and prerequisites in `div.sc_prereqs`. SmartCatalog publishes no component breakdown, so components are inferred from the description plus the first 5000 characters of the page HTML. The classifier then uses a `w/ Lab` or `with Lab` title as lab evidence when the record has no components ([classification](../domain/classification.md)).

## Drupal (`parsers/drupal.py`, Bates)

`_list_course_paths` requests `/courses?page=N` from 0 upward and stops at the first page with no new course-detail links. Detail paths have the form `/{dept-slug}/{prefix}-{num}`, and the department is the title-cased slug.

`TITLE_RE` must accept `&` (rendered `&amp;`). Bates writes Common Course Numbers with an ampersand, and an earlier version without that branch dropped every such course for four months. A fetch error on a listing page prints a message and ends pagination, so the enumeration can be silently truncated. `report_parse_coverage` applies only to the count of unparsed detail pages.

Transfer detail pages carry lecture, lab, and clinical hour fields (`HOURS_RE`); a component declared with zero hours is omitted. Workforce pages carry no hour fields, so components are inferred from the description. The catalog has no year marker, so `catalog_year` is `scraped <date>` as set in `build_dataset.INSTITUTIONS["bates"]`.

**Unpublished courses.** `retain_unpublished.py` is a separate Bates-only step. Its `URL_BUILDERS` maps only `bates`, so other institutions need a new builder. It compares a previous raw scrape with the current `catalogs/<inst>-courses.json`, then probes each dropped course's detail URL:

- HTTP 403 (page exists but is not public): the record is kept and flagged as unpublished.
- HTTP 200 (public but absent from the index): the record is kept, flagged, and reported as a crawl gap.
- HTTP 404: the record is dropped.
- Any other result: reported as unresolved and not kept.

Kept records get a `review_flags` entry that `classify_courses` carries through. `--dry-run` reports without writing. After a real run, re-run `classify_courses.py` and `merge_catalogs.py` ([catalog refresh](../operations/catalog-refresh.md)).

## Legacy TCC PDF (`parsers/tcc.py`, registry key `tcc-pdf`)

`tcc.parse` reads a column-wise text file (`text_path`) produced from a manually downloaded PDF, using `extract_columns.py` for the column step, and yields records through a state machine over course headers, components, and prerequisites. It is kept to reproduce 2025-2026 archived scrapes. It is not selected by any `INSTITUTIONS` entry, does not call `report_parse_coverage`, and is not used for live TCC data. The Coursedog path above replaced it.

## Change recipe: add or re-point a college

1. Identify the platform. Acalog sites answer with `Server: director` (as PIPELINE.md notes), SmartCatalog URLs use `*.smartcatalogiq.com`, and anything else needs a new parser.
2. Add an entry to `INSTITUTIONS` in `build_dataset.py` with `enabled`, `parser` (a registry key), and `config`. Acalog needs `catoid` and `course_navoid` from the "Course Descriptions" link. An unknown `parser` value is logged and skipped by `run_one`.
3. Add `{id, label}` to `INSTITUTIONS` in `build_html.py`. This list feeds the viewer filters.
4. For a new platform, add its key and function to `parsers/__init__.PARSERS`.
5. Add the id and a minimum course count to `EXPECTED_INSTITUTIONS` in `validate_dataset.py`.
6. Add classifier prefix overrides only after a concrete conflict ([classification](../domain/classification.md)).
7. Validate with `python build_dataset.py <inst>`, reading the `N/M pages parsed` line, then run `python validate_dataset.py`.

A new parser should yield `make_record(...)` output, call `report_parse_coverage`, never swallow pages it could not read, and treat a zero-result enumeration as a failure. A full Acalog scrape is a multi-day job, so prefer a single-college run or fixtures saved from one detail page.

## Failure and gating behavior

`build_dataset.run_one` refuses to overwrite a college's file when the new record count is below `COLLAPSE_THRESHOLD` (default 0.5) of the prior count. Setting `FORCE_SCRAPE=1` disables that check. Any exception from a parser, including a listing-level `ChallengeError` or `CoursedogError`, is caught in `main`, which reports the institution as FAILED, leaves its files untouched, still runs the merge, and exits nonzero. Detail-level Acalog gaps are not exceptions, so they reach the file unless the collapse threshold trips. Operational handling is in [validation and deploy](../operations/validation-and-deploy.md).

## Tests

The repository contains no unit-test files for the parsers. Regression protection comes from the output checks in [validation and deploy](../operations/validation-and-deploy.md) and from the coverage warnings each live parser prints.
