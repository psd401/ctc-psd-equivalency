---
type: Domain Logic
title: Classification
description: How classify() in classify_courses.py assigns each course a primary WA SBE / PSD credit type and confidence through the five-tier resolution, plus secondary types, the science lab rule, the 15-type taxonomy, the review-flag and idempotency rules, and the 2026 dated decision categories.
tags: [classification, credit-types, wa-sbe, rules]
openwiki:
  roles: [domain]
  change_kinds: [rules, overrides, classifier]
  source_paths: [classify_courses.py, parsers/base.py, validate_dataset.py]
  symbols: [classify, _resolve_primary, _resolve_secondaries, SPECIFIC_OVERRIDES, COMMON_COURSE_OVERRIDES, PREFIX_DIRECT_BY_INSTITUTION, PREFIX_DIRECT_UNIVERSAL, SECONDARY_TYPES_COMMON, SECONDARY_TYPES_BY_INSTITUTION, SECONDARY_TYPES_BY_PREFIX, TYPES]
  invariants:
    - "classify() is idempotent over its own output and deduplicates review_flags."
    - "Most specific rule wins: specific > common-course > institution prefix > universal prefix > fallback."
    - "Elective is the catch-all: validate_types reports an error when Elective is stored alongside another credit type; classify() itself does not enforce this."
  validation_commands: ["python classify_courses.py", "python validate_dataset.py"]
verified:
  - by: openwiki/0.7.2
    at: 2026-12-07T08:19:51.609Z
sources:
  - id: openwiki-source-ce21294a5442a675f0fc6b9d
    resource: repo://audit_credit_type.py
  - id: openwiki-source-8855eb9573477e7873e7897f
    resource: repo://build_dataset.py
  - id: openwiki-source-f4028df2e6cbc977a8a316e1
    resource: repo://build_html.py
  - id: openwiki-source-0d9aa867d87d274dde2be704
    resource: repo://classify_courses.py
  - id: openwiki-source-5fa23a5d5209fe6875648788
    resource: repo://merge_catalogs.py
  - id: openwiki-source-374b3cc49daeedc423bd4b75
    resource: repo://validate_dataset.py
generated: { by: "openwiki/0.7.2", at: "2026-12-07T08:19:51.609Z" }
---

# Classification

Start here when a course lands on the wrong PSD credit type, when a decider hands back an override, or when a new course prefix appears. All rules live in `classify_courses.py`: module-level dicts hold the decisions, and the function `classify()` applies them. The classifier runs once per record during ingest in `build_dataset.py`, and again over the whole merged dataset afterwards (see [Re-classification after merge](#re-classification-after-merge)). Pipeline context is in [pipeline overview](../architecture/pipeline-overview.md); the record fields it writes are in [data model](../architecture/data-model.md).

## Taxonomy

`TYPES` in `classify_courses.py` lists 15 credit types. The same 15 appear in `VALID_TYPES` in `validate_dataset.py` and in the `ctypes` list in `build_html.py`:

- ELA, Math, Science (Lab), Science (Non-Lab)
- Social Studies - US History, Social Studies - World History, Social Studies - Washington State History, Social Studies - Civics, Social Studies - Elective
- Fine & Performing Arts, World Language, Health, PE / Fitness, CTE
- Elective (the catch-all)

Adding a type means updating all of these: `TYPES`, `VALID_TYPES`, `ctypes`, the `PILL_CLASS` map in the embedded viewer script of `build_html.py`, and the `ALL_TYPES` constant in `audit_credit_type.py`. The validator's freshness and type checks fail on any mismatch that reaches the dataset ([validation and deploy](../operations/validation-and-deploy.md)).

## Resolution tiers

The primary type comes from `_resolve_primary(institution, code, is_common, common_code)`. Tiers are tried in order and the first match wins. The winning label is stored in `classification_rule`.

```mermaid
flowchart TD
  S["course code + institution"] --> T1{"SPECIFIC_OVERRIDES has (inst, code)?"}
  T1 -- yes --> R1["rule specific:inst:code"]
  T1 -- no --> T2{"is_common and CCN in COMMON_COURSE_OVERRIDES?"}
  T2 -- yes --> R2["rule common-course:ccn"]
  T2 -- no --> T3{"prefix in PREFIX_DIRECT_BY_INSTITUTION[inst]?"}
  T3 -- yes --> R3["rule prefix:inst:pfx"]
  T3 -- no --> T4{"prefix in PREFIX_DIRECT_UNIVERSAL?"}
  T4 -- yes --> R4["rule prefix:pfx"]
  T4 -- no --> R5["fallback: Elective at 0.30 confidence"]
```

Caption: the five tiers and their stored labels. The prefix is the leading letters of the code, taken with `re.match(r"([A-Z]+)", code)`.

| Tier | Table (module-level dict) | Key | Scope and purpose |
|---|---|---|---|
| 1 | `SPECIFIC_OVERRIDES` | `(institution, code)` | One college's local course. Applies regardless of CCN status. |
| 2 | `COMMON_COURSE_OVERRIDES` | Common Course Number (`&` code) | Statewide-equivalent decisions. Consulted only when the record has `is_common` set and a `common_code` present in the table. A change here affects every college offering that CCN. |
| 3 | `PREFIX_DIRECT_BY_INSTITUTION` | `institution`, then prefix | Local prefixes whose meaning differs by college, mostly workforce-track CTE. |
| 4 | `PREFIX_DIRECT_UNIVERSAL` | prefix | Default meaning of a prefix across all colleges. |
| 5 | (none) | — | Fallback: `Elective`, confidence 0.30, flag `Unmapped prefix '<pfx>' — review`, rule label `fallback`. |

Each table value is a tuple `(credit_type, confidence, review_flags)`. The rule labels follow the tier: `specific:<inst>:<code>`, `common-course:<CCN>`, `prefix:<inst>:<pfx>`, `prefix:<pfx>`, or `fallback`.

Practical consequences:

- Tiers 1 and 2 beat the per-institution prefix table. Tier 3 beats the universal prefix table, so one college can diverge from the default for the same prefix without touching the universal table.
- Because tier 2 is keyed by CCN, a CCN decision is statewide. Use tier 1 for a course that only one college offers in that form.
- A record with no `institution` field is treated as `tcc` by `classify()`.

## Confidence and the fallback

Confidence is a value in each table, not a computed score. The tables use:

- 0.85 to 0.95 for decided rules. The manual-review prefix tables use 0.85 with the shared `_PFX_FLAG` flag.
- Lower values (0.60 to 0.80) for default prefix mappings that are known to be ambiguous, for example Engineering, Humanities, and HIST/POLS defaults.

The `fallback` tier is the only path that returns a `0.30` confidence. Records on that path show `Elective` as primary and carry the unmapped-prefix flag, so a fallback record is always identifiable from its `classification_rule` and flag.

`classify_courses.py` prints a summary after each run. It counts records with `confidence < 0.70` as "low confidence." That threshold is broader than the fallback: some explicit `Elective` rules (for example tier 4 entries at 0.60 to 0.70) and some non-Elective default rules also fall below it. Do not treat "low confidence" and "fallback" as synonyms.

A 2026-06 statewide planning note cites a share of low-confidence records. That figure is a historical measurement from [the statewide plan](../planning/future-initiatives.md) and is not a current value. Recompute it from the classifier's output before quoting it.

## Secondary credit types

`_resolve_secondaries(institution, code, is_common, common_code, primary)` is independent of the tier that produced the primary. It concatenates three sources and then removes duplicates and the primary:

1. `SECONDARY_TYPES_COMMON`, keyed by CCN, only when `is_common` is true.
2. `SECONDARY_TYPES_BY_INSTITUTION`, keyed by `(institution, code)`.
3. `SECONDARY_TYPES_BY_PREFIX`, keyed by `(institution, prefix)`, applying to every course under that prefix.

The output `credit_types` is `[primary, *secondaries]`, so the primary is always `credit_types[0]`. Secondary tables never contain `Elective`, so the rule tables cannot produce an `Elective` plus another type. The validator still checks stored records for this (see [Verification](#verification)).

## Post-processing inside `classify()`

- **Level and Sub-100.** The level is parsed from the code (`[A-Z]+&?(\d+)`). Levels below 100 set `is_sub_100` and append `Sub-100 — Fresh Start (Open Doors) review`. Sub-100 courses keep their `hs_credits`. A Sub-100 `World Language` course also gets `Sub-100 World Language — verify HS credit eligibility`. The module docstring still says HS value is left null for Sub-100 courses; the code does not do that.
- **HS credits.** `credits_total / 5`, rounded to two decimals, applied to scalar and `{min, max}` values. Semantics and the Pierce exception are in [credit values](credit-values.md).
- **Science lab refinement.** Runs only when the primary starts with `Science`. It forces the result to `Science (Lab)` or `Science (Non-Lab)` using the first available evidence, in this order:
  1. A declared `<Type> Contact Hours <N>` table in the description (`parse_contact_hours` in `parsers/base.py`). This is authoritative in both directions, including a declared lab of zero.
  2. If a specific or common-course override made the decision, keep that decision. Only declared contact hours can overturn it. Stored components are not used for this case, because they can be inferred from prose.
  3. Stored `components` from the parser, where any type containing `Lab` counts.
  4. A `w/ Lab` or `with Lab` title. The pattern is deliberately narrow so that a course merely named "…Lab" is not treated as a science lab.
- **Flags.** Ingest-stage `review_flags` from the incoming record are kept, rule flags are appended, and the list is deduplicated with `dict.fromkeys`, preserving the first occurrence's order.

## Dated decisions (2026)

Decisions dated in 2026 are recorded only in code comments and as rule flags. The table below records the decision categories, the table they live in, and the date stated in the code. It is a map of where to look; read the comment before changing a row.

| Decision category | Table | Date in code |
|---|---|---|
| Communication Studies CCNs (`CMST&101`, `&210`, `&230`, `&240`) set to ELA at every college | `COMMON_COURSE_OVERRIDES` | 2026-06-11 (`&101`), 2026-09-01 (others) |
| `CMST&220` set to ELA; its CTE secondary removed | `COMMON_COURSE_OVERRIDES`, `SECONDARY_TYPES_COMMON` | 2026-05-29 (secondary removal) |
| Economics CCNs (`ECON&201`, `ECON&202`): CTE secondary removed; Social Studies - Elective primary | `SECONDARY_TYPES_COMMON` | 2026-05-29 |
| `NUTR&101`: Health primary, Science (Non-Lab) secondary; earlier Health secondary removed | `COMMON_COURSE_OVERRIDES`, `SECONDARY_TYPES_COMMON` | 2026-05-29, 2026-09-01 |
| Engineering CCNs (`ENGR&204`, `ENGR&215`, `ENGR&224`, `ENGR&225`) normalized across colleges | `COMMON_COURSE_OVERRIDES` | 2026-09-01 |
| CCNs joined from Bates on 2026-09-02 (Anatomy & Physiology, Communication, Education CCNs) aligned to the answer the other colleges already give | `COMMON_COURSE_OVERRIDES` | 2026-09-02 |
| CCNs joined from TCC on 2026-09-02 (`EDUC&240`, `ENVS&101`) | `COMMON_COURSE_OVERRIDES` | 2026-09-02 |
| `CS&141`: CTE primary, Math secondary | `COMMON_COURSE_OVERRIDES`, `SECONDARY_TYPES_COMMON` | undated |
| Olympic Digital Media Arts courses promoted to Fine & Performing Arts | `SPECIFIC_OVERRIDES` | 2026-09-01 |
| College & Career / Financial Education (CCFE) courses at Olympic and TCC counted as CTE | `SPECIFIC_OVERRIDES` | 2026-09-02 |
| Clover Park digital-imaging courses gain a Fine & Performing Arts secondary; a course number was renumbered in the 2026-2027 catalog | `SECONDARY_TYPES_BY_INSTITUTION` | 2026-09-01 |
| Bates high-school-completion social studies and two Clover Park math courses promoted to specific types | `SPECIFIC_OVERRIDES` | 2026-06-11 |
| TCC community-health prefixes moved from Health to CTE (workforce track) | `PREFIX_DIRECT_BY_INSTITUTION["tcc"]` | 2026-05-29 (OSPI-standards audit) |
| Per-college prefix mappings for the other colleges | `PREFIX_DIRECT_BY_INSTITUTION` | 2026-06 manual review (flag text `Prefix mapping — manual review 2026-06`) |

Constraint: a CCN override changes every college that offers that CCN at the base layer. Use `SPECIFIC_OVERRIDES` for a single college's local course. After any change, run `python classify_courses.py && python validate_dataset.py`. `validate_ccn_consistency` warns when colleges still resolve the same CCN differently.

## Re-classification after merge

Classification happens twice in each `build_dataset.py` run, and the second pass is required:

1. Each college's records are classified when that college is scraped (`run_one` calls `classify()` per record and writes `catalogs/<inst>-courses-classified.json`).
2. `merge_catalogs.py` concatenates those per-college files into `ctc-courses-classified.json`. It does no classification and no deduplication.
3. `build_dataset.py` then runs `classify_courses.py` over the merged file.

The second pass exists because each per-college file is frozen at its last scrape. Without it, a rule added to `classify_courses.py` would reach only the colleges that were scraped again, and the other colleges would keep superseded classifications. The orchestrator runs this step even when a college scrape failed, so the other colleges stay current. The validator cannot detect the gap by shape or count, because the stale records are still well-formed ([validation and deploy](../operations/validation-and-deploy.md)). This is why `validate_classification_current` exists.

## Why idempotency is a hard requirement

`classify_courses.py` reads and rewrites `ctc-courses-classified.json` in place, and `classify()` carries ingest-stage flags forward from its input. Re-running it over its own output must therefore give identical results. Without the `dict.fromkeys` dedupe, each run would append another copy of every rule flag.

`validate_dataset.validate_classification_current` re-runs `classify()` over each record and reports an error when any `CLASSIFIED_FIELDS` value differs from the stored one (`credit_type`, `credit_types`, `primary_credit_type`, `hs_credits`, `level`, `is_sub_100`, `classification_rule`, `confidence`, `review_flags`). Any new rule must therefore be idempotent, and the dataset must be re-classified after every rule edit.

## Interplay with human decisions

Rules in this file produce the **base layer** only. District decisions recorded in the decisions Sheet are overlaid at view time by the viewer ([viewer and decisions](../architecture/viewer-and-decisions.md)) and never change this file's output. Verdicts from the [OSPI-standards audit](../workflows/ospi-audit.md) that should be permanent are folded back into these tables by hand.

## Verification

- `validate_types` errors on unknown credit types, on any record with `Elective` plus another type, and on records with no type.
- `validate_flags` errors on duplicate `review_flags`, which indicates `classify()` is not idempotent.
- `validate_ccn_consistency` warns when a CCN resolves differently across colleges.
- `validate_classification_current` errors when stored classifications differ from the current rules.

There is no unit-test file for the classifier. The validator is the regression net.

## Change recipe: add or change a rule

1. Choose the narrowest tier that fits: a specific code (tier 1), then a CCN (tier 2), then an institution prefix (tier 3), then a universal prefix (tier 4).
2. Edit the table in `classify_courses.py`. Use confidence 0.85 to 0.95 for decided rules, and add a flag that records the decision and its date.
3. Run `python classify_courses.py`. It prints the credit-type distribution and the Sub-100, flagged, and `< 0.70` counts.
4. Run `python build_html.py && python validate_dataset.py`.
5. Optional: run `python diff_catalogs.py <old> <new>` between snapshots to see "Credit-type changed" and "Confidence dropped" rows.

Do not hand-edit `ctc-courses-classified.json` or the per-college classified files. They are regenerated, and `validate_classification_current` will flag hand edits that disagree with the rules.
