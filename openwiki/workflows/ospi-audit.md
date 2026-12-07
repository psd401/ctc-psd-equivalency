---
type: Workflow
title: OSPI-standards audit workflow
description: How audit_credit_type.py generates an external multi-agent workflow that checks a credit type against WA OSPI K-12 standards, how the verdicts are applied as AI-attributed append-only decisions, and the conflict and attribution rules that govern re-runs.
tags: [audit, llm, ospi, decisions, classification]
openwiki:
  roles: [workflow]
  change_kinds: [audit, decisions]
  source_paths: [audit_credit_type.py, README.md, PIPELINE.md]
  symbols: [OSPI_STANDARDS_HINTS, TYPE_FRAMING, WORKFLOW_TEMPLATE, main]
  invariants:
    - "Audit artifacts and per-course reasoning stay local and are never committed."
    - "Decisions are append-only; existing deliberate decisions are not overwritten."
  validation_commands: ["python audit_credit_type.py \"Health\" --dry-run"]
verified:
  - by: openwiki/0.7.2
    at: 2026-12-07T08:19:51.609Z
sources:
  - id: openwiki-source-e119253b3c3737247dc63f2a
    resource: repo://.openwikiignore
  - id: openwiki-source-ce21294a5442a675f0fc6b9d
    resource: repo://audit_credit_type.py
  - id: openwiki-source-f4028df2e6cbc977a8a316e1
    resource: repo://build_html.py
  - id: openwiki-source-69b3e709da74097864f54cca
    resource: repo://PIPELINE.md
  - id: openwiki-source-23775c3de52f3ab95a13cb8b
    resource: repo://README.md
generated: { by: "openwiki/0.7.2", at: "2026-12-07T08:19:51.609Z" }
---

# OSPI-standards audit workflow

Use this when a credit type's classifications need systematic review against state K-12 standards, as the Health, CTE and Elective passes did. The audit consumes the [classified dataset](../architecture/data-model.md) and produces verdicts that a person reviews and that are then recorded as [decisions](../architecture/viewer-and-decisions.md). Outcomes that should be permanent are folded back into the [classification rules](../domain/classification.md) by hand.

The workflow has four stages. Only the first is fully implemented in this repository; the middle stage runs outside it, and the last stage is documented but not included in this checkout.

```mermaid
sequenceDiagram
    participant Op as Operator
    participant Gen as audit_credit_type.py
    participant Ext as External workflow runner
    participant Apply as apply_audit_decisions.py
    participant Dec as Decisions endpoint
    Op->>Gen: credit type and selection flags
    Gen-->>Op: candidate counts per institution
    Gen->>Ext: writes /tmp audit-slug.js
    Ext->>Ext: standards research then per-course verdicts
    Ext-->>Op: result JSON with verdicts array
    Op->>Apply: dry-run then apply
    Apply->>Dec: posts AI-attributed decisions
```

*The operator generates the workflow, runs it externally, then applies the saved verdicts (dry-run first).*

## 1. Generate: select candidates

`audit_credit_type.py` reads `ctc-courses-classified.json` from the repository directory (not from `/tmp`). A course is a candidate when its `credit_types` list contains the target credit type, its `confidence` lies within `[--min-confidence, --max-confidence]` (both inclusive; defaults 0.0 and 1.0), and, if `--include-institutions` is given, its institution is in that list. `--max N` truncates the filtered list to its first N entries in file order; it is not sorted by confidence, and 0 means no cap.

`--dry-run` prints the target, the candidate count, and a per-institution count, then returns. It writes nothing. This is the verification step the wiki's validation command relies on; there is no test harness beyond it.

Without `--dry-run`, the script compacts each candidate before embedding it: the description is cut to 600 characters, and only the secondary credit types (every credit type other than the target) are kept. The compaction exists because generated workflow scripts are capped at 512 KB. The output is `/tmp/audit-<slug>.js`, where the slug lowercases the type and replaces spaces, `&` and `/`. The script then prints the `Workflow({scriptPath: ...})` invocation and the follow-up `apply_audit_decisions.py` command.

Per-type inputs are two dictionaries in the script:

- `OSPI_STANDARDS_HINTS` gives the OSPI reference URL that seeds the standards agent. The `Elective` entry is `None`, and any type missing from the map gets an empty hint, so the agent falls back to the generic `k12.wa.us` learning-standards page.
- `TYPE_FRAMING` describes the misalignment to look for, for example college-level epidemiology that sounds like Health. Types without an entry (including `Elective`) receive a generic sentence asking for topics that sound like the type but do not align with K-12 standards.

## 2. Run externally: three phases

The generated JavaScript is a self-contained workflow. Its `meta.phases` are `Standards research`, `Per-course verdicts` and `Synthesize`.

1. **Standards research.** One agent is asked for a structured summary (`summary`, `key_strands`, `misfit_topics`, `source_urls`). The prompt names the target type, the seeded OSPI hint and the type framing. The agent is told to cite only source URLs it actually verified.
2. **Per-course verdicts.** One agent per candidate runs in parallel. It receives the standards summary, strands and misfit topics, plus the course's institution, code, title, secondary types and trimmed description. Its schema requires `verdict`, `recommended_types`, `reasoning` and `confidence`, with `verdict` one of `keep_target`, `remove_target` or `add_other`. `recommended_types` is the full replacement list drawn from the workflow's `ALL_TYPES` constant. The prompt instructs the agent to be conservative and lean `keep_target` when a case is marginal.
3. **Synthesize.** The workflow builds a Markdown report (summary counts, standards reference, and tables for removals and additions) and returns `{ report_md, standards, verdicts }`.

Two behaviours to know about:

- Verdicts that come back empty are dropped with `filter(Boolean)` and not reported as errors. The report header states how many of the candidates were audited (`N of M courses audited`), so a shortfall shows up there rather than as a failure.
- `ALL_TYPES` lives inside the JavaScript template, not in Python. A new credit type therefore has to be added to that list as well as to the classification code described in [classification](../domain/classification.md).

Save the returned `verdicts` array as `audit-<slug>.json` in the working directory. The README and PIPELINE use names such as `audit-health.json` for this file.

## 3. Apply: dry-run, then write

> Source note: `apply_audit_decisions.py`, `cleanup_elective.py` and `normalize_ccn_decisions.py` are excluded from this wiki by `.openwikiignore`. The behaviour below is taken from `README.md` and `PIPELINE.md` and has not been checked against those scripts.

According to the README and PIPELINE, the apply step is run first with `--dry-run` and then without it. It posts the verdicts to the decisions endpoint. For Common Course Numbers (codes beginning with `&`), a verdict collapses to `applies_to=all` when every institution offering that code received the same recommendation; otherwise per-institution decisions are written. `keep_*` verdicts are skipped unless `--include-keep` is passed, in which case they are written as positive confirmations.

The initial audits are complete according to PIPELINE and README: Health, CTE, and a full Elective reclassification on 2026-06-11 that reviewed 1,418 Elective-only courses and applied 862 decisions. Re-running is optional.

## Attribution and conflicts

- **AI attribution.** The README states that decisions posted by the audit carry `decided_by = "Director of Research & Assessment (AI-assisted audit)"`, so they can be told apart from human decisions. The viewer's `DECIDER_ROLES` list in `build_html.py` also offers an `AI Classifier` role for decisions that come from the automated or AI-assisted audit. Both labels appear in project sources; check which one a given run actually wrote.
- **Append-only history.** Every save adds a row. The earlier current row is marked `is_current=FALSE` and given a `superseded_by` pointer. A human override of an audit decision is therefore a new row, and the audit row remains in history. The audit trail for one course is read from the `action=history` endpoint, as PIPELINE documents.
- **Conflicts between audits.** When two audits disagree about a course, the README and PIPELINE direct the operator to apply the more specific, better-reasoned verdict and skip the conflicting one. The Sheet keeps both verdicts for later review.
- **Artifacts stay local.** Audit reports and JSON (`audit-*.md`, `audit-*.json`) are not committed. `.openwikiignore` excludes `audit-*.json` and `audit-*-vs-ospi.md`. Per PIPELINE, the elective artifacts are kept local because they contain per-course decision reasoning, and the district does not publish that reasoning. Decisions reference the artifact by filename in `source_citation`; the artifact's contents are never quoted or published.

## Cost: dated observations

These figures are observations recorded in the README when the audits were run. They are not guarantees and have no current price basis.

- Roughly $0.05 per course, with the Health audit (37 courses) at about $4 and the CTE audit (877 courses) at about $50.
- To control spend, run `--dry-run` first to see the candidate count, and use `--max-confidence` (for example 0.85) to focus on uncertain courses.

## Related operations

- Validation is `python audit_credit_type.py "<type>" --dry-run`. It checks selection and counts only. The generated JavaScript is exercised only by the external runner.
- The repository is public, so keys, decision reasoning and audit artifacts must never be committed. The rules for that are in [validation and deploy](../operations/validation-and-deploy.md).
- Future work that would extend this audit to every credit type is tracked in [future initiatives](../planning/future-initiatives.md).
- The decisions Sheet's schema and the viewer that reads it are described in [data model](../architecture/data-model.md) and [viewer and decisions](../architecture/viewer-and-decisions.md).
