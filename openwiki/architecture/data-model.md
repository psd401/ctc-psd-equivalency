---
type: Data Model
title: Course record and decision data model
description: Shape of the course record produced by parsers and classify(), the validator's required-shape and freshness checks, and the append-only decisions Sheet schema (v2) that the viewer overlays at runtime.
tags: [schema, records, decisions]
openwiki:
  roles: [architecture, domain]
  change_kinds: [schema, serialization]
  source_paths: [parsers/base.py, classify_courses.py, validate_dataset.py, build_html.py]
  symbols: [make_record, dedupe, classify, CLASSIFIED_FIELDS, effective, normalizeDecision]
  invariants:
    - "Parsers emit parser-owned fields; classify() owns the CLASSIFIED_FIELDS and is idempotent."
    - "A record is unique per (institution, code)."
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
  - id: openwiki-source-5fa23a5d5209fe6875648788
    resource: repo://merge_catalogs.py
  - id: openwiki-source-e271602d49b20b66113c925b
    resource: repo://parsers/base.py
  - id: openwiki-source-69b3e709da74097864f54cca
    resource: repo://PIPELINE.md
  - id: openwiki-source-23775c3de52f3ab95a13cb8b
    resource: repo://README.md
  - id: openwiki-source-374b3cc49daeedc423bd4b75
    resource: repo://validate_dataset.py
generated: { by: "openwiki/0.7.2", at: "2026-12-07T08:19:51.609Z" }
---

# Course record and decision data model

The repository has two data layers that meet in the browser. The **course record** is a plain JSON dict produced by the parsers and then enriched by the classifier. The **decision row** is a human (or AI-assisted) override stored in an append-only Google Sheet and overlaid on the base record at view time. The base dataset is never edited by decisions.

## Course record

A record is a plain JSON dict built by `parsers.base.make_record`. There is no schema class. The field contract is written as a docstring in `parsers/base.py`, and the only code that enforces it after a build is [`validate_dataset.py`](../operations/validation-and-deploy.md). The docstring says enforcement happens at the parser-output boundary in `build_dataset.py`, but `build_dataset.py` contains no such check. It classifies each parser's output and writes it out.

```mermaid
erDiagram
  COURSE ||--o{ COMPONENT : has
  COURSE {
    string institution
    string code
    bool is_common_course
    string common_code
    string title
    string department
    string description
    any credits_total
    string prerequisites
    string catalog_year
    string uploaded_at
    string source_url
    list review_flags
  }
  COMPONENT {
    string type
    float credits
  }
```

Caption: parser-owned course fields and the optional component list. Components carry a `type` and, where the parser has it, a `credits` value.

### Parser-owned fields (`make_record`)

`make_record` takes keyword arguments and returns the parser-owned fields: `institution`, `code`, `is_common_course`, `common_code`, `title`, `department`, `description`, `components`, `credits_total`, `prerequisites`, `catalog_year`, `uploaded_at`, and `source_url`.

- `code` goes through `normalize_code`: it is trimmed, uppercased, and stripped of spaces, and `&` is kept. Examples are `MATH&151` and `BUS101`.
- `is_common_course` and `common_code` come from `COMMON_COURSE_RE` (`PREFIX&NNN`). A match marks a WA Common Course Number (CCN), a statewide join key across colleges.
- `title`, `department`, `description`, and `prerequisites` pass through `normalize_text`. It decodes HTML entities and folds smart quotes and non-breaking spaces to ASCII. An empty department becomes `None`.
- `credits_total` is a float, a `{min, max}` dict for variable credit, or `None`. Its meaning is covered in [credit values](../domain/credit-values.md).
- `components` is a list of `{type, credits}` entries such as Lecture, Lab, or Clinical, with variants that carry `credits_min` and `credits_max`. When a parser has no structured data, `infer_components_from_text` builds the list from prose. It prefers an explicit "<Type> Contact Hours N" table, and it drops components declared with zero hours. Its keyword fallback returns entries that carry only `type`. The classifier uses components mainly to detect lab sciences.

### Stamping: `catalog_year` and `uploaded_at`

These two fields are not computed by the parsers. Each institution's `INSTITUTIONS` entry in `build_dataset.py` declares `catalog_year`, `uploaded_at`, and `source_url`, and the orchestrator passes that config to the parser. Examples are `"2026-2027"` for TCC and Clover Park, and `"2025-2026"` for Olympic, Green River, and Pierce. The config's `uploaded_at` is `date.today()` at the time the module loads. `make_record` takes its `uploaded_at` argument if one is given and otherwise uses today's date.

Bates is a special case. Its Drupal catalog has no year marker, so its `catalog_year` is `"scraped <YYYY-MM-DD>"`, not a guessed edition. Each run also writes an archive snapshot under `archives/<catalog_year>/<inst>.json`. If the raw records have no `catalog_year`, the archive falls back to the config value, and then to `"unknown"`.

### Classifier-owned fields

`classify()` in `classify_courses.py` returns `{**course, ...}`. It keeps every parser field and overwrites or adds these fields:

- `hs_credits`: `credits_total / 5`, rounded to two decimals. A `{min, max}` dict stays a dict.
- `level` and `is_sub_100`: the number parsed from the code, and whether it is below 100.
- `credit_types`: the primary type followed by the secondaries. Secondaries are deduplicated and the primary is removed.
- `primary_credit_type`: the primary, which is always `credit_types[0]`.
- `credit_type`: a deprecated alias of the primary, kept for older readers.
- `classification_rule`: which tier decided the primary. The values are `specific:<inst>:<code>`, `common-course:<ccn>`, `prefix:<inst>:<pfx>`, `prefix:<pfx>`, or `fallback`. The tiers are described in [classification](../domain/classification.md).
- `confidence`: the rule's confidence score.
- `review_flags`: see below.

The tuple `CLASSIFIED_FIELDS` in `validate_dataset.py` names these owned fields: `credit_type`, `credit_types`, `primary_credit_type`, `hs_credits`, `level`, `is_sub_100`, `classification_rule`, `confidence`, and `review_flags`. Everything else on a record comes from the parser.

### `review_flags`

`review_flags` is a list of strings with three sources. First, ingest-time flags come from the parser, for example `CREDITS_DERIVED_FLAG` for Pierce's derived credits, or flags added by `retain_unpublished.py`. Second, `classify()` appends rule flags such as the sub-100 review flag. Third, the list is deduplicated with `dict.fromkeys`, which keeps the first occurrence's order. This makes re-running `classify()` over its own output idempotent. `classify_courses.py` re-runs it over the stored merged dataset, and `build_dataset.py` invokes that step after every run, so the dedupe is what stops flags from growing on every run.

### Deduplication and merging

`dedupe(records)` in `parsers/base.py` keeps one record per `(institution, code)`, choosing the one with the longest description, and sorts the result by institution and code. No call site inside the build orchestrator or the merge step uses it, so it is a helper available to parsers rather than a step in the pipeline. `merge_catalogs.py` concatenates the per-institution `catalogs/*-courses-classified.json` files into `ctc-courses-classified.json` and does no deduplication. `build_dataset.py` then re-runs `classify_courses.py` over the merged file, because each per-college file was classified when that college was last scraped.

### What the validator checks

`validate_dataset.py` runs as a CLI after a build and exits with status 1 when any ERROR is found. Its checks cover these rules:

- **Shape.** Each record must have truthy `institution`, `code`, `credit_types`, and `catalog_year`, and a non-blank `title`. There must be no duplicate `(institution, code)` pair. These are the checks the code performs. The validator does not check every field listed in the `make_record` contract.
- **Credit types.** Every entry in `credit_types` must be in `VALID_TYPES`, which mirrors the taxonomy in `classify_courses.py`. A record with more than one type must not include `Elective`. A record with no type at all is an error.
- **Flags.** `review_flags` must not contain duplicates. A duplicate means `classify()` was not idempotent.
- **Derived credits.** A record whose flags include the derived-credit prefix must carry an `hs_credits` value.
- **Catalog year.** A college must not carry more than one `catalog_year`. Mixed editions across colleges are only a warning.
- **Freshness.** `validate_classification_current` re-runs `classify()` on every record and reports an error if any `CLASSIFIED_FIELDS` value differs from the stored one. This catches a stored classification that predates the current rules. Shape checks would not catch it, because the records are still well-formed.

Coverage floors, credit completeness, and CCN consistency are also checked, but they are dataset-level checks and are described in [validation and deploy](../operations/validation-and-deploy.md).

## Decisions (human overrides)

Decisions are not stored in the repository. They live in a Google Sheet behind an Apps Script web app. The viewer reaches that web app through `APPS_SCRIPT_URL` in `build_html.py`. The backend code under `decisions_setup/` and its setup runbook are outside this wiki's scope, so this section describes only the schema and the client-side behavior that the README, PIPELINE, and `build_html.py` define.

The v2 schema is append-only and has these 16 columns:

```
decision_id | course_code | institution | applies_to | status |
override_credit_types | override_hs_credits | rationale | decided_by |
decided_date | source_citation | decided_for_year |
is_current | superseded_by | created_at | last_updated
```

```mermaid
erDiagram
  COURSE ||--o{ DECISION : "matched by course_code and institution"
  DECISION ||--o| DECISION : "superseded by"
  DECISION {
    string decision_id
    string course_code
    string institution
    string applies_to
    string status
    string override_credit_types
    string override_hs_credits
    string rationale
    string decided_by
    string decided_date
    string source_citation
    string decided_for_year
    string is_current
    string superseded_by
    string created_at
    string last_updated
  }
```

Caption: a decision row targets a course by `course_code` and `institution`, and a superseded row points at its replacement.

### Pipe-delimited fields

`applies_to` and `override_credit_types` are pipe-delimited strings in the Sheet.

- `applies_to` can be `all`, which applies the decision at every college offering the code. It can also be a single institution id such as `tcc`, or a subset such as `tcc|olympic`.
- `override_credit_types` lists the replacement credit types. The client splits the string on `|`, trims each part, and drops empty parts. It writes arrays back as pipe-joined strings.
- The README says WA Common Course Numbers default to `applies_to=all`. In the editor, the `all` box is pre-checked for `&`-prefixed courses. Local courses can only be scoped to their own institution. If no scope box is checked on save, the client falls back to the row's own institution.

### Append-only history

The model is documented as follows: every save adds a new row. The prior current row gets `is_current=FALSE` and `superseded_by=<new_id>`. The audit trail for one course is read with `GET /exec?action=history&course_code=X&institution=Y`.

The browser does not interpret `is_current` or `superseded_by`. `fetchDecisions` reads the `list` response and writes each row into a map keyed by `course_code|institution`. If two rows share a key, the later one in the response wins. The overlay is therefore correct only when the list response returns one current row per key. The backend is outside this wiki's scope, so this page cannot confirm that property.

Status values offered by the editor are `pending`, `decided`, and `disputed`. The default for a new decision is `decided`. Decisions made by the AI-assisted audit are stamped with a `decided_by` value that names that workflow, and bulk runs are described in the [OSPI audit workflow](../workflows/ospi-audit.md).

### Client overlay: `effective()`

`effective(c)` in `build_html.py` computes the values a viewer sees for one course. The base record is never changed.

```mermaid
flowchart TD
  A["Course record with auto credit_types"] --> B{"Decision for course_code and institution?"}
  B -- yes --> D["Use that decision"]
  B -- no --> C{"Decision with applies_to all for common_code or code?"}
  C -- yes --> D
  C -- no --> E["Keep auto values"]
  D --> F{"override_credit_types non-empty?"}
  F -- yes --> G["Replace credit_types after dropping Elective when others remain"]
  F -- no --> H["Keep auto credit_types"]
  D --> I{"override_hs_credits set?"}
  I -- yes --> J["Replace hs_credits"]
  I -- no --> K["Keep auto hs_credits"]
```

Caption: the lookup order and override rules that `effective()` applies to each course.

- The direct match uses the decision's `institution`, regardless of its `applies_to`. The all-scope match is used only when `applies_to` contains `all`.
- `dropRedundantElective` keeps `Elective` only when it is the sole type. The same rule is enforced by the validator.
- `override_hs_credits` replaces `hs_credits` only when it is neither blank nor null.

### Clearing a decision

"Clear" in the editor does not delete a row. It appends a `pending` row with no overrides, `rationale` set to `(cleared)`, and blank `decided_by` and `decided_date`. After a successful save, the client also removes the local entry for that key. Because the cleared row has no overrides, `effective()` falls back to the auto classification. The viewer's behavior, redaction, and local cache are covered in [viewer and decisions](viewer-and-decisions.md).
