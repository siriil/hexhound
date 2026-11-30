"""Build a branded PDF vulnerability report for a run in English or Spanish.

The layout includes a cover page, executive severity grid, overview sections,
and full per-finding details (description, impact, technical analysis, proof of
concept, PoC script, evidence, assumptions, and remediation) rendered locally
with ReportLab.
"""

from __future__ import annotations

import html
import re
import secrets
from datetime import datetime
from io import BytesIO
from typing import TYPE_CHECKING, Any, Final

from markdown_it import MarkdownIt
from pypdf import PdfReader, PdfWriter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import (
    Flowable,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from hexhound.interface.viewer.report_translate import (
    SupportedLanguage,
    normalize_language,
    translate_run_for_report,
)
from hexhound.interface.viewer.transcript import (
    primary_target,
    read_run_summary,
    read_vulnerabilities,
    severity_counts,
)


if TYPE_CHECKING:
    from pathlib import Path

    from markdown_it.token import Token


# Palette lifted from the report theme.
_INK = colors.HexColor("#000000")
_BRAND = colors.HexColor("#3ddc84")
_TEXT = colors.HexColor("#1a1a1a")
_MUTED = colors.HexColor("#666666")
_FAINT = colors.HexColor("#999999")
_BORDER = colors.HexColor("#e5e5e5")
_LIGHT_BG = colors.HexColor("#f7f7f7")

_SEVERITY_ORDER = ("critical", "high", "medium", "low")
_FINDING_SORT_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
_SEVERITY_COLORS = {
    "critical": colors.HexColor("#dc2626"),
    "high": colors.HexColor("#ea580c"),
    "medium": colors.HexColor("#ca8a04"),
    "low": colors.HexColor("#2563eb"),
}

# Helvetica stands in for Geist: a clean sans with no font file to ship.
_SANS = "Helvetica"
_SANS_BOLD = "Helvetica-Bold"
_MONO = "Courier"

_PAGE_W, _PAGE_H = A4
_INLINE_MD = MarkdownIt("commonmark", {"html": False, "linkify": False}).disable(
    ["autolink", "image", "link"]
)
_UNSAFE_TEXT_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff\ufffe\uffff]")
_UNICODE_ASCII_SUBS: Final[tuple[tuple[str, str], ...]] = (
    ("\u2192", "->"),
    ("\u2190", "<-"),
    ("\u21d2", "=>"),
    ("\u2264", "<="),
    ("\u2265", ">="),
    ("\u2260", "!="),
)

_LABELS: Final[dict[SupportedLanguage, dict[str, str]]] = {
    "en": {
        "doc_title": "Hexhound Security Report",
        "cover_kicker": "PENETRATION TEST REPORT",
        "cover_title": "Security Assessment",
        "target_default": "Target",
        "unknown_target": "unknown target",
        "meta_target": "TARGET",
        "meta_run": "RUN",
        "meta_scan_mode": "SCAN MODE",
        "meta_status": "STATUS",
        "meta_started": "STARTED",
        "meta_completed": "COMPLETED",
        "meta_duration": "DURATION",
        "confidential": "CONFIDENTIAL",
        "page_footer": "Page {page} of {total}",
        "executive_summary": "Executive Summary",
        "total_findings": "<b>{total}</b> total findings across this assessment.",
        "methodology": "Methodology",
        "technical_analysis": "Technical Analysis",
        "recommendations": "Recommendations",
        "findings": "Findings",
        "no_findings": "No findings were recorded for this run.",
        "untitled_finding": "Untitled finding",
        "field_description": "Description",
        "field_impact": "Impact",
        "field_technical_analysis": "Technical analysis",
        "field_poc": "Proof of concept",
        "field_poc_script": "PoC script",
        "field_evidence": "Evidence",
        "field_assumptions": "Assumptions",
        "field_code_diff": "Code diff",
        "field_remediation": "Remediation",
        "inline_target": "Target",
        "inline_endpoint": "Endpoint",
        "inline_method": "Method",
        "inline_cwe": "CWE",
        "inline_cve": "CVE",
        "inline_effort": "Fix effort",
        "sev_critical": "CRITICAL",
        "sev_high": "HIGH",
        "sev_medium": "MEDIUM",
        "sev_low": "LOW",
        "sev_info": "INFO",
    },
    "es": {
        "doc_title": "Informe de Seguridad Hexhound",
        "cover_kicker": "INFORME DE PRUEBA DE PENETRACIÓN",
        "cover_title": "Evaluación de Seguridad",
        "target_default": "Objetivo",
        "unknown_target": "objetivo desconocido",
        "meta_target": "OBJETIVO",
        "meta_run": "EJECUCIÓN",
        "meta_scan_mode": "MODO DE ESCANEO",
        "meta_status": "ESTADO",
        "meta_started": "INICIADO",
        "meta_completed": "COMPLETADO",
        "meta_duration": "DURACIÓN",
        "confidential": "CONFIDENCIAL",
        "page_footer": "Página {page} de {total}",
        "executive_summary": "Resumen Ejecutivo",
        "total_findings": "<b>{total}</b> hallazgos totales en esta evaluación.",
        "methodology": "Metodología",
        "technical_analysis": "Análisis Técnico",
        "recommendations": "Recomendaciones",
        "findings": "Hallazgos",
        "no_findings": "No se registraron hallazgos para esta ejecución.",
        "untitled_finding": "Hallazgo sin título",
        "field_description": "Descripción",
        "field_impact": "Impacto",
        "field_technical_analysis": "Análisis técnico",
        "field_poc": "Prueba de concepto",
        "field_poc_script": "Script PoC",
        "field_evidence": "Evidencia",
        "field_assumptions": "Supuestos",
        "field_code_diff": "Diferencia de código",
        "field_remediation": "Remediación",
        "inline_target": "Objetivo",
        "inline_endpoint": "Endpoint",
        "inline_method": "Método",
        "inline_cwe": "CWE",
        "inline_cve": "CVE",
        "inline_effort": "Esfuerzo",
        "sev_critical": "CRÍTICO",
        "sev_high": "ALTO",
        "sev_medium": "MEDIO",
        "sev_low": "BAJO",
        "sev_info": "INFO",
    },
}


def _labels(lang: SupportedLanguage) -> dict[str, str]:
    return _LABELS.get(lang, _LABELS["en"])


def _normalize_text(value: Any) -> str:
    """Normalize characters that ReportLab cannot safely serialize."""
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    for src, dst in _UNICODE_ASCII_SUBS:
        if src in text:
            text = text.replace(src, dst)
    return _UNSAFE_TEXT_RE.sub("\ufffd", text)


def _esc(value: Any) -> str:
    """Escape a value for reportlab's Paragraph markup."""
    return html.escape(_normalize_text(value)).replace("\n", "<br/>")


class _NumberedCanvas(pdfcanvas.Canvas):  # type: ignore[misc]  # reportlab base is untyped
    """Two-pass canvas that prints 'Page X of Y' on every page after the cover."""

    footer_template: str = "Page {page} of {total}"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._saved_states: list[dict[str, Any]] = []

    def showPage(self) -> None:  # noqa: N802 - reportlab API
        self._saved_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._saved_states)
        for index, state in enumerate(self._saved_states):
            self.__dict__.update(state)
            if index > 0:  # skip the cover page
                self._draw_footer(index + 1, total)
            super().showPage()
        super().save()

    def _draw_footer(self, page: int, total: int) -> None:
        self.setFont(_SANS, 8)
        self.setFillColor(_FAINT)
        label = self.footer_template.format(page=page, total=total)
        self.drawCentredString(_PAGE_W / 2, 14 * mm, label)


def _canvas_factory(footer_template: str) -> Any:
    class _LocalizedCanvas(_NumberedCanvas):
        pass

    _LocalizedCanvas.footer_template = footer_template
    return _LocalizedCanvas


class _LogoMark(Flowable):  # type: ignore[misc]  # reportlab base is untyped
    """The rounded-square Hexhound mark drawn inline (no raster asset to ship)."""

    def __init__(self, size: float = 30) -> None:
        super().__init__()
        self.size = size
        self.width = size
        self.height = size

    def draw(self) -> None:
        c = self.canv
        s = self.size
        c.setFillColor(_BRAND)
        c.roundRect(0, 0, s, s, s * 0.28, fill=1, stroke=0)
        c.setFillColor(_INK)
        c.setFont(_SANS_BOLD, s * 0.56)
        c.drawCentredString(s / 2, s * 0.27, "H")


def _styles() -> dict[str, ParagraphStyle]:
    styles: dict[str, ParagraphStyle] = {}
    styles["wordmark"] = ParagraphStyle(
        "Wordmark", fontName=_SANS_BOLD, fontSize=17, leading=20, textColor=_INK
    )
    styles["badge_label"] = ParagraphStyle(
        "BadgeLabel", fontName=_SANS_BOLD, fontSize=9, leading=12, textColor=_MUTED
    )
    styles["cover_title"] = ParagraphStyle(
        "CoverTitle", fontName=_SANS_BOLD, fontSize=34, leading=38, textColor=_INK
    )
    styles["cover_org"] = ParagraphStyle(
        "CoverOrg", fontName=_SANS, fontSize=13, leading=18, textColor=_MUTED
    )
    styles["meta_label"] = ParagraphStyle(
        "MetaLabel", fontName=_SANS_BOLD, fontSize=8, leading=12, textColor=_MUTED
    )
    styles["meta_value"] = ParagraphStyle(
        "MetaValue", fontName=_SANS, fontSize=10.5, leading=14, textColor=_TEXT
    )
    styles["section"] = ParagraphStyle(
        "Section", fontName=_SANS_BOLD, fontSize=18, leading=22, textColor=_INK, spaceAfter=6
    )
    styles["finding"] = ParagraphStyle(
        "Finding", fontName=_SANS_BOLD, fontSize=13, leading=17, textColor=_INK, spaceBefore=6
    )
    styles["field_label"] = ParagraphStyle(
        "FieldLabel",
        fontName=_SANS_BOLD,
        fontSize=8.5,
        leading=12,
        textColor=_MUTED,
        spaceBefore=10,
        spaceAfter=2,
    )
    styles["body"] = ParagraphStyle(
        "Body", fontName=_SANS, fontSize=10, leading=15, textColor=_TEXT, spaceAfter=8
    )
    styles["table_header"] = ParagraphStyle(
        "TableHeader", fontName=_SANS_BOLD, fontSize=8.5, leading=12, textColor=_INK
    )
    styles["table_cell"] = ParagraphStyle(
        "TableCell", fontName=_SANS, fontSize=8.5, leading=12, textColor=_TEXT
    )
    styles["md_heading"] = ParagraphStyle(
        "MdHeading",
        fontName=_SANS_BOLD,
        fontSize=11,
        leading=15,
        textColor=_INK,
        spaceBefore=10,
        spaceAfter=4,
    )
    styles["bullet"] = ParagraphStyle(
        "Bullet",
        fontName=_SANS,
        fontSize=10,
        leading=15,
        textColor=_TEXT,
        leftIndent=16,
        firstLineIndent=-11,
        spaceAfter=3,
    )
    styles["meta_inline"] = ParagraphStyle(
        "MetaInline", fontName=_SANS, fontSize=9, leading=13, textColor=_MUTED, spaceBefore=4
    )
    # spaceBefore/spaceAfter must exceed borderPadding: reportlab does not reserve
    # a bordered paragraph's top padding, so too small a gap lets the background
    # box bleed up over the field label above it.
    styles["code"] = ParagraphStyle(
        "Code",
        fontName=_MONO,
        fontSize=8,
        leading=11,
        textColor=_TEXT,
        backColor=_LIGHT_BG,
        borderColor=_BORDER,
        borderWidth=0.5,
        borderPadding=8,
        spaceBefore=12,
        spaceAfter=12,
    )
    styles["count"] = ParagraphStyle(
        "Count", fontName=_SANS_BOLD, fontSize=30, leading=32, alignment=TA_CENTER
    )
    styles["count_label"] = ParagraphStyle(
        "CountLabel",
        fontName=_SANS_BOLD,
        fontSize=8,
        leading=12,
        textColor=_MUTED,
        alignment=TA_CENTER,
        spaceBefore=4,
    )
    styles["badge"] = ParagraphStyle(
        "Badge",
        fontName=_SANS_BOLD,
        fontSize=9,
        leading=11,
        textColor=colors.white,
        alignment=TA_CENTER,
    )
    styles["confidential"] = ParagraphStyle(
        "Confidential",
        fontName=_SANS_BOLD,
        fontSize=9,
        leading=12,
        textColor=colors.white,
        alignment=TA_CENTER,
    )
    return styles


def _parse_time(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not raw:
        return None
    text = raw.strip().replace(" UTC", "Z").replace(" ", "T")
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _fmt_time(raw: Any) -> str:
    parsed = _parse_time(raw)
    return parsed.strftime("%Y-%m-%d %H:%M UTC") if parsed else "n/a"


def _duration(start: Any, end: Any) -> str:
    start_dt = _parse_time(start)
    end_dt = _parse_time(end)
    if not start_dt or not end_dt:
        return "n/a"
    try:
        seconds = int((end_dt - start_dt).total_seconds())
    except (OverflowError, TypeError):
        return "n/a"
    if seconds < 0:
        return "n/a"
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes}m {secs}s"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def _normalize_severity(value: Any) -> str:
    severity = str(value or "").lower().strip()
    if severity == "informational":
        return "info"
    return severity if severity in {*_SEVERITY_COLORS, "info"} else "low"


def _severity_label(severity: str, labels: dict[str, str]) -> str:
    return labels.get(f"sev_{severity}", severity.upper())


def _severity_badge(
    styles: dict[str, ParagraphStyle],
    severity: Any,
    labels: dict[str, str],
) -> Table:
    """A colored pill matching .severity-badge in the report."""
    norm = _normalize_severity(severity)
    color = _SEVERITY_COLORS.get(norm, _MUTED)
    display = _severity_label(norm, labels)
    cell = Paragraph(_esc(display), styles["badge"])
    table = Table([[cell]], colWidths=[len(display) * 6.5 + 20])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), color),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    table.hAlign = "LEFT"
    return table


def _severity_grid(
    styles: dict[str, ParagraphStyle],
    counts: dict[str, int],
    labels: dict[str, str],
) -> Table:
    """The four-card severity grid from the executive summary."""
    cells: list[list[Flowable]] = []
    for name in _SEVERITY_ORDER:
        color = _SEVERITY_COLORS[name]
        count_style = ParagraphStyle(f"Count{name}", parent=styles["count"], textColor=color)
        cells.append(
            [
                Paragraph(str(counts.get(name, 0)), count_style),
                Paragraph(_esc(_severity_label(name, labels)), styles["count_label"]),
            ]
        )
    col = (_PAGE_W - 40 * mm) / 4
    table = Table([cells], colWidths=[col] * 4)
    style = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 16),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 16),
        ("GRID", (0, 0), (-1, -1), 0.5, _BORDER),
    ]
    for index, name in enumerate(_SEVERITY_ORDER):
        style.append(("LINEABOVE", (index, 0), (index, 0), 3, _SEVERITY_COLORS[name]))
    table.setStyle(TableStyle(style))
    return table


def _section(styles: dict[str, ParagraphStyle], title: str) -> Table:
    """Section title with the underline rule from h2.section-title."""
    table = Table([[Paragraph(_esc(title), styles["section"])]], colWidths=[_PAGE_W - 40 * mm])
    table.setStyle(
        TableStyle(
            [
                ("LINEBELOW", (0, 0), (-1, -1), 1, _BORDER),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return table


def _cover(
    styles: dict[str, ParagraphStyle],
    record: dict[str, Any],
    run_name: str,
    labels: dict[str, str],
) -> list[Flowable]:
    header = Table(
        [[_LogoMark(30), Paragraph("Hexhound", styles["wordmark"])]],
        colWidths=[38, _PAGE_W - 40 * mm - 38],
    )
    header.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )

    target = primary_target(record) or labels["target_default"]
    meta_rows = [
        (labels["meta_target"], primary_target(record) or labels["unknown_target"]),
        (labels["meta_run"], run_name),
        (labels["meta_scan_mode"], str(record.get("scan_mode") or "n/a")),
        (labels["meta_status"], str(record.get("status") or "n/a")),
        (labels["meta_started"], _fmt_time(record.get("start_time"))),
        (labels["meta_completed"], _fmt_time(record.get("end_time"))),
        (labels["meta_duration"], _duration(record.get("start_time"), record.get("end_time"))),
    ]
    meta_table = Table(
        [
            [Paragraph(label, styles["meta_label"]), Paragraph(_esc(value), styles["meta_value"])]
            for label, value in meta_rows
        ],
        colWidths=[42 * mm, _PAGE_W - 40 * mm - 42 * mm],
    )
    meta_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LINEBELOW", (0, 0), (-1, -2), 0.5, _BORDER),
            ]
        )
    )

    conf_text = labels["confidential"]
    confidential = Table(
        [[Paragraph(_esc(conf_text), styles["confidential"])]],
        colWidths=[max(120, len(conf_text) * 8 + 28)],
    )
    confidential.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), _INK),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    confidential.hAlign = "CENTER"

    return [
        header,
        Spacer(1, 150),
        Paragraph(_esc(labels["cover_kicker"]), styles["badge_label"]),
        Spacer(1, 20),
        Paragraph(_esc(labels["cover_title"]), styles["cover_title"]),
        Paragraph(_esc(target), styles["cover_org"]),
        Spacer(1, 28),
        meta_table,
        Spacer(1, 90),
        confidential,
        PageBreak(),
    ]


def _inline_md(text: str) -> str:
    """Render a safe subset of inline Markdown as ReportLab markup."""
    tokens = _INLINE_MD.parseInline(_normalize_text(text))[0].children or []
    return "".join(_inline_token_markup(token) for token in tokens)


def _inline_token_markup(token: Token) -> str:
    fixed_markup = {
        "strong_open": "<b>",
        "strong_close": "</b>",
        "em_open": "<i>",
        "em_close": "</i>",
        "hardbreak": "<br/>",
        "softbreak": " ",
    }.get(token.type)
    if fixed_markup is not None:
        return fixed_markup
    if token.type == "code_inline":
        return f'<font face="{_MONO}" color="#b31d28">{html.escape(token.content)}</font>'
    # Unsupported token content remains escaped so parser extensions cannot
    # expose ReportLab tags.
    return html.escape(token.content)


def _markdown_paragraph(text: str, style: ParagraphStyle) -> Paragraph:
    """Build a Markdown paragraph, falling back to escaped source text."""
    source = _normalize_text(text)
    try:
        return Paragraph(_inline_md(source), style)
    except ValueError:
        return Paragraph(_esc(source), style)


def _strip_leading_heading(md: str) -> str:
    """Drop a single leading markdown heading (each section adds its own title)."""
    lines = md.lstrip("\n").split("\n")
    if lines and re.match(r"^#{1,6}\s+", lines[0].strip()):
        return "\n".join(lines[1:]).lstrip("\n")
    return md


_TABLE_SEP_RE = re.compile(r"^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?$")


def _split_table_row(line: str) -> list[str]:
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|"):
        text = text[:-1]
    return [cell.strip() for cell in text.split("|")]


def _build_md_table(rows: list[list[str]], styles: dict[str, ParagraphStyle]) -> Flowable:
    col_count = max((len(r) for r in rows), default=1)
    avail_w = _PAGE_W - 40 * mm
    col_w = avail_w / max(1, col_count)
    table_data: list[list[Paragraph]] = []
    for row_idx, row in enumerate(rows):
        padded = row + [""] * (col_count - len(row))
        cell_style = styles["table_header"] if row_idx == 0 else styles["table_cell"]
        table_data.append([_markdown_paragraph(cell, cell_style) for cell in padded])

    tbl = Table(table_data, colWidths=[col_w] * col_count)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _LIGHT_BG),
                ("GRID", (0, 0), (-1, -1), 0.5, _BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return tbl


def _markdown_flowables(  # noqa: PLR0915 - cohesive block parser
    md: str, styles: dict[str, ParagraphStyle]
) -> list[Flowable]:
    """Render a markdown block (headings, lists, tables, fenced code, prose) to flowables."""
    flow: list[Flowable] = []
    para: list[str] = []
    bullets: list[tuple[str, str]] = []

    def flush_para() -> None:
        if para:
            flow.append(_markdown_paragraph(" ".join(para), styles["body"]))
            para.clear()

    def flush_bullets() -> None:
        for marker, item in bullets:
            flow.append(_markdown_paragraph(f"{marker}\u00a0{item}", styles["bullet"]))
        bullets.clear()

    lines = md.replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines):
        stripped = lines[i].strip()
        if stripped.startswith("```"):
            flush_para()
            flush_bullets()
            i += 1
            code: list[str] = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1  # closing fence
            flow.append(Paragraph(_esc("\n".join(code)) or "&nbsp;", styles["code"]))
            continue
        if not stripped:
            flush_para()
            flush_bullets()
            i += 1
            continue
        if "|" in stripped and i + 1 < len(lines) and _TABLE_SEP_RE.match(lines[i + 1].strip()):
            flush_para()
            flush_bullets()
            table_rows: list[list[str]] = [_split_table_row(stripped)]
            i += 2  # skip header and separator
            while i < len(lines) and "|" in lines[i].strip() and lines[i].strip():
                if not _TABLE_SEP_RE.match(lines[i].strip()):
                    table_rows.append(_split_table_row(lines[i].strip()))
                i += 1
            flow.append(Spacer(1, 4))
            flow.append(_build_md_table(table_rows, styles))
            flow.append(Spacer(1, 8))
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading:
            flush_para()
            flush_bullets()
            flow.append(_markdown_paragraph(heading.group(2), styles["md_heading"]))
            i += 1
            continue
        ordered = re.match(r"^(\d+)\.\s+(.*)$", stripped)
        unordered = re.match(r"^[-*+]\s+(.*)$", stripped)
        if ordered:
            flush_para()
            bullets.append((f"{ordered.group(1)}.", ordered.group(2)))
            i += 1
            continue
        if unordered:
            flush_para()
            bullets.append(("•", unordered.group(1)))
            i += 1
            continue
        flush_bullets()
        para.append(stripped)
        i += 1

    flush_para()
    flush_bullets()
    return flow


_FENCE_RE = re.compile(r"^```([^\n`]*)\n(.*?)\n?```$", re.DOTALL)


def _strip_code_fence(value: Any) -> Any:
    """Drop a wrapping markdown code fence so raw-code fields don't show the
    ``` ```lang ``` marker lines literally in the PDF."""
    if not isinstance(value, str):
        return value
    match = _FENCE_RE.match(value.strip())
    return match.group(2) if match else value


def _field_block(
    styles: dict[str, ParagraphStyle], label: str, value: Any, *, code: bool = False
) -> list[Flowable]:
    if value is None or (isinstance(value, str) and not value.strip()):
        return []
    flow: list[Flowable] = [Paragraph(_esc(label.upper()), styles["field_label"])]
    if code:
        flow.append(Paragraph(_esc(value), styles["code"]))
    else:
        flow.extend(_markdown_flowables(str(value), styles))
    return flow


def _finding_flowables(
    styles: dict[str, ParagraphStyle],
    index: int,
    vuln: dict[str, Any],
    labels: dict[str, str],
) -> list[Flowable]:
    title = vuln.get("title") or labels["untitled_finding"]
    severity = _normalize_severity(vuln.get("severity"))

    meta_bits: list[str] = []
    if vuln.get("cvss") is not None:
        meta_bits.append(f"<b>CVSS</b> {_esc(vuln.get('cvss'))}")
    cwe_val = vuln.get("cwe")
    if isinstance(cwe_val, list) and cwe_val:
        meta_bits.append(
            f"<b>{_esc(labels['inline_cwe'])}</b> {_esc(', '.join(str(x) for x in cwe_val))}"
        )
    elif isinstance(cwe_val, str) and cwe_val.strip():
        meta_bits.append(f"<b>{_esc(labels['inline_cwe'])}</b> {_esc(cwe_val)}")
    if vuln.get("cve"):
        meta_bits.append(f"<b>{_esc(labels['inline_cve'])}</b> {_esc(vuln.get('cve'))}")
    for key, label_key in (
        ("target", "inline_target"),
        ("endpoint", "inline_endpoint"),
        ("method", "inline_method"),
        ("fix_effort", "inline_effort"),
    ):
        if vuln.get(key):
            meta_bits.append(f"<b>{_esc(labels[label_key])}</b> {_esc(vuln.get(key))}")

    header: list[Flowable] = [
        Paragraph(f"{index}. {_esc(title)}", styles["finding"]),
        Spacer(1, 4),
        _severity_badge(styles, severity, labels),
    ]
    if meta_bits:
        header.append(Paragraph("&nbsp;&nbsp;".join(meta_bits), styles["meta_inline"]))

    story: list[Flowable] = [KeepTogether(header)]
    story.extend(_field_block(styles, labels["field_description"], vuln.get("description")))
    story.extend(_field_block(styles, labels["field_impact"], vuln.get("impact")))
    story.extend(
        _field_block(styles, labels["field_technical_analysis"], vuln.get("technical_analysis"))
    )
    story.extend(_field_block(styles, labels["field_poc"], vuln.get("poc_description")))
    poc_script = _strip_code_fence(vuln.get("poc_script_code"))
    story.extend(_field_block(styles, labels["field_poc_script"], poc_script, code=True))
    story.extend(_field_block(styles, labels["field_evidence"], vuln.get("evidence"), code=True))
    story.extend(_field_block(styles, labels["field_assumptions"], vuln.get("assumptions")))
    code_diff = _strip_code_fence(vuln.get("code_diff"))
    story.extend(_field_block(styles, labels["field_code_diff"], code_diff, code=True))

    remediation = vuln.get("remediation_steps")
    if isinstance(remediation, list):
        remediation = "\n".join(str(step) for step in remediation)
    story.extend(_field_block(styles, labels["field_remediation"], remediation))

    story.append(Spacer(1, 22))
    return story


def _overview_flowables(
    styles: dict[str, ParagraphStyle],
    record: dict[str, Any],
    total: int,
    counts: dict[str, int],
    labels: dict[str, str],
) -> list[Flowable]:
    story: list[Flowable] = [
        _section(styles, labels["executive_summary"]),
        Spacer(1, 16),
        _severity_grid(styles, counts, labels),
        Spacer(1, 10),
        Paragraph(labels["total_findings"].format(total=total), styles["body"]),
    ]
    scan_results = record.get("scan_results")
    if not isinstance(scan_results, dict):
        return story
    summary = scan_results.get("executive_summary")
    if isinstance(summary, str) and summary.strip():
        story.append(Spacer(1, 16))
        story.extend(_markdown_flowables(_strip_leading_heading(summary), styles))
    for label_key, key in (
        ("methodology", "methodology"),
        ("technical_analysis", "technical_analysis"),
        ("recommendations", "recommendations"),
    ):
        value = scan_results.get(key)
        if isinstance(value, str) and value.strip():
            story.append(Spacer(1, 20))
            story.append(_section(styles, labels[label_key]))
            story.append(Spacer(1, 12))
            story.extend(_markdown_flowables(_strip_leading_heading(value), styles))
    return story


def generate_report_pdf(
    run_dir: Path,
    *,
    lang: str = "en",
    translate_prose: bool = True,
) -> bytes:
    """Render a branded, full-detail PDF report for the run at ``run_dir``."""
    norm_lang = normalize_language(lang)
    labels = _labels(norm_lang)

    record = read_run_summary(run_dir)
    vulns = [v for v in read_vulnerabilities(run_dir) if isinstance(v, dict)]
    vulns.sort(key=lambda v: _FINDING_SORT_ORDER.get(_normalize_severity(v.get("severity")), 3))

    if norm_lang == "es":
        record, vulns = translate_run_for_report(
            run_dir,
            record,
            vulns,
            lang=norm_lang,
            use_llm=translate_prose,
        )

    counts = severity_counts(vulns)
    run_name = str(record.get("run_name") or run_dir.name)

    styles = _styles()
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        title=labels["doc_title"],
        author="Hexhound",
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=22 * mm,
        bottomMargin=24 * mm,
    )

    story: list[Flowable] = []
    story.extend(_cover(styles, record, run_name, labels))
    story.extend(_overview_flowables(styles, record, len(vulns), counts, labels))

    story.append(PageBreak())
    story.append(_section(styles, labels["findings"]))
    story.append(Spacer(1, 16))
    if vulns:
        for index, vuln in enumerate(vulns, start=1):
            story.extend(_finding_flowables(styles, index, vuln, labels))
    else:
        story.append(Paragraph(_esc(labels["no_findings"]), styles["body"]))

    doc.build(story, canvasmaker=_canvas_factory(labels["page_footer"]))
    return buffer.getvalue()


def report_filename(run_dir: Path, *, lang: str = "en") -> str:
    """Return a clean download filename for the run's PDF report."""
    norm_lang = normalize_language(lang)
    record = read_run_summary(run_dir)
    raw_name = str(record.get("run_name") or run_dir.name)
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "-", raw_name).strip("-") or "run"
    return f"hexhound-report-{safe_name}-{norm_lang}.pdf"


def generate_password() -> str:
    """Return a >=20 character URL-safe password from a CSPRNG."""
    return secrets.token_urlsafe(16)


def encrypt_pdf(pdf_bytes: bytes, password: str) -> bytes:
    """Encrypt a PDF with AES-256 using ``password`` as the user password."""
    reader = PdfReader(BytesIO(pdf_bytes))
    writer = PdfWriter()
    writer.append(reader)
    writer.encrypt(user_password=password, algorithm="AES-256")
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def build_encrypted_report(run_dir: Path, *, lang: str = "en") -> tuple[bytes, str, str]:
    """Build, encrypt, and name the report. Returns (pdf_bytes, password, filename)."""
    record = read_run_summary(run_dir)
    run_name = str(record.get("run_name") or run_dir.name)
    pdf_bytes = generate_report_pdf(run_dir, lang=lang)
    password = generate_password()
    encrypted = encrypt_pdf(pdf_bytes, password)
    filename = f"hexhound-report-{run_name}.pdf"
    return encrypted, password, filename


__all__ = [
    "build_encrypted_report",
    "encrypt_pdf",
    "generate_password",
    "generate_report_pdf",
    "report_filename",
]
