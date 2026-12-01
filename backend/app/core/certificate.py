"""
Certificate PDF Generator
==========================

Generates a professional completion certificate for a mentorship cycle using
ReportLab. Returns the PDF as bytes — the caller decides where to store it.

Design:
  - Dark navy header band with AlumniLink branding
  - Gold accent line separator
  - Recipient name in large serif font
  - Mentor name, domain, duration, completion date
  - Decorative border frame
  - AlumniLink footer with issue date
"""
from __future__ import annotations

import io
from datetime import date

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm, mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

# ── Brand colours ─────────────────────────────────────────────────────────────
NAVY    = colors.HexColor("#0f172a")
GOLD    = colors.HexColor("#f59e0b")
ACCENT  = colors.HexColor("#3b82f6")
WHITE   = colors.white
GRAY    = colors.HexColor("#64748b")
LIGHT   = colors.HexColor("#f8fafc")


def _draw_border(c: canvas.Canvas, width: float, height: float) -> None:
    """Decorative outer + inner double-rule border."""
    margin = 12 * mm
    c.setStrokeColor(GOLD)
    c.setLineWidth(2.5)
    c.rect(margin, margin, width - 2 * margin, height - 2 * margin)
    c.setLineWidth(0.8)
    inner = margin + 4 * mm
    c.rect(inner, inner, width - 2 * inner, height - 2 * inner)


def _draw_header(c: canvas.Canvas, width: float, height: float) -> None:
    """Navy header band with AlumniLink name and tagline."""
    band_h = 3.8 * cm
    c.setFillColor(NAVY)
    c.rect(0, height - band_h, width, band_h, fill=1, stroke=0)

    # Gold accent line under header
    c.setFillColor(GOLD)
    c.rect(0, height - band_h - 3 * mm, width, 3 * mm, fill=1, stroke=0)

    # Logo text
    c.setFillColor(WHITE)
    c.setFont("Helvetica-Bold", 26)
    c.drawCentredString(width / 2, height - 2.0 * cm, "AlumniLink")

    c.setFillColor(GOLD)
    c.setFont("Helvetica", 10)
    c.drawCentredString(width / 2, height - 2.9 * cm, "MENTORSHIP NETWORK")


def _draw_footer(c: canvas.Canvas, width: float, issued_on: str) -> None:
    """Light footer with issue date and verification note."""
    footer_h = 2.2 * cm
    c.setFillColor(LIGHT)
    c.rect(0, 0, width, footer_h, fill=1, stroke=0)

    c.setFillColor(GRAY)
    c.setFont("Helvetica", 8)
    c.drawCentredString(width / 2, 1.2 * cm, f"Issued on {issued_on}  ·  alumnilink-mentorship.vercel.app")
    c.drawCentredString(width / 2, 0.7 * cm, "This certificate is digitally generated and verifiable via the AlumniLink platform.")


def _centered_text(c: canvas.Canvas, text: str, y: float, width: float,
                   font: str, size: int, color: colors.Color) -> None:
    c.setFont(font, size)
    c.setFillColor(color)
    c.drawCentredString(width / 2, y, text)


def generate_certificate(
    *,
    student_name: str,
    mentor_name: str,
    domain: str,
    total_weeks: int,
    completion_date: date,
) -> bytes:
    """
    Generate a completion certificate PDF.
    Returns the raw PDF bytes.
    """
    buf = io.BytesIO()
    width, height = A4   # 595 x 842 pts

    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle("AlumniLink Mentorship Certificate")

    # Background
    c.setFillColor(WHITE)
    c.rect(0, 0, width, height, fill=1, stroke=0)

    _draw_border(c, width, height)
    _draw_header(c, width, height)

    issued_str = completion_date.strftime("%d %B %Y")
    _draw_footer(c, width, issued_str)

    # ── Body ──────────────────────────────────────────────────────────────────

    # "Certificate of Completion"
    _centered_text(c, "CERTIFICATE OF COMPLETION", height - 5.8 * cm,
                   width, "Helvetica-Bold", 14, ACCENT)

    # Thin gold divider
    div_y = height - 6.4 * cm
    c.setStrokeColor(GOLD)
    c.setLineWidth(1)
    c.line(width * 0.15, div_y, width * 0.85, div_y)

    # "This is to certify that"
    _centered_text(c, "This is to certify that", height - 7.6 * cm,
                   width, "Helvetica", 13, GRAY)

    # Student name — prominent
    _centered_text(c, student_name, height - 9.6 * cm,
                   width, "Helvetica-Bold", 32, NAVY)

    # Gold underline under name
    name_y = height - 10.0 * cm
    c.setStrokeColor(GOLD)
    c.setLineWidth(1.5)
    c.line(width * 0.2, name_y, width * 0.8, name_y)

    # "has successfully completed"
    _centered_text(c, "has successfully completed the mentorship programme in",
                   height - 11.2 * cm, width, "Helvetica", 13, GRAY)

    # Domain
    _centered_text(c, domain if domain else "General Mentorship",
                   height - 12.4 * cm, width, "Helvetica-Bold", 20, ACCENT)

    # Duration
    duration_text = f"Duration: {total_weeks} Weeks"
    _centered_text(c, duration_text, height - 13.4 * cm,
                   width, "Helvetica", 12, GRAY)

    # Thin divider
    div2_y = height - 14.2 * cm
    c.setStrokeColor(colors.HexColor("#e2e8f0"))
    c.setLineWidth(0.8)
    c.line(width * 0.2, div2_y, width * 0.8, div2_y)

    # "Under the mentorship of"
    _centered_text(c, "Under the guidance and mentorship of",
                   height - 15.2 * cm, width, "Helvetica", 12, GRAY)

    # Mentor name
    _centered_text(c, mentor_name, height - 16.4 * cm,
                   width, "Helvetica-Bold", 22, NAVY)

    # Completion date
    _centered_text(c, f"Completed on {issued_str}",
                   height - 17.4 * cm, width, "Helvetica-Oblique", 11, GRAY)

    # Signature area
    sig_y = height - 20.5 * cm
    sig_x_left  = width * 0.22
    sig_x_right = width * 0.65

    c.setStrokeColor(NAVY)
    c.setLineWidth(0.8)
    # Left signature line — Mentor
    c.line(sig_x_left, sig_y, sig_x_left + 5 * cm, sig_y)
    c.setFont("Helvetica", 9)
    c.setFillColor(GRAY)
    c.drawCentredString(sig_x_left + 2.5 * cm, sig_y - 0.5 * cm, mentor_name)
    c.drawCentredString(sig_x_left + 2.5 * cm, sig_y - 1.0 * cm, "Mentor")

    # Right signature line — AlumniLink
    c.line(sig_x_right, sig_y, sig_x_right + 5 * cm, sig_y)
    c.drawCentredString(sig_x_right + 2.5 * cm, sig_y - 0.5 * cm, "AlumniLink Platform")
    c.drawCentredString(sig_x_right + 2.5 * cm, sig_y - 1.0 * cm, "Authorised Issuer")

    c.save()
    return buf.getvalue()
