# Changelog

## Unreleased

- Added year-by-year and leave-one-year-out checks to the seasonality report,
  including the close July and August limited-service results.
- Made the release snapshot the quick start, preserved its LF line endings on
  Windows checkouts, and linked the chart CSV and source metadata.
- Published each complete build as one generation through an atomic
  `latest.json` update. Earlier generations remain readable on reruns.
- Expanded tests for live-input parsing, output publication, headline values,
  and example reproduction. Added Windows checkout and Python 3.13 CI coverage.
- Expanded the public file and Git history scan to flag common credentials and
  unexpected contact details.

## 0.1.0 - 2026-12-01

- Added a seven-page analysis of Ontario restaurant sales seasonality, a one-page summary, and a portfolio description.
- Added a command that downloads the Statistics Canada table and rebuilds the reports, plus a bundled data slice for repeatable builds.
- Added numerical tests, Linux CI checks, and a public text scan.
