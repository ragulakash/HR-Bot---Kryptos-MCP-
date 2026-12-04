import html
import io
import os
from datetime import datetime
from typing import Any, Dict, List

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


class PDFReportGenerator:
    """Generates professional executive PDF reports using ReportLab."""

    PRIMARY_COLOR = colors.HexColor("#0066B3")      # Kryptos Corporate Blue
    SECONDARY_COLOR = colors.HexColor("#005292")
    SLATE_DARK = colors.HexColor("#1e293b")
    SLATE_MUTED = colors.HexColor("#64748b")
    SLATE_LIGHT = colors.HexColor("#f8fafc")
    BORDER_COLOR = colors.HexColor("#cbd5e1")
    ALERT_ROSE = colors.HexColor("#e11d48")
    ALERT_BG = colors.HexColor("#fff1f2")
    SUCCESS_GREEN = colors.HexColor("#16a34a")

    @classmethod
    def _get_styles(cls):
        styles = getSampleStyleSheet()

        title_style = ParagraphStyle(
            "DocTitle",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=16,
            leading=20,
            textColor=cls.PRIMARY_COLOR,
            spaceAfter=4,
        )

        subtitle_style = ParagraphStyle(
            "DocSubTitle",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=10,
            leading=13,
            textColor=cls.SLATE_MUTED,
            spaceAfter=12,
        )

        h2_style = ParagraphStyle(
            "SectionH2",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=16,
            textColor=cls.SLATE_DARK,
            spaceBefore=10,
            spaceAfter=6,
        )

        body_style = ParagraphStyle(
            "DocBody",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=9,
            leading=12,
            textColor=cls.SLATE_DARK,
        )

        bullet_style = ParagraphStyle(
            "DocBullet",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=12,
            textColor=cls.SLATE_DARK,
            leftIndent=12,
            firstLineIndent=-8,
        )

        table_header_style = ParagraphStyle(
            "TableHeader",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8.5,
            leading=11,
            textColor=colors.white,
        )

        table_cell_style = ParagraphStyle(
            "TableCell",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8,
            leading=11,
            textColor=cls.SLATE_DARK,
        )

        table_cell_bold = ParagraphStyle(
            "TableCellBold",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=11,
            textColor=cls.SLATE_DARK,
        )

        table_cell_rose = ParagraphStyle(
            "TableCellRose",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=11,
            textColor=cls.ALERT_ROSE,
        )

        return {
            "title": title_style,
            "subtitle": subtitle_style,
            "h2": h2_style,
            "body": body_style,
            "bullet": bullet_style,
            "th": table_header_style,
            "td": table_cell_style,
            "td_bold": table_cell_bold,
            "td_rose": table_cell_rose,
        }

    @classmethod
    def generate_timesheet_deficit_pdf(
        cls,
        period_label: str,
        active_deficit_employees: List[Dict[str, Any]],
        zero_hour_employees: List[Dict[str, Any]],
        compliant_employees: List[Dict[str, Any]],
        target_hours: float = 40.0,
    ) -> bytes:
        """Generate Report 1: Weekly Timesheet Deficit Report."""
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=letter,
            leftMargin=36,
            rightMargin=36,
            topMargin=36,
            bottomMargin=36,
        )

        styles = cls._get_styles()
        story = []

        # Header Block
        story.append(Paragraph("KRYPTOS MANAGEMENT REPORT", styles["subtitle"]))
        story.append(Paragraph("Weekly Timesheet Deficit & Compliance Report", styles["title"]))
        story.append(Paragraph(
            f"<b>Reporting Period:</b> {period_label} &nbsp;&nbsp;|&nbsp;&nbsp; <b>Baseline:</b> {target_hours:.1f} Hours / Week &nbsp;&nbsp;|&nbsp;&nbsp; <b>Generated:</b> {datetime.now().strftime('%d %b %Y, %I:%M %p')}",
            styles["subtitle"]
        ))
        story.append(HRFlowable(width="100%", thickness=1.5, color=cls.PRIMARY_COLOR, spaceBefore=0, spaceAfter=10))

        # KPI Metrics Summary Table
        kpi_data = [
            [
                Paragraph("<b>Total Active with Deficit</b>", styles["td"]),
                Paragraph("<b>Zero-Hours Logged</b>", styles["td"]),
                Paragraph("<b>Fully Compliant</b>", styles["td"]),
                Paragraph("<b>Weekly Target</b>", styles["td"]),
            ],
            [
                Paragraph(f"<font size=12 color='#e11d48'><b>{len(active_deficit_employees)}</b></font>", styles["td"]),
                Paragraph(f"<font size=12 color='#64748b'><b>{len(zero_hour_employees)}</b></font>", styles["td"]),
                Paragraph(f"<font size=12 color='#16a34a'><b>{len(compliant_employees)}</b></font>", styles["td"]),
                Paragraph(f"<font size=12 color='#0066B3'><b>{target_hours:.0f}h</b></font>", styles["td"]),
            ]
        ]
        kpi_table = Table(kpi_data, colWidths=[135, 135, 135, 135])
        kpi_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), cls.SLATE_LIGHT),
            ('BOX', (0, 0), (-1, -1), 1, cls.BORDER_COLOR),
            ('INNERGRID', (0, 0), (-1, -1), 0.5, cls.BORDER_COLOR),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 6),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ]))
        story.append(kpi_table)
        story.append(Spacer(1, 14))

        # Section 1: Active Project Contributors with Deficits
        story.append(Paragraph(
            f"1. Active Project Contributors with Deficit ({len(active_deficit_employees)} Employees)",
            styles["h2"]
        ))
        story.append(Paragraph(
            "Employees who logged active time on company projects during the week but remained below the standard 40.0-hour requirement.",
            styles["subtitle"]
        ))

        t1_rows = [
            [
                Paragraph("Employee Name", styles["th"]),
                Paragraph("Logged", styles["th"]),
                Paragraph("Target", styles["th"]),
                Paragraph("Deficit", styles["th"]),
                Paragraph("Active Project(s) Contributed", styles["th"]),
            ]
        ]

        for e in active_deficit_employees:
            name = html.escape(e.get("name", "Unknown"))
            logged = f"{e.get('logged_hours', 0.0):.1f}h"
            target = f"{target_hours:.1f}h"
            deficit = f"-{e.get('deficit_hours', 0.0):.1f}h"
            projs = html.escape(", ".join(e.get("projects", [])) or "Internal")
            t1_rows.append([
                Paragraph(name, styles["td_bold"]),
                Paragraph(logged, styles["td"]),
                Paragraph(target, styles["td"]),
                Paragraph(deficit, styles["td_rose"]),
                Paragraph(projs, styles["td"]),
            ])

        t1_table = Table(t1_rows, colWidths=[110, 50, 50, 55, 275])
        t1_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), cls.PRIMARY_COLOR),
            ('ALIGN', (1, 1), (3, -1), 'CENTER'),
            ('GRID', (0, 0), (-1, -1), 0.5, cls.BORDER_COLOR),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, cls.SLATE_LIGHT]),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ]))
        story.append(t1_table)
        story.append(Spacer(1, 16))

        # Section 2: Compliant Employees (Full Target Met)
        if compliant_employees:
            story.append(Paragraph(
                f"2. Compliant Contributors ({len(compliant_employees)} Employees Met/Exceeded 40.0h Target)",
                styles["h2"]
            ))
            t2_rows = [
                [
                    Paragraph("Employee Name", styles["th"]),
                    Paragraph("Logged Hours", styles["th"]),
                    Paragraph("Status", styles["th"]),
                    Paragraph("Active Projects Contributed", styles["th"]),
                ]
            ]
            for e in compliant_employees:
                name = html.escape(e.get("name", "Unknown"))
                logged = f"{e.get('logged_hours', 0.0):.1f}h"
                projs = html.escape(", ".join(e.get("projects", [])) or "Internal")
                t2_rows.append([
                    Paragraph(name, styles["td_bold"]),
                    Paragraph(logged, styles["td"]),
                    Paragraph("<font color='#16a34a'><b>Target Met</b></font>", styles["td"]),
                    Paragraph(projs, styles["td"]),
                ])

            t2_table = Table(t2_rows, colWidths=[140, 75, 75, 250])
            t2_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), cls.SECONDARY_COLOR),
                ('ALIGN', (1, 1), (2, -1), 'CENTER'),
                ('GRID', (0, 0), (-1, -1), 0.5, cls.BORDER_COLOR),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, cls.SLATE_LIGHT]),
                ('TOPPADDING', (0, 0), (-1, -1), 4),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ]))
            story.append(t2_table)

        doc.build(story)
        buffer.seek(0)
        return buffer.getvalue()

    @classmethod
    def generate_project_updates_pdf(
        cls,
        period_label: str,
        ranked_projects: List[Dict[str, Any]],
    ) -> bytes:
        """Generate Report 2: Weekly Project Updates Report (Ranked Highest to Lowest Hours)."""
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=letter,
            leftMargin=36,
            rightMargin=36,
            topMargin=36,
            bottomMargin=36,
        )

        styles = cls._get_styles()
        story = []

        # Header Block
        story.append(Paragraph("KRYPTOS MANAGEMENT REPORT", styles["subtitle"]))
        story.append(Paragraph("Weekly Active Projects & Operational Updates", styles["title"]))
        story.append(Paragraph(
            f"<b>Reporting Period:</b> {period_label} &nbsp;&nbsp;|&nbsp;&nbsp; <b>Projects Monitored:</b> {len(ranked_projects)} Active Projects &nbsp;&nbsp;|&nbsp;&nbsp; <b>Ranking:</b> Highest Logged Time to Lowest",
            styles["subtitle"]
        ))
        story.append(HRFlowable(width="100%", thickness=1.5, color=cls.PRIMARY_COLOR, spaceBefore=0, spaceAfter=12))

        # Summary Table of Projects Ranked by Effort
        story.append(Paragraph("1. Executive Overview: Project Effort Distribution", styles["h2"]))
        rank_rows = [
            [
                Paragraph("#", styles["th"]),
                Paragraph("Project Name", styles["th"]),
                Paragraph("Client Organization", styles["th"]),
                Paragraph("Logged Hours", styles["th"]),
                Paragraph("Contributors", styles["th"]),
            ]
        ]
        total_hours_all = sum(p.get("total_hours", 0.0) for p in ranked_projects)

        for idx, p in enumerate(ranked_projects, 1):
            pname = html.escape(p.get("name", "Untitled"))
            client = html.escape(p.get("client", "Internal"))
            h_val = p.get("total_hours", 0.0)
            contrib_count = len(p.get("contributors", []))
            pct = (h_val / total_hours_all * 100) if total_hours_all > 0 else 0
            rank_rows.append([
                Paragraph(str(idx), styles["td_bold"]),
                Paragraph(pname, styles["td_bold"]),
                Paragraph(client, styles["td"]),
                Paragraph(f"<b>{h_val:.1f}h</b> ({pct:.1f}%)", styles["td"]),
                Paragraph(f"{contrib_count} members", styles["td"]),
            ])

        rank_table = Table(rank_rows, colWidths=[25, 220, 140, 85, 70])
        rank_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), cls.PRIMARY_COLOR),
            ('ALIGN', (0, 1), (0, -1), 'CENTER'),
            ('ALIGN', (3, 1), (4, -1), 'CENTER'),
            ('GRID', (0, 0), (-1, -1), 0.5, cls.BORDER_COLOR),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, cls.SLATE_LIGHT]),
            ('TOPPADDING', (0, 0), (-1, -1), 3.5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ]))
        story.append(rank_table)
        story.append(Spacer(1, 14))

        story.append(PageBreak())

        # Section 2: Detailed Project Deliverables & Key Changes (Ranked Highest to Lowest)
        story.append(Paragraph("2. Detailed Project Deliverables & Operational Updates", styles["h2"]))
        story.append(Paragraph(
            "Synthesized 4–5 core updates per project highlighting architectural progress, sprint deliverables, and milestone movement.",
            styles["subtitle"]
        ))

        for idx, p in enumerate(ranked_projects, 1):
            pname = html.escape(p.get("name", "Untitled"))
            client = html.escape(p.get("client", "Internal"))
            h_val = p.get("total_hours", 0.0)
            contribs = html.escape(", ".join(p.get("contributors", [])[:5]) or "Team")
            bullets = p.get("bullet_points", [])

            p_story = []
            header_text = f"<b>#{idx}. {pname}</b> &nbsp;&nbsp;|&nbsp;&nbsp; <b>{h_val:.1f} hrs logged</b> &nbsp;&nbsp;|&nbsp;&nbsp; <i>Client: {client}</i>"
            p_story.append(Paragraph(header_text, styles["body"]))
            p_story.append(Paragraph(f"<font color='#64748b'>Contributors: {contribs}</font>", styles["td"]))
            p_story.append(Spacer(1, 3))

            if bullets:
                for b in bullets:
                    b_clean = html.escape(str(b).lstrip("•*- "))
                    p_story.append(Paragraph(f"• &nbsp; {b_clean}", styles["bullet"]))
            else:
                p_story.append(Paragraph("• &nbsp; Ongoing development and maintenance tasks logged for the sprint.", styles["bullet"]))

            p_story.append(Spacer(1, 8))
            p_story.append(HRFlowable(width="100%", thickness=0.5, color=cls.BORDER_COLOR, spaceBefore=2, spaceAfter=8))

            story.append(KeepTogether(p_story))

        doc.build(story)
        buffer.seek(0)
        return buffer.getvalue()
