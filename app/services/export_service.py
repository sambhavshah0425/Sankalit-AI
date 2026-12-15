"""Enterprise export service for Sankalit Intelligence.
Generates professional branded PDF, Word (.docx), and clean Markdown exports
strictly conforming to Sankalit Brand Style Guide Rev 05 (June 2026),
Commercial Proposal Master SKL-INT-CPR-001, and Technical Proposal Master SKL-INT-PRP-001.
"""

import io
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

# ReportLab imports for professional PDF compilation
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    HRFlowable,
    Image as RLImage,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.lib.enums import TA_JUSTIFY, TA_LEFT, TA_RIGHT

# python-docx imports for executive Word exports
import docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from docx.shared import Inches, Pt, RGBColor


# =====================================================================
# SANKALIT BRAND PALETTE & CONSTANTS (STYLE GUIDE REV 05)
# =====================================================================
COLOR_PRIMARY_CHARCOAL = HexColor("#5A5A5A")   # Headings H1-H4 & Table Headers
COLOR_ACCENT_ORANGE = HexColor("#F5A623")       # Accent rules & brand highlights (NEVER heading text)
COLOR_TEXT_BODY = HexColor("#333333")           # Body text Dark Grey
COLOR_LIGHT_BG = HexColor("#F5F5F5")            # Alternating table rows & callouts
COLOR_BORDER_GREY = HexColor("#CCCCCC")         # Table grid borders & dividers
COLOR_MUTED_GREY = HexColor("#777777")          # Metadata & running headers
COLOR_SUCCESS_GREEN = HexColor("#2E7D32")
COLOR_WARNING_AMBER = HexColor("#D97706")

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
BRAND_LOGO_PATH = PROJECT_ROOT / "frontend" / "public" / "sankalit-logo.png"
_CLEAN_LOGO_BYTES: Optional[bytes] = None


def _get_clean_logo_stream() -> Optional[io.BytesIO]:
    """Load the official Sankalit wordmark and whiten near-white JPEG background (#F7F7F7 -> #FFFFFF)
    so no visible grey rectangle appears on white PDF pages.
    """
    global _CLEAN_LOGO_BYTES
    if _CLEAN_LOGO_BYTES is None:
        if not BRAND_LOGO_PATH.exists():
            return None
        try:
            from PIL import Image
            with Image.open(BRAND_LOGO_PATH) as im:
                rgb = im.convert("RGB")
                pixels = rgb.load()
                w, h = rgb.size
                for y in range(h):
                    for x in range(w):
                        r, g, b = pixels[x, y]
                        # Turn near-white grey background (#F7F7F7) to pure white without touching grey circle (~204)
                        if r >= 238 and g >= 238 and b >= 238:
                            pixels[x, y] = (255, 255, 255)
                out_buf = io.BytesIO()
                rgb.save(out_buf, format="PNG")
                _CLEAN_LOGO_BYTES = out_buf.getvalue()
        except Exception:
            _CLEAN_LOGO_BYTES = BRAND_LOGO_PATH.read_bytes()
    return io.BytesIO(_CLEAN_LOGO_BYTES)

_FONTS_REGISTERED = False
FONT_BODY = "Helvetica"
FONT_BODY_BOLD = "Helvetica-Bold"
FONT_BODY_ITALIC = "Helvetica-Oblique"
FONT_MONO = "Courier"
FONT_MONO_BOLD = "Courier-Bold"


def _register_brand_fonts() -> None:
    """Register official Sankalit fonts (Calibri & Consolas) from Windows Fonts with Helvetica fallback."""
    global _FONTS_REGISTERED, FONT_BODY, FONT_BODY_BOLD, FONT_BODY_ITALIC, FONT_MONO, FONT_MONO_BOLD
    if _FONTS_REGISTERED:
        return
    _FONTS_REGISTERED = True

    win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    calibri_reg = win_fonts / "calibri.ttf"
    calibri_bold = win_fonts / "calibrib.ttf"
    calibri_ital = win_fonts / "calibrii.ttf"
    calibri_bi = win_fonts / "calibriz.ttf"
    consola_reg = win_fonts / "consola.ttf"
    consola_bold = win_fonts / "consolab.ttf"

    try:
        if calibri_reg.exists() and calibri_bold.exists():
            pdfmetrics.registerFont(TTFont("Calibri", str(calibri_reg)))
            pdfmetrics.registerFont(TTFont("Calibri-Bold", str(calibri_bold)))
            ital_font = "Calibri-Italic" if calibri_ital.exists() else "Calibri"
            bi_font = "Calibri-BoldItalic" if calibri_bi.exists() else "Calibri-Bold"
            if calibri_ital.exists():
                pdfmetrics.registerFont(TTFont("Calibri-Italic", str(calibri_ital)))
            if calibri_bi.exists():
                pdfmetrics.registerFont(TTFont("Calibri-BoldItalic", str(calibri_bi)))
            registerFontFamily(
                "Calibri",
                normal="Calibri",
                bold="Calibri-Bold",
                italic=ital_font,
                boldItalic=bi_font,
            )
            FONT_BODY = "Calibri"
            FONT_BODY_BOLD = "Calibri-Bold"
            FONT_BODY_ITALIC = ital_font

        if consola_reg.exists():
            pdfmetrics.registerFont(TTFont("Consolas", str(consola_reg)))
            c_bold = "Consolas-Bold" if consola_bold.exists() else "Consolas"
            if consola_bold.exists():
                pdfmetrics.registerFont(TTFont("Consolas-Bold", str(consola_bold)))
            registerFontFamily("Consolas", normal="Consolas", bold=c_bold)
            FONT_MONO = "Consolas"
            FONT_MONO_BOLD = c_bold
    except Exception:
        # Gracefully retain Helvetica/Courier defaults if font loading fails
        pass


# =====================================================================
# PDF TWO-PASS NUMBERED CANVAS (Running Header/Footer with Page X of Y)
# =====================================================================
class NumberedCanvas(canvas.Canvas):
    """Two-pass canvas that accumulates total page count and stamps
    consistent Rev 05 running headers, footers, and page numbers.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_page_decorations(self, page_count: int):
        self.saveState()

        # Running Header on ALL pages (matching SKL-TP-BDD-PRP-001 Style)
        header_title = getattr(self, "_doc_header_title", "Enterprise Knowledge Deliverable")
        doc_ref = getattr(self, "_doc_ref_code", "SKL-INT-RPT-001 | Rev 01")

        self.setFont(FONT_BODY_BOLD, 8)
        self.setFillColor(COLOR_PRIMARY_CHARCOAL)
        self.drawString(54, 800, "SANKALIT CONSULTANT")

        self.setFont(FONT_BODY, 8)
        self.setFillColor(COLOR_PRIMARY_CHARCOAL)
        self.drawCentredString(297.5, 800, header_title[:52])

        self.setFont(FONT_MONO, 8)
        self.setFillColor(COLOR_PRIMARY_CHARCOAL)
        self.drawRightString(541, 800, doc_ref)

        # 1.25pt Orange rule under running header
        self.setStrokeColor(COLOR_ACCENT_ORANGE)
        self.setLineWidth(1.25)
        self.line(54, 791, 541, 791)

        # Running Footer on all pages: 1.25pt Orange rule above footer
        self.setStrokeColor(COLOR_ACCENT_ORANGE)
        self.setLineWidth(1.25)
        self.line(54, 48, 541, 48)

        self.setFont(FONT_BODY_ITALIC, 8)
        self.setFillColor(COLOR_PRIMARY_CHARCOAL)
        self.drawString(54, 36, "Private & Confidential")
        self.setFont(FONT_BODY, 8)
        self.setFillColor(COLOR_PRIMARY_CHARCOAL)
        self.drawRightString(541, 36, f"Page {self._pageNumber} of {page_count}")

        self.restoreState()


# =====================================================================
# MARKDOWN TO HTML/REPORTLAB STRING HELPER
# =====================================================================
def markdown_to_reportlab_html(text: str) -> str:
    """Convert common inline markdown (bold, italic, code, quotes)
    to ReportLab Paragraph-compatible XML tags.
    """
    if not text:
        return ""

    escaped = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(r"__(.+?)__", r"<b>\1</b>", escaped)
    escaped = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<i>\1</i>", escaped)
    escaped = re.sub(r"(?<!_)_(?!_)(.+?)(?<!_)_(?!_)", r"<i>\1</i>", escaped)
    escaped = re.sub(
        r"`([^`]+)`",
        rf'<font face="{FONT_MONO_BOLD}" color="#5A5A5A">\1</font>',
        escaped
    )
    return escaped


def clean_markdown_for_text(text: str) -> str:
    """Strip raw markdown formatting for pure text rendering."""
    if not text:
        return ""
    cleaned = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    cleaned = re.sub(r"\*(.+?)\*", r"\1", cleaned)
    cleaned = re.sub(r"`(.+?)`", r"\1", cleaned)
    cleaned = re.sub(r"^#{1,6}\s*", "", cleaned)
    return cleaned.strip()


def _format_response_mode_label(response_mode: Optional[str]) -> str:
    """Format technical response mode into professional corporate document title."""
    MODE_NAMES = {
        "auto": "ENGINEERING SYNTHESIS",
        "commercial": "COMMERCIAL PROPOSAL (SKL-INT-CPR-001)",
        "commercial_proposal": "COMMERCIAL PROPOSAL (SKL-INT-CPR-001)",
        "technical": "TECHNICAL PROPOSAL (SKL-INT-PRP-001)",
        "technical_proposal": "TECHNICAL PROPOSAL (SKL-INT-PRP-001)",
        "table": "STRUCTURED COMPARISON MATRIX",
        "markdown_table": "STRUCTURED COMPARISON MATRIX",
        "specs": "TECHNICAL SPECIFICATIONS",
        "spec_sheet": "TECHNICAL SPECIFICATIONS",
        "email": "CLIENT COMMUNICATION (SKL-INT-CCT-002)",
        "comparison": "COMPARISON MATRIX",
        "sop": "STANDARD OPERATING PROCEDURE (SKL-INT-OPS-001)",
        "procedure": "STANDARD OPERATING PROCEDURE (SKL-INT-OPS-001)",
        "checklist": "SOP & INSPECTION CHECKLIST (SKL-INT-OPS-001)",
        "boq": "BILL OF QUANTITIES (BOQ) & SCHEDULE OF RATES",
        "schedule_of_rates": "BILL OF QUANTITIES (BOQ) & SCHEDULE OF RATES",
        "sor": "BILL OF QUANTITIES (BOQ) & SCHEDULE OF RATES",
        "executive": "EXECUTIVE BRIEFING",
        "compliance": "COMPLIANCE AUDIT",
    }
    if not response_mode:
        return "OFFICIAL DELIVERABLE"
    return MODE_NAMES.get(response_mode.lower(), response_mode.upper().replace("_", " "))


def _derive_deliverable_title(query: str, content: str, response_mode: Optional[str]) -> str:
    """Produce a clean corporate deliverable title instead of echoing internal quick-action prompts."""
    clean_q = clean_markdown_for_text(query)
    lower_q = clean_q.lower()

    generic_prompts = (
        "convert this response",
        "please restructure the above",
        "draft a client email",
        "please draft a professional client",
        "summarize this response",
        "please summarize the above",
    )
    is_generic = any(lower_q.startswith(p) for p in generic_prompts)

    if not is_generic and clean_q:
        return clean_q[0].upper() + clean_q[1:]

    # Extract subject line if email, or first meaningful heading
    subj_match = re.search(r"(?im)^\*{0,2}Subject(?:\s+Line)?:\*{0,2}\s*(.+)$", content)
    if subj_match:
        return clean_markdown_for_text(subj_match.group(1))

    h_match = re.search(r"(?m)^#{1,3}\s+(.+)$", content)
    if h_match:
        cand = clean_markdown_for_text(h_match.group(1))
        if cand.lower() not in ("executive takeaway", "executive summary", "strategic highlights"):
            return cand

    # Fallback: extract concise lead clause from first non-empty body sentence
    for ln in content.splitlines():
        s = clean_markdown_for_text(ln).lstrip("•-*0123456789. ").strip()
        if not s or s.lower().rstrip(":") in ("executive takeaway", "strategic highlights", "operational & commercial impact", "takeaway"):
            continue
        snippet = re.split(r"[.,;:]", s)[0].strip()
        if 12 <= len(snippet) <= 72:
            return snippet

    mode_key = (response_mode or "").lower()
    if mode_key == "email":
        return "Client Technical Communication"
    if mode_key in ("table", "markdown_table", "comparison"):
        return "Structured Technical Analysis"
    if mode_key in ("executive", "summary"):
        return "Sankalit Enterprise Engineering Brief"
    return "Technical Knowledge Deliverable"


def _compute_smart_col_widths(parsed_rows: List[List[str]], total_width: float = 487.0) -> List[float]:
    """Allocate proportional column widths based on cell text length so wide narrative columns get more room."""
    num_cols = max(len(r) for r in parsed_rows)
    if num_cols <= 1:
        return [total_width]

    col_weights = []
    for c_idx in range(num_cols):
        lengths = []
        for r_idx, row in enumerate(parsed_rows):
            if c_idx < len(row):
                txt = clean_markdown_for_text(row[c_idx])
                # Cap header bias, measure actual body length primarily
                lengths.append(len(txt) if r_idx > 0 else min(len(txt), 24))
        avg_len = (sum(lengths) / max(len(lengths), 1)) if lengths else 10
        max_len = max(lengths) if lengths else 10
        weight = max(14.0, (0.65 * avg_len + 0.35 * max_len))
        col_weights.append(weight)

    total_weight = sum(col_weights) or 1.0
    raw_widths = [total_width * (w / total_weight) for w in col_weights]

    # Enforce sensible minimum width (70pt) without exceeding total_width
    min_w = min(74.0, total_width / num_cols * 0.75)
    adjusted = [max(min_w, w) for w in raw_widths]
    scale = total_width / sum(adjusted)
    return [w * scale for w in adjusted]


# =====================================================================
# 1. PROFESSIONAL PDF EXPORT GENERATOR (STYLE GUIDE REV 05)
# =====================================================================
def _format_doc_banner_type(response_mode: Optional[str]) -> str:
    """Return large uppercase banner heading matching SKL-TP-BDD-PRP-001 cover typography."""
    BANNER_MAP = {
        "auto": "TECHNICAL BRIEFING",
        "commercial": "COMMERCIAL PROPOSAL",
        "commercial_proposal": "COMMERCIAL PROPOSAL",
        "technical": "TECHNICAL PROPOSAL",
        "technical_proposal": "TECHNICAL PROPOSAL",
        "table": "TECHNICAL MATRIX",
        "markdown_table": "TECHNICAL MATRIX",
        "specs": "TECHNICAL SPECIFICATIONS",
        "spec_sheet": "TECHNICAL SPECIFICATIONS",
        "email": "CLIENT COMMUNICATION",
        "comparison": "COMPARISON MATRIX",
        "sop": "STANDARD OPERATING PROCEDURE",
        "procedure": "STANDARD OPERATING PROCEDURE",
        "checklist": "INSPECTION CHECKLIST",
        "boq": "BILL OF QUANTITIES",
        "schedule_of_rates": "SCHEDULE OF RATES",
        "sor": "SCHEDULE OF RATES",
        "executive": "EXECUTIVE BRIEFING",
        "compliance": "COMPLIANCE AUDIT",
    }
    if not response_mode:
        return "TECHNICAL BRIEFING"
    return BANNER_MAP.get(response_mode.lower(), response_mode.upper().replace("_", " "))


def _resolve_doc_ref(response_mode: Optional[str]) -> str:
    """Resolve authentic Sankalit document reference code based on deliverable mode."""
    REF_MAP = {
        "commercial": "SKL-INT-CPR-001",
        "commercial_proposal": "SKL-INT-CPR-001",
        "technical": "SKL-INT-PRP-001",
        "technical_proposal": "SKL-INT-PRP-001",
        "email": "SKL-INT-CCT-002",
        "sop": "SKL-INT-OPS-001",
        "procedure": "SKL-INT-OPS-001",
        "checklist": "SKL-INT-OPS-001",
        "boq": "SKL-INT-BOQ-001",
    }
    return REF_MAP.get((response_mode or "").lower(), "SKL-INT-RPT-001")


def generate_pdf_export(
    query: str,
    content: str,
    sources: Optional[List[Dict[str, Any]]] = None,
    grounding: Optional[Dict[str, Any]] = None,
    user_info: Optional[Dict[str, Any]] = None,
    response_mode: Optional[str] = None,
    include_sources: bool = False
) -> bytes:
    """Generate an authoritative branded PDF report strictly matching Sankalit's
    official SKL-TP-BDD-PRP-001 layout and Brand Style Guide Rev 05 standards.
    """
    _register_brand_fonts()

    buffer = io.BytesIO()
    deliverable_title = _derive_deliverable_title(query, content, response_mode)
    banner_type = _format_doc_banner_type(response_mode)
    doc_ref_code = _resolve_doc_ref(response_mode)

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=54,
        rightMargin=54,
        topMargin=68,
        bottomMargin=62,
        title=f"Sankalit Consultant - {deliverable_title[:50]}",
        author="Sankalit Consultant"
    )

    styles = getSampleStyleSheet()

    # Typography Hierarchy matching SKL-TP-BDD-PRP-001
    style_logo_disciplines = ParagraphStyle(
        "LogoDisciplines",
        parent=styles["Normal"],
        fontName=FONT_BODY,
        fontSize=6.8,
        leading=9.2,
        textColor=COLOR_PRIMARY_CHARCOAL,
    )

    style_masthead_desc = ParagraphStyle(
        "MastheadDesc",
        parent=styles["Normal"],
        fontName=FONT_BODY,
        fontSize=10.5,
        leading=14,
        textColor=COLOR_PRIMARY_CHARCOAL,
        spaceBefore=10,
        spaceAfter=2,
    )

    style_masthead_hubs = ParagraphStyle(
        "MastheadHubs",
        parent=styles["Normal"],
        fontName=FONT_BODY_ITALIC,
        fontSize=9.8,
        leading=13.5,
        textColor=COLOR_PRIMARY_CHARCOAL,
        spaceAfter=2,
    )

    style_masthead_tagline = ParagraphStyle(
        "MastheadTagline",
        parent=styles["Normal"],
        fontName=FONT_BODY_ITALIC,
        fontSize=9.8,
        leading=13.5,
        textColor=HexColor("#E8820C"),
        spaceAfter=18,
    )

    style_banner_type = ParagraphStyle(
        "BannerType",
        parent=styles["Normal"],
        fontName=FONT_BODY_BOLD,
        fontSize=26,
        leading=30,
        textColor=COLOR_PRIMARY_CHARCOAL,
        spaceAfter=5,
    )

    style_doc_title = ParagraphStyle(
        "DocTitle",
        parent=styles["Normal"],
        fontName=FONT_BODY_BOLD,
        fontSize=13.5,
        leading=18,
        textColor=COLOR_ACCENT_ORANGE,
        spaceAfter=5,
    )

    style_doc_subcontext = ParagraphStyle(
        "DocSubcontext",
        parent=styles["Normal"],
        fontName=FONT_BODY,
        fontSize=10.5,
        leading=14,
        textColor=COLOR_PRIMARY_CHARCOAL,
        spaceAfter=18,
    )

    style_meta_label = ParagraphStyle(
        "MetaLabel",
        parent=styles["Normal"],
        fontName=FONT_BODY_BOLD,
        fontSize=9.5,
        leading=13,
        textColor=COLOR_TEXT_BODY
    )

    style_meta_val = ParagraphStyle(
        "MetaVal",
        parent=styles["Normal"],
        fontName=FONT_BODY,
        fontSize=9.5,
        leading=13,
        textColor=COLOR_TEXT_BODY
    )

    style_meta_code = ParagraphStyle(
        "MetaCode",
        parent=styles["Normal"],
        fontName=FONT_MONO,
        fontSize=9.5,
        leading=13,
        textColor=COLOR_TEXT_BODY
    )

    style_table_header = ParagraphStyle(
        "TableHeader",
        parent=styles["Normal"],
        fontName=FONT_BODY_BOLD,
        fontSize=10,
        leading=13,
        textColor=HexColor("#FFFFFF")
    )

    style_table_body = ParagraphStyle(
        "TableBody",
        parent=styles["Normal"],
        fontName=FONT_BODY,
        fontSize=10,
        leading=13.5,
        textColor=COLOR_TEXT_BODY
    )

    style_h1 = ParagraphStyle(
        "Heading1_Custom",
        parent=styles["Normal"],
        fontName=FONT_BODY_BOLD,
        fontSize=13.5,
        leading=17.5,
        textColor=COLOR_PRIMARY_CHARCOAL,
        spaceBefore=16,
        spaceAfter=8,
        keepWithNext=True
    )

    style_h2 = ParagraphStyle(
        "Heading2_Custom",
        parent=styles["Normal"],
        fontName=FONT_BODY_BOLD,
        fontSize=11.5,
        leading=15,
        textColor=COLOR_PRIMARY_CHARCOAL,
        spaceBefore=12,
        spaceAfter=6,
        keepWithNext=True
    )

    style_h3 = ParagraphStyle(
        "Heading3_Custom",
        parent=styles["Normal"],
        fontName=FONT_BODY_BOLD,
        fontSize=10.5,
        leading=14,
        textColor=COLOR_TEXT_BODY,
        spaceBefore=10,
        spaceAfter=4,
        keepWithNext=True
    )

    style_body = ParagraphStyle(
        "Body_Custom",
        parent=styles["Normal"],
        fontName=FONT_BODY,
        fontSize=10.5,
        leading=15,
        alignment=TA_JUSTIFY,
        textColor=COLOR_TEXT_BODY,
        spaceBefore=2,
        spaceAfter=6
    )

    style_bullet = ParagraphStyle(
        "Bullet_Custom",
        parent=styles["Normal"],
        fontName=FONT_BODY,
        fontSize=10.5,
        leading=15,
        alignment=TA_JUSTIFY,
        textColor=COLOR_TEXT_BODY,
        leftIndent=22,
        firstLineIndent=-12,
        spaceBefore=2,
        spaceAfter=5
    )

    style_citation_title = ParagraphStyle(
        "CiteTitle",
        parent=styles["Normal"],
        fontName=FONT_BODY_BOLD,
        fontSize=9,
        leading=12.5,
        textColor=COLOR_PRIMARY_CHARCOAL
    )

    style_citation_meta = ParagraphStyle(
        "CiteMeta",
        parent=styles["Normal"],
        fontName=FONT_MONO,
        fontSize=8,
        leading=10.5,
        textColor=COLOR_MUTED_GREY
    )

    style_citation_excerpt = ParagraphStyle(
        "CiteExcerpt",
        parent=styles["Normal"],
        fontName=FONT_BODY_ITALIC,
        fontSize=8.5,
        leading=12.5,
        textColor=COLOR_TEXT_BODY
    )

    story = []

    # Official Logo Block matching Page 1 of SKL-TP-BDD-PRP-001 (pure white background)
    logo_stream = _get_clean_logo_stream()
    if logo_stream is not None:
        # Original logo is 688x99 (~6.95:1) -> 178pt x 25.6pt aligns cleanly with the discipline lockup width
        story.append(RLImage(logo_stream, width=178, height=25.6, hAlign="LEFT"))
    else:
        story.append(Paragraph("<b>SANKALIT</b>", style_banner_type))

    story.append(Spacer(1, 2))
    story.append(
        Paragraph(
            "ACOUSTIC &nbsp;|&nbsp; AIRPORT SYSTEMS &nbsp;|&nbsp; IT &nbsp;|&nbsp; LIGHTING &nbsp;|&nbsp; MEP<br/>"
            "MUMBAI &nbsp;|&nbsp; GURUGRAM &nbsp;|&nbsp; HYDERABAD &nbsp;|&nbsp; DUBAI",
            style_logo_disciplines,
        )
    )
    story.append(Paragraph("Multi-Discipline Technology &amp; Engineering Design Consultancy", style_masthead_desc))
    story.append(Paragraph("Mumbai &middot; Gurugram &middot; Hyderabad &middot; Dubai", style_masthead_hubs))
    story.append(Paragraph("It's all about Integration.", style_masthead_tagline))

    # Cover / Deliverable Banner Title + Orange Subtitle (exact SKL-TP-BDD-PRP-001 hierarchy)
    story.append(Paragraph(banner_type, style_banner_type))
    story.append(Paragraph(markdown_to_reportlab_html(deliverable_title), style_doc_title))
    story.append(Paragraph("Sankalit Consultant &middot; Enterprise Knowledge Deliverable", style_doc_subcontext))

    # Clean 2-Column Document Control Table matching SKL-TP-BDD-PRP-001 Page 1
    now_str = datetime.now().strftime("%d %B %Y")
    actor_name = "Sankalit Administrator"
    if user_info:
        actor_name = user_info.get("full_name") or user_info.get("username") or actor_name

    mode_label = _format_response_mode_label(response_mode)

    meta_table_data = [
        [Paragraph("Deliverable", style_meta_label), Paragraph(markdown_to_reportlab_html(deliverable_title), style_meta_val)],
        [Paragraph("Deliverable Type", style_meta_label), Paragraph(mode_label.title(), style_meta_val)],
        [Paragraph("Document Ref.", style_meta_label), Paragraph(doc_ref_code, style_meta_code)],
        [Paragraph("Revision", style_meta_label), Paragraph("Rev 01", style_meta_val)],
        [Paragraph("Date", style_meta_label), Paragraph(now_str, style_meta_val)],
        [Paragraph("Prepared for", style_meta_label), Paragraph(actor_name, style_meta_val)],
        [Paragraph("Classification", style_meta_label), Paragraph("Private &amp; Confidential", style_meta_val)],
    ]

    meta_table = Table(meta_table_data, colWidths=[142, 345])
    meta_table.setStyle(
        TableStyle([
            ("ROWBACKGROUNDS", (0, 0), (-1, -1), [HexColor("#FFFFFF"), COLOR_LIGHT_BG]),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("BOX", (0, 0), (-1, -1), 0.5, COLOR_BORDER_GREY),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, COLOR_BORDER_GREY),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ])
    )
    story.append(meta_table)
    # Dedicated Cover Page (Page 1) matching SKL-TP-BDD-PRP-001 layout; body begins cleanly on Page 2
    story.append(PageBreak())

    trimmed_content = content.strip()

    # Contextual Section Heading (skip if content already begins with a Markdown heading)
    if not re.match(r"^#{1,3}\s+", trimmed_content):
        mode_key = (response_mode or "").lower()
        section_heading = {
            "email": "Client communication",
            "table": "Structured technical analysis",
            "markdown_table": "Structured technical analysis",
            "executive": "Executive summary",
            "comparison": "Technical comparison",
        }.get(mode_key, "Technical analysis")
        story.append(Paragraph(section_heading, style_h1))

    lines = trimmed_content.split("\n")
    in_table_buffer = []

    def flush_pdf_table(tbl_lines: List[str]):
        if not tbl_lines:
            return
        parsed_rows = []
        for tl in tbl_lines:
            cells = [c.strip() for c in tl.strip().strip("|").split("|")]
            if all(set(c) <= set("-: ") for c in cells):
                continue
            parsed_rows.append(cells)
        if len(parsed_rows) >= 2:
            num_cols = max(len(r) for r in parsed_rows)
            col_widths = _compute_smart_col_widths(parsed_rows, total_width=487.0)
            table_flow_data = []
            for r_idx, row in enumerate(parsed_rows):
                row_flow = []
                for cell in row:
                    if r_idx == 0:
                        clean_hdr = re.sub(r"(\w)/(\w)", r"\1 / \2", cell.rstrip(":").strip())
                        p = Paragraph(markdown_to_reportlab_html(clean_hdr), style_table_header)
                    else:
                        clean_cell = re.sub(r"(\w)/(\w)", r"\1 / \2", cell)
                        p = Paragraph(markdown_to_reportlab_html(clean_cell), style_table_body)
                    row_flow.append(p)
                while len(row_flow) < num_cols:
                    row_flow.append(Paragraph("", style_table_body))
                table_flow_data.append(row_flow)

            t = Table(table_flow_data, colWidths=col_widths, repeatRows=1)
            t.setStyle(
                TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), COLOR_PRIMARY_CHARCOAL),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [HexColor("#FFFFFF"), COLOR_LIGHT_BG]),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("BOX", (0, 0), (-1, -1), 0.5, COLOR_BORDER_GREY),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, COLOR_BORDER_GREY),
                    ("LINEAFTER", (0, 0), (-2, 0), 0.5, HexColor("#888888")),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ])
            )
            story.append(Spacer(1, 8))
            story.append(t)
            story.append(Spacer(1, 8))

    for line in lines:
        s_line = line.strip()
        if s_line.startswith("|") and s_line.endswith("|"):
            in_table_buffer.append(s_line)
            continue
        elif in_table_buffer:
            flush_pdf_table(in_table_buffer)
            in_table_buffer = []

        if not s_line:
            story.append(Spacer(1, 4))
            continue

        if s_line.startswith("#### "):
            story.append(Paragraph(markdown_to_reportlab_html(s_line[5:]), style_h3))
        elif s_line.startswith("### "):
            story.append(Paragraph(markdown_to_reportlab_html(s_line[4:]), style_h2))
        elif s_line.startswith("## "):
            story.append(Paragraph(markdown_to_reportlab_html(s_line[3:]), style_h1))
        elif s_line.startswith("# "):
            story.append(Paragraph(markdown_to_reportlab_html(s_line[2:]), style_h1))
        elif s_line.startswith("- ") or s_line.startswith("* "):
            formatted_bullet = f'<font color="#E8820C">&bull;</font>&nbsp;&nbsp;{markdown_to_reportlab_html(s_line[2:].strip())}'
            story.append(Paragraph(formatted_bullet, style_bullet))
        elif re.match(r"^\d+\.\s", s_line):
            match = re.match(r"^(\d+\.)\s*(.*)", s_line)
            num_prefix = match.group(1) if match else "1."
            body_text = match.group(2) if match else s_line
            formatted_item = f"<b>{num_prefix}</b>&nbsp;&nbsp;{markdown_to_reportlab_html(body_text)}"
            story.append(Paragraph(formatted_item, style_bullet))
        else:
            story.append(Paragraph(markdown_to_reportlab_html(s_line), style_body))

    if in_table_buffer:
        flush_pdf_table(in_table_buffer)

    # Citations Appendix (Only included if explicitly requested)
    if include_sources and sources and len(sources) > 0:
        story.append(Spacer(1, 14))
        story.append(KeepTogether([
            HRFlowable(width="100%", thickness=1.0, color=COLOR_ACCENT_ORANGE, spaceBefore=6, spaceAfter=10),
            Paragraph("Appendix: Retrieved Company Source Citations", style_h1),
            Paragraph(
                "The statements in this deliverable were synthesized strictly from the following verified company passages:",
                style_meta_val
            ),
            Spacer(1, 6)
        ]))

        for idx, src in enumerate(sources, start=1):
            fname = src.get("filename") or f"Document #{src.get('document_id', idx)}"
            chunk_idx = src.get("chunk_index", 0)
            score_pct = int(src.get("similarity", 0) * 100) if src.get("similarity") else 0
            method = (src.get("retrieval_method") or "hybrid").upper()

            header_p = Paragraph(f"<b>[{idx}] {fname}</b> (Chunk {chunk_idx})", style_citation_title)
            meta_p = Paragraph(f"Relevance: {score_pct}% | Search: {method}", style_citation_meta)

            excerpt_raw = src.get("content") or src.get("text") or ""
            excerpt_cleaned = excerpt_raw.strip().replace("\n", " ")
            if len(excerpt_cleaned) > 260:
                excerpt_cleaned = excerpt_cleaned[:260] + "..."
            excerpt_p = Paragraph(f'"{markdown_to_reportlab_html(excerpt_cleaned)}"', style_citation_excerpt)

            box_table = Table([[header_p], [meta_p], [excerpt_p]], colWidths=[487])
            box_table.setStyle(
                TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), HexColor("#F5F5F5")),
                    ("LINELEFT", (0, 0), (0, -1), 3, COLOR_ACCENT_ORANGE),
                    ("BOX", (0, 0), (-1, -1), 0.5, COLOR_BORDER_GREY),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ])
            )
            story.append(box_table)
            story.append(Spacer(1, 5))

    def _build_canvas(*args, **kwargs):
        c = NumberedCanvas(*args, **kwargs)
        c._doc_header_title = deliverable_title
        c._doc_ref_code = f"{doc_ref_code} | Rev 01"
        return c

    doc.build(story, canvasmaker=_build_canvas)
    return buffer.getvalue()


# =====================================================================
# 2. EXECUTIVE WORD (.DOCX) EXPORT GENERATOR (STYLE GUIDE REV 05)
# =====================================================================
def _set_cell_shading(cell, color_hex: str):
    """Set background color of a Word table cell."""
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{color_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shd)


def _set_table_borders(table, color="CCCCCC", sz="4", val="single"):
    """Apply clean 0.5pt silver borders to a Word table."""
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:bottom w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:left w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:right w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:insideH w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:insideV w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'</w:tblBorders>'
    )
    tblPr.append(borders)


def _set_table_no_borders(table):
    """Remove all borders from a layout table (header/footer/cover lockup)."""
    _set_table_borders(table, color="auto", sz="0", val="none")


def _set_paragraph_orange_rule(paragraph, edge: str = "bottom", color: str = "F5A623", sz: str = "10"):
    """Attach a 1.25pt Sankalit Accent Orange horizontal rule to a paragraph."""
    pPr = paragraph._p.get_or_add_pPr()
    pBdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}>'
        f'<w:{edge} w:val="single" w:sz="{sz}" w:space="4" w:color="{color}"/>'
        f'</w:pBdr>'
    )
    pPr.append(pBdr)


def _add_word_field(paragraph, field_name: str, font_size: int = 8, color: RGBColor = RGBColor(0x5A, 0x5A, 0x5A)):
    """Insert an OOXML dynamic Word field (PAGE / NUMPAGES) inside a paragraph."""
    fld = parse_xml(
        f'<w:fldSimple {nsdecls("w")} w:instr=" {field_name} ">'
        f'<w:r><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/>'
        f'<w:sz w:val="{font_size * 2}"/></w:rPr><w:t>1</w:t></w:r>'
        f'</w:fldSimple>'
    )
    paragraph._p.append(fld)


def _apply_docx_brand_chrome(
    document: docx.Document,
    deliverable_title: str,
    doc_ref_code: str,
    user_info: Optional[Dict[str, Any]],
    response_mode: Optional[str],
) -> None:
    """Configure 0.75in margins, 3-zone Charcoal running header + orange rule,
    Private & Confidential + Page X of Y footer, and Page 1 Cover Sheet matching SKL-TP-BDD-PRP-001.
    """
    banner_type = _format_doc_banner_type(response_mode)
    full_ref = f"{doc_ref_code} | Rev 01"
    charcoal = RGBColor(0x5A, 0x5A, 0x5A)
    orange = RGBColor(0xF5, 0xA6, 0x23)
    deep_orange = RGBColor(0xE8, 0x82, 0x0C)
    body_grey = RGBColor(0x33, 0x33, 0x33)

    # Set Normal style to Calibri 10pt Dark Grey
    normal_style = document.styles["Normal"]
    normal_style.font.name = "Calibri"
    normal_style.font.size = Pt(10)
    normal_style.font.color.rgb = body_grey

    for section in document.sections:
        section.top_margin = Inches(0.85)
        section.bottom_margin = Inches(0.75)
        section.left_margin = Inches(0.75)
        section.right_margin = Inches(0.75)
        section.header_distance = Inches(0.35)
        section.footer_distance = Inches(0.35)

        # 3-Zone Running Header on ALL pages (7.0 in usable width on Letter/A4 ~6.77-7.0 in)
        header = section.header
        for p in list(header.paragraphs):
            p.text = ""
        hdr_tbl = header.add_table(rows=1, cols=3, width=Inches(6.8))
        hdr_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_no_borders(hdr_tbl)
        widths = [Inches(1.8), Inches(3.2), Inches(1.8)]
        for i, w in enumerate(widths):
            hdr_tbl.columns[i].width = w
            hdr_tbl.rows[0].cells[i].width = w

        p_left = hdr_tbl.rows[0].cells[0].paragraphs[0]
        p_left.alignment = WD_ALIGN_PARAGRAPH.LEFT
        r_l = p_left.add_run("SANKALIT CONSULTANT")
        r_l.font.name = "Calibri"
        r_l.font.size = Pt(8)
        r_l.font.bold = True
        r_l.font.color.rgb = charcoal

        p_mid = hdr_tbl.rows[0].cells[1].paragraphs[0]
        p_mid.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_m = p_mid.add_run(deliverable_title[:52])
        r_m.font.name = "Calibri"
        r_m.font.size = Pt(8)
        r_m.font.color.rgb = charcoal

        p_right = hdr_tbl.rows[0].cells[2].paragraphs[0]
        p_right.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        r_r = p_right.add_run(full_ref)
        r_r.font.name = "Consolas"
        r_r.font.size = Pt(8)
        r_r.font.color.rgb = charcoal

        # Orange bottom rule below header table
        hdr_rule_p = header.add_paragraph()
        hdr_rule_p.paragraph_format.space_before = Pt(0)
        hdr_rule_p.paragraph_format.space_after = Pt(2)
        _set_paragraph_orange_rule(hdr_rule_p, edge="bottom")

        # Running Footer: Orange top rule + Private & Confidential left + Page X of Y right
        footer = section.footer
        for p in list(footer.paragraphs):
            p.text = ""
        ftr_rule_p = footer.paragraphs[0]
        ftr_rule_p.paragraph_format.space_before = Pt(0)
        ftr_rule_p.paragraph_format.space_after = Pt(2)
        _set_paragraph_orange_rule(ftr_rule_p, edge="top")

        ftr_tbl = footer.add_table(rows=1, cols=2, width=Inches(6.8))
        ftr_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_no_borders(ftr_tbl)
        ftr_tbl.columns[0].width = Inches(3.8)
        ftr_tbl.columns[1].width = Inches(3.0)
        ftr_tbl.rows[0].cells[0].width = Inches(3.8)
        ftr_tbl.rows[0].cells[1].width = Inches(3.0)

        fp_left = ftr_tbl.rows[0].cells[0].paragraphs[0]
        fp_left.alignment = WD_ALIGN_PARAGRAPH.LEFT
        fr_l = fp_left.add_run("Private & Confidential")
        fr_l.font.name = "Calibri"
        fr_l.font.size = Pt(8)
        fr_l.font.italic = True
        fr_l.font.color.rgb = charcoal

        fp_right = ftr_tbl.rows[0].cells[1].paragraphs[0]
        fp_right.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        fr_p1 = fp_right.add_run("Page ")
        fr_p1.font.name = "Calibri"
        fr_p1.font.size = Pt(8)
        fr_p1.font.color.rgb = charcoal
        _add_word_field(fp_right, "PAGE")
        fr_p2 = fp_right.add_run(" of ")
        fr_p2.font.name = "Calibri"
        fr_p2.font.size = Pt(8)
        fr_p2.font.color.rgb = charcoal
        _add_word_field(fp_right, "NUMPAGES")

    # PAGE 1 COVER SHEET: Logo + Disciplines Lockup
    logo_stream = _get_clean_logo_stream()
    cover_tbl = document.add_table(rows=1, cols=2)
    cover_tbl.alignment = WD_TABLE_ALIGNMENT.LEFT
    _set_table_no_borders(cover_tbl)
    cover_tbl.columns[0].width = Inches(2.65)
    cover_tbl.columns[1].width = Inches(4.15)
    cover_tbl.rows[0].cells[0].width = Inches(2.65)
    cover_tbl.rows[0].cells[1].width = Inches(4.15)

    p_logo = cover_tbl.rows[0].cells[0].paragraphs[0]
    p_logo.paragraph_format.space_before = Pt(0)
    p_logo.paragraph_format.space_after = Pt(0)
    if logo_stream:
        p_logo.add_run().add_picture(logo_stream, width=Inches(2.45))
    else:
        r_fallback = p_logo.add_run("SANKALIT CONSULTANT")
        r_fallback.font.name = "Calibri"
        r_fallback.font.size = Pt(16)
        r_fallback.font.bold = True
        r_fallback.font.color.rgb = charcoal

    p_disc = cover_tbl.rows[0].cells[1].paragraphs[0]
    p_disc.paragraph_format.space_before = Pt(4)
    p_disc.paragraph_format.line_spacing = 1.05
    r_disc = p_disc.add_run(
        "Architecture | Structure | Acoustics | Audio Visual\n"
        "IT | HVAC | PHE | Fire Fighting | Electrical | Security\n"
        "Lighting | Vertical Transportation | Airport Systems\n"
        "BMS | IBMS | ELV | Master Planning"
    )
    r_disc.font.name = "Calibri"
    r_disc.font.size = Pt(7.5)
    r_disc.font.color.rgb = charcoal

    p_desc = document.add_paragraph()
    p_desc.paragraph_format.space_before = Pt(12)
    p_desc.paragraph_format.space_after = Pt(2)
    r_desc = p_desc.add_run(
        "Sankalit Consultant provides end-to-end engineering design across BIM, CAD, MEPF, "
        "Acoustics, ELV, IT & AV systems for mission-critical infrastructure."
    )
    r_desc.font.name = "Calibri"
    r_desc.font.size = Pt(10.5)
    r_desc.font.color.rgb = body_grey

    p_hubs = document.add_paragraph()
    p_hubs.paragraph_format.space_before = Pt(0)
    p_hubs.paragraph_format.space_after = Pt(2)
    r_hubs = p_hubs.add_run("Strategic Integration Hubs: Delhi | Bangalore | Ahmedabad | Mumbai | Kolkata")
    r_hubs.font.name = "Calibri"
    r_hubs.font.size = Pt(10)
    r_hubs.font.italic = True
    r_hubs.font.color.rgb = charcoal

    p_tag = document.add_paragraph()
    p_tag.paragraph_format.space_before = Pt(0)
    p_tag.paragraph_format.space_after = Pt(22)
    r_tag = p_tag.add_run("It's all about Integration.")
    r_tag.font.name = "Calibri"
    r_tag.font.size = Pt(10)
    r_tag.font.italic = True
    r_tag.font.color.rgb = deep_orange

    p_banner = document.add_paragraph()
    p_banner.paragraph_format.space_before = Pt(6)
    p_banner.paragraph_format.space_after = Pt(4)
    r_banner = p_banner.add_run(banner_type)
    r_banner.font.name = "Calibri"
    r_banner.font.size = Pt(26)
    r_banner.font.bold = True
    r_banner.font.color.rgb = charcoal

    p_sub = document.add_paragraph()
    p_sub.paragraph_format.space_before = Pt(0)
    p_sub.paragraph_format.space_after = Pt(4)
    r_sub = p_sub.add_run(deliverable_title[:95])
    r_sub.font.name = "Calibri"
    r_sub.font.size = Pt(13.5)
    r_sub.font.bold = True
    r_sub.font.color.rgb = orange

    p_ctx = document.add_paragraph()
    p_ctx.paragraph_format.space_before = Pt(0)
    p_ctx.paragraph_format.space_after = Pt(18)
    r_ctx = p_ctx.add_run(f"Verified Enterprise Intelligence Deliverable — {_format_response_mode_label(response_mode)}")
    r_ctx.font.name = "Calibri"
    r_ctx.font.size = Pt(10.5)
    r_ctx.font.color.rgb = charcoal

    # 2-Column Document Control Block matching SKL-TP-BDD-PRP-001 Page 1
    doc_date = datetime.now().strftime("%d %B %Y")
    author_name = (user_info or {}).get("full_name") or (user_info or {}).get("username") or "Sankalit Engineering Team"
    meta_rows = [
        ("Document Reference", full_ref),
        ("Date", doc_date),
        ("Prepared By", f"{author_name} (Sankalit Consultant)"),
        ("Format Category", _format_response_mode_label(response_mode)),
        ("Confidentiality", "Private & Confidential"),
    ]
    meta_tbl = document.add_table(rows=len(meta_rows), cols=2)
    meta_tbl.alignment = WD_TABLE_ALIGNMENT.LEFT
    _set_table_borders(meta_tbl, color="CCCCCC", sz="4")
    for r_idx, (k, v) in enumerate(meta_rows):
        row = meta_tbl.rows[r_idx]
        row.cells[0].width = Inches(1.9)
        row.cells[1].width = Inches(4.9)
        bg = "F5F5F5" if r_idx % 2 == 1 else "FFFFFF"
        _set_cell_shading(row.cells[0], bg)
        _set_cell_shading(row.cells[1], bg)
        p0 = row.cells[0].paragraphs[0]
        p0.paragraph_format.space_before = Pt(3)
        p0.paragraph_format.space_after = Pt(3)
        rk = p0.add_run(k)
        rk.font.name = "Calibri"
        rk.font.size = Pt(10)
        rk.font.bold = True
        rk.font.color.rgb = body_grey

        p1 = row.cells[1].paragraphs[0]
        p1.paragraph_format.space_before = Pt(3)
        p1.paragraph_format.space_after = Pt(3)
        rv = p1.add_run(v)
        rv.font.name = "Calibri"
        rv.font.size = Pt(10)
        rv.font.color.rgb = body_grey

    # Dedicated Page 1 Cover Sheet ends cleanly -> Body starts on Page 2
    document.add_page_break()


def generate_docx_export(
    query: str,
    content: str,
    sources: Optional[List[Dict[str, Any]]] = None,
    grounding: Optional[Dict[str, Any]] = None,
    user_info: Optional[Dict[str, Any]] = None,
    response_mode: Optional[str] = None,
    include_sources: bool = False
) -> bytes:
    """Generate an executive Word document (.docx) strictly conforming
    to Sankalit Brand Style Guide Rev 05 typography, colors, and layout.
    """
    document = docx.Document()

    deliverable_title = _derive_deliverable_title(query, content, response_mode)
    doc_ref_code = _resolve_doc_ref(response_mode)
    _apply_docx_brand_chrome(
        document=document,
        deliverable_title=deliverable_title,
        doc_ref_code=doc_ref_code,
        user_info=user_info,
        response_mode=response_mode,
    )

    # 5. Content Parsing & Section Generation (Starts cleanly on Page 2)
    h1 = document.add_paragraph()
    h1.paragraph_format.space_before = Pt(4)
    h1.paragraph_format.space_after = Pt(8)
    h1_run = h1.add_run("Executive Response & Technical Synthesis")
    h1_run.font.name = "Calibri"
    h1_run.font.size = Pt(14)
    h1_run.font.bold = True
    h1_run.font.color.rgb = RGBColor(0x5A, 0x5A, 0x5A)

    lines = content.split("\n")
    table_lines_buf = []

    def flush_docx_table(t_lines: List[str]):
        if not t_lines:
            return
        parsed_rows = []
        for tl in t_lines:
            cells = [c.strip() for c in tl.strip().strip("|").split("|")]
            if all(set(c) <= set("-: ") for c in cells):
                continue
            parsed_rows.append(cells)
        if len(parsed_rows) >= 2:
            num_cols = max(len(r) for r in parsed_rows)
            tbl = document.add_table(rows=len(parsed_rows), cols=num_cols)
            tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            _set_table_borders(tbl, color="CCCCCC", sz="4")

            for r_idx, row in enumerate(parsed_rows):
                for c_idx, cell_text in enumerate(row):
                    cell = tbl.cell(r_idx, c_idx)
                    p = cell.paragraphs[0]
                    p.paragraph_format.space_before = Pt(3)
                    p.paragraph_format.space_after = Pt(3)
                    run = p.add_run(clean_markdown_for_text(cell_text))
                    run.font.name = "Calibri"

                    if r_idx == 0:
                        _set_cell_shading(cell, "5A5A5A")
                        run.font.size = Pt(9.5)
                        run.font.bold = True
                        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
                    else:
                        if r_idx % 2 == 1:
                            _set_cell_shading(cell, "FFFFFF")
                        else:
                            _set_cell_shading(cell, "F5F5F5")
                        run.font.size = Pt(9)
                        run.font.color.rgb = RGBColor(0x33, 0x33, 0x33)

            document.add_paragraph()

    for line in lines:
        s_line = line.strip()
        if s_line.startswith("|") and s_line.endswith("|"):
            table_lines_buf.append(s_line)
            continue
        elif table_lines_buf:
            flush_docx_table(table_lines_buf)
            table_lines_buf = []

        if not s_line:
            continue

        if s_line.startswith("### "):
            hp = document.add_paragraph()
            hp.paragraph_format.space_before = Pt(12)
            hp.paragraph_format.space_after = Pt(4)
            hr = hp.add_run(clean_markdown_for_text(s_line[4:]))
            hr.font.name = "Calibri"
            hr.font.size = Pt(11)
            hr.font.bold = True
            hr.font.color.rgb = RGBColor(0x5A, 0x5A, 0x5A)

        elif s_line.startswith("## "):
            hp = document.add_paragraph()
            hp.paragraph_format.space_before = Pt(14)
            hp.paragraph_format.space_after = Pt(6)
            hr = hp.add_run(clean_markdown_for_text(s_line[3:]))
            hr.font.name = "Calibri"
            hr.font.size = Pt(12)
            hr.font.bold = True
            hr.font.color.rgb = RGBColor(0x5A, 0x5A, 0x5A)

        elif s_line.startswith("# "):
            hp = document.add_paragraph()
            hp.paragraph_format.space_before = Pt(16)
            hp.paragraph_format.space_after = Pt(8)
            hr = hp.add_run(clean_markdown_for_text(s_line[2:]))
            hr.font.name = "Calibri"
            hr.font.size = Pt(14)
            hr.font.bold = True
            hr.font.color.rgb = RGBColor(0x5A, 0x5A, 0x5A)

        elif s_line.startswith("- ") or s_line.startswith("* "):
            bp = document.add_paragraph(style="List Bullet")
            bp.paragraph_format.space_before = Pt(2)
            bp.paragraph_format.space_after = Pt(2)
            br = bp.add_run(clean_markdown_for_text(s_line[2:]))
            br.font.name = "Calibri"
            br.font.size = Pt(10)
            br.font.color.rgb = RGBColor(0x33, 0x33, 0x33)

        elif re.match(r"^\d+\.\s", s_line):
            text = re.sub(r"^\d+\.\s*", "", s_line)
            np_item = document.add_paragraph(style="List Number")
            np_item.paragraph_format.space_before = Pt(2)
            np_item.paragraph_format.space_after = Pt(2)
            nr = np_item.add_run(clean_markdown_for_text(text))
            nr.font.name = "Calibri"
            nr.font.size = Pt(10)
            nr.font.color.rgb = RGBColor(0x33, 0x33, 0x33)

        else:
            p = document.add_paragraph()
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(4)
            p.paragraph_format.line_spacing = 1.15
            run = p.add_run(clean_markdown_for_text(s_line))
            run.font.name = "Calibri"
            run.font.size = Pt(10.5)
            run.font.color.rgb = RGBColor(0x33, 0x33, 0x33)

    if table_lines_buf:
        flush_docx_table(table_lines_buf)

    # 6. Citations Appendix (Only included if explicitly requested)
    if include_sources and sources and len(sources) > 0:
        ap_p = document.add_paragraph()
        ap_p.paragraph_format.space_before = Pt(18)
        ap_p.paragraph_format.space_after = Pt(6)
        ap_run = ap_p.add_run("Appendix: Retrieved Company Source Citations")
        ap_run.font.name = "Calibri"
        ap_run.font.size = Pt(12)
        ap_run.font.bold = True
        ap_run.font.color.rgb = RGBColor(0x5A, 0x5A, 0x5A)

        for idx, src in enumerate(sources, start=1):
            fname = src.get("filename") or f"Document #{src.get('document_id', idx)}"
            chunk_idx = src.get("chunk_index", 0)
            score_pct = int(src.get("similarity", 0) * 100) if src.get("similarity") else 0

            p = document.add_paragraph()
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(2)
            hr = p.add_run(f"[{idx}] {fname} (Chunk {chunk_idx}) — {score_pct}% Match\n")
            hr.font.name = "Calibri"
            hr.font.size = Pt(9.5)
            hr.font.bold = True
            hr.font.color.rgb = RGBColor(0x5A, 0x5A, 0x5A)

            excerpt = (src.get("content") or src.get("text") or "").strip().replace("\n", " ")
            if len(excerpt) > 260:
                excerpt = excerpt[:260] + "..."
            er = p.add_run(f'"{excerpt}"')
            er.font.name = "Calibri"
            er.font.size = Pt(8.5)
            er.font.italic = True
            er.font.color.rgb = RGBColor(0x77, 0x77, 0x77)

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


# =====================================================================
# 3. CLEAN MARKDOWN (.MD) EXPORT GENERATOR
# =====================================================================
def generate_markdown_export(
    query: str,
    content: str,
    sources: Optional[List[Dict[str, Any]]] = None,
    grounding: Optional[Dict[str, Any]] = None,
    user_info: Optional[Dict[str, Any]] = None,
    response_mode: Optional[str] = None,
    include_sources: bool = False
) -> str:
    """Generate a clean, structured Markdown export suitable for
    knowledge base wikis, note repositories, or git archives.
    """
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M IST")
    actor_name = "Authorized Personnel"
    if user_info:
        actor_name = user_info.get("full_name") or user_info.get("username") or actor_name

    score_str = "Verified Hybrid Retrieval"
    if grounding and grounding.get("grounding_score") is not None:
        score_str = f"{grounding.get('grounding_score')}% Grounded"

    md_lines = [
        f"# {query.strip()}",
        "",
        "> **Sankalit Consultant — Enterprise Intelligence Brief**  ",
        f"> **Document Ref:** SKL-INT-RPT-001 | **Date:** {now_str}  ",
        f"> **Prepared For:** {actor_name} | **Grounding:** {score_str}  ",
        f"> **Classification:** INTERNAL & CONFIDENTIAL",
        "",
        "---",
        "",
        "## Executive Response",
        "",
        content.strip(),
        "",
    ]

    # Grounding Claims Audit Table (Only included if explicitly requested)
    if include_sources and grounding and grounding.get("claims"):
        verifiable = [c for c in grounding["claims"] if c.get("is_verifiable")]
        if verifiable:
            md_lines.extend([
                "---",
                "",
                "## Evidence Grounding Audit",
                "",
                "| # | Factual Claim | Status | Source Reference |",
                "|---|---|---|---|",
            ])
            for idx, clm in enumerate(verifiable, start=1):
                st = clm.get("status", "UNSUPPORTED")
                doc_ref = clm.get("source_document") or "N/A"
                if clm.get("page_number"):
                    doc_ref += f" (p. {clm['page_number']})"
                claim_txt = clm.get("claim_text", "").replace("|", "-")
                md_lines.append(f"| {idx} | {claim_txt} | `{st}` | {doc_ref} |")
            md_lines.append("")

    # Citations (Only included if explicitly requested)
    if include_sources and sources and len(sources) > 0:
        md_lines.extend([
            "---",
            "",
            "## Source References",
            "",
        ])
        for idx, src in enumerate(sources, start=1):
            fname = src.get("filename") or f"Document #{src.get('document_id', idx)}"
            chunk_idx = src.get("chunk_index", 0)
            score_pct = int(src.get("similarity", 0) * 100) if src.get("similarity") else 0
            excerpt = (src.get("content") or src.get("text") or "").strip().replace("\n", " ")
            if len(excerpt) > 220:
                excerpt = excerpt[:220] + "..."
            md_lines.append(f"**[{idx}] {fname}** (Chunk {chunk_idx}, {score_pct}% match)")
            md_lines.append(f"> \"{excerpt}\"")
            md_lines.append("")

    return "\n".join(md_lines)
