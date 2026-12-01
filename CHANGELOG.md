# Changelog

## Unreleased

- Compared the 2024 and 2025 retrospective seasonal allocations with prior-year,
  calendar-day, and equal-month shares from the same data vintage.
- Suppressed the worksheet's annual days-open total for invalid day inputs.
  Added a workbook preview and verified saved allocation calculations against
  the staged benchmarks.
- Staged report examples as complete generations and kept the prior generation
  available if a write fails.
- Generated the README preview description and February budget example from
  exact data, and explained how to open the full PDF's companion files.
- Added an OCR check for visible CJK text in current previews and PDF figures.

- Flagged invalid pasted sales, annual budgets, and restaurant formats in the
  worksheet. Hid calculations that depend on invalid inputs and tested the
  workbook in LibreOffice Calc.
- Checked that the report ZIP contains byte-for-byte copies of its own chart
  and PDFs alongside the cross-platform content comparison.
- Generated the README's findings and omission table from a staged report.
  Added examples that interpret February's store and provincial shares and
  distinguish the standalone sales stress case from a fixed annual allocation.
- Added an exploratory 2025 comparison of the seasonal and equal-month shares
  to the browser report, using 2022 through 2024 to estimate the seasonal shares.

- Validated workbook operating days against the selected POS year and flagged
  positive sales entered alongside zero days. Documented and tested the
  one-dollar differences that rounded worksheet weights can produce. Added
  a versioned workbook source and spreadsheet recalculation checks to the
  Ubuntu Python 3.12 job.
- Reused the report's scenario and ranking calculations across PDF and
  Markdown. Embedded the seasonality chart in the browser report and added
  the annual July and August limited-service indices. Extended the brief's
  cash schedule through card settlement and showed an observed-low case
  with its minimum cash balance.
- Made the report staging directory explicit and added a CI comparison of
  release tables, document text and links, and ZIP contents.

- Added an editable workbook for comparing synthetic store activity with
  provincial monthly shares and reconciling a whole-dollar annual budget.
- Added a browser-readable report and a reproducible download that keeps
  the PDFs and linked companions together. CI stages it from a fresh build.
- Expanded the brief's dated cash schedule and protected footer space when
  several months tie.
- Handled damaged compressed inputs with snapshot guidance. Extended the
  public scan to cover workbook XML and figures and PDFs inside bundles.
- Clarified the chart's historical ranges and calendar-day denominator, and
  added checks for the limited-service June result after each year omission.

- Added an opt-in live export of the exact source ZIP, with a digest check
  before publication. The refresh instructions use files from one generation.
- Linked the PDF figures to offline HTML tables and linked the report to its
  budget CSV. Generated companions travel with the PDFs.
- Explained the static budget export and added a worked settlement and fees
  example to the brief.
- Serialized access to Matplotlib's process-wide configuration and made Git
  test commits independent of commit-signing settings.

- Added normalized annual budget shares and a 12-month allocation for each
  restaurant format. Whole-dollar allocations reconcile to the chosen total.
- Added a worked sales scenario to the one-page brief and clarified rounding
  for the indices and dollar amounts in the full report.
- Archived the dated Statistics Canada ZIP, verified the extraction offline,
  and extended the disclosure scan to cover archive contents.
- Added a text and table companion for the three report charts. Added
  regression checks for the embedded chart previews and the README's
  headline figures and omission table.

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
