---
type: Runbook
title: Dataset validation, deploy and CI
description: How validate_dataset.py acts as the quality gate (CHECKS order and what each check enforces, --strict), how deploy.sh rebuilds, gates, and stages the public GitHub Pages files into docs/ (SKIP_VALIDATE escape hatch), and which repository GitHub Actions workflows exist and do not validate data.
tags: [validation, deploy, github-pages, ci, quality-gate]
openwiki:
  roles: [operations, testing, delivery]
  change_kinds: [validation, deploy, ci]
  source_paths: [validate_dataset.py, deploy.sh, serve.sh, .github/workflows/security-scan.yml, .github/workflows/openwiki-update.yml, .github/workflows/claude-review.yml, .github/workflows/dependabot-auto-merge.yml, .github/dependabot.yml]
  symbols: [CHECKS, EXPECTED_INSTITUTIONS, MAX_MISSING_CREDITS, CREDITS_EXEMPT, VALID_TYPES, CLASSIFIED_FIELDS, validate_classification_current, validate_common_courses, validate_derived_credits]
  test_paths: [validate_dataset.py]
  invariants:
    - "deploy.sh aborts when validate_dataset.py exits non-zero unless SKIP_VALIDATE=1."
    - "Only docs/index.html, docs/equivalency-data.json and docs/.nojekyll are deployed; the decider tool never is."
  validation_commands: ["python validate_dataset.py", "python validate_dataset.py --strict"]
sources:
  - id: openwiki-source-79b37831c9c81206da1d88ec
    resource: repo://.github/dependabot.yml
  - id: openwiki-source-a2f4abc06f837a45024baadd
    resource: repo://.github/workflows/claude-review.yml
  - id: openwiki-source-0767dcdcf3570ba72e794f9b
    resource: repo://.github/workflows/dependabot-auto-merge.yml
  - id: openwiki-source-6d4b4e707b8d60b6ccfa3425
    resource: repo://.github/workflows/openwiki-update.yml
  - id: openwiki-source-2ec11422580d5c42b11b6396
    resource: repo://.github/workflows/security-scan.yml
  - id: openwiki-source-0d9aa867d87d274dde2be704
    resource: repo://classify_courses.py
  - id: openwiki-source-828d24ee9ccc8738afe410fb
    resource: repo://deploy.sh
  - id: openwiki-source-4fc8bf6fe64fa376d8b7f5b8
    resource: repo://serve.sh
  - id: openwiki-source-374b3cc49daeedc423bd4b75
    resource: repo://validate_dataset.py
generated: { by: "openwiki/0.9.0", at: "2026-12-28T08:17:31.903Z" }
verified:
  - by: openwiki/0.9.0
    at: 2026-12-28T08:17:31.903Z
---

# Dataset validation, deploy and CI

The repo has **no unit-test suite**. `validate_dataset.py` is the quality gate: it asserts properties of the published dataset (`equivalency-data.json` by default, or a path argument). Its docstring records the history: every serious defect (Bates dropping all Common Course Numbers for four months, Green River's blank credits, a WAF challenge read as an empty catalog, Pierce labelled with the wrong year) was a *silent absence* that produced a plausible smaller file. Checks encode what "plausible" is NOT.

The validator exits 0 when there are no errors. Warnings do not change the exit code unless `--strict` is passed, in which case any warning also fails the run (the summary reads `FAILED (--strict)`). Errors always exit 1.

## Checks (`CHECKS`, in order)

`CHECKS` is a tuple defined near the end of the module and run in the order below. Every check appends to one shared report; nothing stops at the first failure, so a run prints every `WARN` and `ERROR` line before the summary.

| Check | Fails (ERROR) when | Notes |
|---|---|---|
| `validate_shape` | records lack `institution`, `code`, `title`, `credit_types`, `catalog_year`; blank titles; duplicate `(institution, code)` | viewer reads these |
| `validate_coverage` | a college is absent or under its floor in `EXPECTED_INSTITUTIONS` (bates 900, cloverpark 800, greenriver 1000, olympic 900, pierce 700, tcc 600) | warns on unexpected colleges; floors catch collapse, not churn |
| `validate_credits` | a college has more than `MAX_MISSING_CREDITS` (25%) records without `hs_credits` | `CREDITS_EXEMPT` is empty since Pierce credits are derived; any missing value below the threshold only warns |
| `validate_common_courses` | a college has zero `&` Common Course Number records | warns when under 10% of the median; the check that would have caught the Bates bug |
| `validate_flags` | duplicate entries in `review_flags` | proves `classify()` idempotence |
| `validate_derived_credits` | flagged-derived record has no `hs_credits` | warns with counts; see [credit values](../domain/credit-values.md) |
| `validate_types` | unknown type (not in `VALID_TYPES`), Elective alongside other types, or no type | |
| `validate_ccn_consistency` | never errors; warns when a CCN resolves differently across colleges | base layer only; decisions overlay at runtime |
| `validate_classification_current` | stored classification differs from re-running `classify()` on `CLASSIFIED_FIELDS` | catches stale per-college files after a rule change; fix by `python classify_courses.py`, then rebuild the sidecar |
| `validate_catalog_year` | mixed catalog years inside one college | warns when colleges differ in edition (currently expected) |

The order matters only for readability of the output; each check is independent. Shape and coverage come first because later checks assume the fields exist. `validate_classification_current` is the only check that imports project code (`classify_courses.classify`); if that import fails it warns instead of failing.

When you change `classify_courses.py`, the stale-classification check is the one most likely to fire; when you add a college, update `EXPECTED_INSTITUTIONS` ([catalog refresh](catalog-refresh.md)). Keep `VALID_TYPES` aligned with `classify_courses.TYPES` and `build_html.ctypes` ([classification](../domain/classification.md)).

## Deploy (`deploy.sh`)

GitHub Pages serves the `main` branch `/docs` folder; live site https://psd401.github.io/ctc-psd-equivalency/.

```mermaid
flowchart TD
  A["deploy.sh"] --> B["python build_html.py"]
  B --> C{"SKIP_VALIDATE is 1?"}
  C -- no --> D["python validate_dataset.py"]
  D -- fails --> X["abort, exit 1"]
  D -- ok --> E["stage docs"]
  C -- yes --> E
  E --> F["copy HTML to docs/index.html"]
  F --> G["copy equivalency-data.json to docs"]
  G --> H["write docs/.nojekyll"]
  H --> I["manual git add docs, commit, push"]
```

Caption: the script rebuilds, gates on validation, stages only public files; commit and push are manual.

The script runs under `set -euo pipefail` and does the following in order:

1. Rebuilds the outputs with `build_html.py` (its stdout is discarded). This writes `ctc-psd-equivalency.html` and `equivalency-data.json` from the merged `ctc-courses-classified.json`.
2. Unless `SKIP_VALIDATE=1`, runs `validate_dataset.py` against the freshly written sidecar. A non-zero exit prints an abort message and exits 1 before anything is copied.
3. Creates `docs/` and copies the public viewer to `docs/index.html` and the sidecar to `docs/equivalency-data.json`.
4. Writes an empty `docs/.nojekyll` so GitHub Pages does not run Jekyll over the HTML.
5. Lists `docs/` and prints the manual publish steps. It does not run `git add`, `git commit` or `git push`.

- Python comes from `$PYTHON`, else `./.venv/bin/python`, else `python3`. Use the local `.venv` for manual Python so the same interpreter is used as in `deploy.sh`.
- `SKIP_VALIDATE=1` bypasses the gate; use only with a verified reason. The script's own message tells the operator to fix the cause or re-run with it set once the failure is confirmed expected.
- The decider tool (`ctc-psd-decisions.html`) is intentionally not staged. It is local-only: run `./serve.sh` and open its page from localhost.
- The repo is **public**: never commit keys, per-course decision reasoning, or audit artifacts, and never stage the decider tool ([viewer](../architecture/viewer-and-decisions.md)). `.gitleaksignore` exists for the security scan.
- `docs/` contents (`index.html`, `equivalency-data.json`) are generated; edit sources and re-run `deploy.sh`.
- Local viewing: `./serve.sh` starts `python3 -m http.server` (default port 8000). The public viewer fetches its sidecar, so it must be served over HTTP rather than opened as `file://`.

## GitHub Actions (`.github/workflows/`)

Every workflow in this repository is a thin caller. Each one declares its own triggers and permissions, then `uses:` a reusable workflow in the organisation's `PSD401/.github` repository, pinned to a full commit SHA with a version comment. In this checkout, `security-scan`, `openwiki-update` and `dependabot-auto-merge` pin v1.25.0, and `claude-review` pins v1.28.4. The workflows do not validate data: none of them runs `validate_dataset.py` or `build_html.py`. Validation is a local pre-deploy step.

```mermaid
flowchart LR
  PR["pull_request"] --> SS["security-scan"]
  PR --> CR["claude-review, not dependabot"]
  PR --> DA["dependabot-auto-merge, dependabot only"]
  PUSH["push to main"] --> SS
  PUSH --> OW["openwiki-update"]
  C9["cron Monday 09:00"] --> SS
  C8["cron Monday 08:00"] --> OW
  MAN["workflow_dispatch"] --> SS
  MAN --> OW
```

Caption: which triggers start each workflow; `claude-review` and `dependabot-auto-merge` are both pull-request triggered, with opposite actor filters.

- `security-scan.yml`: runs the organisation's reusable security scan on `pull_request`, on pushes to `main`, on a weekly cron (Monday 09:00) and on `workflow_dispatch`. Its top-level and job-level permissions are both `contents: read`.
- `openwiki-update.yml`: runs on `workflow_dispatch`, on pushes to `main` and on a weekly cron (Monday 08:00), and calls the reusable OpenWiki workflow with `base_branch: main`. The job requires `contents: write` (the caller must grant it, because the org default token is read-only) and `pull-requests: write`. It forwards `BEDROCK_API_KEY` and `PSD_AUTOMATION_APP_PRIVATE_KEY`. A single workflow-level concurrency group, `openwiki`, uses `cancel-in-progress: true`, so queued merges do not each start a full regeneration and only the latest run's output survives. This page is produced by that job, so hand edits to generated pages are overwritten.
- `claude-review.yml`: triggers on `pull_request` with types `opened`, `synchronize`, `ready_for_review` and `reopened`. The job is skipped when the actor is `dependabot[bot]`, because Dependabot cannot read the `BEDROCK_API_KEY` Actions secret. It grants `pull-requests: write` (the reusable workflow posts the review), `contents: read` and `issues: read`, and forwards `BEDROCK_API_KEY`.
- `dependabot-auto-merge.yml`: triggers on `pull_request`, and the job runs only when the pull request author is `dependabot[bot]`. Top-level permissions are empty (`{}`); the job grants `contents: write` and `pull-requests: write`. It calls the reusable auto-merge workflow with `merge_method: squash` and `psd_reusable_pins: true`. Under the organisation policy it enables squash auto-merge for patch updates to development dependencies and for patch or minor bumps of the shared PSD401/.github workflows; GitHub merges once the required checks pass. Other Dependabot pull requests wait for a person.
- `.github/dependabot.yml` (not a workflow): weekly Dependabot updates for the `github-actions` ecosystem with a 7-day default cooldown. The `exclude` entry `PSD401/.github/*` makes the organisation's own reusable workflows skip the cooldown; the source comment records this as "Decided (a staff member, 2026-12-17)". The schedule keeps the SHA-pinned workflow references current.

## Narrow validation recipe

After classifier or parser changes, the sidecar must be rebuilt before validating, because `validate_dataset.py` reads `equivalency-data.json` and not the merged file: `python classify_courses.py && python build_html.py && python validate_dataset.py`. Success prints a `Validating ...` header, then one `OK — 0 errors, N warning(s)` summary line; failures print every `WARN`/`ERROR` line before `FAILED`. Add `--strict` to make warnings fail as well. After viewer-only changes: `python build_html.py` and open via `./serve.sh`. Full rescrapes and `deploy.sh` are conditional on needing fresh data or publishing.

Note: `equivalency-data.json` is generated by `build_html.py`; if it is absent in your checkout, build it before validating.
