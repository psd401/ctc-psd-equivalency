---
type: Planning Reference
title: Tabled initiatives - statewide expansion and Olympic DTA proposal
description: Summary of the two planning-only folders (statewide/ TABLED, dta-olympic/ SKETCH) - status and gates, locked decisions D1-D7, dated sizing evidence, proposed slices 0-5, DTA work steps, open questions, and the existing code seams each would touch. Not an implementation.
tags: [planning, statewide, dta, roadmap]
openwiki:
  roles: [repository]
  change_kinds: [planning]
  source_paths: [statewide/PLAN.md, statewide/README.md, dta-olympic/PLAN.md, dta-olympic/README.md]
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
  - id: openwiki-source-911806657b49d10c35c0140b
    resource: repo://dta-olympic/PLAN.md
  - id: openwiki-source-f11f1c3be19c482a99ab93f2
    resource: repo://dta-olympic/README.md
  - id: openwiki-source-7eaaa235bf0652bc0caf3431
    resource: repo://parsers/__init__.py
  - id: openwiki-source-e271602d49b20b66113c925b
    resource: repo://parsers/base.py
  - id: openwiki-source-bb384e7c71e60b011854007f
    resource: repo://statewide/PLAN.md
  - id: openwiki-source-77cf4848aa6f914ab77f29bb
    resource: repo://statewide/README.md
  - id: openwiki-source-374b3cc49daeedc423bd4b75
    resource: repo://validate_dataset.py
generated: { by: "openwiki/0.7.2", at: "2026-12-07T08:19:51.609Z" }
---

# Tabled initiatives

> **Not implementations.** Both folders hold planning notes only. Do not start building from them until the stated gate is cleared. The code they reference is the existing [pipeline](../architecture/pipeline-overview.md); nothing under `statewide/` or `dta-olympic/` is code.

| Folder | Status banner (verbatim) | Gate before any work |
|---|---|---|
| [`statewide/`](../../statewide/PLAN.md) | **TABLED (2026-06-02).** Do **not** start building. | Stakeholder validation of the *outputs* (what is published and how recommendations are framed). |
| [`dta-olympic/`](../../dta-olympic/PLAN.md) | **SKETCH (2026-06-02).** Plan only - not executed. | A discussion document for one meeting with Olympic College; no build gate is written, but the open questions in §Open questions must be answered first. |

Both plans state "no time estimates by design."

## Statewide expansion (`statewide/`)

**Status: TABLED 2026-06-02.** Source: [`statewide/README.md`](../../statewide/README.md) and [`statewide/PLAN.md`](../../statewide/PLAN.md).

**Goal.** Extend the six-college tool to all 34 WA community and technical colleges, searchable and filterable, with **recommended HS credit conversions and credit types**, not just a raw catalog. The plan's one-line verdict is "feasible": the ingestion architecture already extends, and the real cost is adjudication quality rather than infrastructure.

**Current foundation.** The repository configures six colleges in `INSTITUTIONS` in [`build_dataset.py`](../../build_dataset.py#L31-L124): `tcc` (Coursedog), `olympic`, `greenriver` and `pierce` (Acalog), `cloverpark` (SmartCatalog) and `bates` (Drupal). The parser registry in [`parsers/__init__.py`](../../parsers/__init__.py#L9-L22) maps those platform keys to parsers. See [catalog parsers](../integrations/catalog-parsers.md) and [pipeline overview](../architecture/pipeline-overview.md).

### Locked decisions (D1-D7)

These are recorded in the feasibility discussion of 2026-06-02 and stand until the gate reopens them.

| # | Decision | Consequence for future work |
|---|---|---|
| D1 | Statewide at launch, not staged by region or platform. | Slice 1 targets all 34 colleges at once. |
| D2 | Recommendations are in scope, not catalog-only. | The output includes a recommended conversion, which needs the gate in §Gate. |
| D3 | Single owner: PSD short term; a consortium that does not yet exist medium term. | Handoff design is part of Slice 5. |
| D4 | No named maintenance successor; bus factor of one is accepted. | Drives the hosting choice in D5. |
| D5 | Static files plus a real search index now; managed Postgres (Supabase or Neon) only once a consortium or maintainer exists; avoid bespoke cloud apps (Amplify, DynamoDB, Cognito). | Portability over operations footprint. |
| D6 | Recommendations are advisory defaults with a disclaimer ("verify with your district"). | Slice 4 framing. |
| D7 | Harvest the human-reviewed six-college set to improve the statewide LLM pass. | Slice 0 produces a gold eval set and exemplar bank. |

### Sizing evidence (measured 2026-06-02)

The figures below are the values recorded in `statewide/PLAN.md` §3 on **2026-06-02**, measured against the current six-college dataset. The statewide numbers are extrapolations, not observations. This page does not re-measure them, and the generated catalog artifacts they came from are not all present in the reviewed working tree.

- Coverage: 6 of 34 colleges (about 18%).
- Projected scale: about 38,000 courses (1,133 per college times 34).
- Platform reuse: four parsers cover the six colleges today; Acalog covers three of six and is the most common platform statewide, so most new colleges should be configuration rather than new parser code.
- WA Common Course Numbers (`&`): 715 records (10.5%) and 268 distinct codes. A decision on a CCN applies to every college offering it (`applies_to=all`), so CCN review is the highest-leverage human work.
- Classification quality is the bottleneck: 63.7% of records land on the low-confidence `Elective` fallback, 83.7% carry at least one review flag, and about 36% resolve through prefix or common-course rules. The plan estimates about 24,000 low-confidence courses statewide to adjudicate.
- LLM audit cost: about $0.05 per course, roughly $2,000 for one full statewide pass across all credit types. The [OSPI audit workflow](../workflows/ospi-audit.md) describes the existing audit that this would extend.
- Output scaling: the current design inlines all data into the decider page (an 11 MB single-file decider HTML at 6,800 courses, which the plan projects at about 60 MB at 38,000). The public viewer already loads a sidecar instead (see [viewer and decisions](../architecture/viewer-and-decisions.md)), so the inline limit is a decider-page and `build_html.py` problem, independent of host.

Fallback behavior is defined in the classifier: the fifth resolution tier in `_resolve_primary` returns `Elective` at confidence 0.30 with an "Unmapped prefix" flag ([`classify_courses.py`](../../classify_courses.py#L471-L472)). See [classification](../domain/classification.md).

### Proposed slices 0-5

The slices are vertical and roughly ordered; Slice 0 is a prerequisite. The plan says they are "to define in detail later," so they are not a committed backlog.

```mermaid
flowchart LR
  G{Output gate O1 to O4 cleared} -.-> S0
  S0[Slice 0 curate seed set and gold eval] --> S2
  S1[Slice 1 ingestion scale-out] --> S2
  S2[Slice 2 statewide classification pass] --> S4
  S3[Slice 3 search index and front end] --> S4
  S4[Slice 4 recommendation provenance and publishing] --> S5
  S5[Slice 5 handoff readiness]
```

The diagram shows the dependencies the plan states explicitly: Slice 2 is seeded with Slice 0 exemplars, and Slice 2 publishes a credit type only above a measured accuracy bar. Slice 3 is drawn as feeding Slice 4 by inference, not by the plan's text.

| Slice | Intent (from the plan) | Code seams it would touch |
|---|---|---|
| 0 - Curate seed set | Human-review the six-college classifications, prioritising the 268 CCNs. Produce a labelled gold eval set and a few-shot exemplar bank of hard reclassifications (for example the CHP/CHPM "Community Health = workforce, not K-12 Health" call). | Existing decisions and CCN overrides; no new code is named. |
| 1 - Ingestion scale-out | Extend to all 34 colleges, mapping each to a platform parser and adding a parser only for a genuinely new platform. | [`INSTITUTIONS` in build_dataset.py](../../build_dataset.py#L31-L124), [`INSTITUTIONS` in build_html.py](../../build_html.py#L37-L44), [`PARSERS`](../../parsers/__init__.py#L9-L22), [`EXPECTED_INSTITUTIONS` in validate_dataset.py](../../validate_dataset.py#L39-L46). See [catalog refresh](../operations/catalog-refresh.md). |
| 2 - Statewide classification pass | Run the LLM audit across all credit types, seeded with Slice 0 exemplars, measured against the held-out gold set, and route low-confidence records to humans. | The audit workflow ([OSPI audit](../workflows/ospi-audit.md)); the rule tiers in `_resolve_primary` ([`classify_courses.py`](../../classify_courses.py#L445-L472)). |
| 3 - Search index and front end | Replace inline-everything with a sharded or lazy index (Pagefind, or MiniSearch or FlexSearch over chunked JSON) and a statewide-scale search and filter UI. | The decisions-mode inline `##DATA##` injection and the public sidecar in [`build_html.py`](../../build_html.py#L1271-L1279). |
| 4 - Recommendation, provenance and publishing | Advisory framing and disclaimer (D6); decision provenance (`decided_by`, append-only, already present); choose a write store (Google Sheet or versioned JSON in the repo); public read versus a gated decider tool. | [viewer and decisions backend](../architecture/viewer-and-decisions.md). |
| 5 - Handoff readiness | Keep credit policy as configuration, not hard-coded; document consortium transfer; confirm the system is operable under D4. | The hard-coded ratio in [`classify_courses.py`](../../classify_courses.py#L515-L526) and the viewer text in [`build_html.py`](../../build_html.py#L335). See [credit values](../domain/credit-values.md). |

### Gate: outputs to validate with stakeholders

Before building, the plan requires feedback on what the tool publishes:

- **O1** - Is an advisory PSD-authored statewide recommendation credible or usable for other districts, or does it need different framing to be adopted?
- **O2** - What does a useful public output look like (course, recommended HS credit, type, confidence, rationale), and which fields matter to counselors and families?
- **O3** - Should the conversion default (`5 quarter credits = 1.0 HS credit`) stand as the statewide default, or be presented as configurable per district? Today the ratio is fixed in `classify()` ([`classify_courses.py`](../../classify_courses.py#L515-L526)).
- **O4** - How should low-confidence or unreviewed courses be shown (hidden, flagged, or with a caveat)?

### Open questions (statewide)

- 2.1 Search index: Pagefind (turnkey, static-first) or MiniSearch or FlexSearch (more control over facets)?
- 2.2 Write store at statewide scale: keep the Google Sheet, or move decisions to versioned JSON in the repo, with Git as the audit trail?
- 2.3 Public read-only at launch, or gated until the statewide pass clears the accuracy bar in Slice 2?
- 2.4 Who, if anyone, becomes the eventual consortium, and what artifact (data plus decisions export) do they need?

### Caveats (statewide)

- "Feasible" means the architecture extends and costs are bounded. It does not mean statewide accuracy has been demonstrated; Slice 2's accuracy bar exists to prove that.
- Local and CTE prefix decisions are college-specific. They inform LLM reasoning, not statewide labels, so do not overfit to PSD-local prefix quirks.

## Olympic College DTA pathway proposal (`dta-olympic/`)

**Status: SKETCH 2026-06-02.** Source: [`dta-olympic/PLAN.md`](../../dta-olympic/PLAN.md) and [`dta-olympic/README.md`](../../dta-olympic/README.md).

**Goal.** A discussion document that Kelsey presents to Olympic College (OC). It shows how PSD's existing dual-credit offerings already cover parts of a Direct Transfer Associate (DTA) degree, where the gaps are, and what OC partnership would fill them. It is advisory, not a binding articulation.

### Inputs and their status

| Input | Source | Status (per plan) |
|---|---|---|
| OC course catalog | `catalogs/olympic-courses-classified.json`, 1,246 courses and 174 CCNs (plan figures, 2026-06-02) | Listed as in repo; refreshable with `python build_dataset.py olympic`. |
| OC DTA requirement structure | OC worksheet or advising guide (ICRC frame) | To confirm. |
| PSD dual-credit offerings | Registration guide, CiHS contracts, CTE articulations, Running Start partners, AP/IB list | To gather; not in this repo. |
| DTA-area mapping | New layer | To build. |

The plan records these anchors as present in OC's data (2026-06-02): `ENGL&101`, `ENGL&102`, `CMST&220`, `MATH&107`, `MATH&141`, `MATH&146`, `MATH&148`, `PHIL&101`, `ENGL&235`, plus 39 lab-science and 16 world-language courses by the HS-type proxy. The `catalogs/` directory is generated output excluded from this wiki ([`.openwikiignore`](../../.openwikiignore#L17-L21)), and it was not present in the working tree reviewed here, so these counts are the plan's recorded measurements rather than a re-count.

The catalog is produced by the normal pipeline: [`build_dataset.py`](../../build_dataset.py#L1-L12) writes per-institution classified files under `catalogs/`. See [catalog refresh](../operations/catalog-refresh.md) for the refresh path.

### Reference frame (to confirm)

The plan uses the standard WA ICRC Associate in Arts DTA (about 90 quarter credits, junior standing at WA public four-years) as a working frame. Its typical buckets are: Communication about 10 credits, Quantitative or Symbolic Reasoning about 5, Humanities about 15, Social Sciences about 15, Natural Sciences about 15 including at least one lab, and electives to reach 90, plus cumulative GPA 2.0 and a residency minimum. **These are not verified against OC's worksheet.** Major-related DTA or MRP variants (AS-T, Business DTA) are a separate choice (open question 3.2).

### The new piece: DTA-area mapping

The existing classifier outputs PSD HS credit types. Those are **not** DTA distribution areas, so a new layer maps `OC course to DTA area` (Communication, Quantitative, Humanities, Social Science, Natural Science with lab, elective). ICRC distribution lists are largely keyed to WA Common Course Numbers, so the core can use a CCN lookup table; local courses without an `&` need OC's own distribution list.

The fields that carry over from the existing record are `credits_total`, `level`, `is_common_course`, `common_code` and `components`. These are built by `make_record` ([`parsers/base.py`](../../parsers/base.py#L237-L251)). Lab detection, which the science classifier already uses to split Lab from Non-Lab ([`classify_courses.py`](../../classify_courses.py#L539-L570)), is the basis for the Natural Science lab requirement. The data fields are described in [data model](../architecture/data-model.md).

### Proposed work steps (when un-tabled)

1. **Inventory PSD dual credit.** Compile Running Start (which colleges), College in the High School courses and partners, CTE Dual Credit articulations, and AP/IB. Output: an offering list tagged by subject.
2. **Lock the DTA target and worksheet.** Confirm OC's AA-DTA or MRP requirements from OC's catalog or advising sheet and encode area buckets and credit minimums.
3. **Map OC catalog to DTA areas.** Build the CCN-keyed table and place local courses using OC's distribution list.
4. **Crosswalk PSD offerings to DTA areas.** Produce a coverage matrix showing which areas PSD students already satisfy and which are gaps. The PSD inventory from step 1 must exist first.
5. **Draft the proposal.** Assemble a model DTA course plan, the coverage and gap crosswalk, concrete asks for OC (CiHS sections, Running Start advising, guaranteed seats, equivalency confirmations), and the advisory framing and disclaimer.

### Proposal outline (deliverable for Kelsey)

1. Purpose: a DTA pathway for PSD students via OC, and what is being asked.
2. Model DTA plan: OC courses filling each area, sequenced across a student's timeline.
3. PSD coverage today.
4. Gap analysis.
5. Asks for OC.
6. Caveats: advisory; the final degree audit is OC's; equivalencies must be verified.

### Open questions (DTA)

- 3.1 Kelsey's authority: what can she propose or commit at the meeting? This shapes how strong the asks can be.
- 3.2 Which DTA: general AA-DTA, or a major-related degree (Business, STEM AS-T)?
- 3.3 Pathway vehicle: Running Start, College in the High School, or a blend?
- 3.4 Target student profile: full DTA by graduation, or a partial or accelerated start?
- 3.5 Is OC the right CTC? PSD also borders Tacoma CC and Pierce College.
- 3.6 Meeting date and format, which sets how polished the deliverable must be.

### Caveats (DTA)

- The §3 requirements are the standard ICRC frame and must be checked against OC's published worksheet before drafting.
- The HS-type counts are a proxy. DTA-area placement needs the §4 mapping, not the existing classifier output.
- The PSD dual-credit inventory is not in this repo and must be gathered before Step 4.

## Relationship to the running tool

Neither initiative changes the current pipeline. Any future work would reach the code only through the seams listed above: the `INSTITUTIONS` configuration, the parser registry, the classifier's rule tiers and fixed ratio, the viewer's inline-data design, and the decisions backend. Treat those links as the places a future change would start, not as planned edits.
