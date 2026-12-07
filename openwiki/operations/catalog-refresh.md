---
type: Runbook
title: Catalog refresh, scraping safety and year-over-year diffs
description: Operational guide for re-scraping college catalogs - build_dataset.py run semantics, collapse guard and FORCE_SCRAPE, Acalog WAF challenge and crawl-delay policy, the overnight retry runner, retaining unpublished courses, annual refresh and diff reports, adding a new institution.
tags: [operations, scraping, acalog, waf, refresh, diff]
openwiki:
  roles: [operations, workflow]
  change_kinds: [ingest, institution-config, scrape-safety]
  source_paths: [build_dataset.py, run_acalog_overnight.sh, retain_unpublished.py, diff_catalogs.py, parsers/acalog.py, parsers/base.py]
  symbols: [INSTITUTIONS, COLLAPSE_THRESHOLD, run_one, ChallengeError, report_parse_coverage, URL_BUILDERS, compute]
  invariants:
    - "A scrape returning under COLLAPSE_THRESHOLD of the on-disk record count never overwrites the catalog file."
    - "build_dataset.py exits non-zero if any selected institution failed."
    - "Acalog request_delay defaults to 120s (robots.txt crawl-delay); do not lower it on a hunch."
  validation_commands: ["python build_dataset.py <inst>", "python validate_dataset.py"]
verified:
  - by: openwiki/0.7.2
    at: 2026-12-07T08:19:51.609Z
sources:
  - id: openwiki-source-8855eb9573477e7873e7897f
    resource: repo://build_dataset.py
  - id: openwiki-source-f4028df2e6cbc977a8a316e1
    resource: repo://build_html.py
  - id: openwiki-source-58353938e996703bf88cf426
    resource: repo://diff_catalogs.py
  - id: openwiki-source-7eaaa235bf0652bc0caf3431
    resource: repo://parsers/__init__.py
  - id: openwiki-source-fa077e949cf33d672aa2aec6
    resource: repo://parsers/acalog.py
  - id: openwiki-source-e271602d49b20b66113c925b
    resource: repo://parsers/base.py
  - id: openwiki-source-69b3e709da74097864f54cca
    resource: repo://PIPELINE.md
  - id: openwiki-source-23775c3de52f3ab95a13cb8b
    resource: repo://README.md
  - id: openwiki-source-48372eeddd0e1a50f37886dc
    resource: repo://retain_unpublished.py
  - id: openwiki-source-8a25f1c7ae14d347dd968bf1
    resource: repo://run_acalog_overnight.sh
  - id: openwiki-source-374b3cc49daeedc423bd4b75
    resource: repo://validate_dataset.py
generated: { by: "openwiki/0.7.2", at: "2026-12-07T08:19:51.609Z" }
---

# Catalog refresh and scraping safety

Consult this page before re-running any scrape, adding a college, or interpreting a suspiciously small result. Pipeline context: [pipeline overview](../architecture/pipeline-overview.md); per-platform parsing: [catalog parsers](../integrations/catalog-parsers.md).

## Routine commands

```bash
python build_dataset.py            # all enabled colleges
python build_dataset.py olympic    # one college (or several ids)
python build_html.py               # rebuild outputs from ctc-courses-classified.json
```

Do not plan a full run as a short job. The three Acalog colleges use a 120-second request delay by default, so a full pass of each takes roughly 32 to 46 hours (see [Acalog](#acalog-olympic-green-river-pierce-waf-challenge)). Only the non-Acalog colleges (TCC at 0.30s, Clover Park and Bates at 0.50s) run at short delays.

### What `build_dataset.py` does

`main()` selects institutions in one of two ways:

- With arguments, it keeps only the ids that are keys of `INSTITUTIONS`. Unknown ids in a mixed list are silently ignored. If nothing matches, it prints the available ids and exits 1.
- With no arguments, it selects every entry whose `enabled` flag is true.

For each selected college it calls `run_one` inside a `try`. An exception is recorded as a failure and the loop continues with the next college. After the loop, the run always executes `merge_catalogs.py` and then `classify_courses.py` as subprocesses with `check=True`. Those two steps run even when a college failed, so rule changes reach colleges that were not re-scraped and a failed college keeps its last good classified file. Only after both steps does `main()` exit 1 if the failed list is non-empty, printing that the existing catalog files were left untouched. A failure inside the merge or classify subprocess also stops the run with a non-zero exit, through the uncaught `CalledProcessError`.

Each college writes only its own `catalogs/<inst>-*.json` files and its archive snapshot, so separate runs may proceed in parallel. Each run still rebuilds the merged file, so a follow-up `python merge_catalogs.py` is only needed when you want the merged output without a re-scrape.

## Safeguards against silent absence

The project's worst defects were quiet shrinkages. The layers, in order:

1. **Parser coverage report** (`base.report_parse_coverage`). It prints `N/M pages parsed`. When some detail pages were fetched but not parsed, it prints the count and a sample of URLs. When enumeration returns zero courses it warns that this is almost certainly a blocked crawl and says not to publish the run. This function only prints. It does not raise, so the coverage line is the only signal for those cases unless a later check trips.
2. **Collapse guard** in `run_one`, described below. It is the only automatic refusal to overwrite a file.
3. **Challenge detection** (`acalog.ChallengeError`), described in the Acalog section. A challenged listing page aborts the college. A challenged detail page does not.
4. **Dataset validation** before publishing: [validation and deploy](validation-and-deploy.md).

### Collapse guard

<!-- openwiki: mermaid parse failed and this diagram was converted to a text fence so it does not break rendering. Fix the diagram source and restore the mermaid fence. Parser error: Heuristic: an unescaped angle bracket inside a label breaks rendering; rephrase the label. -->
```text
flowchart TD
    A[run_one: parser returns raw records] --> B{catalogs/inst-courses.json exists and prior_n > 0?}
    B -- no --> E[classify, write raw, classified and archives/year/inst.json]
    B -- yes --> C{len raw < prior_n x COLLAPSE_THRESHOLD?}
    C -- yes --> D[raise RuntimeError: no file written]
    C -- no --> E
    D --> F[main: record failure, continue with next college]
```

- `COLLAPSE_THRESHOLD` is read from the environment at import time and defaults to `0.5`.
- The check runs only when a prior `catalogs/<inst>-courses.json` exists with a non-zero count. A first scrape of a college has no guard.
- When it trips, `run_one` raises before writing the raw, classified or archive files, so the college's previous files remain on disk. The error message names `FORCE_SCRAPE=1` as the override.
- `FORCE_SCRAPE=1` sets the threshold to `0.0`. With a threshold of zero the check can never fire, including when the new scrape returns zero records. Use it only after confirming the drop is real and the coverage line shows a genuine enumeration. Bates legitimately went from 1285 to 1167 records (91%), which is why the default threshold is not tighter.

### Challenge handling in the parser

`_fetch` raises `ChallengeError` for any HTTP status other than 200 and for any empty body. It is never read as an empty catalog. The two call sites behave differently:

- **Listing pages** (`_list_coids`): up to 3 attempts per page, waiting `delay × attempt` seconds between them (or `30 × attempt` when the delay is zero). If all attempts fail, it raises `ChallengeError` and the whole college fails. It never returns a partial course list.
- **Detail pages** (`parse`): up to 3 attempts per course, with the same wait pattern. If all fail, the course's coid goes into the `unparsed` list and the scrape continues. A run where detail pages are challenged therefore does not abort. It writes a partial catalog unless the loss crosses the collapse threshold. Read the `N/M pages parsed` line and the unparsed sample before trusting any Acalog run.

## Acalog (Olympic, Green River, Pierce) WAF challenge

Since 2026-09-02 `content.php` answers with an AWS WAF challenge, according to the repository's notes and comments. The colleges' `robots.txt` permits the paths read but asks `crawl-delay: 120`. The earlier 0.5s rate is the likely trigger.

- **Default delay.** `INSTITUTIONS["olympic"|"greenriver"|"pierce"]["config"]["request_delay"]` is `float(os.environ.get("ACALOG_DELAY", "120"))`. Override it only when the colleges say a different rate is acceptable.
- **Standing rule.** A smoke test showed challenges even at 45s and 90s waits. Treat the 120s policy as standing, not as a transient rate trip. The notes name a supported export from the colleges as the durable fix.
- **Estimated pass times.** About 41h for Olympic, 46h for Green River and 32h for Pierce, per the runner's header.

### `run_acalog_overnight.sh`

The runner scrapes the three colleges serially in the order olympic, greenriver, pierce. For each college:

- It calls `build_dataset.py <inst>` up to `ACALOG_RETRIES` times (default 8).
- It stops retrying on the first exit status of 0 and logs `OK`.
- After each refused attempt it logs that the existing catalog was left untouched. It then sleeps `ACALOG_RETRY_GAP` seconds (default 3600) unless that was the last attempt. That is up to 7 hours of sleep per college, plus the time each attempt runs.
- If every attempt fails it logs that the college needs cooperation and moves on to the next college.

It exports `ACALOG_DELAY` (default 120), uses `.venv/bin/python` if it is executable and `python3` otherwise, and writes all output through `tee` to `logs/acalog-<timestamp>.log`. The script sets `pipefail` but not `errexit`, and it has no explicit exit status. Its last command is an `echo` inside a group piped to `tee`, so it exits 0 even when a college was refused. Read the log, not the exit status, to learn what happened. Run it detached with `nohup`, as its header describes, and check the log with `tail -f`. The script is safe to interrupt because each college writes only after its own scrape completes.

Each attempt also reruns the merge and classify steps. That is harmless but adds work to every retry.

### Pierce catalog pin

`INSTITUTIONS["pierce"]` pins `catoid` to `17` and labels `catalog_year` as `2025-2026`. The repository's pipeline and README document `catoid=17` as Acalog's **2023-2024** catalog. Treat the `2025-2026` label as known to be inaccurate. The current edition named in `PIPELINE.md` is `catoid=21`, but moving to it is blocked by the same challenge. Do not present `catoid=17` or `catoid=21` as the current edition without checking the config and the live site.

### Other crawl delays

TCC uses 0.30s, Clover Park and Bates use 0.50s. These are set per institution in `INSTITUTIONS`.

## Retaining unpublished courses

A re-scrape treats the live index as truth, so unpublished courses vanish. `retain_unpublished.py <inst> --previous <old raw scrape> [--dry-run]` diffs against a prior scrape and probes each dropped course URL:

- 403 (node exists, not public) and 200 (public but missing from the index) keep the old record with a `review_flags` entry (`FLAG_UNPUBLISHED` / `FLAG_UNLISTED`).
- 404 drops it.
- Anything else is reported as unresolved and not retained.

Only Bates has a `URL_BUILDERS` entry, so the script refuses other institutions. Without `--dry-run` it overwrites `catalogs/<inst>-courses.json` with the live records plus the retained ones. Because `run_one` also overwrites that file on every scrape, retained records last only until the next re-scrape. Run `retain_unpublished.py` again after each Bates scrape, then re-run classify and merge.

## Annual refresh

1. Update catalog ids and years in `INSTITUTIONS`.
   - TCC's Coursedog `catalog_id` changes every year, and its `effective_date` must match the new edition. The inline comment in `build_dataset.py` explains where to read the id: the `courses/search` request on the catalog site. The value in the config today is the one the repository holds. Check it against the live site before each run.
   - Bates' `catalog_year` is intentionally `scraped <date>`, because its Drupal catalog has no year marker and cannot be addressed by year.
   - The Acalog `catoid` values are edition pins, not refreshed automatically. See the Pierce note above.
2. `python build_dataset.py` stamps `catalog_year` and `uploaded_at` on each record and writes `archives/<catalog_year>/<inst>.json`. Bates is archived under its scrape-date label.
3. Run the diff:

   ```bash
   python diff_catalogs.py --year-from 2025-2026 --year-to 2026-2027 -o diff.md
   ```

   You can also pass two explicit files. The report has these sections, in order: Added, Removed, Credit-type changed, HS-credit changed, Title changed, and Confidence dropped (> 0.10). "Credit-type changed" compares the set of credit types, and "Confidence dropped" fires when confidence falls by more than 0.10. Review those two sections for decisions that need reconfirmation.

   Notes on the diff tool:
   - With `--year-from`/`--year-to`, it reads every JSON file in each archive directory and writes the combined records to `.diff_old_<year>.json` and `.diff_new_<year>.json` in the repository root. It does not delete them, and `.gitignore` does not list them.
   - If either archive directory is missing, it prints `Missing archive` and returns without writing a report, and the exit status is still 0.
4. `python build_html.py`, then validate and deploy.

## Adding a new institution

1. Identify the platform ([catalog parsers](../integrations/catalog-parsers.md)). Add a parser only for a genuinely new platform, and register it in the `PARSERS` dictionary in `parsers/__init__.py`.
2. Add an `INSTITUTIONS` entry in `build_dataset.py` with `enabled`, `parser` (a key of `PARSERS`) and `config`. An unknown `parser` value is logged and skipped by `run_one`.
3. Add `{id, label}` to the `INSTITUTIONS` list in `build_html.py` ([viewer](../architecture/viewer-and-decisions.md)). This list controls the viewer's filters and checkboxes.
4. Add the id and a course-count floor to `EXPECTED_INSTITUTIONS` in `validate_dataset.py`. The validator errors when a listed college is missing or falls below its floor. It only warns about institutions not in the dictionary.
5. Add classifier overrides only when concrete conflicts emerge ([classification](../domain/classification.md)).

Omitting step 3 hides the college from the viewer's filters. Omitting step 4 leaves the college unguarded by the coverage check, though the build still runs.

## Validation

There are no scraper tests in the repository. The narrow checks are the coverage lines printed by each run, `python validate_dataset.py` (errors block a deploy, warnings do not), and a before/after `diff_catalogs.py`. Live scraping is conditional: run it only when parser or config changes require fresh data, and prefer a single college.
