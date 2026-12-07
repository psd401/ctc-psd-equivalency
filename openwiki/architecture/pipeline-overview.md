---
type: Architecture Overview
title: Pipeline overview - scrape, merge, classify, build, publish
description: End-to-end data flow of the CTC-to-PSD course equivalency pipeline, from catalog scrape through merge, re-classification, validation and deploy staging, with the scripts, intermediate artifacts, daily build order, and ordering invariants.
tags: [pipeline, python, data-flow]
openwiki:
  roles: [architecture, workflow]
  change_kinds: [pipeline, lifecycle, artifacts]
  source_paths: [build_dataset.py, merge_catalogs.py, classify_courses.py, build_html.py, validate_dataset.py, deploy.sh, parsers/__init__.py, parsers/base.py, parsers/coursedog.py, parsers/tcc.py]
  symbols: [INSTITUTIONS, PARSERS, run_one, COLLAPSE_THRESHOLD, classify, emit, validate_classification_current, CHECKS]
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
  - id: openwiki-source-828d24ee9ccc8738afe410fb
    resource: repo://deploy.sh
  - id: openwiki-source-5fa23a5d5209fe6875648788
    resource: repo://merge_catalogs.py
  - id: openwiki-source-7eaaa235bf0652bc0caf3431
    resource: repo://parsers/__init__.py
  - id: openwiki-source-48372eeddd0e1a50f37886dc
    resource: repo://retain_unpublished.py
  - id: openwiki-source-8a25f1c7ae14d347dd968bf1
    resource: repo://run_acalog_overnight.sh
  - id: openwiki-source-374b3cc49daeedc423bd4b75
    resource: repo://validate_dataset.py
generated: { by: "openwiki/0.7.2", at: "2026-12-07T08:19:51.609Z" }
---

# Pipeline overview

The repo is a flat set of Python scripts with no package manifest and no test suite. `validate_dataset.py` is the quality gate. The pipeline scrapes six Washington community and technical college catalogs, classifies each course to a PSD high-school credit type under the WA SBE 24-credit framework, and emits two single-file HTML tools plus a JSON sidecar. Product context lives in [README.md](../../README.md). The long operational guide is [PIPELINE.md](../../PIPELINE.md); this page is the canonical description of how the stages connect and which invariants must hold.

## Repository layout

Generated data and code that the pipeline reads or writes:

```
catalogs/                      per-college raw and classified JSON (generated)
archives/<catalog_year>/       per-college classified snapshots (input to diff_catalogs.py)
parsers/
  __init__.py                  PARSERS registry: platform key -> parse function
  base.py                      make_record, normalize_code, parse_credit_string, parse_contact_hours
  coursedog.py                 TCC live Coursedog catalog API, registry key "tcc"
  tcc.py                       legacy PDF-text parser, registry key "tcc-pdf" (reproduces older scrapes)
  acalog.py                    Olympic, Green River, Pierce
  smartcatalog.py              Clover Park
  drupal.py                    Bates
build_dataset.py               orchestrator: parse, guard, classify, archive, merge, re-classify
merge_catalogs.py              per-college classified files -> ctc-courses-classified.json
classify_courses.py            classify(); CLI re-classifies the merged file in place
build_html.py                  writes ctc-psd-decisions.html, ctc-psd-equivalency.html, equivalency-data.json
validate_dataset.py            quality gate over equivalency-data.json
deploy.sh                      rebuilds HTML, validates, stages public files into docs/
retain_unpublished.py          optional out-of-band step that re-adds unpublished courses (not called by build_dataset.py)
```

`apply_audit_decisions.py` and `decisions_setup/` are referenced in [PIPELINE.md](../../PIPELINE.md) and [README.md](../../README.md) but are not present in this checkout; the OSPI audit tooling is covered in [OSPI audit](../workflows/ospi-audit.md).

## Stages and artifacts

```mermaid
flowchart LR
  A["Scrape via parsers.PARSERS"] --> B["Collapse guard and raw JSON"]
  B --> C["classify per record"]
  C --> D["Per-college classified JSON and archive snapshot"]
  D --> E["merge_catalogs.py"]
  E --> F["classify_courses.py re-run in place"]
  F --> G["build_html.py"]
  G --> H["validate_dataset.py on equivalency-data.json"]
  H --> I["deploy.sh copies to docs"]
```

Caption: `build_dataset.py` drives scrape, classify, archive, merge and re-classify. `build_html.py` runs next, then validation gates the staging step in `deploy.sh`. Validation runs after the HTML build because it checks the sidecar that `build_html.py` writes.

| Stage | Owner | Output |
|---|---|---|
| Parse one college | `build_dataset.run_one` looks up `parsers.PARSERS[cfg["parser"]]` ([catalog parsers](../integrations/catalog-parsers.md)) | `catalogs/<inst>-courses.json` (raw) |
| Collapse guard | `build_dataset.run_one`, before any write | raises instead of overwriting when the scrape collapses |
| Classify | `classify_courses.classify`, called per record in `run_one` ([classification](../domain/classification.md)) | `catalogs/<inst>-courses-classified.json` |
| Archive | `build_dataset.run_one` | `archives/<catalog_year>/<inst>.json` |
| Merge | `merge_catalogs.main` | `ctc-courses-classified.json` |
| Re-classify merged | `classify_courses.py`, run as a subprocess by `build_dataset.main` | same file, rewritten in place |
| Build outputs | `build_html.py` ([viewer and decisions](viewer-and-decisions.md)) | `ctc-psd-decisions.html`, `ctc-psd-equivalency.html`, `equivalency-data.json` |
| Validate | `validate_dataset.py` (default input `equivalency-data.json`) ([validation and deploy](../operations/validation-and-deploy.md)) | exit status only |
| Stage | `deploy.sh` | `docs/index.html`, `docs/equivalency-data.json`, `docs/.nojekyll` |

Generated data (`catalogs/`, `archives/`, the merged JSON, the sidecar and the HTML) is not hand-edited source. Many of these paths are excluded from OpenWiki by `.openwikiignore`.

Parser selection is by registry key. TCC is configured with parser `"tcc"`, which resolves to `coursedog.parse` and reads the Coursedog catalog live. The `"tcc-pdf"` key maps to the legacy `tcc.parse` path, which is kept for reproducing older scrapes from archived PDF text. Olympic, Green River and Pierce share `acalog.parse`; Clover Park uses `smartcatalog.parse`; Bates uses `drupal.parse`.

## Daily build sequence

```mermaid
sequenceDiagram
  participant Op as Operator
  participant BD as build_dataset.py
  participant PR as Parser
  participant MG as merge_catalogs.py
  participant CL as classify_courses.py
  participant BH as build_html.py
  participant VD as validate_dataset.py
  Op->>BD: python build_dataset.py
  loop each selected college
    BD->>PR: parse(config)
    PR-->>BD: raw records
    alt scrape under COLLAPSE_THRESHOLD of prior raw file
      BD-->>BD: raise and keep existing files
    else
      BD-->>BD: write raw, classified and archive
    end
  end
  BD->>MG: subprocess merge
  MG-->>BD: ctc-courses-classified.json
  BD->>CL: subprocess re-classify
  CL-->>BD: merged file rewritten
  BD-->>Op: exit 1 if any college failed, else exit 0
  Op->>BH: python build_html.py
  BH-->>Op: HTML and sidecar written
  Op->>VD: python validate_dataset.py
  VD-->>Op: exit 1 on any ERROR
```

Caption: the daily build from a clean checkout. `deploy.sh` performs the same HTML build and validation itself before it copies files into `docs/`.

## Ordering invariants

- **Merge and re-classify always run after the college loop.** `build_dataset.main` runs `merge_catalogs.py` and then `classify_courses.py` even when a college failed, so the other colleges stay current. Both subprocesses use `check=True`, so a failure in either one stops the run with a non-zero exit.
- **Re-classification after merge is mandatory.** Each per-college classified file is frozen at its last scrape. Without the re-run, a rule added to `classify_courses.py` would silently not reach colleges that were not re-scraped. `validate_dataset.validate_classification_current` re-runs `classify()` over the published records and fails the build when any classified field differs from the stored value.
- **Collapse guard runs before any write.** `run_one` refuses to overwrite `<inst>-courses.json` when the new raw count is below `COLLAPSE_THRESHOLD` (default 0.5, env `COLLAPSE_THRESHOLD`) of the non-zero count already on disk. `FORCE_SCRAPE=1` sets the threshold to 0. The guard only applies when a prior raw file exists. Because the raise happens before the write, the college's raw file, classified file and archive snapshot are all left untouched. Details are in [catalog refresh](../operations/catalog-refresh.md).
- **Exit status reports college failures.** `build_dataset.main` exits 1 when no institution is selected, and again after merge and re-classify when any college failed. Failure output names the colleges, and their existing files are left untouched.
- **Archive keying.** `run_one` keys the archive by the first record's `catalog_year`, then the config's `catalog_year`, then `"unknown"`. Bates uses `scraped <date>` because its catalog has no year. Only `run_one` writes archives, so merge and re-classify do not change them.
- **Validation gates publishing, not the scrape.** `build_dataset.py` never runs `build_html.py` or `validate_dataset.py`. `deploy.sh` runs `build_html.py`, then `validate_dataset.py` unless `SKIP_VALIDATE=1`, and aborts on failure before copying anything into `docs/`.
- **Institution config lives in several places.** `INSTITUTIONS` in `build_dataset.py` holds parser name, scrape config and the `enabled` flag. `INSTITUTIONS` in `build_html.py` holds the id and label order for filters. `EXPECTED_INSTITUTIONS` in `validate_dataset.py` holds the count floors. `parsers/__init__.PARSERS` also needs an entry when the platform is new.
- **Explicit selection overrides `enabled`.** `build_dataset.main` filters requested names against `INSTITUTIONS` without checking `enabled`, so a disabled college runs when named on the command line. Unknown names are dropped silently; the run fails only when nothing valid is selected.
- **Default paths depend on the working directory.** `classify_courses.py` reads and writes the relative path `ctc-courses-classified.json`. `merge_catalogs.py` and `build_html.py` resolve paths from the script location. Run the pipeline from the repository root.
- **Shell wrappers default to the local venv.** `deploy.sh` and `run_acalog_overnight.sh` use `.venv/bin/python` when it exists, else `python3`. The Python entry points do not select an interpreter themselves.
- **`merge_catalogs.py`'s docstring is stale.** It says a single-college run overwrites the merged file with that college only. The current `build_dataset.main` always merges every file on disk, and `merge_catalogs.main` always globs all `catalogs/*-courses-classified.json` files.

## Entry points

| Intent | Command |
|---|---|
| Refresh all enabled colleges, then merge and re-classify | `python build_dataset.py` |
| Refresh a subset | `python build_dataset.py tcc olympic` |
| Re-classify after editing rules | `python classify_courses.py` |
| Re-merge only | `python merge_catalogs.py` |
| Rebuild HTML and sidecar | `python build_html.py` |
| Validate the built sidecar | `python validate_dataset.py` |
| Stage the public site | `./deploy.sh` (rebuilds, validates, copies to `docs/`) |
| Run the decider tool locally | `./serve.sh`, then open `ctc-psd-decisions.html` |
| Year-over-year diff | `python diff_catalogs.py --year-from 2025-2026 --year-to 2026-2027 -o diff.md` |

Scrapes are network-bound, and Acalog colleges take days at the published crawl rate. See [catalog refresh](../operations/catalog-refresh.md). For rule-only changes you do not need to scrape: edit `classify_courses.py`, run it, then `build_html.py` and `validate_dataset.py`. `run_acalog_overnight.sh` runs `build_dataset.py` for each Acalog college with retries, so each attempt also performs the merge and re-classify.

## Related

- Record shape and classified fields: [data model](data-model.md).
- Viewer and decisions HTML: [viewer and decisions](viewer-and-decisions.md).
- Credit semantics that every stage depends on: [credit values](../domain/credit-values.md).
- Long operational guide: [PIPELINE.md](../../PIPELINE.md).
