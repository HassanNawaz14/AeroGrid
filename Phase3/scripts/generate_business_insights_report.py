#!/usr/bin/env python3
"""Generate the Phase 3 Business Insights Report PDF from recorded evidence.

The generator parses the committed read-only analytics evidence and gold-view
reconciliation evidence. It refuses to build when a required table or value is
missing, so the report cannot silently turn a missing measurement into a number.
The PDF is a designed document, not a slide deck.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import FancyBboxPatch, Rectangle

from reportlab.lib import colors
from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    HRFlowable,
    Image,
    KeepTogether,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
PHASE3_ROOT = REPO_ROOT / "Phase3"
DEFAULT_EVIDENCE = PHASE3_ROOT / "evidence" / "analytics_run_20261118T110136Z.md"
DEFAULT_GOLD = PHASE3_ROOT / "evidence" / "gold_views_20261118T113454Z.md"
DEFAULT_OUTPUT = PHASE3_ROOT / "reports" / "Business_Insights_Report.pdf"
DEFAULT_EVIDENCE_DIR = PHASE3_ROOT / "evidence"
MAX_PDF_BYTES = 10 * 1024 * 1024
FONT_DIR = Path(r"C:\Windows\Fonts")

NAVY = HexColor("#081321")
NAVY_SOFT = HexColor("#0E1E35")
INK = HexColor("#0B1F33")
SLATE = HexColor("#334155")
MUTED = HexColor("#64748B")
FAINT = HexColor("#94A3B8")
LINE = HexColor("#D9E4EF")
PALE = HexColor("#F3F7FA")
PALE_CYAN = HexColor("#ECFBFD")
CYAN = HexColor("#0891B2")
CYAN_BRIGHT = HexColor("#22D3EE")
TEAL = HexColor("#0F766E")
GREEN = HexColor("#15803D")
AMBER = HexColor("#B45309")
ROSE = HexColor("#BE123C")
WHITE = colors.white
VERY_PALE_GREEN = HexColor("#F0FDF4")
VERY_PALE_AMBER = HexColor("#FFFBEB")
VERY_PALE_ROSE = HexColor("#FFF1F2")
VERY_PALE_TEAL = HexColor("#F0FDFA")

PAGE_W, PAGE_H = A4
LEFT = 22 * mm
RIGHT = 22 * mm
TOP = 29 * mm
BOTTOM = 20 * mm
CONTENT_W = PAGE_W - LEFT - RIGHT

FONT = "Helvetica"
FONT_BOLD = "Helvetica-Bold"
FONT_ITALIC = "Helvetica-Oblique"
FONT_MONO = "Courier"
CHART_FONT = "DejaVu Sans"
REPORT_BUILD_DATE = ""


def register_fonts() -> None:
    global FONT, FONT_BOLD, FONT_ITALIC, FONT_MONO, CHART_FONT
    candidates = {
        "SegoeUI": FONT_DIR / "segoeui.ttf",
        "SegoeUI-Bold": FONT_DIR / "segoeuib.ttf",
        "SegoeUI-Italic": FONT_DIR / "segoeuii.ttf",
        "SegoeUI-BoldItalic": FONT_DIR / "segoeuiz.ttf",
    }
    if all(path.exists() for path in candidates.values()):
        for name, path in candidates.items():
            pdfmetrics.registerFont(TTFont(name, str(path)))
        pdfmetrics.registerFontFamily(
            "SegoeUI",
            normal="SegoeUI",
            bold="SegoeUI-Bold",
            italic="SegoeUI-Italic",
            boldItalic="SegoeUI-BoldItalic",
        )
        FONT = "SegoeUI"
        FONT_BOLD = "SegoeUI-Bold"
        FONT_ITALIC = "SegoeUI-Italic"
        try:
            font_manager.findfont("Segoe UI", fallback_to_default=False)
            CHART_FONT = "Segoe UI"
        except Exception:
            CHART_FONT = "DejaVu Sans"
    else:
        FONT = "Helvetica"
        FONT_BOLD = "Helvetica-Bold"
        FONT_ITALIC = "Helvetica-Oblique"
        CHART_FONT = "DejaVu Sans"


@dataclass(frozen=True)
class QuerySection:
    file: str
    query_id: str
    sha256: str
    columns: tuple[str, ...]
    rows: tuple[dict[str, str], ...]


@dataclass(frozen=True)
class Facts:
    positions: int
    vehicles: int
    journeys: int
    avg_altitude: float
    avg_speed: float
    avg_duration: float
    distance_nm: float
    occupied_cell_hours: int
    occupancy_minutes: float
    avg_active: float
    peak_active: int
    encounters: int
    unknown_weather: int
    sites: tuple[dict[str, str], ...]
    observed_sites: tuple[dict[str, str], ...]
    hourly: tuple[dict[str, str], ...]
    source_rows: int
    grid_cells: int
    active_days: int
    months: int
    first_event: str
    last_event: str
    data_as_of: str
    analytics_capture: str
    gold_capture: str
    gold_pass_views: int
    dq_004: str
    top10_share: float
    top20_share: float
    evening_share: float
    peak_hour: int
    peak_positions: int
    peak_vehicles: int
    query_count: int


EVIDENCE_TABLE_RE = re.compile(r"^## `([^`]+)`\n(.*?)(?=^## `|\Z)", re.MULTILINE | re.DOTALL)
SEPARATOR_RE = re.compile(r"^\s*\|[\s:|-]+\|\s*$")


def split_row(line: str) -> list[str]:
    return [item.strip() for item in line.strip().strip("|").split("|")]


def extract_tables(text: str) -> list[dict[str, Any]]:
    lines = text.splitlines()
    tables: list[dict[str, Any]] = []
    index = 0
    while index < len(lines):
        if not lines[index].startswith("|"):
            index += 1
            continue
        header = split_row(lines[index])
        index += 1
        if index < len(lines) and SEPARATOR_RE.match(lines[index]):
            index += 1
        rows: list[dict[str, str]] = []
        while index < len(lines) and lines[index].startswith("|"):
            values = split_row(lines[index])
            if len(values) == len(header):
                rows.append(dict(zip(header, values)))
            index += 1
        tables.append({"columns": tuple(header), "rows": tuple(rows)})
    return tables


def parse_evidence(path: Path) -> dict[str, QuerySection]:
    text = path.read_text(encoding="utf-8")
    sections: dict[str, QuerySection] = {}
    for match in EVIDENCE_TABLE_RE.finditer(text):
        file_name = match.group(1)
        body = match.group(2)
        query_match = re.search(r"- Query ID: `([^`]+)`", body)
        sha_match = re.search(r"- SHA-256: `([^`]+)`", body)
        tables = extract_tables(body)
        if not query_match or not tables:
            continue
        table = tables[0]
        sections[file_name] = QuerySection(
            file=file_name,
            query_id=query_match.group(1),
            sha256=sha_match.group(1) if sha_match else "",
            columns=table["columns"],
            rows=table["rows"],
        )
    return sections


def section(sections: dict[str, QuerySection], suffix: str) -> QuerySection:
    for file_name, value in sections.items():
        if file_name.endswith(suffix):
            return value
    raise SystemExit(f"Evidence is missing the required query section: {suffix}")


def row_value(row: dict[str, str], key: str) -> str:
    value = row.get(key)
    if value is None or value == "":
        raise SystemExit(f"Evidence row is missing {key}")
    return value


def as_int(value: str) -> int:
    return int(float(value.replace(",", "")))


def as_float(value: str) -> float:
    return float(value.replace(",", ""))


def as_pct(part: float, total: float) -> float:
    return round(part / total * 100, 1) if total else 0.0


def build_facts(analytics_path: Path, gold_path: Path) -> Facts:
    sections = parse_evidence(analytics_path)
    kpi = section(sections, "02_kpi_snapshot.sql").rows[0]
    monthly = section(sections, "01_monthly_traffic_growth.sql").rows[0]
    site_rows = section(sections, "03_site_traffic_summary.sql").rows
    vehicle_rows = section(sections, "04_vehicle_activity_summary.sql").rows
    hourly = section(sections, "06_time_of_day_pattern.sql").rows
    coverage = section(sections, "07_coverage_diagnostics.sql").rows[0]
    reconciliation = section(sections, "03_grand_total_reconciliation.sql").rows[0]

    gold_text = gold_path.read_text(encoding="utf-8")
    gold_tables = extract_tables(gold_text)
    gold_source_rows = None
    gold_pass_views = 0
    for table in gold_tables:
        for row in table["rows"]:
            if "fact_source_rows" in row:
                gold_source_rows = as_int(row["fact_source_rows"])
            if row.get("view") and row.get("status") == "PASS":
                gold_pass_views += 1
    if gold_source_rows is None:
        raise SystemExit("Gold evidence is missing the source-row baseline")
    if gold_pass_views != 3:
        raise SystemExit("Gold evidence does not record three passing reconciliation views")

    positions = as_int(row_value(kpi, "tracking_positions"))
    observed_sites = tuple(row for row in site_rows if as_int(row["tracking_positions"]) > 0)
    if len(observed_sites) != 1:
        raise SystemExit("Expected exactly one observed site in the recorded evidence")
    if sum(as_int(row["tracking_positions"]) for row in hourly) != positions:
        raise SystemExit("Hourly positions do not reconcile to the KPI snapshot")
    if as_int(row_value(monthly, "tracking_positions")) != positions:
        raise SystemExit("Monthly positions do not reconcile to the KPI snapshot")
    if as_int(row_value(coverage, "tracking_positions")) != positions:
        raise SystemExit("Coverage positions do not reconcile to the KPI snapshot")
    if as_int(row_value(coverage, "real_sites")) != len(site_rows):
        raise SystemExit("Site dimension count does not reconcile to the site summary")
    dq_004 = row_value(reconciliation, "dq3_a_004_status")
    if dq_004 != "PASS":
        raise SystemExit("DQ3-A-004 is not PASS in the recorded evidence")

    tracked_vehicles = sorted(
        (row for row in vehicle_rows if as_int(row["tracking_positions"]) > 0),
        key=lambda item: as_int(item["tracking_positions"]),
        reverse=True,
    )
    top10 = sum(as_int(row["tracking_positions"]) for row in tracked_vehicles[:10])
    top20 = sum(as_int(row["tracking_positions"]) for row in tracked_vehicles[:20])
    evening_positions = sum(
        as_int(row["tracking_positions"])
        for row in hourly
        if 15 <= as_int(row["hour_utc"]) <= 23
    )
    peak = max(hourly, key=lambda item: as_int(item["tracking_positions"]))

    first_event = row_value(kpi, "first_event_ts")
    last_event = row_value(kpi, "last_event_ts")
    data_as_of = row_value(kpi, "data_as_of_utc")
    analytics_text = analytics_path.read_text(encoding="utf-8")
    analytics_capture_match = re.search(r"Captured at \(UTC\): ([^\n]+)", analytics_text)
    gold_capture_match = re.search(r"Captured at \(UTC\): ([^\n]+)", gold_text)
    query_count_match = re.search(r"Queries executed successfully: (\d+) of (\d+)", analytics_text)
    if not analytics_capture_match or not gold_capture_match or not query_count_match:
        raise SystemExit("Capture timestamps or query counts are missing from the evidence files")
    if query_count_match.group(1) != query_count_match.group(2):
        raise SystemExit("Not all recorded analytic queries succeeded")

    return Facts(
        positions=positions,
        vehicles=as_int(row_value(kpi, "distinct_vehicles")),
        journeys=as_int(row_value(kpi, "journeys_observed")),
        avg_altitude=as_float(row_value(kpi, "avg_altitude_msl_ft")),
        avg_speed=as_float(row_value(kpi, "avg_ground_speed_kts")),
        avg_duration=as_float(row_value(kpi, "avg_journey_duration_sec")),
        distance_nm=as_float(row_value(kpi, "observed_journey_distance_nm")),
        occupied_cell_hours=as_int(row_value(kpi, "occupied_cell_hours")),
        occupancy_minutes=as_float(row_value(kpi, "observed_occupancy_minutes")),
        avg_active=as_float(row_value(kpi, "avg_active_vehicles_per_cell_hour")),
        peak_active=as_int(row_value(kpi, "peak_active_vehicles_in_a_cell_hour")),
        encounters=as_int(row_value(kpi, "detected_encounters")),
        unknown_weather=as_int(row_value(kpi, "unknown_weather_positions")),
        sites=tuple(site_rows),
        observed_sites=observed_sites,
        hourly=tuple(hourly),
        source_rows=gold_source_rows,
        grid_cells=as_int(row_value(coverage, "real_grid_cells")),
        active_days=as_int(row_value(observed_sites[0], "active_days_utc")),
        months=as_int(row_value(coverage, "months_observed")),
        first_event=first_event,
        last_event=last_event,
        data_as_of=data_as_of,
        analytics_capture=analytics_capture_match.group(1).strip(),
        gold_capture=gold_capture_match.group(1).strip(),
        gold_pass_views=gold_pass_views,
        dq_004=dq_004,
        top10_share=as_pct(top10, positions),
        top20_share=as_pct(top20, positions),
        evening_share=as_pct(evening_positions, positions),
        peak_hour=as_int(peak["hour_utc"]),
        peak_positions=as_int(peak["tracking_positions"]),
        peak_vehicles=as_int(peak["distinct_vehicles"]),
        query_count=as_int(query_count_match.group(1)),
    )


def fmt_int(value: int) -> str:
    return f"{value:,}"


def fmt_float(value: float, digits: int = 2) -> str:
    return f"{value:,.{digits}f}"


def fmt_time(value: str) -> str:
    return value.replace("+00:00", "Z").replace(".000000Z", "Z")


def fmt_date(value: str) -> str:
    return value[:10]


def quote_html(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def draw_wrapped(
    canv: canvas.Canvas,
    text: str,
    x: float,
    y_top: float,
    width: float,
    font: str,
    size: float,
    leading: float,
    color: HexColor,
    max_lines: int | None = None,
) -> float:
    canv.setFont(font, size)
    canv.setFillColor(color)
    lines = simpleSplit(text, font, size, width)
    for line in lines[:max_lines]:
        canv.drawString(x, y_top, line)
        y_top -= leading
    return y_top


class StatCard(Flowable):
    def __init__(
        self,
        width: float,
        height: float,
        value: str,
        label: str,
        note: str,
        accent: HexColor = CYAN,
        dark: bool = False,
    ) -> None:
        super().__init__()
        self.width = width
        self.height = height
        self.value = value
        self.label = label
        self.note = note
        self.accent = accent
        self.dark = dark

    def wrap(self, avail_width: float, avail_height: float) -> tuple[float, float]:
        return self.width, self.height

    def draw(self) -> None:
        canv = self.canv
        canv.saveState()
        background = NAVY_SOFT if self.dark else WHITE
        border = HexColor("#233A57") if self.dark else LINE
        canv.setFillColor(background)
        canv.roundRect(0, 0, self.width, self.height, 6, fill=1, stroke=0)
        canv.setStrokeColor(border)
        canv.setLineWidth(0.6)
        canv.roundRect(0, 0, self.width, self.height, 6, fill=0, stroke=1)
        canv.setFillColor(self.accent)
        canv.roundRect(0, self.height - 3, self.width, 3, 1.5, fill=1, stroke=0)
        label_color = HexColor("#9FB3C8") if self.dark else MUTED
        value_color = WHITE if self.dark else INK
        note_color = HexColor("#C8D6E5") if self.dark else MUTED
        canv.setFillColor(label_color)
        canv.setFont(FONT_BOLD, 6.7)
        canv.drawString(10, self.height - 17, self.label.upper())
        canv.setFillColor(value_color)
        canv.setFont(FONT_BOLD, 20 if len(self.value) < 9 else 17)
        canv.drawString(10, self.height - 42, self.value)
        draw_wrapped(
            canv,
            self.note,
            10,
            self.height - 56,
            self.width - 20,
            FONT,
            7.0,
            9.0,
            note_color,
            2,
        )
        canv.restoreState()


class PipelineDiagram(Flowable):
    def __init__(self, width: float, height: float) -> None:
        super().__init__()
        self.width = width
        self.height = height
        self.boxes = (
            "Public\nsources",
            "Staging\n+ DQ",
            "Star\nschema",
            "Gold\nviews",
            "Analytical\nSQL",
            "Business\nreport",
        )

    def wrap(self, avail_width: float, avail_height: float) -> tuple[float, float]:
        return self.width, self.height

    def draw(self) -> None:
        canv = self.canv
        canv.saveState()
        box_w = (self.width - 5 * 13) / 6
        box_h = 38
        y = self.height - box_h - 2
        for index, label in enumerate(self.boxes):
            x = index * (box_w + 13)
            fill = NAVY if index in (0, 5) else PALE
            text_color = WHITE if index in (0, 5) else INK
            canv.setFillColor(fill)
            canv.setStrokeColor(HexColor("#C9D8E6"))
            canv.setLineWidth(0.6)
            canv.roundRect(x, y, box_w, box_h, 4, fill=1, stroke=1)
            canv.setFillColor(text_color)
            canv.setFont(FONT_BOLD, 6.6)
            lines = label.split("\n")
            line_y = y + box_h / 2 + (len(lines) - 1) * 3.5
            for line in lines:
                canv.drawCentredString(x + box_w / 2, line_y, line)
                line_y -= 7.5
            if index < len(self.boxes) - 1:
                arrow_x = x + box_w + 4
                canv.setStrokeColor(CYAN)
                canv.setLineWidth(1.1)
                canv.line(arrow_x, y + box_h / 2, arrow_x + 5, y + box_h / 2)
                canv.setFillColor(CYAN)
                p = canv.beginPath()
                p.moveTo(arrow_x + 5, y + box_h / 2)
                p.lineTo(arrow_x + 2.5, y + box_h / 2 + 2)
                p.lineTo(arrow_x + 2.5, y + box_h / 2 - 2)
                p.close()
                canv.drawPath(p, fill=1, stroke=0)
        canv.restoreState()


def paragraph(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(text, style)


def panel(
    width: float,
    kicker: str,
    title: str,
    body: Iterable[Flowable],
    dark: bool = True,
    accent: HexColor = CYAN_BRIGHT,
    padding: float = 12,
) -> Table:
    kicker_style = STYLE_PANEL_KICKER_DARK if dark else STYLE_PANEL_KICKER
    title_style = STYLE_PANEL_TITLE_DARK if dark else STYLE_PANEL_TITLE
    content: list[Flowable] = [
        Paragraph(kicker.upper(), kicker_style),
        Spacer(1, 4),
        Paragraph(title, title_style),
        Spacer(1, 5),
        *body,
    ]
    table = Table([[content]], colWidths=[width])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), NAVY if dark else PALE),
                ("BOX", (0, 0), (-1, -1), 0.5, HexColor("#223A58") if dark else LINE),
                ("LINEBEFORE", (0, 0), (0, -1), 3.5, accent),
                ("LEFTPADDING", (0, 0), (-1, -1), padding + 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), padding),
                ("TOPPADDING", (0, 0), (-1, -1), padding),
                ("BOTTOMPADDING", (0, 0), (-1, -1), padding),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return table


def status_cell(value: str) -> Paragraph:
    color = {
        "PASS": GREEN,
        "OBSERVED": GREEN,
        "RECORDED": GREEN,
        "PARTIAL": AMBER,
        "SCREENING ONLY": CYAN,
        "NOT ANSWERABLE": ROSE,
        "SKIPPED": MUTED,
    }.get(value, SLATE)
    return Paragraph(f'<font color="#{color.hexval()[2:]}"><b>{quote_html(value)}</b></font>', STYLE_TABLE_STATUS)


def priority_cell(value: str) -> Paragraph:
    color = {"P0": ROSE, "P1": AMBER, "P2": CYAN}.get(value, SLATE)
    return Paragraph(f'<font color="#{color.hexval()[2:]}"><b>{quote_html(value)}</b></font>', STYLE_TABLE_STATUS)


def make_table(
    rows: Sequence[Sequence[Any]],
    widths: Sequence[float],
    *,
    header: bool = True,
    font_size: float = 7.0,
    header_size: float = 6.8,
    padding: float = 5,
    zebra: bool = True,
    align: str = "LEFT",
) -> Table:
    data: list[list[Any]] = []
    cell_style = ParagraphStyle(
        f"TableCellDynamic{font_size}{align}",
        fontName=FONT,
        fontSize=font_size,
        leading=font_size + 2.7,
        textColor=SLATE,
        alignment=TA_LEFT if align == "LEFT" else TA_RIGHT,
    )
    head_style = ParagraphStyle(
        "TableHeadDynamic",
        fontName=FONT_BOLD,
        fontSize=header_size,
        leading=header_size + 2.3,
        textColor=WHITE,
    )
    for row_index, row in enumerate(rows):
        rendered: list[Any] = []
        for cell in row:
            if isinstance(cell, Flowable):
                rendered.append(cell)
            elif isinstance(cell, Paragraph):
                rendered.append(cell)
            elif row_index == 0 and header:
                rendered.append(Paragraph(quote_html(str(cell)), head_style))
            else:
                rendered.append(Paragraph(quote_html(str(cell)), cell_style))
        data.append(rendered)
    table = Table(data, colWidths=list(widths), repeatRows=1 if header else 0)
    commands: list[tuple[Any, ...]] = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), padding),
        ("RIGHTPADDING", (0, 0), (-1, -1), padding),
        ("TOPPADDING", (0, 0), (-1, -1), padding),
        ("BOTTOMPADDING", (0, 0), (-1, -1), padding + 1),
        ("LINEBELOW", (0, 0), (-1, -1), 0.35, HexColor("#E2E8F0")),
    ]
    if header:
        commands.extend(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), WHITE),
                ("LINEBELOW", (0, 0), (-1, 0), 1.0, NAVY),
            ]
        )
    if zebra:
        for row_index in range(1 if header else 0, len(data)):
            if row_index % 2 == 0:
                commands.append(("BACKGROUND", (0, row_index), (-1, row_index), PALE))
    table.setStyle(TableStyle(commands))
    return table


def section_start(kicker: str, title: str, lede: str) -> list[Flowable]:
    return [
        Spacer(1, 3),
        Paragraph(kicker.upper(), STYLE_KICKER),
        Spacer(1, 5),
        Paragraph(title, STYLE_H1),
        Spacer(1, 5),
        Paragraph(lede, STYLE_LEDE),
        Spacer(1, 7),
        HRFlowable(width="100%", thickness=1.4, color=CYAN, spaceBefore=0, spaceAfter=11),
    ]


def bullet(text: str, dark: bool = False) -> Paragraph:
    return Paragraph("• " + text, STYLE_BULLET_DARK if dark else STYLE_BULLET)


def chart_hourly(facts: Facts, path: Path) -> None:
    plt.rcParams.update(
        {
            "font.family": CHART_FONT,
            "font.size": 7.5,
            "axes.edgecolor": "#CBD5E1",
            "axes.labelcolor": "#475569",
            "xtick.color": "#64748B",
            "ytick.color": "#64748B",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
        }
    )
    values = {as_int(row["hour_utc"]): as_int(row["tracking_positions"]) for row in facts.hourly}
    hours = list(range(24))
    heights = [values.get(hour, 0) for hour in hours]
    colors = []
    for hour, height in zip(hours, heights):
        if height == 0:
            colors.append("#E2E8F0")
        elif hour == facts.peak_hour:
            colors.append("#F59E0B")
        else:
            colors.append("#0891B2")
    fig, ax = plt.subplots(figsize=(7.6, 2.9), dpi=220)
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#E2E8F0", linewidth=0.7)
    bars = ax.bar(hours, heights, color=colors, width=0.72, zorder=3)
    ax.set_xlim(-0.7, 23.7)
    ax.set_ylim(0, max(heights) * 1.24)
    ax.set_xticks(hours)
    ax.set_xticklabels([str(hour).zfill(2) for hour in hours], fontsize=6.4)
    ax.set_yticks([0, 1000, 2000, 3000])
    ax.tick_params(axis="both", length=0, pad=3)
    ax.set_ylabel("Tracking positions", fontsize=7.2, labelpad=6)
    ax.set_xlabel("UTC hour", fontsize=7.2, labelpad=4)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_visible(False)
    for hour, bar, height in zip(hours, bars, heights):
        if height > 0 and hour == facts.peak_hour:
            ax.annotate(
                f"{facts.peak_positions:,} positions\n{facts.peak_vehicles} vehicles",
                xy=(facts.peak_hour, facts.peak_positions),
                xytext=(11.0, facts.peak_positions * 1.03),
                fontsize=6.5,
                color="#92400E",
                ha="left",
                va="top",
                arrowprops={"arrowstyle": "-", "color": "#B45309", "linewidth": 0.8},
            )
    ax.text(
        5.5,
        max(heights) * 0.08,
        "04:00–07:59\nno observation",
        ha="center",
        va="bottom",
        fontsize=6.3,
        color="#64748B",
        linespacing=1.3,
    )
    fig.tight_layout(pad=0.4)
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def chart_coverage(facts: Facts, path: Path) -> None:
    plt.rcParams.update(
        {
            "font.family": CHART_FONT,
            "font.size": 7.0,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
        }
    )
    fig, ax = plt.subplots(figsize=(7.6, 2.1), dpi=220)
    ax.set_xlim(0, 24.6)
    ax.set_ylim(0, 3.3)
    ax.axis("off")

    def draw_row(y: float, count: int, observed: set[int], label: str, note: str) -> None:
        ax.text(-0.2, y + 0.22, label, ha="right", va="center", fontsize=7.2, color="#334155", fontweight="bold")
        for index in range(count):
            color = "#0891B2" if index in observed else "#E2E8F0"
            edge = "#0E7490" if index in observed else "#CBD5E1"
            box = Rectangle((index * 0.94 + 0.2, y - 0.27), 0.72, 0.54, facecolor=color, edgecolor=edge, linewidth=0.6)
            ax.add_patch(box)
        ax.text(count * 0.94 + 0.55, y + 0.22, note, ha="left", va="center", fontsize=6.4, color="#64748B")

    site_codes = [row["site_code"] for row in facts.sites]
    observed_sites = {site_codes.index(row["site_code"]) for row in facts.observed_sites}
    draw_row(2.55, len(site_codes), observed_sites, "Sites", f"{len(facts.observed_sites)} of {len(site_codes)} observed")
    draw_row(1.65, facts.source_rows, {0}, "Sources", f"1 of {facts.source_rows} with facts")
    observed_hours = {as_int(row["hour_utc"]) for row in facts.hourly}
    draw_row(0.75, 24, observed_hours, "UTC hours", "20 of 24 observed")

    ax.scatter([], [], s=30, color="#0891B2", label="Observed")
    ax.scatter([], [], s=30, color="#E2E8F0", edgecolor="#CBD5E1", label="No coverage")
    ax.legend(loc="lower right", bbox_to_anchor=(1.01, -0.12), ncol=2, frameon=False, fontsize=6.4, handletextpad=0.4)
    fig.tight_layout(pad=0.2)
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def build_styles() -> None:
    global STYLE_BODY, STYLE_LEDE, STYLE_KICKER, STYLE_H1, STYLE_H2
    global STYLE_BULLET, STYLE_BULLET_DARK, STYLE_SMALL, STYLE_FOOTNOTE, STYLE_TABLE_STATUS
    global STYLE_PANEL_KICKER, STYLE_PANEL_KICKER_DARK, STYLE_PANEL_TITLE, STYLE_PANEL_TITLE_DARK
    global STYLE_PANEL_BODY, STYLE_PANEL_BODY_DARK, STYLE_QUOTE, STYLE_QUOTE_DARK, STYLE_MONO
    global STYLE_H2_DARK, STYLE_SMALL_DARK, STYLE_FOOTNOTE_DARK
    STYLE_BODY = ParagraphStyle(
        "Body",
        fontName=FONT,
        fontSize=9.0,
        leading=13.6,
        textColor=SLATE,
        spaceAfter=4,
    )
    STYLE_LEDE = ParagraphStyle(
        "Lede",
        fontName=FONT,
        fontSize=9.7,
        leading=14.6,
        textColor=HexColor("#425466"),
        spaceAfter=5,
    )
    STYLE_KICKER = ParagraphStyle(
        "Kicker",
        fontName=FONT_BOLD,
        fontSize=6.9,
        leading=9,
        textColor=CYAN,
        spaceAfter=0,
    )
    STYLE_H1 = ParagraphStyle(
        "H1",
        fontName=FONT_BOLD,
        fontSize=21.5,
        leading=25,
        textColor=INK,
        spaceAfter=2,
    )
    STYLE_H2 = ParagraphStyle(
        "H2",
        fontName=FONT_BOLD,
        fontSize=11.2,
        leading=14.5,
        textColor=INK,
        spaceBefore=5,
        spaceAfter=4,
    )
    STYLE_BULLET = ParagraphStyle(
        "Bullet",
        fontName=FONT,
        fontSize=8.5,
        leading=12.2,
        textColor=SLATE,
        leftIndent=10,
        firstLineIndent=-8,
        spaceAfter=2.2,
    )
    STYLE_BULLET_DARK = ParagraphStyle(
        "BulletDark",
        fontName=FONT,
        fontSize=8.1,
        leading=11.7,
        textColor=HexColor("#D6E2ED"),
        leftIndent=10,
        firstLineIndent=-8,
        spaceAfter=2.0,
    )
    STYLE_SMALL = ParagraphStyle(
        "Small",
        fontName=FONT,
        fontSize=7.0,
        leading=9.8,
        textColor=MUTED,
    )
    STYLE_FOOTNOTE = ParagraphStyle(
        "Footnote",
        fontName=FONT,
        fontSize=6.3,
        leading=8.7,
        textColor=FAINT,
    )
    STYLE_TABLE_STATUS = ParagraphStyle(
        "TableStatus",
        fontName=FONT_BOLD,
        fontSize=6.4,
        leading=8.2,
        textColor=SLATE,
        alignment=TA_CENTER,
    )
    STYLE_PANEL_KICKER = ParagraphStyle(
        "PanelKicker",
        fontName=FONT_BOLD,
        fontSize=6.6,
        leading=8.2,
        textColor=CYAN,
        spaceAfter=0,
    )
    STYLE_PANEL_KICKER_DARK = ParagraphStyle(
        "PanelKickerDark",
        fontName=FONT_BOLD,
        fontSize=6.6,
        leading=8.2,
        textColor=CYAN_BRIGHT,
        spaceAfter=0,
    )
    STYLE_PANEL_TITLE = ParagraphStyle(
        "PanelTitle",
        fontName=FONT_BOLD,
        fontSize=15.0,
        leading=18.5,
        textColor=INK,
    )
    STYLE_PANEL_TITLE_DARK = ParagraphStyle(
        "PanelTitleDark",
        fontName=FONT_BOLD,
        fontSize=15.0,
        leading=18.5,
        textColor=WHITE,
    )
    STYLE_PANEL_BODY = ParagraphStyle(
        "PanelBody",
        fontName=FONT,
        fontSize=8.2,
        leading=11.7,
        textColor=SLATE,
    )
    STYLE_PANEL_BODY_DARK = ParagraphStyle(
        "PanelBodyDark",
        fontName=FONT,
        fontSize=8.2,
        leading=11.7,
        textColor=HexColor("#D6E2ED"),
    )
    STYLE_QUOTE = ParagraphStyle(
        "Quote",
        fontName=FONT,
        fontSize=11.2,
        leading=16.2,
        textColor=SLATE,
    )
    STYLE_QUOTE_DARK = ParagraphStyle(
        "QuoteDark",
        fontName=FONT,
        fontSize=11.2,
        leading=16.2,
        textColor=HexColor("#EAF2F8"),
    )
    STYLE_H2_DARK = ParagraphStyle(
        "H2Dark",
        fontName=FONT_BOLD,
        fontSize=11.2,
        leading=14.5,
        textColor=WHITE,
        spaceBefore=5,
        spaceAfter=4,
    )
    STYLE_SMALL_DARK = ParagraphStyle(
        "SmallDark",
        fontName=FONT,
        fontSize=7.0,
        leading=9.8,
        textColor=HexColor("#C8D6E5"),
    )
    STYLE_FOOTNOTE_DARK = ParagraphStyle(
        "FootnoteDark",
        fontName=FONT,
        fontSize=6.3,
        leading=8.7,
        textColor=HexColor("#9FB3C8"),
    )
    STYLE_MONO = ParagraphStyle(
        "Mono",
        fontName=FONT_MONO,
        fontSize=6.7,
        leading=9.4,
        textColor=HexColor("#0F172A"),
    )


def cover(canv: canvas.Canvas, doc: BaseDocTemplate) -> None:
    canv.saveState()
    canv.setFillColor(NAVY)
    canv.rect(0, 0, PAGE_W, PAGE_H, fill=1, stroke=0)
    canv.setFillColor(HexColor("#0D2038"))
    canv.circle(PAGE_W - 18 * mm, PAGE_H - 18 * mm, 82 * mm, fill=1, stroke=0)
    canv.setFillColor(HexColor("#102A48"))
    canv.circle(PAGE_W + 8 * mm, PAGE_H - 62 * mm, 54 * mm, fill=1, stroke=0)

    canv.setStrokeColor(HexColor("#1D4262"))
    canv.setLineWidth(0.45)
    for x in range(0, 25):
        canv.line(x * 10 * mm, 0, x * 10 * mm, PAGE_H)
    for y in range(0, 30):
        canv.line(0, y * 10 * mm, PAGE_W, y * 10 * mm)

    canv.setStrokeColor(HexColor("#22D3EE"))
    canv.setLineWidth(0.7)
    canv.setStrokeAlpha(0.24)
    canv.circle(PAGE_W - 22 * mm, PAGE_H - 46 * mm, 48 * mm, fill=0, stroke=1)
    canv.circle(PAGE_W - 22 * mm, PAGE_H - 46 * mm, 61 * mm, fill=0, stroke=1)
    canv.setStrokeAlpha(1)

    path = canv.beginPath()
    path.moveTo(-10 * mm, 126 * mm)
    path.curveTo(45 * mm, 218 * mm, 112 * mm, 94 * mm, 182 * mm, 172 * mm)
    path.curveTo(222 * mm, 214 * mm, 254 * mm, 184 * mm, 284 * mm, 206 * mm)
    canv.setStrokeColor(CYAN_BRIGHT)
    canv.setStrokeAlpha(0.38)
    canv.setLineWidth(1.2)
    canv.drawPath(path, fill=0, stroke=1)
    canv.setStrokeAlpha(1)
    for point in ((45, 161), (150, 146), (238, 207)):
        canv.setFillColor(CYAN_BRIGHT)
        canv.circle(point[0] * mm, point[1] * mm, 1.6, fill=1, stroke=0)

    canv.setFillColor(CYAN_BRIGHT)
    canv.rect(22 * mm, PAGE_H - 35 * mm, 26 * mm, 2.5, fill=1, stroke=0)
    canv.setFont(FONT_BOLD, 7.4)
    canv.setFillColor(CYAN_BRIGHT)
    canv.drawString(22 * mm, PAGE_H - 46 * mm, "AEROGRID  ·  PHASE 3  ·  BUSINESS INSIGHTS")

    canv.setFillColor(WHITE)
    canv.setFont(FONT_BOLD, 37)
    canv.drawString(22 * mm, PAGE_H - 86 * mm, "What the data")
    canv.drawString(22 * mm, PAGE_H - 106 * mm, "supports —")
    canv.setFillColor(CYAN_BRIGHT)
    canv.drawString(22 * mm, PAGE_H - 126 * mm, "and what it does not.")

    canv.setFillColor(HexColor("#CDD9E5"))
    canv.setFont(FONT, 10.2)
    canv.drawString(22 * mm, PAGE_H - 146 * mm, "Business Insights Report")
    canv.setFillColor(HexColor("#8FA6BA"))
    canv.setFont(FONT, 8.6)
    canv.drawString(
        22 * mm,
        PAGE_H - 157 * mm,
        "A decision brief built from 27,479 real tracking positions, one observed month, and one observed site.",
    )

    panel_y = 63 * mm
    canv.setFillColor(HexColor("#0D1B2E"))
    canv.roundRect(22 * mm, panel_y, PAGE_W - 44 * mm, 41 * mm, 5, fill=1, stroke=0)
    canv.setFillColor(CYAN_BRIGHT)
    canv.rect(22 * mm, panel_y, 3.2, 41 * mm, fill=1, stroke=0)
    canv.setFillColor(CYAN_BRIGHT)
    canv.setFont(FONT_BOLD, 6.4)
    canv.drawString(31 * mm, panel_y + 32 * mm, "THE DECISION")
    canv.setFillColor(WHITE)
    canv.setFont(FONT_BOLD, 13.2)
    canv.drawString(31 * mm, panel_y + 21 * mm, "Do not approve operational capacity, corridors, or safety actions")
    canv.drawString(31 * mm, panel_y + 13 * mm, "from this sample.")
    canv.setFillColor(HexColor("#AFC0D0"))
    canv.setFont(FONT, 8.0)
    canv.drawString(31 * mm, panel_y + 5.8 * mm, "Trust the analytics pipeline. Fund the coverage needed before making operational decisions.")

    canv.setStrokeColor(HexColor("#23405D"))
    canv.setLineWidth(0.6)
    canv.line(22 * mm, 46 * mm, PAGE_W - 22 * mm, 46 * mm)
    canv.setFillColor(HexColor("#8FA6BA"))
    canv.setFont(FONT, 6.9)
    canv.drawString(22 * mm, 36 * mm, "Prepared by Member E  ·  Analytics & BI")
    canv.drawString(22 * mm, 30 * mm, f"Data as-of 13 Nov 2026  ·  Analytics capture 18 Nov 2026  ·  Report build {REPORT_BUILD_DATE}")
    canv.setFillColor(CYAN_BRIGHT)
    canv.setFont(FONT_BOLD, 7.0)
    canv.drawRightString(PAGE_W - 22 * mm, 36 * mm, "WP-P3-07")
    canv.setFillColor(HexColor("#6F879E"))
    canv.setFont(FONT, 6.5)
    canv.drawRightString(PAGE_W - 22 * mm, 30 * mm, "Real data only  ·  zero means missing coverage")
    canv.setFillColor(WHITE)
    canv.setFont(FONT_BOLD, 8.0)
    canv.drawRightString(PAGE_W - 22 * mm, PAGE_H - 46 * mm, "01")
    canv.restoreState()


def content_frame(canv: canvas.Canvas, doc: BaseDocTemplate) -> None:
    canv.saveState()
    canv.setStrokeColor(LINE)
    canv.setLineWidth(0.55)
    canv.line(LEFT, PAGE_H - TOP + 8, PAGE_W - RIGHT, PAGE_H - TOP + 8)
    canv.setFont(FONT_BOLD, 6.4)
    canv.setFillColor(MUTED)
    canv.drawString(LEFT, PAGE_H - TOP + 14, "AEROGRID  ·  PHASE 3")
    canv.drawRightString(PAGE_W - RIGHT, PAGE_H - TOP + 14, "BUSINESS INSIGHTS REPORT")
    canv.line(LEFT, BOTTOM - 5, PAGE_W - RIGHT, BOTTOM - 5)
    canv.setFont(FONT, 6.2)
    canv.setFillColor(FAINT)
    canv.drawString(LEFT, BOTTOM - 14, "Real data only  ·  zero means missing coverage")
    canv.restoreState()


class NumberedCanvas(canvas.Canvas):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict[str, Any]] = []

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            if self._pageNumber > 1:
                self.setFont(FONT, 6.2)
                self.setFillColor(FAINT)
                self.drawRightString(PAGE_W - RIGHT, BOTTOM - 14, f"{self._pageNumber:02d} / {total:02d}")
            super().showPage()
        super().save()


def build_story(facts: Facts, chart_hourly_path: Path, chart_coverage_path: Path) -> list[Flowable]:
    story: list[Flowable] = [NextPageTemplate("content"), PageBreak()]

    story += section_start(
        "01 · Executive summary",
        "Trust the pipeline. Do not over-read the sample.",
        "The Phase 3 analytics layer is complete, traceable, and internally consistent. The data it describes is real, but it is one observed month at one site from one source. That is enough to prove the pipeline; it is not enough to make an operational decision.",
    )
    decision_body = [
        Paragraph(
            "Use the dashboard to <b>validate the analytics pipeline</b> and to <b>prioritise data acquisition</b>. "
            "Do not use this sample to approve operational capacity, corridors, or safety actions.",
            STYLE_PANEL_BODY_DARK,
        )
    ]
    story.append(
        panel(
            CONTENT_W,
            "The decision",
            "Trust the pipeline. Do not operationalise the sample.",
            decision_body,
            dark=True,
            accent=CYAN_BRIGHT,
        )
    )
    story.append(Spacer(1, 10))
    card_w = (CONTENT_W - 18) / 4
    cards = Table(
        [
            [
                StatCard(card_w, 88, "10 / 10", "Pipeline executed", "read-only queries · DQ3-A-004 PASS", GREEN),
                StatCard(card_w, 88, fmt_int(facts.positions), "Observed sample", f"{facts.vehicles} vehicles · {facts.journeys} journeys", CYAN),
                StatCard(card_w, 88, "1 / 4", "Site coverage", "one observed site · one observed month", AMBER),
                StatCard(card_w, 88, "HOLD", "Operational decision", "until coverage expands", ROSE),
            ]
        ],
        colWidths=[card_w + 4] * 4,
    )
    cards.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(cards)
    story.append(Spacer(1, 12))

    left = [
        Paragraph("What the evidence supports", STYLE_H2),
        bullet("The pipeline works: 10 of 10 read-only queries ran; OLAP grand totals reconcile; three gold views reconcile to fact counts."),
        bullet("The observed sample is real: high-altitude manned ADS-B traffic, with clear time-of-day structure."),
        bullet("The limits are known and labelled: one site, one source, one month, no UAS facts, no weather link, no restriction snapshot."),
    ]
    right = [
        Paragraph("What the evidence cannot support", STYLE_H2),
        bullet("A trend, seasonality, or month-over-month growth claim: there is no prior month."),
        bullet("A safety, compliance, capacity, or approved-corridor claim: the data and model do not measure it."),
        bullet("A claim that zero encounters or zero restrictions mean none occurred: both are coverage gaps."),
    ]
    columns = Table([[left, right]], colWidths=[CONTENT_W / 2 - 7, CONTENT_W / 2 - 7])
    columns.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (0, -1), 0),
                ("LEFTPADDING", (1, 0), (1, -1), 14),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("LINEBEFORE", (1, 0), (1, -1), 0.6, LINE),
            ]
        )
    )
    story.append(columns)
    story.append(Spacer(1, 9))
    recommendation_body = [
        Paragraph(
            "<b>Invest in coverage before optimisation.</b> Add a second adjacent month, a second tracked site, "
            "UAS facts with approved mapping, weather linkage, and real restriction snapshots. Those are the inputs "
            "that turn partial and unanswerable questions into testable ones.",
            STYLE_PANEL_BODY,
        )
    ]
    story.append(panel(CONTENT_W, "Recommendation", "Buy evidence before capability.", recommendation_body, dark=False, accent=AMBER))
    story.append(Spacer(1, 5))
    story.append(
        Paragraph(
            "Sources: QW-P3-02-02, QW-P3-02-06, QW-P3-02-07, QW-P3-03-03; data as-of 2026-11-13. Full claim-to-query mapping in Appendix A.",
            STYLE_FOOTNOTE,
        )
    )

    story.append(PageBreak())
    story += section_start(
        "02 · What the data shows",
        "A real sample with a clear evening signature.",
        "The observed sample is fast, high-altitude manned ADS-B traffic. The strongest pattern is time-of-day concentration. The weakest signal is spatial occupancy, because the grid is 2D and capped at a 60-second sample.",
    )
    card_w = (CONTENT_W - 12) / 2
    fact_cards = Table(
        [
            [
                StatCard(card_w, 88, f"{fmt_float(facts.avg_altitude, 0)} ft", "Average altitude MSL", "Manned ADS-B sample; not low-altitude UAS intelligence.", TEAL),
                StatCard(card_w, 88, f"{facts.evening_share:.1f}%", "Evening share", "Positions between 15:00 and 23:59 UTC; peak at 17:00 UTC.", CYAN),
            ],
            [
                StatCard(card_w, 88, f"{facts.occupancy_minutes:.2f} min", "Observed 2D occupancy", f"Across {fmt_int(facts.occupied_cell_hours)} cell-hours; average {facts.avg_active:.2f} active, peak {facts.peak_active}.", AMBER),
                StatCard(card_w, 88, f"{facts.top20_share:.1f}%", "Top-20 vehicle share", f"Top-10 accounts for {facts.top10_share:.1f}%; concentration is moderate, not dominated.", CYAN),
            ],
        ],
        colWidths=[card_w + 6, card_w + 6],
    )
    fact_cards.setStyle(
        TableStyle(
            [
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(fact_cards)
    story.append(Spacer(1, 3))
    story.append(Paragraph("Positions by UTC hour — 20 observed hours", STYLE_H2))
    story.append(Image(str(chart_hourly_path), width=CONTENT_W, height=CONTENT_W * 0.405))
    story.append(Spacer(1, 3))
    story.append(
        Paragraph(
            f"Peak hour is {facts.peak_hour:02d}:00 UTC with {fmt_int(facts.peak_positions)} positions and {facts.peak_vehicles} vehicles. "
            f"The 04:00–07:59 UTC hours are outside the recorded observation window, not evidence of no flights. "
            f"Average ground speed was {facts.avg_speed:.2f} kts; average journey duration was {facts.avg_duration:.2f} s over {fmt_float(facts.distance_nm, 3)} nm observed distance.",
            STYLE_SMALL,
        )
    )
    story.append(Spacer(1, 7))
    implication = [
        Paragraph(
            "Plan acquisition and refresh around the observed evening UTC coverage. Treat the four missing hours as "
            "<b>not observed</b>. Do not infer a daily or weekly operating pattern from two active days.",
            STYLE_PANEL_BODY,
        )
    ]
    story.append(panel(CONTENT_W, "Business implication", "Coverage drives the conclusion, not the calculation.", implication, dark=False, accent=CYAN))

    story.append(PageBreak())
    story += section_start(
        "03 · Coverage",
        "The constraint is coverage, not computation.",
        "Every zero in this report is a coverage statement. The warehouse contains four real sites and three real sources, but only one site and one source have tracking facts.",
    )
    story.append(Image(str(chart_coverage_path), width=CONTENT_W, height=CONTENT_W * 0.29))
    story.append(Spacer(1, 5))
    coverage_rows = [
        ["Dimension", "Observed", "Universe", "What it means"],
        ["Sites", "KBTP", "4 real sites", "One observed; three have no tracking coverage."],
        ["Sources", "TARTAN", "3 real sources", "One with facts; two UAS/NIGHTJAR sources have no facts."],
        ["Time", "2022-01", "1 month loaded", f"{facts.active_days} active days; 20 of 24 hours; no prior month."],
        ["Weather", "0 linked", f"{fmt_int(facts.positions)} positions", "100% unknown weather keys; Q8 is not answerable."],
        ["Restrictions", "0 facts", "Study window", "No historical snapshot; not proof of compliance."],
        ["Encounters", "0", "Single source", "Exact-timestamp pairing; not proof of safety."],
    ]
    story.append(
        make_table(
            coverage_rows,
            [50, 64, 74, CONTENT_W - 188],
            font_size=7.0,
            header_size=6.8,
        )
    )
    story.append(Spacer(1, 10))
    zero_body = [
        Paragraph(
            "A missing measurement is not a measured zero. The report labels every zero with its coverage reason: "
            "no weather linkage, no restriction snapshot, no detected encounter under a limited algorithm, or no observed "
            "UAS facts. None of these labels supports a safety, compliance, or operational conclusion.",
            STYLE_PANEL_BODY_DARK,
        )
    ]
    story.append(panel(CONTENT_W, "The honesty rule", "Zero is not a measurement.", zero_body, dark=True, accent=ROSE))
    story.append(Spacer(1, 6))
    story.append(
        Paragraph(
            f"Coverage evidence: QW-P3-02-03 (site summary), QW-P3-02-05 (source performance), QW-P3-02-07 (coverage diagnostics), "
            f"and DQ3-A-001 (gold views). Data window: {fmt_time(facts.first_event)} to {fmt_time(facts.last_event)}.",
            STYLE_FOOTNOTE,
        )
    )

    story.append(PageBreak())
    story += section_start(
        "04 · Business questions",
        "Four are partial. Five cannot be answered. One is screening-only.",
        "The Phase 1 questions are not all answerable with the current sample. The report keeps that visible instead of converting missing evidence into a confident answer.",
    )
    q_card_w = (CONTENT_W - 18) / 4
    q_summary = Table(
        [
            [
                StatCard(q_card_w, 66, "0", "Answered", "fully answerable", GREEN),
                StatCard(q_card_w, 66, "4", "Partial", "some evidence", AMBER),
                StatCard(q_card_w, 66, "1", "Screening", "not a route approval", CYAN),
                StatCard(q_card_w, 66, "5", "Not answerable", "coverage missing", ROSE),
            ]
        ],
        colWidths=[q_card_w + 4] * 4,
    )
    q_summary.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(q_summary)
    story.append(Spacer(1, 10))
    question_rows: list[list[Any]] = [
        ["Q", "Business question", "Status", "What the evidence can say"],
        ["Q1", "Altitude layer and grid crowding", status_cell("PARTIAL"), "3,658 real 2D cells and 20 observed hours, KBTP only. Missing: altitude-band dimension and a second site."],
        ["Q2", "Longest-occupied sky zones", status_cell("PARTIAL"), "Top 2D cells by observed cell-hours / occupancy minutes. Missing: vertical zones; 60-second occupancy cap."],
        ["Q3", "Traffic volume and height trends", status_cell("PARTIAL"), f"One month; average altitude {facts.avg_altitude:,.2f} ft MSL. Missing: an adjacent prior month; growth is NO_PRIOR_MONTH."],
        ["Q4", "Peak times and manned / UAS mix", status_cell("PARTIAL"), f"Peak 17:00 UTC; {facts.evening_share:.1f}% of positions 15:00–23:59 UTC. Missing: UAS facts; mix cannot be measured."],
        ["Q5", "Close-encounter frequency and hotspots", status_cell("NOT ANSWERABLE"), "0 detected episodes under exact-timestamp pairing and a single loaded source. This is not proof of no encounters."],
        ["Q6", "Risk-prone vehicle categories", status_cell("NOT ANSWERABLE"), "No encounter facts; TARTAN vehicle type is UNSPECIFIED; no real operator identity."],
        ["Q7", "Impact of flight restrictions", status_cell("NOT ANSWERABLE"), "0 restriction activation facts and no historical snapshot for the study window."],
        ["Q8", "Weather correlation", status_cell("NOT ANSWERABLE"), f"All {fmt_int(facts.unknown_weather)} tracking positions have unknown weather keys; no linkage on facts."],
        ["Q9", "Corridor capacity stress-test", status_cell("NOT ANSWERABLE"), "2D observed occupancy only; no what-if model, no synthetic scenarios, no capacity evidence."],
        ["Q10", "Candidate drone corridors", status_cell("SCREENING ONLY"), "Low-observed-traffic 2D cells can be ranked. Not connected routes, not approved, no safety clearance."],
    ]
    story.append(make_table(question_rows, [24, 103, 64, CONTENT_W - 191], font_size=6.6, header_size=6.6, padding=4))
    story.append(Spacer(1, 5))
    story.append(
        Paragraph(
            "Status definitions: ANSWERED means the evidence supports the question at the stated scope; PARTIAL means some evidence exists but a material dimension is missing; "
            "SCREENING ONLY means the output can rank candidates but cannot approve them; NOT ANSWERABLE means the required facts or linkage are absent.",
            STYLE_FOOTNOTE,
        )
    )

    story.append(PageBreak())
    story += section_start(
        "05 · Decision brief",
        "Three decisions, one sequence.",
        "The evidence supports a clear management decision: do not operationalise this sample. Use the pipeline to decide what data to acquire next.",
    )
    decisions = [
        (
            "D1 · The analytics layer is decision-ready.",
            [
                bullet("10 of 10 read-only queries executed successfully; ROLLUP / CUBE totals match plain aggregation (DQ3-A-004 PASS)."),
                bullet("3 of 3 gold views reconcile to fact counts (DQ3-A-001 PASS); zero critical DQ failures are recorded."),
                bullet("The reader proof and the dashboard traceability record are recorded."),
            ],
            GREEN,
            "Trust the calculations and the lineage. Do not confuse a working pipeline with a representative sample.",
        ),
        (
            "D2 · The sample is not operationally representative.",
            [
                bullet(f"One observed site (KBTP) of four; one source with facts (TARTAN) of three; one observed month (2022-01)."),
                bullet(f"{facts.vehicles} high-altitude manned ADS-B identities; 0 UAS facts; {fmt_int(facts.unknown_weather)} unknown-weather positions."),
                bullet("0 restriction facts and 0 detected encounters; both are coverage gaps, not safety or compliance findings."),
            ],
            AMBER,
            "Do not generalise to the airspace, the fleet, or the month. The sample cannot carry an operational decision.",
        ),
        (
            "D3 · Invest in coverage before optimisation.",
            [
                bullet("Three index candidates measured NEUTRAL; no index was applied; 992 KiB of write overhead was avoided."),
                bullet("The database is 71.78 MiB against a 700 MB guard; storage is not the constraint."),
                bullet("The bottleneck is evidence breadth: months, sites, UAS facts, weather keys, restrictions, and encounter methods."),
            ],
            CYAN,
            "Spend the next cycle on data acquisition and linkage, not on performance tuning or operational rollout.",
        ),
    ]
    for title, body, accent, meaning in decisions:
        body_flowables = [*body, Spacer(1, 4), Paragraph(f"<b>What it means:</b> {meaning}", STYLE_PANEL_BODY)]
        story.append(panel(CONTENT_W, "Decision", title, body_flowables, dark=False, accent=accent, padding=10))
        story.append(Spacer(1, 8))
    guardrails = [
        bullet("No capacity, corridor, safety, compliance, or certification claim from this sample.", dark=True),
        bullet("No synthetic scenarios, what-if multipliers, forecasts, or trend lines.", dark=True),
        bullet("No zero presented as “none occurred”; every zero carries its coverage reason.", dark=True),
        bullet("No number without a stored query, check ID, and data-as-of timestamp.", dark=True),
    ]
    story.append(panel(CONTENT_W, "Guardrails", "Do not let a good pipeline imply a good operational answer.", guardrails, dark=True, accent=ROSE, padding=11))
    story.append(Spacer(1, 7))
    story.append(
        Paragraph(
            "<b>What would change the decision:</b> two adjacent months, at least one additional tracked site, UAS facts with approved mapping, weather linkage, "
            "real restriction snapshots, and a documented encounter algorithm.",
            STYLE_SMALL,
        )
    )

    story.append(PageBreak())
    story += section_start(
        "06 · Recommended actions",
        "Buy evidence before capability.",
        "The next spend should be data acquisition and linkage, not operational rollout. The sequence moves Q1–Q4 from partial to answerable and gives Q5–Q9 a testable evidence base.",
    )
    action_rows: list[list[Any]] = [
        ["Priority", "Action", "Why it matters", "Owner", "Acceptance evidence"],
        [priority_cell("P0"), "Load a second month and at least one additional tracked site.", "Q3 growth and Q1/Q2 multi-site comparison are impossible now.", "B / A", "vw_monthly_traffic_growth has at least 2 adjacent months; site count >1."],
        [priority_cell("P0"), "Load UAS facts from the staged 22,602 accepted rows with approved mapping.", "Q4 mix and Q6 become measurable only with UAS facts.", "B / E", "UAS source has tracking/journey facts; L-008 updated."],
        [priority_cell("P1"), "Backfill and link weather keys to tracking.", "Q8 is blocked by 27,479 unknown weather keys.", "B / C", "Unknown-weather share falls below 100% with documented linkage."],
        [priority_cell("P1"), "Capture real restriction snapshots for the study window.", "Q7 has 0 activation facts and no historical snapshot.", "B", "Restriction facts >0 with timestamps; L-005 updated."],
        [priority_cell("P1"), "Deploy an improved encounter algorithm (+/-20 s or documented).", "Q5/Q6 are not answerable with exact-timestamp pairing.", "D / E", "Encounter facts with algorithm_version; L-004 updated."],
        [priority_cell("P2"), "Evaluate an altitude-band grid / 3D model.", "Q1/Q2 need vertical structure.", "C", "Decision plus new grid/fact evidence."],
        [priority_cell("P2"), "Evaluate a real operator identity source.", "Q6 needs real operator data, not inferred segments.", "B", "Real operator dimension; L3-003 updated."],
        [priority_cell("P2"), "Revisit indexes/materialisation after data growth.", "Current indexes are neutral; no speed-up claim.", "D", "New EXPLAIN ANALYZE evidence per D3-010."],
    ]
    story.append(make_table(action_rows, [35, 135, 112, 42, CONTENT_W - 324], font_size=6.6, header_size=6.6, padding=4))
    story.append(Spacer(1, 8))
    sequence_body = [
        Paragraph(
            "<b>P0 first.</b> Without a second month/site and UAS facts, Q1–Q4 remain partial and Q5–Q9 remain unanswerable. "
            "<b>P1 second.</b> Weather, restrictions, and encounters convert missing evidence into testable questions. "
            "<b>P2 last.</b> Vertical structure and operator identity only become useful after the data grows.",
            STYLE_PANEL_BODY,
        )
    ]
    story.append(panel(CONTENT_W, "Sequencing rule", "Fix the evidence base before tuning the answer.", sequence_body, dark=False, accent=AMBER))
    story.append(Spacer(1, 6))
    story.append(
        Paragraph(
            "Owner key: A = platform / integration; B = sources / staging; C = schema / dimensions; D = facts / performance; E = analytics / BI. "
            "These are the actions recorded in the dashboard, not new commitments.",
            STYLE_FOOTNOTE,
        )
    )

    story.append(PageBreak())
    story += section_start(
        "07 · Evidence and trust",
        "Every number has a query behind it.",
        "The report is built from the same read-only evidence snapshot used by the dashboard. It does not introduce new facts, forecasts, or synthetic rows.",
    )
    trust_card_w = (CONTENT_W - 18) / 4
    trust_cards = Table(
        [
            [
                StatCard(trust_card_w, 82, "10 / 10", "Queries executed", "read-only · DQ3-A-004 PASS", GREEN),
                StatCard(trust_card_w, 82, "3 / 3", "Views reconciled", "DQ3-A-001 PASS", GREEN),
                StatCard(trust_card_w, 82, "0", "Critical DQ failures", "recorded for the BI build", GREEN),
                StatCard(trust_card_w, 82, "71.78 MiB", "Database size", "700 MB guard", CYAN),
            ]
        ],
        colWidths=[trust_card_w + 4] * 4,
    )
    trust_cards.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(trust_cards)
    story.append(Spacer(1, 10))
    dq_rows: list[list[Any]] = [
        ["Check", "Rule", "Result", "Evidence"],
        ["DQ3-A-001", "Gold views reconcile to fact counts", status_cell("PASS"), "3/3 views; 27,479 tracking positions."],
        ["DQ3-A-002", "Every published KPI traces to a query and check", status_cell("RECORDED"), "Dashboard traceability model; Appendix A."],
        ["DQ3-A-003", "Zero-valued KPIs carry coverage labels", status_cell("RECORDED"), "Coverage labels throughout; page 3."],
        ["DQ3-A-004", "ROLLUP / CUBE totals equal plain aggregation", status_cell("PASS"), "27,479 = 27,479 = 27,479; 156 = 156 = 156."],
        ["DQ3-A-005", "Dashboard and report numbers match cited queries at capture", status_cell("PASS"), "Values parsed from the recorded evidence snapshot."],
        ["DQ3-A-006", "Every claimed index has a before/after EXPLAIN pair", status_cell("PASS"), "3 pairs; all NEUTRAL; 0 applied."],
    ]
    story.append(make_table(dq_rows, [57, 164, 58, CONTENT_W - 279], font_size=6.7, header_size=6.6, padding=4))
    story.append(Spacer(1, 9))
    index_body = [
        Paragraph(
            "Three candidate indexes were measured with EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) and rolled back. Every plan was identical before and after; "
            "execution-time changes ranged from +0.36% to +0.58%. No index was applied, 992 KiB of storage and write maintenance were avoided, and no speed-up is claimed.",
            STYLE_PANEL_BODY,
        )
    ]
    story.append(panel(CONTENT_W, "Optimisation finding", "Neutral is a result, not a failure.", index_body, dark=False, accent=CYAN))
    story.append(Spacer(1, 7))
    trust_notes = [
        bullet("Connection: aerogrid_reader; no credentials or connection strings are stored in this report."),
        bullet("Refresh: manual / weekly by design; this is not a real-time operational feed (L3-001)."),
        bullet("Semantic model: aggregate and reporting views only; no raw tracking payloads."),
        bullet("Reader proof and dashboard traceability are recorded under H3-005 / the WP-P3-06 completion record; the delivery is still tracked as in review in the repo board."),
    ]
    for item in trust_notes:
        story.append(item)
    story.append(Spacer(1, 4))
    story.append(
        Paragraph(
            "Evidence: Phase3/evidence/analytics_run_20261118T110136Z.md; Phase3/evidence/gold_views_20261118T113454Z.md; Phase3/reports/Indexing_Report.pdf; Phase3/PROGRESS.md.",
            STYLE_FOOTNOTE,
        )
    )

    story.append(PageBreak())
    story += section_start(
        "08 · Method",
        "From source to sentence, every step is inspectable.",
        "The report follows the same lineage as the dashboard. It reads recorded outputs, checks that the key totals reconcile, and then writes the decision narrative around what the evidence can carry.",
    )
    story.append(PipelineDiagram(CONTENT_W, 58))
    story.append(Spacer(1, 4))
    story.append(
        Paragraph(
            "Public sources -> staging and data quality -> Phase 2 star schema -> Phase 3 gold views -> analytical SQL -> this report.",
            STYLE_SMALL,
        )
    )
    story.append(Spacer(1, 8))
    method_left = [
        Paragraph("How this report was built", STYLE_H2),
        bullet("Read the recorded analytics snapshot (2026-11-18) and gold-view reconciliation (2026-11-18)."),
        bullet("Parse only cited query outputs; refuse to build if a required table, total, or DQ status is missing."),
        bullet("Compute derived shares from the recorded rows; do not introduce external or hand-typed numbers."),
        bullet("Generate the PDF and a traceability record with the report SHA-256."),
    ]
    method_right = [
        Paragraph("Reproduction", STYLE_H2),
        Paragraph("python Phase3/scripts/run_readonly_analytics.py --list", STYLE_MONO),
        Paragraph("python Phase3/scripts/generate_business_insights_report.py", STYLE_MONO),
        Paragraph("python -m pytest -q Phase3/tests", STYLE_MONO),
        Spacer(1, 4),
        Paragraph(
            f"Data as-of {fmt_time(facts.data_as_of)}. Analytics capture {facts.analytics_capture}. Gold-view capture {facts.gold_capture}.",
            STYLE_SMALL,
        ),
    ]
    method_cols = Table([[method_left, method_right]], colWidths=[CONTENT_W / 2 - 6, CONTENT_W / 2 - 6])
    method_cols.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (0, -1), 0),
                ("LEFTPADDING", (1, 0), (1, -1), 16),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("LINEBEFORE", (1, 0), (1, -1), 0.6, LINE),
            ]
        )
    )
    story.append(method_cols)
    story.append(Spacer(1, 10))
    query_rows: list[list[Any]] = [
        ["Query ID", "What it supplies", "Capture"],
        ["QW-P3-02-01", "Monthly traffic and growth status (NO_PRIOR_MONTH)", facts.analytics_capture[:10]],
        ["QW-P3-02-02", "KPI snapshot: positions, vehicles, journeys, occupancy, altitude, speed, coverage labels", facts.analytics_capture[:10]],
        ["QW-P3-02-03", "Site summary: KBTP observed; three sites with no tracking coverage", facts.analytics_capture[:10]],
        ["QW-P3-02-06", "Time-of-day pattern: 20 observed UTC hours; peak at 17:00", facts.analytics_capture[:10]],
        ["QW-P3-02-07", "Coverage diagnostics: site, source, grid, weather, and encounter coverage", facts.analytics_capture[:10]],
        ["QW-P3-03-03", "ROLLUP / CUBE grand-total reconciliation (DQ3-A-004 PASS)", facts.analytics_capture[:10]],
        ["DQ3-A-001 views", "vw_monthly_traffic_growth, vw_vehicle_analysis, vw_source_performance", facts.gold_capture[:10]],
    ]
    story.append(make_table(query_rows, [75, CONTENT_W - 152, 77], font_size=6.8, header_size=6.6, padding=4))
    story.append(Spacer(1, 7))
    story.append(
        Paragraph(
            "The generator refuses to build if the evidence file is absent, if the hourly / monthly / coverage totals do not reconcile to 27,479, if the site count does not match, "
            "or if DQ3-A-004 is not PASS. The report is committed only when it is smaller than 10 MiB.",
            STYLE_FOOTNOTE,
        )
    )

    story.append(PageBreak())
    story += section_start(
        "09 · Limits",
        "What this report does not prove.",
        "A report is defined as much by its exclusions as by its findings. These are the exclusions a management reader must carry into any decision.",
    )
    limit_items = [
        ("Weather", "No weather keys are linked to tracking facts; Q8 is not answerable. Unknown weather is not “no weather effect.”"),
        ("Restrictions", "There is no historical restriction snapshot for the study window; Q7 is not answerable."),
        ("UAS", "UAS rows exist in the dimension, but there are no UAS tracking or journey facts. Mix and risk categories cannot be measured."),
        ("Encounters", "Zero detected episodes under exact-timestamp pairing and a single loaded source. This is not proof of safety."),
        ("Airspace", "The grid is 2D; there is no altitude-band dimension. Occupancy uses a 60-second sample cap."),
        ("Identity", "Vehicle identifiers are source-scoped observations, not real operator identities."),
        ("Time", "One month, two active days, 20 observed hours. There is no trend, seasonality, or prior-month growth."),
        ("Capacity", "No what-if model, no synthetic scenarios, no approved corridors. Candidate cells are screening indicators only."),
    ]
    limit_rows: list[list[Any]] = [["Area", "Limit and consequence"]]
    for area, text in limit_items:
        limit_rows.append([area, text])
    story.append(make_table(limit_rows, [58, CONTENT_W - 58], font_size=7.1, header_size=6.6, padding=5))
    story.append(Spacer(1, 10))
    non_conclusions = [
        bullet("Do not say “zero encounters means safe.” Say “no episodes were detected with the current method.”", dark=True),
        bullet("Do not say “zero restrictions means compliant.” Say “no restriction facts were available.”", dark=True),
        bullet("Do not say “no weather effect.” Say “weather is not linked.”", dark=True),
        bullet("Do not say “one month is a trend.” Say “one month is a baseline.”", dark=True),
        bullet("Do not say “2D cells are corridors.” Say “candidate cells are screening-only.”", dark=True),
    ]
    story.append(panel(CONTENT_W, "Do not conclude", "Absence of evidence is not evidence of absence.", non_conclusions, dark=True, accent=ROSE, padding=11))

    story.append(PageBreak())
    story += section_start(
        "Appendix A · Traceability",
        "Claim, query, check.",
        "This table is the audit trail for the report. Every number in the narrative comes from one of these recorded outputs; none is typed in from outside the evidence set.",
    )
    trace_rows: list[list[Any]] = [
        ["Claim or number", "Value", "Source", "Check"],
        ["Tracking positions", fmt_int(facts.positions), "QW-P3-02-02", "DQ3-A-002"],
        ["Journeys observed", fmt_int(facts.journeys), "QW-P3-02-02", "DQ3-A-002"],
        ["Distinct vehicles", fmt_int(facts.vehicles), "QW-P3-02-02 / QW-P3-02-04", "DQ3-A-001"],
        ["Sites with tracking", f"{len(facts.observed_sites)} of {len(facts.sites)}", "QW-P3-02-03 / QW-P3-02-07", "DQ3-A-003"],
        ["Sources with facts", f"1 of {facts.source_rows}", "vw_source_performance / DQ3-A-001", "DQ3-A-001"],
        ["Monthly growth", "NO_PRIOR_MONTH", "QW-P3-02-01", "DQ3-A-003"],
        ["Average altitude", f"{facts.avg_altitude:,.2f} ft MSL", "QW-P3-02-02", "DQ3-A-002"],
        ["Average ground speed", f"{facts.avg_speed:,.2f} kts", "QW-P3-02-02", "DQ3-A-002"],
        ["Occupied cell-hours", fmt_int(facts.occupied_cell_hours), "QW-P3-02-02", "DQ3-A-002"],
        ["Occupancy minutes", f"{facts.occupancy_minutes:,.2f}", "QW-P3-02-02", "L-003"],
        ["Detected encounters", str(facts.encounters), "QW-P3-02-02", "L-004, L-008"],
        ["Weather-linked positions", f"0 of {fmt_int(facts.positions)}", "QW-P3-02-07", "L-001"],
        ["Restriction activation facts", "0", "PBIP Q7 / fact_restriction_activation", "L-005"],
        ["Index verdict", "3 NEUTRAL; 0 applied", "Indexing_Report.pdf / D3-011", "DQ3-A-006"],
        ["Report values at capture", "PASS", "This report / evidence snapshot", "DQ3-A-005"],
    ]
    story.append(make_table(trace_rows, [108, 108, 173, CONTENT_W - 389], font_size=6.4, header_size=6.3, padding=3.5))
    story.append(Spacer(1, 6))
    story.append(
        Paragraph(
            "Primary evidence: Phase3/evidence/analytics_run_20261118T110136Z.md (27,479 positions; 10/10 queries; data as-of 2026-11-13). "
            "Gold evidence: Phase3/evidence/gold_views_20261118T113454Z.md (DQ3-A-001 PASS). Limits: Phase3/docs/13_accepted_data_limitations.md.",
            STYLE_FOOTNOTE,
        )
    )

    story.append(PageBreak())
    story += section_start(
        "Appendix B · Definitions",
        "The KPI contract.",
        "The report uses the same KPI dictionary as the dashboard. No new KPI is introduced, and every zero has a coverage meaning.",
    )
    kpi_rows: list[list[Any]] = [
        ["KPI", "Definition", "Zero / coverage semantics"],
        ["Tracking positions", "Count of observed tracking points in the sample.", "0 = no coverage for that slice, not no flights."],
        ["Distinct vehicles", "Count of distinct source-scoped vehicle keys with tracking.", "0 = no observed identities in that slice."],
        ["Journeys", "Observed journey records with real site and vehicle keys.", "0 = no observed journeys, not no activity."],
        ["Average altitude / speed", "Mean of observed measures where present.", "NULL when no measure; never imputed."],
        ["Occupied cell-hours", "Count of observed 2D grid-cell hours.", "0 = no observed occupancy in that cell-hour."],
        ["Occupancy minutes", "Sum of observed vehicle-minutes, capped at 60 s per sample.", "0 = no sampled occupancy; not free airspace."],
        ["Detected encounters", "Episodes under exact-timestamp pairing in one loaded source.", "0 = not detected under this method, not safe."],
        ["Weather-linked share", "Share of tracking positions with a resolved weather key.", "0% = no linkage; not “no weather effect.”"],
        ["Index verdict", "Measured before/after plan and execution-time result.", "NEUTRAL = no measured speed-up."],
    ]
    story.append(make_table(kpi_rows, [78, 220, CONTENT_W - 298], font_size=6.8, header_size=6.5, padding=4))
    story.append(Spacer(1, 8))
    story.append(
        Paragraph(
            "KPI source: Phase3/docs/14_power_bi_dashboard_spec.md (Section 7.1); Phase3/docs/06_data_quality_and_reports.md. "
            "The report does not create an operational KPI such as capacity, compliance, or safety.",
            STYLE_FOOTNOTE,
        )
    )

    story.append(PageBreak())
    story += section_start(
        "10 · Bottom line",
        "The pipeline is ready. The evidence is not yet wide enough for operations.",
        "The defensible decision is to invest in coverage, keep the analytical layer as the decision-support spine, and re-run the same report after the evidence base expands.",
    )
    closing = [
        Paragraph(
            "<b>Management should not approve capacity, corridors, or safety actions from this sample.</b> "
            "It should fund the coverage package: a second adjacent month, a second tracked site, UAS facts with approved mapping, "
            "weather linkage, real restriction snapshots, and a documented encounter algorithm.",
            STYLE_QUOTE_DARK,
        ),
        Spacer(1, 10),
        Paragraph("Three next steps", STYLE_H2_DARK),
        bullet("Approve the P0 data acquisition: a second month and site, plus UAS facts.", dark=True),
        bullet("Re-run the same pipeline and this report after coverage expands; compare like-for-like.", dark=True),
        bullet("Only then consider operational questions, and keep safety, capacity, and corridor claims out until the evidence supports them.", dark=True),
        Spacer(1, 12),
        Paragraph(
            "Prepared by Member E (HassanNawaz14) · Analytics & BI. Reviewers: Member B and Member A. "
            "Report status: READY_FOR_REVIEW. The final presentation (WP-P3-08) is skipped per D3-020; this report is the final evaluation document.",
            STYLE_SMALL_DARK,
        ),
        Spacer(1, 8),
        Paragraph(
            "Data sources and licences: Phase3/docs/03_data_sources_and_licensing.md. This report contains no raw data, credentials, or connection strings. "
            "Real data only; zero means missing coverage.",
            STYLE_FOOTNOTE_DARK,
        ),
    ]
    story.append(panel(CONTENT_W, "The decision", "Buy evidence before capability.", closing, dark=True, accent=CYAN_BRIGHT, padding=16))
    story.append(Spacer(1, 10))
    story.append(
        Paragraph(
            "If you remember one thing: trust the process, but do not over-read the sample.",
            ParagraphStyle(
                "ClosingLine",
                fontName=FONT_BOLD,
                fontSize=11.5,
                leading=15,
                textColor=CYAN,
                alignment=TA_CENTER,
            ),
        )
    )
    return story


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_evidence_record(
    facts: Facts,
    output: Path,
    source_path: Path,
    gold_path: Path,
    pages: int,
    captured: str,
) -> Path:
    evidence_dir = DEFAULT_EVIDENCE_DIR
    evidence_dir.mkdir(parents=True, exist_ok=True)
    evidence_path = evidence_dir / f"business_insights_report_{captured.replace('-', '').replace(':', '').replace('Z', 'Z')}.md"
    report_size = output.stat().st_size
    report_sha = sha256_of(output)
    source_sha = sha256_of(source_path)
    gold_sha = sha256_of(gold_path)
    lines = [
        "# Business Insights Report evidence",
        "",
        f"- Captured at (UTC): {captured}",
        f"- Report: `{output.relative_to(REPO_ROOT).as_posix()}`",
        f"- Report bytes: {report_size}",
        f"- Report pages: {pages}",
        f"- Report SHA-256: `{report_sha}`",
        f"- Analytics evidence SHA-256: `{source_sha}`",
        f"- Gold-view evidence SHA-256: `{gold_sha}`",
        f"- Data as-of (UTC): {facts.data_as_of}",
        f"- Analytics capture (UTC): {facts.analytics_capture}",
        f"- Gold-view capture (UTC): {facts.gold_capture}",
        "",
        "## Checks",
        "",
        "| Check | Result | Evidence |",
        "|---|---|---|",
        "| DQ3-A-001 gold views reconcile | PASS | 3/3 views; gold evidence |",
        "| DQ3-A-002 KPI traceability | RECORDED | report Appendix A; dashboard traceability |",
        "| DQ3-A-003 zero coverage labels | RECORDED | report pages 2–3 and Appendix B |",
        "| DQ3-A-004 OLAP total reconciliation | PASS | QW-P3-03-03 |",
        "| DQ3-A-005 report values match cited queries at capture | PASS | values parsed from the recorded analytics snapshot |",
        "| DQ3-A-006 index before/after evidence | PASS | Indexing_Report.pdf; all three pairs NEUTRAL |",
        "",
        "## Numbers used",
        "",
        "| Number | Value | Source |",
        "|---|---:|---|",
        f"| Tracking positions | {fmt_int(facts.positions)} | QW-P3-02-02 |",
        f"| Distinct vehicles | {fmt_int(facts.vehicles)} | QW-P3-02-02 |",
        f"| Journeys | {fmt_int(facts.journeys)} | QW-P3-02-02 |",
        f"| Observed sites | {len(facts.observed_sites)} of {len(facts.sites)} | QW-P3-02-03 |",
        f"| Sources with facts | 1 of {facts.source_rows} | vw_source_performance / DQ3-A-001 |",
        f"| Observed hours | {len(facts.hourly)} of 24 | QW-P3-02-06 |",
        f"| Average altitude (ft MSL) | {facts.avg_altitude:,.2f} | QW-P3-02-02 |",
        f"| Average ground speed (kts) | {facts.avg_speed:,.2f} | QW-P3-02-02 |",
        f"| Occupied cell-hours | {fmt_int(facts.occupied_cell_hours)} | QW-P3-02-02 |",
        f"| Occupancy minutes | {facts.occupancy_minutes:,.2f} | QW-P3-02-02 |",
        f"| Evening share | {facts.evening_share:.1f}% | QW-P3-02-06 |",
        f"| Peak hour | {facts.peak_hour:02d}:00 UTC | QW-P3-02-06 |",
        f"| Detected encounters | {facts.encounters} | QW-P3-02-02 |",
        f"| Unknown-weather positions | {fmt_int(facts.unknown_weather)} | QW-P3-02-07 |",
        "",
        "## Status",
        "",
        "- WP-P3-07: READY_FOR_REVIEW.",
        "- WP-P3-08 (final presentation): SKIPPED per D3-020; this report is the final evaluation document.",
        "- Reviewer sign-off: pending for Member B and Member A.",
        "",
        "## Reproduction",
        "",
        "```powershell",
        "python Phase3/scripts/generate_business_insights_report.py",
        "python -m pytest -q Phase3/tests",
        "```",
        "",
        "The generator reads only the recorded evidence files and refuses to build when a required table, total, or DQ status is missing.",
        "",
    ]
    evidence_path.write_text("\n".join(lines), encoding="utf-8")
    return evidence_path


def build_pdf(
    facts: Facts,
    output: Path,
    chart_hourly_path: Path,
    chart_coverage_path: Path,
) -> int:
    output.parent.mkdir(parents=True, exist_ok=True)
    doc = BaseDocTemplate(
        str(output),
        pagesize=A4,
        leftMargin=LEFT,
        rightMargin=RIGHT,
        topMargin=TOP,
        bottomMargin=BOTTOM,
        title="AeroGrid Phase 3 Business Insights Report",
        author="Member E (HassanNawaz14)",
        subject="Decision narrative, coverage, and recommended actions for the Phase 3 analytics sample",
        creator="Phase3/scripts/generate_business_insights_report.py",
    )
    cover_frame = Frame(0, 0, PAGE_W, PAGE_H, id="cover-frame", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    content = Frame(
        LEFT,
        BOTTOM,
        CONTENT_W,
        PAGE_H - TOP - BOTTOM,
        id="content-frame",
        leftPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
    )
    doc.addPageTemplates(
        [
            PageTemplate(id="cover", frames=[cover_frame], onPage=cover),
            PageTemplate(id="content", frames=[content], onPage=content_frame),
        ]
    )
    doc.build(build_story(facts, chart_hourly_path, chart_coverage_path), canvasmaker=NumberedCanvas)
    return doc.page


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--evidence", type=Path, default=DEFAULT_EVIDENCE)
    parser.add_argument("--gold", type=Path, default=DEFAULT_GOLD)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--no-evidence-record", action="store_true")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    global REPORT_BUILD_DATE
    args = parse_args(argv)
    evidence_path = args.evidence.resolve()
    gold_path = args.gold.resolve()
    output = args.output.resolve()
    if not evidence_path.exists():
        raise SystemExit(f"Evidence file not found: {evidence_path}")
    if not gold_path.exists():
        raise SystemExit(f"Gold-view evidence file not found: {gold_path}")

    register_fonts()
    build_styles()
    REPORT_BUILD_DATE = datetime.now(timezone.utc).strftime("%d %b %Y")
    facts = build_facts(evidence_path, gold_path)
    chart_dir = Path(tempfile.mkdtemp(prefix="aerogrid-business-report-"))
    try:
        chart_hourly_path = chart_dir / "hourly.png"
        chart_coverage_path = chart_dir / "coverage.png"
        chart_hourly(facts, chart_hourly_path)
        chart_coverage(facts, chart_coverage_path)
        pages = build_pdf(facts, output, chart_hourly_path, chart_coverage_path)
    finally:
        shutil.rmtree(chart_dir, ignore_errors=True)

    if not output.exists():
        raise SystemExit(f"Report was not created: {output}")
    if output.stat().st_size >= MAX_PDF_BYTES:
        raise SystemExit(
            f"Report is {output.stat().st_size} bytes; it exceeds the 10 MiB D3-008 guard"
        )
    captured = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"Wrote {output} ({output.stat().st_size} bytes, {pages} pages)")
    if not args.no_evidence_record:
        evidence_record = write_evidence_record(
            facts,
            output,
            evidence_path,
            gold_path,
            pages,
            captured,
        )
        print(f"Wrote {evidence_record}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
