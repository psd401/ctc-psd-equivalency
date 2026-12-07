# Files

- [Catalog refresh, scraping safety and year-over-year diffs](catalog-refresh.md) - Operational guide for re-scraping college catalogs - build_dataset.py run semantics, collapse guard and FORCE_SCRAPE, Acalog WAF challenge and crawl-delay policy, the overnight retry runner, retaining unpublished courses, annual refresh and diff reports, adding a new institution.
- [Dataset validation, deploy and CI](validation-and-deploy.md) - How validate_dataset.py acts as the quality gate (CHECKS order and what each check enforces, --strict), how deploy.sh rebuilds, gates, and stages the public GitHub Pages files into docs/ (SKIP_VALIDATE escape hatch), and which repository GitHub Actions workflows exist and do not validate data.
