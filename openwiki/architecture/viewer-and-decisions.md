---
type: Architecture Component
title: HTML viewers and the decisions backend
description: How build_html.py emits the public read-only viewer and the local-only decider tool from one template, how the public viewer loads its equivalency-data.json sidecar, how Sheet-backed decisions are overlaid on base classifications on the client, and the public/private boundary.
tags: [viewer, html, decisions, apps-script, security]
openwiki:
  roles: [architecture, integration]
  change_kinds: [ui, decisions, public-surface]
  source_paths: [build_html.py, deploy.sh, serve.sh]
  symbols: [emit, TEMPLATE, APPS_SCRIPT_URL, DECIDER_ROLES, INSTITUTIONS, effective, fetchDecisions, postDecision, normalizeDecision, indexDecisions, dropRedundantElective, creditsAreDerived, boot]
  invariants:
    - "Public mode fetches equivalency-data.json and must be served over http(s), never file://."
    - "The decisions API key is never embedded in generated HTML or committed."
    - "The decider tool is not deployed to docs/."
  validation_commands: ["python build_html.py", "python validate_dataset.py"]
verified:
  - by: openwiki/0.7.2
    at: 2026-12-07T08:19:51.609Z
sources:
  - id: openwiki-source-f4028df2e6cbc977a8a316e1
    resource: repo://build_html.py
  - id: openwiki-source-828d24ee9ccc8738afe410fb
    resource: repo://deploy.sh
  - id: openwiki-source-e271602d49b20b66113c925b
    resource: repo://parsers/base.py
  - id: openwiki-source-4fc8bf6fe64fa376d8b7f5b8
    resource: repo://serve.sh
  - id: openwiki-source-374b3cc49daeedc423bd4b75
    resource: repo://validate_dataset.py
generated: { by: "openwiki/0.7.2", at: "2026-12-07T08:19:51.609Z" }
---

# HTML viewers and the decisions backend

`build_html.py` has one function, `emit(mode)`, and otherwise runs as module-level code: importing or running it reads `ctc-courses-classified.json` ([pipeline](pipeline-overview.md)), fills a single HTML/CSS/JS string named `TEMPLATE`, and writes three files. The template is shared by both HTML outputs; the mode decides what data is injected and which features are shown.

| Output | Mode | Data | Audience |
|---|---|---|---|
| `ctc-psd-equivalency.html` | `public` | `DATA = null` in the page; fetched at boot from `./equivalency-data.json` (`DATA_SIDECAR_URL`) | counselors, college staff, families; copied to `docs/index.html` by `deploy.sh` |
| `equivalency-data.json` | sidecar | compact JSON of all course records | read by the public page and by `validate_dataset.py` |
| `ctc-psd-decisions.html` | `decisions` | the full course JSON inlined into the page, so it opens from `file://` | district deciders; local only, not deployed |

## How `emit(mode)` selects a mode

`emit` builds the page by replacing `##PLACEHOLDER##` tokens in `TEMPLATE`. Only the data injection and the audience text depend on the mode:

- **`emit("decisions")`** sets the audience to "Deciders only", appends "Decisions tool" to the heading, and replaces `##DATA##` with `data_js`, the full dataset as compact inline JSON. The boot code then never fetches the sidecar.
- **`emit("public")`** (any value other than `"decisions"` takes this branch) sets the counselor/student audience text and replaces `##DATA##` with the literal `null`. The boot sequence sees `DATA === null` and fetches the sidecar.
- **Both modes** write the mode into the body class (`mode-<mode>`) and into the script constant `MODE`. The template's CSS and JavaScript branch on `MODE` to hide or show decider-only features.
- **Both modes** also inject, as JSON literals, `APPS_SCRIPT_URL`, `DECIDER_ROLES`, and `INSTITUTIONS`, plus the credit-type and department `<option>` lists and the build date.

The sidecar is written after both HTML files from the same `courses` list, using compact `json.dumps`. It is a separate output, not a copy embedded in the public page.

Two injected constants matter to the client:

- `INSTITUTIONS` (`id` and `label` pairs) sets the institution checkbox order. The filter shows only institutions that appear in the loaded data. It also supplies the labels and the "applies to" checkboxes in the decision editor.
- `DECIDER_ROLES` is the list behind the "Decided by" dropdown. It is built only in the decider editor, which exists only in decisions mode. The list includes "AI Classifier" for decisions recorded by the automated or AI-assisted audit.

## Public viewer: sidecar load at boot

The public page starts with `DATA = null`. `boot()` does the following, in order:

1. `ensureKey()` does nothing in public mode.
2. `loadCache()` restores any cached decisions from `localStorage`.
3. When `DATA === null`, it shows "Loading…" and fetches `./equivalency-data.json` with the default cache mode. The URL is relative, so the page must be served from the same folder as the sidecar.
4. If the fetch fails, the page shows a warning banner that explains the file must be served over http(s) and not opened from `file://`. It then sets `DATA = []` and continues, so the table is empty.
5. On success, it populates the institution filter, the catalog metadata, the summary tiles, and the table. Only after that does it call `fetchDecisions()` and re-render when it returns.

## Runtime flow

```mermaid
sequenceDiagram
  participant B as Browser
  participant S as equivalency-data.json
  participant A as Apps Script
  B->>B: boot - ensureKey (decisions mode), loadCache
  B->>S: fetch sidecar (public mode only)
  B->>B: populate filters, render table
  B->>A: GET action=list (k= sent only if a key is stored, decisions mode)
  A-->>B: current decision rows (redacted without a valid key)
  B->>B: indexDecisions, rebuild summary, render
  B->>A: POST decision as text/plain (decisions mode only)
  A-->>B: saved decision row, merged into the local map
```

Caption: `boot()` loads the base data first and then overlays decisions. Both modes call `fetchDecisions()` at boot. Only decisions mode can post.

The page also re-runs `fetchDecisions()` every 30 seconds while the tab is visible, but only when a backend URL is configured. In decisions mode it skips the refresh while a row editor is open, so unsaved input is not overwritten.

## Decision overlay (`effective(c)`)

`effective(c)` computes what a viewer sees for one course. The base record is never changed.

1. **Direct match.** It looks up `c.code|institution` in `DECISIONS_BY_KEY`, which `indexDecisions()` builds from the decision list.
2. **All-scope match.** If there is no direct match, it looks up `c.common_code || c.code` in `DECISIONS_BY_CODE_ALL`. That map holds decisions whose `applies_to` includes `all`.
3. **Overrides.** A non-empty `override_credit_types` replaces the base `credit_types`, after `dropRedundantElective` removes `Elective` when another type is present. A non-blank `override_hs_credits` replaces `hs_credits`.

The result includes `decided`, `decision`, and `decision_is_cross` (true when an all-scope decision applies to a course at a different institution). Filters, sorting, the summary tiles, the CSV export, and the row rendering all read `effective(c)`, not the base fields.

Because the overlay is runtime-only, changing a decision does not change `equivalency-data.json`. The validator reads only the base JSON, so its checks, such as `validate_ccn_consistency`, see the base layer only. The row schema and the replacement rules are described in [data model](data-model.md).

## Decision transport on the client

- **`fetchDecisions()`** calls `APPS_SCRIPT_URL?action=list`. In decisions mode it appends `&k=` with the stored key when one is present. Each returned row goes through `normalizeDecision`, which splits pipe-delimited `applies_to` and `override_credit_types` strings into arrays, defaults a missing institution to `tcc`, and blanks the legacy singular field. The rows are then keyed as `course_code|institution`, indexed, and cached to `localStorage` under `LS_KEY`.
- **Failure handling.** If the backend is not configured, `fetchDecisions()` returns false, and only decisions mode shows the "not configured" banner. If the request fails, the page keeps the cached copy and shows a "Couldn't load live decisions" message.
- **`postDecision(decision)`** serializes arrays to pipe strings and sends a `POST` with `Content-Type: text/plain;charset=utf-8`, which avoids a CORS preflight. The body is the JSON payload plus the key. When the response is not `ok`, an "unauthorized" error clears the stored key and asks for a reload. Otherwise the returned `decision` row replaces the local entry and the cache is saved.
- **No backend.** When `APPS_SCRIPT_URL` is unset, `postDecision` writes to the local map and cache only and returns `offline: true`. The editor then reports "Saved locally (no backend)".
- **Save and clear.** The editor's "Save decision" posts the form values. "Clear decision" posts a new row with status `pending`, no overrides, rationale `(cleared)`, and blank `decided_by` and `decided_date`, then deletes the local entry for that key. The backend, not the client, keeps the history; the viewer does not call the `action=history` endpoint that [PIPELINE.md](../../PIPELINE.md) documents for audit trails.

The two names that carry most of this flow are `normalizeDecision` (the row shape the page works with) and `postDecision` (the only write path).

## Decider-only and public features

`MODE` gates these features in the template:

- **Decider-only:** the decision status badge, the Sub-100, CTE, and review badges, the decision editor, the "Refresh decisions" button, the decision rationale block, and the "Review flags" list. The editor and decision details are rendered only when `MODE === "decisions"`.
- **Public:** the effective credit types and HS credits, the components and prerequisites, and the `derived` badge. CSS also hides the confidence and CTC-quarter columns and the review-flag badges in the public view.
- **Both modes:** the decision overlay itself. A public reader sees effective values from the decision list without seeing that a decision exists, how it was made, or who made it.

The decision rationale is not published. The `build_html.py` comments describe the list endpoint as redacting rationale, `decided_by`, and `source_citation` unless the request carries the key. The page does not depend on that redaction for its own display logic, but the public view should be expected to show blank decision fields for these columns.

## Credit-value "derived" badge

Pierce credits are derived from contact hours, not published by the college ([credit values](../domain/credit-values.md)). The parser stores a review flag that begins with `Credit value DERIVED from published contact hours` (`CREDITS_DERIVED_FLAG` in `parsers/base.py`). `creditsAreDerived(c)` matches that prefix, and `derivedMark(c)` renders a small `derived` label beside the HS credit value in both modes. Its `title` tooltip is the full flag text: the derivation formula (lecture/10 + lab/20 + clinical/30) and the instruction to confirm with the college before the figure counts toward a graduation requirement. The badge is intentionally visible in the public view.

## Public/private boundary

- The public HTML and the sidecar contain only course records, with the base classification and the review flags. The decider HTML contains the same records inline, so the decider file is as sensitive as the data it carries.
- In decisions mode the page reads a key from `localStorage` and sends it as `k` on list and save requests. The page never embeds the key; `build_html.py` prompts for it at run time. The key handling is only described here as far as the client code shows it. The backend setup and the Apps Script code are outside this wiki's scope.
- `deploy.sh` copies only the public HTML (as `docs/index.html`) and `equivalency-data.json` into `docs/`. It rebuilds first and gates the copy on `validate_dataset.py` unless `SKIP_VALIDATE=1`. The decider tool is intentionally not copied; `deploy.sh` notes that the repository is public, so an unguessable filename would still be browsable. Do not reintroduce it to `docs/`, commit a key, or publish per-course decision reasoning ([validation and deploy](../operations/validation-and-deploy.md)).
- `exportCSV()` exports the filtered rows with effective credit types, effective HS credits, and the decision status, decider, date, and rationale columns. In public view those decision fields come from the list response, so they are blank when the backend redacts them.

## Local viewing

The public viewer needs HTTP serving. Opened from `file://`, its sidecar fetch is blocked, the table stays empty, and the warning banner appears. To view locally:

```bash
./serve.sh [port]   # python3 -m http.server at the repo root, default port 8000
# then open http://localhost:8000/ctc-psd-equivalency.html
```

`./serve.sh` is also the only supported way to open the decider tool, at `http://localhost:8000/ctc-psd-decisions.html`. The decider tool is local-only: `serve.sh` serves it from the working tree, and `deploy.sh` never stages it for GitHub Pages. The decider file itself can be opened from `file://` because its data is inline, but the README and deploy notes direct deciders to use `serve.sh`.

## Change recipes

- **New filter, column, or badge:** edit `TEMPLATE` (`applyFilters`, `render`, `detailRow`, `flagBadges`, `buildSummary`). Gate decider-only features behind `MODE === "decisions"`. Rebuild with `python build_html.py`, then check the page through `./serve.sh`. The repository has no automated UI tests.
- **New college or credit type:** update `INSTITUTIONS` or `ctypes` in `build_html.py` and `PILL_CLASS` in the template. See [catalog parsers](../integrations/catalog-parsers.md) and [classification](../domain/classification.md). The validator's type list must match too.
- **New decider role:** edit `DECIDER_ROLES`.
- **Backend URL change:** edit `APPS_SCRIPT_URL`. The setup runbook `decisions_setup/SETUP.md` is outside this wiki.
- **Generated files:** edit `build_html.py`, never the generated HTML or the sidecar. Validate with `python build_html.py && python validate_dataset.py`. The validator reads `equivalency-data.json` by default. `deploy.sh` runs the same validation before staging files for Pages.
