# Files

- [Course record and decision data model](data-model.md) - Shape of the course record produced by parsers and classify(), the validator's required-shape and freshness checks, and the append-only decisions Sheet schema (v2) that the viewer overlays at runtime.
- [Pipeline overview - scrape, merge, classify, build, publish](pipeline-overview.md) - End-to-end data flow of the CTC-to-PSD course equivalency pipeline, from catalog scrape through merge, re-classification, validation and deploy staging, with the scripts, intermediate artifacts, daily build order, and ordering invariants.
- [HTML viewers and the decisions backend](viewer-and-decisions.md) - How build_html.py emits the public read-only viewer and the local-only decider tool from one template, how the public viewer loads its equivalency-data.json sidecar, how Sheet-backed decisions are overlaid on base classifications on the client, and the public/private boundary.
