---
type: Domain Logic
title: HS credit values - published versus derived
description: How hs_credits is computed from credits_total (5 quarter credits = 1.0 HS credit), where each college's credit figure comes from, and the Pierce contact-hour derivation with its DERIVED flag, badge and validator.
tags: [credits, pierce, derived-credits, hs-credits]
openwiki:
  roles: [domain]
  change_kinds: [credits, parser, validation]
  source_paths: [parsers/base.py, parsers/acalog.py, parsers/coursedog.py, classify_courses.py, validate_dataset.py, build_html.py]
  symbols: [derive_credits_from_contact_hours, CONTACT_HOURS_PER_CREDIT, CREDITS_DERIVED_FLAG, CREDITS_TEXT_RE, validate_derived_credits, validate_credits, MAX_MISSING_CREDITS, creditsAreDerived]
  invariants:
    - "hs_credits = credits_total / 5; ranges stay ranges."
    - "Every derived credit value carries CREDITS_DERIVED_FLAG; never strip it."
    - "A flagged record with no hs_credits fails validation."
  validation_commands: ["python validate_dataset.py"]
verified:
  - by: openwiki/0.7.2
    at: 2026-12-07T08:19:51.609Z
sources:
  - id: openwiki-source-8855eb9573477e7873e7897f
    resource: repo://build_dataset.py
  - id: openwiki-source-f4028df2e6cbc977a8a316e1
    resource: repo://build_html.py
  - id: openwiki-source-0d9aa867d87d274dde2be704
    resource: repo://classify_courses.py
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
  - id: openwiki-source-69b3e709da74097864f54cca
    resource: repo://PIPELINE.md
  - id: openwiki-source-374b3cc49daeedc423bd4b75
    resource: repo://validate_dataset.py
generated: { by: "openwiki/0.7.2", at: "2026-12-07T08:19:51.609Z" }
---

# HS credit values: published versus derived

Everything downstream (the viewer's credit column, graduation counting) depends on `credits_total`, so where each college's number comes from matters. `classify()` turns it into `hs_credits = credits_total / 5` (5 quarter credits = 1.0 HS credit, rounded to 2 places; `{min,max}` converts both ends). The conversion rule is hard-coded in `classify_courses.classify`; the [statewide plan](../planning/future-initiatives.md) names this ratio as a seam it would have to make configurable.

## Source of the credit figure per college

| College | Source | Implementation |
|---|---|---|
| Bates | `field-credits` on detail page | `parsers/drupal.py` `CREDITS_RE` |
| Clover Park | `div.credits` | `parsers/smartcatalog.py` |
| Green River | plain text `Credits: N` | `acalog.CREDITS_TEXT_RE` fallback |
| Olympic | `<strong>Credits:</strong><strong>N</strong>` | `acalog.CREDITS_RE` |
| TCC | catalog CSV export "Total Credits" (JSON is null for ~86%) | `coursedog._fetch_credits_csv`, `_resolve_credits` |
| Pierce | **derived** from contact hours | `base.derive_credits_from_contact_hours` |

Two silent failures shaped this design: Green River's markup differs from Olympic's so one regex left all its credits `None`; and Pierce publishes no credit field at all.

Note that the Acalog path (`acalog._parse_detail`) runs the published patterns for every Acalog college, so Pierce is derived only when neither `CREDITS_RE` nor `CREDITS_TEXT_RE` finds a figure on its detail page.

### TCC credit resolution

TCC is the only college whose credits do not come from its detail pages. `coursedog.parse` reads the Active course list from the Coursedog JSON search endpoint and separately reads the catalog's CSV export. The CSV has no code column, so the two are joined by position. Before any credit is attached, the parser compares the first 120 characters of each description in both sources and raises `CoursedogError` if the row counts or any description disagree. `_resolve_credits` then picks, per course, in this order: a JSON `min`/`max` range; a range from an earlier scrape (`credits_fallback_path`) only when its minimum equals the CSV figure; otherwise the CSV's single figure. The CSV publishes only one figure, so a variable-credit course appears at its minimum unless a range is recovered. Courses with an empty CSV cell keep `credits_total: None` and are counted in a log line.

## Pierce derivation

`derive_credits_from_contact_hours` parses `Lecture/Lab/Clinical Contact Hours N` (via `parse_contact_hours`) and sums lecture/10 + lab/20 + clinical/30 (`CONTACT_HOURS_PER_CREDIT`, WA quarter-credit convention), rounded to 2 places. `parse_contact_hours` keeps an explicit 0 distinct from an absent entry, and the sum skips zero entries. The function returns `None` when there is no table or the declared hours total zero. `acalog._parse_detail` calls it only when no published credit was found and sets `credits_derived`; `acalog.parse` then adds `base.CREDITS_DERIVED_FLAG` to `review_flags`. Examples: 50 lecture -> 5.0; 40 lecture + 40 lab -> 6.0; 5 lecture + 45 clinical -> 2.0. Two Pierce courses (EMS150, SSBH125) have no table and stay valueless.

Validation evidence recorded in `PIPELINE.md`: all 164 Pierce CCNs also offered by peer colleges derive a value that at least one peer assigns. Peers disagree with each other on lab sciences (BIOL&241 is 5.0 at four colleges and 6.0 at Olympic), so the check is "inside the peer range", not "equals the mode". The validator's `validate_credits` docstring quotes a different figure (139 of 150 CCN courses "match" peers, using lecture/10 + lab/20 only). It uses another count and criterion, so do not compare the two numbers directly; `PIPELINE.md` is the source for the 164-course result. No unit test in the repository exercises the derivation; the build-time validators below are the guard.

The derivation is still unpublished data: Pierce's registrar is the authority before it counts toward a graduation requirement.

Pierce is also pinned to Acalog `catoid=17`, which is the 2023-2024 catalog although `catalog_year` is labelled 2025-2026; updating is blocked by the WAF ([catalog refresh](../operations/catalog-refresh.md)). Treat the label as known-inaccurate.

## Guardrails

- **Flag:** `CREDITS_DERIVED_FLAG` starts with the text `Credit value DERIVED from published contact hours`; the validator (`DERIVED_CREDITS_PREFIX`) and the viewer (`DERIVED_CREDITS_RE`) both match on that prefix, so changing the wording means changing all three.
- **Flag survival:** `classify()` carries ingest-stage `review_flags` forward and de-duplicates them, so the derived flag persists through every re-classification.
- **Viewer:** `derivedMark` renders a `derived` badge with the flag as tooltip in the **public** view too ([viewer](../architecture/viewer-and-decisions.md)).
- **Validator:** `validate_derived_credits` errors on a flagged record with `hs_credits is None` and warns with counts; `validate_credits` errors if more than `MAX_MISSING_CREDITS` (25%) of a college lacks credits (`CREDITS_EXEMPT` is now empty, so Pierce is held to the same bar). See [validation and deploy](../operations/validation-and-deploy.md).
- Sub-100 courses still get `hs_credits`, but are flagged for Fresh Start (Open Doors) review ([classification](classification.md)).

## Change recipe: a new credit source or ratio

Change the parser (not the classifier) so `credits_total` is correct; if the value is inferred, attach a flag using the shared prefix; confirm with `python build_dataset.py <inst>` plus `python validate_dataset.py`; variable credit stays a `{min,max}` dict end to end. A change to the ratio itself is a change in `classify_courses.classify` and in `CONTACT_HOURS_PER_CREDIT`, and the flag text, which spells out the formula, must be updated to match.
