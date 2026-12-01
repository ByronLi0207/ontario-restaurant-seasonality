# Changelog

## Unreleased

- Kept index ratios exact through median and ranking calculations so
  mathematically equal results share the same rank.
- Distinguished nominal-dollar, monthly-index, and per-calendar-day-index
  rankings. Clarified flat medians, individual-month stress scenarios, and
  how to allocate a fixed annual budget.
- Added the data vintage to the standalone brief and documented how to
  verify the release extraction against the original source ZIP.
- Updated the locked plotting dependencies by Python version to remove
  deprecation warnings. Extended Ubuntu CI to all five supported versions.

- Preserved preliminary and revised source symbols independently of quality
  grades. Updated the bundled schema from the original archive while keeping
  earlier snapshots readable.
- Rejected duplicate CSV columns and irregular rows, and added snapshot
  guidance for incomplete downloads.
- Added exact normalized inputs and seasonal ranks to each build. Published
  monthly indices and ranks with the examples and documented the snapshot
  refresh procedure.
- Made report extrema tie-aware, added PDF section bookmarks and January's
  per-day table values, and clarified how nominal sales relate to cash timing.
- Expanded the release scan to catch home-relative paths.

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
