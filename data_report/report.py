"""Render the report, plain-language brief and seasonal profile preview."""

from datetime import date
from fractions import Fraction
from io import BytesIO
from pathlib import Path
from typing import Mapping
from xml.sax.saxutils import escape

from matplotlib import dates as mdates
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen import canvas
from reportlab.platypus import KeepInFrame, Paragraph, Spacer, Table, TableStyle

from .analysis import MONTHS, SERIES, YEARS, SeriesAnalysis, leave_one_year_out, month_extrema
from .report_facts import (
    ATTRIBUTION,
    EXAMPLE_MONTHLY_BASELINE_CAD,
    OBSERVED_RANGE_CAVEAT,
    WITHIN_YEAR_CAVEAT,
    monthly_index_lead,
    nominal_sales_leaders,
    profile_extrema,
    scenario_sales,
    stress_cases,
)

TITLE = "Ontario Restaurant Sales Seasonality"
TABLE_URL = "https://doi.org/10.25318/2110001901-eng"
METHOD_URL = "https://www23.statcan.gc.ca/imdb/p2SV.pl?Function=getSurvey&Id=1533050"
LICENCE_URL = "https://www.statcan.gc.ca/en/terms-conditions/open-licence"
INK = "#172C3C"
MUTED = "#465C6D"
RULE = "#D4DFE7"
PANEL = "#EFF4F8"
BLUE = "#155F92"
ORANGE = "#A43F1D"
WHITE = "#FFFFFF"
WIDTH, HEIGHT = letter
MARGIN = 54
CONTENT = WIDTH - 2 * MARGIN
FOOTER_TOP = 739
MONTH_NAMES = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)
MONTH_ABBR = tuple(name[:3] for name in MONTH_NAMES)
LABELS = {"full_service": "Full-service", "limited_service": "Limited-service"}
SERIES_COLOURS = {"full_service": BLUE, "limited_service": ORANGE}
LINE_STYLES = {"full_service": "-", "limited_service": "--"}
Results = Mapping[str, SeriesAnalysis]


def _paragraph(text, *, size=12, leading=None, bold=False, colour=INK):
    style = ParagraphStyle(
        "report",
        fontName="Helvetica-Bold" if bold else "Helvetica",
        fontSize=size,
        leading=leading or size * 1.35,
        textColor=colors.HexColor(colour),
        alignment=TA_LEFT,
    )
    return Paragraph(text, style)


class Page:
    """Small set of drawing primitives shared by the report and brief."""

    def __init__(self, path: Path, title: str):
        self.pdf = canvas.Canvas(str(path), pagesize=letter, invariant=1, pageCompression=1)
        self.pdf.setTitle(title)
        self.pdf.setAuthor("")
        self.pdf.setSubject("Ontario food service sales, 2022-2025")

    def text(self, text, top, *, x=MARGIN, width=CONTENT, size=12, leading=None,
             bold=False, colour=INK):
        paragraph = _paragraph(text, size=size, leading=leading, bold=bold, colour=colour)
        _, height = paragraph.wrap(width, HEIGHT)
        paragraph.drawOn(self.pdf, x, HEIGHT - top - height)
        return top + height

    def bar(self, top, *, x=MARGIN, width=CONTENT, colour=RULE, thickness=0.7):
        self.pdf.setStrokeColor(colors.HexColor(colour))
        self.pdf.setLineWidth(thickness)
        self.pdf.line(x, HEIGHT - top, x + width, HEIGHT - top)

    def box(self, x, top, width, height, *, colour=PANEL):
        self.pdf.setFillColor(colors.HexColor(colour))
        self.pdf.rect(x, HEIGHT - top - height, width, height, stroke=0, fill=1)

    def bookmark(self, title):
        self.pdf.bookmarkPage(title)
        self.pdf.addOutlineEntry(title, title)

    def header(self, section, title, deck):
        self.bookmark(section)
        self.text(section.upper(), 43, size=9, bold=True, colour=BLUE)
        self.bar(63)
        bottom = self.text(title, 79, size=29, leading=32, bold=True)
        return self.text(deck, bottom + 9, size=11.5, colour=MUTED) + 20

    def footer(self, number, total):
        self.bar(FOOTER_TOP)
        self.text(TITLE.upper(), 749, size=8, bold=True, colour=MUTED)
        self.text(f"{number} / {total}", 749, x=WIDTH - MARGIN - 24, width=28,
                  size=8, colour=MUTED)
        self.pdf.showPage()

    def note(self, title, body, top, *, width=CONTENT, x=MARGIN):
        top = self.text(title, top, x=x, width=width, size=13.5, bold=True)
        return self.text(body, top + 4, x=x, width=width, size=11.5)

    def plot(self, image, top, *, height):
        self.pdf.drawImage(ImageReader(image), MARGIN, HEIGHT - top - height,
                           width=CONTENT, height=height)

    def table(self, headers, rows, widths, top):
        for index, row in enumerate((headers, *rows)):
            font = "Helvetica-Bold" if index == 0 else "Helvetica"
            lines = max(len(simpleSplit(str(value), font, 9.5, width - 16))
                        for value, width in zip(row, widths))
            row_height = 12 * (lines + 1)
            if index == 0:
                self.box(MARGIN, top, sum(widths), row_height, colour=INK)
            elif index % 2:
                self.box(MARGIN, top, sum(widths), row_height)
            x = MARGIN
            for value, width in zip(row, widths):
                self.text(str(value), top + 6, x=x + 10, width=width - 16, size=9.5,
                          leading=12, bold=index == 0, colour=WHITE if index == 0 else INK)
                x += width
            top += row_height
        self.bar(top)
        return top

    def save(self):
        self.pdf.save()


def _profile_points(profile, field):
    return [float(getattr(profile[month], field)) for month in MONTHS]


def _decimal(value, places=1):
    return f"{float(round(value, places)):.{places}f}"


def _plot_frame(axis):
    axis.set_axisbelow(True)
    axis.grid(axis="y", color=RULE, linewidth=0.7)
    for edge in ("top", "right", "left"):
        axis.spines[edge].set_visible(False)
    axis.spines["bottom"].set_color(RULE)
    axis.tick_params(axis="both", labelcolor=MUTED, length=0, pad=6, labelsize=9)
    axis.yaxis.label.set_color(MUTED)


def _save_image(fig, destination):
    FigureCanvasAgg(fig)
    fig.savefig(destination, format="png", dpi=170, facecolor=WHITE,
                metadata={"Software": "Ontario Restaurant Sales Seasonality"})


def _profile_image(results, dest):
    fig = Figure(figsize=(8.4, 4.35), facecolor=WHITE)
    ax = fig.add_axes((0.082, 0.277, 0.886, 0.504))
    for series in SERIES:
        profile = results[series].monthly_profile
        colour = SERIES_COLOURS[series]
        ax.fill_between(MONTHS, _profile_points(profile, "minimum"),
                        _profile_points(profile, "maximum"), color=colour, alpha=0.13)
        ax.plot(MONTHS, _profile_points(profile, "median"), color=colour,
                linestyle=LINE_STYLES[series], linewidth=2.2, marker="o",
                markersize=3.8, label=LABELS[series])
    _plot_frame(ax)
    ax.axhline(100, color=MUTED, linestyle=":", linewidth=1.1)
    ax.set_xticks(MONTHS, MONTH_ABBR)
    ax.set_xlim(0.6, 12.4)
    january = results["full_service"].monthly_index[2022, 1]
    ax.scatter(1, float(january), color=BLUE, s=18, zorder=4)
    ax.annotate(f"Jan 2022 full-service index: {_decimal(january)}", xy=(1, float(january)),
                xytext=(28, 5), textcoords="offset points", fontsize=8, color=BLUE,
                bbox={"facecolor": WHITE, "edgecolor": "none", "alpha": 0.9, "pad": 2},
                arrowprops={"arrowstyle": "-", "color": BLUE, "linewidth": 0.7})
    fig.text(0.082, 0.92, "The seasonal sales calendar", fontsize=17, weight="bold", color=INK)
    fig.text(0.082, 0.851, "Ontario restaurants | 2022-2025", fontsize=11, color=MUTED)
    fig.text(0.082, 0.801, "Within-year monthly index (100 = same-year average month)",
             fontsize=10, color=MUTED)
    handles, labels = ax.get_legend_handles_labels()
    fig.legend(handles, labels, loc="center", bbox_to_anchor=(0.5, 0.183), frameon=False,
               ncols=2, fontsize=10, labelcolor=INK, handlelength=3)
    fig.text(0.082, 0.13, "Lines show four-year medians. Bands show the observed range.",
             fontsize=10, color=MUTED)
    fig.text(0.082, 0.087,
             "Adapted from Statistics Canada, Monthly survey of food services and drinking places",
             fontsize=8.2, color=MUTED)
    fig.text(0.082, 0.055,
             "(Table 21-10-0019-01), January 2022 to December 2025. This does not constitute an",
             fontsize=8.2, color=MUTED)
    fig.text(0.082, 0.023,
             "endorsement by Statistics Canada of this product.", fontsize=8.2, color=MUTED)
    _save_image(fig, dest)


def _sales_image(results):
    fig = Figure(figsize=(8.4, 3.35), facecolor=WHITE)
    ax = fig.add_axes((0.078, 0.24, 0.89, 0.67))
    dates = [date(year, month, 1) for year in YEARS for month in MONTHS]
    for series in SERIES:
        observations = results[series].sales
        ax.plot(dates, [observations[year, month] / 1_000_000 for year in YEARS
                        for month in MONTHS], color=SERIES_COLOURS[series],
                linestyle=LINE_STYLES[series], linewidth=2.2, label=LABELS[series])
    _plot_frame(ax)
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.set_xlim(dates[0], dates[-1])
    ax.set_ylim(bottom=0)
    fig.text(0.078, 0.938, "Monthly nominal sales (CAD billions)", fontsize=10, color=MUTED)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.17), frameon=False,
              ncols=2, fontsize=10, labelcolor=INK, handlelength=3)
    image = BytesIO()
    _save_image(fig, image)
    return image


def _daily_image(results):
    fig = Figure(figsize=(8.4, 3.14), facecolor=WHITE)
    left, right = fig.subplots(1, 2, sharey=True)
    fig.subplots_adjust(left=0.083, right=0.98, bottom=0.235, top=0.78, wspace=0.12)
    for series, ax in zip(SERIES, (left, right)):
        result = results[series]
        _plot_frame(ax)
        ax.axhline(100, color=MUTED, linestyle=":", linewidth=1)
        ax.plot(MONTHS, _profile_points(result.monthly_profile, "median"), color=MUTED,
                linewidth=1.7, linestyle="--", label="Monthly index")
        ax.plot(MONTHS, _profile_points(result.daily_profile, "median"), color=SERIES_COLOURS[series],
                linewidth=2.1, marker="o", markersize=3, label="Per-calendar-day index")
        tick_months = (1, 2, 4, 6, 8, 10, 12)
        ax.set_xticks(tick_months, [MONTH_ABBR[month - 1] for month in tick_months])
        ax.set_title(LABELS[series], fontsize=12, loc="center", color=INK, pad=12)
    fig.text(0.083, 0.946, "Median index (100 = corresponding same-year average)",
             fontsize=10, color=MUTED)
    handles, labels = left.get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", bbox_to_anchor=(0.5, 0.029),
               ncols=2, frameon=False, fontsize=10, labelcolor=INK, handlelength=3)
    image = BytesIO()
    _save_image(fig, image)
    return image


def _month_name(month):
    return MONTH_NAMES[month - 1]


def _ranked_months(months):
    if len(months) == len(MONTHS):
        return "All months"
    if len(months) <= 2:
        return " and ".join(_month_name(month) for month in months)
    return ", ".join(MONTH_ABBR[month - 1] for month in months)


def _annual_peak_counts(result, pair):
    annual_peaks = [month_extrema({month: result.monthly_index[year, month]
                                  for month in MONTHS}).high for year in YEARS]
    return tuple(sum(month in peaks for peaks in annual_peaks) for month in pair)


def _monthly_omission_note(result, rank, label):
    full_ranking = getattr(profile_extrema(result.monthly_profile), rank)
    checks = leave_one_year_out(result.monthly_index)
    changes = [(year, getattr(check, rank)) for year, check in checks.items()
               if getattr(check, rank) != full_ranking]
    if not changes:
        return f"{label.capitalize()} held in all four checks."
    if len(changes) == 1:
        year, months = changes[0]
        return (f"Omitting {year} moved {label} from {_ranked_months(full_ranking)} "
                f"to {_ranked_months(months)}.")
    return f"{label.capitalize()} changed in {len(changes)} of the four checks."


def _pct_change(index):
    delta = index - 100
    direction = "above" if delta >= 0 else "below"
    if delta == 0:
        return "at the same year's average month"
    return f"{round(abs(delta))}% {direction} the same year's average month"


def _profile_labels(results, series):
    profile = results[series].monthly_profile
    extrema = profile_extrema(profile)
    return extrema.low, extrema.high, profile[extrema.low[0]].median, profile[extrema.high[0]].median


def _cover(page, results):
    page.bookmark("Overview")
    page.text("SALES PLANNING BRIEF  /  ONTARIO", 48, size=10, bold=True, colour=BLUE)
    page.bar(68)
    page.box(MARGIN, 84, CONTENT, 203, colour=INK)
    page.text("Ontario restaurant<br/>sales seasonality", 109, x=MARGIN + 26,
              width=CONTENT - 52, size=43, leading=46, bold=True, colour=WHITE)
    page.text("A four-year benchmark for budgeting and scheduling",
              220, x=MARGIN + 26, width=CONTENT - 52, size=15, colour=WHITE)
    page.text("January 2022 to December 2025", 249, x=MARGIN + 26,
              width=CONTENT - 52, size=10, colour=WHITE)

    page.text("How much should a typical month move the sales budget?", 313,
              size=17, bold=True)
    page.text("Use provincial history to flag months worth stress-testing, then size any "
              "staffing or purchasing changes from your own sales and transaction records.",
              344, size=12.5)
    card_width = (CONTENT - 14) / 2
    for pos, series in enumerate(SERIES):
        low, high, low_value, high_value = _profile_labels(results, series)
        x = MARGIN + pos * (card_width + 14)
        page.box(x, 406, card_width, 132)
        page.text(LABELS[series].upper(), 421, x=x + 14, width=card_width - 28,
                  size=9, bold=True, colour=SERIES_COLOURS[series])
        page.text(f"{_decimal(high_value - low_value)} index points", 443, x=x + 14,
                  width=card_width - 28, size=24, bold=True)
        if low == high:
            value = "100" if low_value == 100 else _decimal(low_value, 2)
            label = f"High-to-low spread.<br/>All 12 monthly median indices equal {value}."
        else:
            label = (f"High-to-low spread in the monthly median index<br/>"
                     f"Low: {_ranked_months(low)} ({_decimal(low_value)})<br/>"
                     f"High: {_ranked_months(high)} ({_decimal(high_value)})")
        page.text(label,
                  482, x=x + 14, width=card_width - 28, size=10, colour=MUTED)

    top = page.note("How to use this report",
                    "Pages 2-4 show the dollar totals, the seasonal calendar and how it changes "
                    "when months are put on a per-day basis. Page 5 walks through a budget "
                    "example. Pages 6-7 document the methods and limitations.",
                    561)
    top = page.text("Categories include full-service restaurants and limited-service eating places. "
                    "Sales are nominal, in current Canadian dollars.",
                    top + 14, size=10, colour=MUTED)
    page.text("<b>Companion files.</b> Extract the report bundle into one folder to keep the chart "
              "tables and budget CSV beside the PDF. If your viewer blocks local links, open "
              "chart-data.html or chart-data.md directly.",
              top + 10, size=10, colour=MUTED)
    page.footer(1, 7)


def _sales_page(page, results):
    top = page.header("Market context", "How large are the two markets?",
                      "Unadjusted nominal sales describe the size of the two Ontario restaurant "
                      "categories in current Canadian dollars.")
    page.plot(_sales_image(results), top, height=201)
    top += 212
    page.text(f'Figure 1. <link href="chart-data.html#figure-1" color="{BLUE}">'
              '<u>Read the nominal monthly sales chart data</u></link>.',
              top, size=10, colour=MUTED)

    top += 34
    page.text("Annual nominal sales", top, size=15, bold=True)
    rows = [(year,
             f"${results['full_service'].annual_totals[year] / 1_000_000:.2f}B",
             f"${results['limited_service'].annual_totals[year] / 1_000_000:.2f}B")
            for year in YEARS]
    top = page.table(("Year", "Full-service", "Limited-service"), rows, (118, 193, 193), top + 28)
    page.note("Why compare within each year?",
              "A month in a larger sales year can outrank a month that did well relative "
              "to its own year. Referencing each year's monthly average puts seasonal "
              "timing on a common scale. The annual figures include changes in prices as well "
              "as sales activity. Monthly data are available in the accompanying monthly-sales.csv.",
              top + 24)
    page.footer(2, 7)


def _season_page(page, results, preview_path):
    top = page.header("Monthly index", "Where the calendar matters most",
                      "Index each month to the same year's average month, then take the median "
                      "for that calendar month across four years.")
    page.plot(preview_path, top - 13, height=261)
    top += 263
    page.text(f'Figure 2. Bands show four-year bounds. <link href="chart-data.html#figure-2" '
              f'color="{BLUE}"><u>Read the monthly median and range data</u></link>.',
              top, size=10, colour=MUTED)
    rows = []
    for series in SERIES:
        low, high, low_value, high_value = _profile_labels(results, series)
        profile = results[series].monthly_profile
        for label, months, value in (("Low", low, low_value), ("High", high, high_value)):
            bounds = {(profile[month].minimum, profile[month].maximum) for month in months}
            if len(bounds) == 1:
                minimum, maximum = bounds.pop()
                observed_range = f"{_decimal(minimum)} to {_decimal(maximum)}"
            else:
                observed_range = "Varies by month"
            rows.append((LABELS[series], f"{label}: {_ranked_months(months)}", _decimal(value),
                         observed_range))
    top = page.table(("Category", "Extreme month", "Median index", "Observed index range"),
                     rows, (128, 142, 87, 147), top + 25)
    limited = results["limited_service"]
    nominal_leaders = _ranked_months(nominal_sales_leaders(limited))
    lead = monthly_index_lead(limited)
    if lead and len(lead.runners) == 1:
        first, second = map(_month_name, (lead.month, *lead.runners))
        first_count, second_count = _annual_peak_counts(limited, (lead.month, *lead.runners))
        comparison = (f"{first} led {second} by {_decimal(lead.gap, 2)} points on the monthly median "
                      f"index. Annual first-place counts, including ties, were {first_count} "
                      f"for {first} and {second_count} for {second}.")
    else:
        comparison = "At least two months share one of the two highest monthly index ranks."
    omission = _monthly_omission_note(limited, "high", "the monthly index high")
    page.note("Limited-service leaders by measure",
              f"Highest median nominal sales: {nominal_leaders}. {comparison} {omission}", top + 20)
    page.footer(3, 7)


def _day_page(page, results):
    top = page.header("Calendar sensitivity", "What changes on a per-day basis?",
                      "The per-calendar-day index compares sales per day with the average day "
                      "in the same year. The table reports four-year medians for both indices.")
    page.plot(_daily_image(results), top, height=188)
    top += 197
    page.text(f'Figure 3. <link href="chart-data.html#figure-3" color="{BLUE}">'
              '<u>Read the monthly and daily index data for all 12 months</u></link>.',
              top, size=10, colour=MUTED)

    limited = results["limited_service"]
    limited_high = profile_extrema(limited.daily_profile).high
    comparison_months = sorted({1, 2, 12, *limited_high} if len(limited_high) == 1 else {1, 2, 12})
    rows = [(_month_name(month), *(
        _decimal(profile[month].median)
        for series in SERIES
        for profile in (results[series].monthly_profile, results[series].daily_profile)
    )) for month in comparison_months]
    top = page.table(("Month", "Full-service monthly index", "Full-service per-day index",
                      "Limited-service monthly index", "Limited-service per-day index"),
                     rows, (82, 104, 104, 107, 107), top + 25)
    top = page.note("February is the shorter-month check",
                    "The February index rises after adjusting for month length. December "
                    "provides a 31-day comparison. The daily measure includes weekdays, "
                    "weekends, holidays and closures.",
                    top + 17)
    troughs = [profile_extrema(results[series].daily_profile).low for series in SERIES]
    omission_checks = [leave_one_year_out(results[series].daily_index) for series in SERIES]
    months = [_ranked_months(trough) for trough in troughs]
    daily_lows = (
        f"Lowest median per-calendar-day index for both categories: {months[0]}."
        if troughs[0] == troughs[1]
        else f"Lowest median per-calendar-day index: {months[0]} for full-service "
             f"and {months[1]} for limited-service."
    )
    both_hold = all(
        check.low == trough
        for checks, trough in zip(omission_checks, troughs)
        for check in checks.values()
    )
    stability = ("Both lows held in all four year-omission checks."
                 if both_hold else "A lowest-month ranking changed in at least one omission.")
    high_value = _decimal(limited.daily_profile[limited_high[0]].median)
    limited_stability = (" That high held in all four year-omission checks."
                         if all(check.high == limited_high for check in omission_checks[1].values())
                         else " The high changed in at least one year-omission check.")
    page.note("How the daily index changes the leaders",
              f"{daily_lows} {stability} Limited-service daily index high: {_ranked_months(limited_high)} "
              f"({high_value}).{limited_stability}", top + 17)
    page.footer(4, 7)


def _playbook(page, results):
    top = page.header("Operating example", "Build a two-sided budget check",
                      "Start with current store data for the dollar baseline, then use a "
                      "matching provincial category to choose scenarios worth discussing.")
    rows = [
        (_month_name(case.month), _decimal(case.median_index),
         f"${case.median_sales:,}", f"${case.minimum_sales:,} to ${case.maximum_sales:,}")
        for case in stress_cases(results["full_service"].monthly_profile)
    ]
    page.box(MARGIN, top, CONTENT, 81)
    page.text(f"Full-service example with a CAD ${EXAMPLE_MONTHLY_BASELINE_CAD:,} baseline month", top + 14,
              x=MARGIN + 16, width=CONTENT - 32, size=14, bold=True)
    page.text("Divide the last 12 months of store sales by 12 for a baseline. For individual month "
              "stress tests, multiply that baseline by the provincial index divided by 100.",
              top + 39, x=MARGIN + 16, width=CONTENT - 32, size=10.5)
    top = page.table(("Month", "Median index (rounded)", "Median case", "Observed-index cases"),
                     rows, (101, 102, 109, 192), top + 99)
    top = page.text("Dollar amounts use unrounded indices and are rounded to whole dollars.",
                    top + 6, size=9.5, colour=MUTED) + 13

    steps = (
        ("Allocate a fixed annual budget", "To make the monthly amounts add up to a fixed total, "
         "divide each month's median index by the sum of all 12 monthly median indices. "
         f'Multiply that share by the annual budget. <link href="annual-budget.csv" '
         f'color="{BLUE}"><u>Open the annual budget CSV for both formats</u></link>.'),
        ("1. Check local fit", "Compare the benchmark with your own monthly point-of-sale totals "
         "and opening calendar for at least one complete year. Flag months that behave "
         "differently in your catchment or service model."),
        ("2. Stress-test cash separately", "Use your actual cash collection and card settlement "
         "timing to turn the lower sales scenario into expected cash inflows. Compare those inflows "
         "with the due dates for rent, payroll and supplier payments."),
        ("3. Separate demand from capacity", "Before a strong month, check transactions per open "
         "day and peak-hour capacity. Use those measures to adjust shift coverage and ordering."),
    )
    for title, body in steps:
        top = page.note(title, body, top) + 14
    page.text("These figures illustrate arithmetic using provincial history. A store's observed "
              "results and current costs are the inputs for its own budget.",
              top + 3, size=10, colour=MUTED)
    page.footer(5, 7)


def _methods(page, provenance):
    top = page.header("Data and methods", "From survey table to sales index",
                      "The comparison uses 96 observations: 48 months for each of two Ontario "
                      "industry categories.")
    steps = (
        ("1. Scope", "Use the unadjusted Ontario series for full-service restaurants and "
         "limited-service eating places, January 2022 through December 2025. "
         "Special food services and drinking places fall outside the two series."),
        ("2. Input checks", "Require one positive, published sales value for every category "
         "and month. Values are nominal sales in thousands of current Canadian dollars. "
         "The example uses the published values directly, without imputing missing months."),
        ("3. Monthly index", "Divide a month's sales by the sum of its category's 12 monthly "
         "sales in that year divided by 12. Multiply by 100. An index of 90 corresponds "
         "to sales 10% below that year's monthly average."),
        ("4. Daily index", "Divide monthly sales by the number of calendar days in the month. "
         "Divide that daily amount by annual sales per calendar day and multiply by 100. "
         "The calculation uses 366 days in 2024 and 365 in the other three years."),
        ("5. Four-year profile", "For each calendar month and category, compute the median "
         "of the four yearly index values. Take the minimum and maximum as the observed "
         "range. Rankings use exact ratios. If extrema tie, worked examples use the first "
         "tied month in calendar order."),
    )
    for title, body in steps:
        top = page.note(title, body, top) + 18
    quality = provenance.get("quality_counts")
    if quality:
        breakdown = ", ".join(f"{escape(str(status))}: {count}"
                              for status, count in sorted(quality.items()))
        top = page.text(f"<b>Published quality flags</b> ({breakdown}). "
                        "Statistics Canada defines A as excellent.", top,
                        size=10, colour=MUTED) + 10
    symbols = provenance.get("publication_symbol_counts")
    publication = ("Publication symbols unknown for this input." if symbols is None else
                   f"Publication symbols. Preliminary: {symbols.get('p', 0)}. "
                   f"Revised: {symbols.get('r', 0)}.")
    top = page.text(publication, top, size=10, colour=MUTED) + 10
    page.text("If the annual total is CAD $960,000, the monthly "
              "baseline is CAD $80,000. A month with CAD $88,000 scores 110.",
              top, size=10, colour=MUTED)
    page.footer(6, 7)


def _recent_median(result, month):
    values = sorted(result.monthly_index[year, month] for year in YEARS[1:])
    return values[len(values) // 2]


def _limitations(page, results, provenance):
    top = page.header("Interpretation and sources", "How far the benchmark travels",
                      "Use these as descriptive comparisons for Ontario. Treat the values as "
                      "historical context for testing decisions against your own records.")
    full = results["full_service"]
    jan = full.monthly_profile[1]
    jan_2022 = full.monthly_index[2022, 1]
    recent_jan = _recent_median(full, 1)
    top = page.note("A closer look at January 2022",
                    f"The full-service monthly index for January 2022 was {_decimal(jan_2022)}, "
                    f"compared with a January median of {_decimal(jan.median)} across 2022-2025 "
                    f"and {_decimal(recent_jan)} "
                    "across 2023-2025. "
                    "Ontario eased January 2022 indoor dining restrictions at the end of that month. "
                    f"The difference may reflect several factors. {WITHIN_YEAR_CAVEAT}",
                    top) + 17
    full_low = _monthly_omission_note(full, "low", "the full-service monthly index low")
    limited_high = _monthly_omission_note(results["limited_service"], "high",
                                          "the limited-service monthly index high")
    top = page.note("What changes when one year is omitted?",
                    "Recalculate the medians using the three remaining years. "
                    f"{full_low} {limited_high} Page 4 shows the per-day check.", top) + 17
    top = page.note("Four years and provincial totals",
                    f"{OBSERVED_RANGE_CAVEAT} Regional conditions, business mix, openings, "
                    "closures and prices can change how the aggregate relates to an individual "
                    "restaurant. Calendar days also differ from days open.",
                    top) + 17
    top = page.note("Published estimates can change",
                    "Statistics Canada combines survey responses, administrative data and "
                    "modeled values. Revisions can change past values. In addition, the profile "
                    "uses each year's complete sales history and is a retrospective benchmark.",
                    top) + 21

    page.bar(top)
    top = page.text("Sources and provenance", top + 11, size=14, bold=True)
    sources = (
        ("Statistics Canada. Table 21-10-0019-01, Monthly survey of food services and drinking places.",
         TABLE_URL),
        ("Statistics Canada. Monthly Survey of Food Services and Drinking Places methodology.",
         METHOD_URL),
        ("Statistics Canada Open Licence.", LICENCE_URL),
        ("Government of Ontario. January 2022 public health measures and reopening dates.",
         "https://news.ontario.ca/en/release/1001451/ontario-outlines-steps-to-cautiously-and-gradually-ease-public-health-measures"),
    )
    for label, url in sources:
        top = page.text(f'<link href="{escape(url)}" color="{BLUE}">{escape(label)}</link>',
                        top + 5, size=9.5, colour=BLUE)
    top = page.text(f"Data retrieved {provenance['retrieved_on']} (UTC). "
                    "Source metadata and hashes are in the generated provenance.json.",
                    top + 11, size=9.5, colour=MUTED)
    page.text(ATTRIBUTION, top + 8, size=9.2, colour=MUTED)
    page.footer(7, 7)


def _brief_note(title, body, *, space_after=10):
    return [
        _paragraph(title, size=13.5, leading=17, bold=True),
        Spacer(1, 2),
        _paragraph(body, size=11, leading=14),
        Spacer(1, space_after),
    ]


def _cash_amount(amount):
    return f"{'-' if amount < 0 else ''}${abs(amount):,}"


def _cash_schedule(february):
    median_sales = scenario_sales(february.median)
    downside_sales = scenario_sales(february.minimum)
    cash_share = Fraction(1, 5)
    card_fee = Fraction(1, 50)
    sales_cases = (median_sales, downside_sales)
    february_cash = [round(sales * cash_share) for sales in sales_cases]
    february_card = [round(sales * (1 - cash_share) * (1 - card_fee)) for sales in sales_cases]
    january_card_sales = 32_000
    january_settlement = round(january_card_sales * (1 - card_fee))
    opening_cash = 12_000
    movements = (
        ("Feb 2", "January card settlement (net)", january_settlement, january_settlement),
        ("Feb 15", "Payroll", -25_000, -25_000),
        ("Feb 22", "Supplier payment", -15_000, -15_000),
        ("Feb 28", "February cash collections", *february_cash),
        ("Mar 1", "Rent", -16_000, -16_000),
        ("Mar 2", "February card settlement (net)", *february_card),
    )
    rows = [
        ("Date", "Cash movement", "Median change", "Median balance", "Low change", "Low balance"),
        ("Feb 1", "Opening cash", "", _cash_amount(opening_cash), "", _cash_amount(opening_cash)),
    ]
    median_balance = downside_balance = opening_cash
    downside_balances = [(downside_balance, "Feb 1")]
    for day, label, median_change, downside_change in movements:
        median_balance += median_change
        downside_balance += downside_change
        downside_balances.append((downside_balance, day))
        rows.append((day, label,
                     ("+" if median_change > 0 else "") + _cash_amount(median_change),
                     _cash_amount(median_balance),
                     ("+" if downside_change > 0 else "") + _cash_amount(downside_change),
                     _cash_amount(downside_balance)))
    low_balance, low_date = min(downside_balances, key=lambda entry: entry[0])
    body = (
        f"Apply the unrounded February indices to a CAD ${EXAMPLE_MONTHLY_BASELINE_CAD:,} "
        f"baseline for CAD ${median_sales:,} in nominal sales at the median and "
        f"CAD ${downside_sales:,} at the observed low. Assume 20% cash and 80% card "
        "with a 2% card fee and settlement on day 2 of the next month."
    )
    table = Table(
        rows,
        colWidths=(48, 162, 71, 76, 70, 77),
        style=TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(INK)),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor(WHITE)),
            ("TEXTCOLOR", (0, 1), (-1, -1), colors.HexColor(INK)),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor(PANEL), colors.white]),
        ]),
    )
    return [
        *_brief_note("Worked full-service scenario", body, space_after=5),
        _paragraph(
            f"The schedule uses CAD ${january_card_sales:,} in gross January card sales "
            "and totals February cash collections at month-end. All entries are in CAD.",
            size=10, leading=12.5, colour=MUTED,
        ),
        Spacer(1, 5),
        table,
        Spacer(1, 4),
        _paragraph(f"The lowest downside balance is {_cash_amount(low_balance)} on {low_date}.",
                   size=10, leading=12.5, bold=True),
        Spacer(1, 8),
    ]


def _brief_body(results, provenance):
    content = []
    for series in SERIES:
        low, high, low_value, high_value = _profile_labels(results, series)
        title = {"full_service": "Full-service restaurants",
                 "limited_service": "Limited-service eating places"}[series]
        if low == high:
            value = "100" if low_value == 100 else _decimal(low_value, 2)
            headline = f"All 12 monthly median indices equal {value}. Individual years can still vary."
        else:
            headline = (f"Monthly median index low: {_ranked_months(low)} ({_pct_change(low_value)}). "
                        f"High: {_ranked_months(high)} ({_pct_change(high_value)}).")
        content.extend(_brief_note(title, headline))
    limited = results["limited_service"]
    lead = monthly_index_lead(limited)
    comparison = ""
    if lead and len(lead.runners) == 1:
        first, second = map(_month_name, (lead.month, *lead.runners))
        omission = _monthly_omission_note(limited, "high", "the monthly index high")
        comparison = (f" For limited service, {first} led {second} by "
                      f"{_decimal(lead.gap, 2)} monthly index points. {omission}")
    content.extend([
        _paragraph(
            "First compare each month's sales with its own year's average month. "
            f"Then use the median of the four years' index values.{comparison}",
            size=10.5, leading=13, colour=MUTED,
        ),
        Spacer(1, 10),
    ])
    daily_low = [profile_extrema(results[series].daily_profile).low for series in SERIES]
    full_daily, limited_daily = map(_ranked_months, daily_low)
    daily_comparison = (
        f"Lowest median per-calendar-day index for both formats: {full_daily}."
        if daily_low[0] == daily_low[1]
        else f"Lowest median per-calendar-day index: {full_daily} for full-service "
             f"and {limited_daily} for limited-service."
    )
    content.extend(_brief_note(
        "Why count the days?",
        f"{daily_comparison} Use your own transactions per day open for staffing.",
    ))
    content.extend(_cash_schedule(results["full_service"].monthly_profile[2]))
    content.extend([
        _paragraph(
            "Provincial nominal sales include price changes and cover four past years. "
            "Use your store's actual receipts and outflow dates for cash planning.",
            size=10, leading=12.5, colour=MUTED,
        ),
        Spacer(1, 6),
        _paragraph(f"Data retrieved {provenance['retrieved_on']} (UTC).", size=9, colour=MUTED),
        Spacer(1, 7),
    ])
    attribution = f'<link href="{TABLE_URL}" color="{BLUE}">{ATTRIBUTION}</link>'
    content.append(_paragraph(attribution, size=9, leading=11, colour=MUTED))
    return content


def _write_summary(results, provenance, destination):
    page = Page(destination, f"{TITLE} - One-page brief")
    page.text("ONE-PAGE BRIEF  /  ONTARIO RESTAURANTS", 47, size=10, bold=True, colour=BLUE)
    page.bar(66)
    top = page.text("Plan for the sales calendar", 83, size=35, leading=40, bold=True)
    top = page.text("A benchmark for independent restaurant operators | 2022-2025",
                    top + 5, size=13, colour=MUTED) + 13
    page.box(MARGIN, top, CONTENT, 61, colour=INK)
    page.text("Use your own sales to start the budget.", top + 11,
              x=MARGIN + 17, width=CONTENT - 34, size=15, bold=True, colour=WHITE)
    page.text("Use the provincial pattern to choose months worth testing against store records.",
              top + 35, x=MARGIN + 17, width=CONTENT - 34, size=11.5, colour=WHITE)

    top += 76
    max_height = FOOTER_TOP - top - 12
    body = KeepInFrame(CONTENT, max_height, _brief_body(results, provenance), mode="shrink")
    _, height = body.wrapOn(page.pdf, CONTENT, max_height)
    body.drawOn(page.pdf, MARGIN, HEIGHT - top - height)
    page.footer(1, 1)
    page.save()


def write_reports(results: Results, provenance: Mapping, pdf_dir: Path, preview_path: Path) -> None:
    """Write two PDFs and the published PNG preview from the analyzed sales."""
    pdf_dir.mkdir(parents=True, exist_ok=True)
    preview_path.parent.mkdir(parents=True, exist_ok=True)
    _profile_image(results, preview_path)
    report = Page(pdf_dir / "ontario-restaurant-seasonality.pdf", TITLE)
    _cover(report, results)
    _sales_page(report, results)
    _season_page(report, results, preview_path)
    _day_page(report, results)
    _playbook(report, results)
    _methods(report, provenance)
    _limitations(report, results, provenance)
    report.save()
    _write_summary(results, provenance, pdf_dir / "summary.pdf")
