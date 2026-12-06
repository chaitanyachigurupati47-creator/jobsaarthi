"""ATS-friendly PDF and DOCX resume exporters using fpdf2 and python-docx."""

from __future__ import annotations

import io
import re

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from fpdf import FPDF

from app.schemas import ResumeExportRequest


def _pdf_safe_text(text: str) -> str:
    """Normalize Unicode punctuation so built-in PDF core fonts never fail."""
    replacements = {
        "\u2022": "-",   # bullet
        "\u25cf": "-",   # black circle
        "\u2013": "-",   # en dash
        "\u2014": "-",   # em dash
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u00b7": "|",   # middle dot
        "\u2026": "...",
        "\u00a0": " ",
    }
    out = text or ""
    for src, dst in replacements.items():
        out = out.replace(src, dst)
    # Strip any remaining non-latin-1 characters safely
    return out.encode("latin-1", "replace").decode("latin-1")


def _split_lines(text: str) -> list[str]:
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


def render_resume_pdf(data: ResumeExportRequest) -> bytes:
    """Build a crisp, single-column ATS-friendly PDF resume."""
    pdf = FPDF(format="A4", unit="mm")
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.set_margins(15, 14, 15)
    pdf.add_page()

    navy = (15, 41, 74)
    slate = (71, 85, 105)
    body = (30, 41, 59)
    accent = (29, 108, 224)

    # Header: Candidate Name
    name = _pdf_safe_text((data.fullName or "Candidate Name").strip())
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_text_color(*navy)
    pdf.cell(0, 8, name.upper(), new_x="LMARGIN", new_y="NEXT")

    # Target Role
    if data.targetRole.strip():
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(*accent)
        pdf.cell(0, 6, _pdf_safe_text(data.targetRole.strip()), new_x="LMARGIN", new_y="NEXT")

    # Contact line
    contact_parts = [p.strip() for p in (data.phoneNumber, data.email, data.city) if p and p.strip()]
    if contact_parts:
        pdf.set_font("Helvetica", "", 9.5)
        pdf.set_text_color(*slate)
        pdf.cell(0, 5.5, _pdf_safe_text(" | ".join(contact_parts)), new_x="LMARGIN", new_y="NEXT")

    pdf.ln(2)
    pdf.set_draw_color(205, 224, 255)
    pdf.set_line_width(0.5)
    pdf.line(15, pdf.get_y(), 195, pdf.get_y())
    pdf.ln(4)

    def add_section(title: str, content: str) -> None:
        cleaned = (content or "").strip()
        if not cleaned:
            return
        pdf.set_font("Helvetica", "B", 10.5)
        pdf.set_text_color(*navy)
        pdf.cell(0, 6, title, new_x="LMARGIN", new_y="NEXT")
        pdf.set_draw_color(226, 232, 240)
        pdf.set_line_width(0.25)
        pdf.line(15, pdf.get_y(), 195, pdf.get_y())
        pdf.ln(2)

        pdf.set_font("Helvetica", "", 10)
        pdf.set_text_color(*body)
        for line in _split_lines(cleaned):
            pdf.multi_cell(0, 5, _pdf_safe_text(line), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)

    add_section("PROFESSIONAL SUMMARY", data.professionalSummary)
    add_section("EDUCATION", data.education)
    add_section("SKILLS", data.skills)
    add_section("PROJECTS", data.projects)
    add_section("INTERNSHIPS / EXPERIENCE", data.experience)
    add_section("CERTIFICATIONS", data.certifications)
    add_section("ACHIEVEMENTS", data.achievements)
    add_section("EXTRACURRICULAR ACTIVITIES", data.extracurriculars)

    return bytes(pdf.output())


def render_resume_docx(data: ResumeExportRequest) -> bytes:
    """Build an editable ATS-friendly Word (.docx) resume."""
    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(0.6)
        section.bottom_margin = Inches(0.6)
        section.left_margin = Inches(0.7)
        section.right_margin = Inches(0.7)

    navy = RGBColor(15, 41, 74)
    accent = RGBColor(29, 108, 224)
    slate = RGBColor(71, 85, 105)

    p_name = doc.add_paragraph()
    p_name.paragraph_format.space_after = Pt(2)
    run_name = p_name.add_run((data.fullName or "Candidate Name").strip().upper())
    run_name.bold = True
    run_name.font.size = Pt(17)
    run_name.font.color.rgb = navy

    if data.targetRole.strip():
        p_role = doc.add_paragraph()
        p_role.paragraph_format.space_after = Pt(2)
        run_role = p_role.add_run(data.targetRole.strip())
        run_role.bold = True
        run_role.font.size = Pt(11)
        run_role.font.color.rgb = accent

    contact_parts = [p.strip() for p in (data.phoneNumber, data.email, data.city) if p and p.strip()]
    if contact_parts:
        p_contact = doc.add_paragraph()
        p_contact.paragraph_format.space_after = Pt(8)
        run_c = p_contact.add_run(" | ".join(contact_parts))
        run_c.font.size = Pt(9.5)
        run_c.font.color.rgb = slate

    def add_section(title: str, content: str) -> None:
        cleaned = (content or "").strip()
        if not cleaned:
            return
        h = doc.add_paragraph()
        h.paragraph_format.space_before = Pt(6)
        h.paragraph_format.space_after = Pt(3)
        r_h = h.add_run(title)
        r_h.bold = True
        r_h.font.size = Pt(11)
        r_h.font.color.rgb = navy

        for line in _split_lines(cleaned):
            is_bullet = line.startswith(("•", "-", "*"))
            clean_line = re.sub(r"^[•\-*]\s*", "", line)
            if is_bullet:
                p = doc.add_paragraph(style="List Bullet")
                p.paragraph_format.space_after = Pt(2)
                r = p.add_run(clean_line)
                r.font.size = Pt(10)
            else:
                p = doc.add_paragraph()
                p.paragraph_format.space_after = Pt(3)
                r = p.add_run(line)
                r.font.size = Pt(10)

    add_section("PROFESSIONAL SUMMARY", data.professionalSummary)
    add_section("EDUCATION", data.education)
    add_section("SKILLS", data.skills)
    add_section("PROJECTS", data.projects)
    add_section("INTERNSHIPS / EXPERIENCE", data.experience)
    add_section("CERTIFICATIONS", data.certifications)
    add_section("ACHIEVEMENTS", data.achievements)
    add_section("EXTRACURRICULAR ACTIVITIES", data.extracurriculars)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
