"""Export utilities for CSV, JSON, and ReportLab PDF benchmark reports."""

from __future__ import annotations

import io
import json
from typing import Any, Optional

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def export_dataframe_csv(df: pd.DataFrame) -> bytes:
    """Serialize a Pandas DataFrame cleanly to UTF-8 CSV bytes."""
    if df is None or df.empty:
        return b""
    return df.to_csv(index=False).encode("utf-8")


def export_json_bytes(payload: Any) -> bytes:
    """Serialize evaluation/benchmark data to pretty UTF-8 JSON bytes."""
    return json.dumps(payload, indent=2, default=str).encode("utf-8")


def _safe_str(val: Any) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return "N/A"
    return str(val)


def generate_pdf_report(
    title: str,
    summary_stats: dict[str, Any],
    leaderboard_df: pd.DataFrame,
    category_df: Optional[pd.DataFrame] = None,
    insights: Optional[list[dict[str, Any]]] = None,
    notes: str = "",
) -> bytes:
    """Generate a structured PDF benchmark report using ReportLab."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=0.55 * inch,
        leftMargin=0.55 * inch,
        topMargin=0.55 * inch,
        bottomMargin=0.55 * inch,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Title"],
        fontSize=18,
        textColor=colors.HexColor("#1e1b4b"),
        spaceAfter=6,
    )
    h2_style = ParagraphStyle(
        "SectionH2",
        parent=styles["Heading2"],
        fontSize=12.5,
        textColor=colors.HexColor("#312e81"),
        spaceBefore=12,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "BodySmall",
        parent=styles["Normal"],
        fontSize=9,
        leading=12.5,
    )

    story: list[Any] = [
        Paragraph(title, title_style),
        Paragraph(notes or "Generated from stored SQLite benchmark and evaluation records.", body_style),
        Spacer(1, 10),
    ]

    # Executive Summary Table
    story.append(Paragraph("Executive Summary", h2_style))
    sum_rows = [["Metric", "Value"]]
    for k, v in summary_stats.items():
        sum_rows.append([str(k), _safe_str(v)])
    sum_table = Table(sum_rows, colWidths=[3.0 * inch, 4.1 * inch])
    sum_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#312e81")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(sum_table)

    # Leaderboard Table
    story.append(Paragraph("Model Leaderboard", h2_style))
    if leaderboard_df is not None and not leaderboard_df.empty:
        keep_cols = [
            c for c in [
                "Rank", "Model", "Samples (OK/Total)", "Confidence",
                "Final Score (/100)", "Weight Coverage (%)", "Test Pass Rate (%)",
                "Static Quality (/100)", "Avg Latency (s)", "Total Est. Cost ($)",
            ]
            if c in leaderboard_df.columns
        ]
        sub = leaderboard_df[keep_cols]
        data = [keep_cols]
        for _, row in sub.iterrows():
            data.append([_safe_str(row[c]) for c in keep_cols])
        col_width = (7.2 * inch) / max(1, len(keep_cols))
        tbl = Table(data, colWidths=[col_width] * len(keep_cols), repeatRows=1)
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.2),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f5f9")]),
                    ("PADDING", (0, 0), (-1, -1), 4),
                    ("WORDWRAP", (0, 0), (-1, -1), "CJK"),
                ]
            )
        )
        story.append(tbl)
    else:
        story.append(Paragraph("No leaderboard records match the selected filters.", body_style))

    # Model Insights
    if insights:
        story.append(Paragraph("Model Comparison Insights (Measured vs Subjective)", h2_style))
        for ins in insights:
            header = f"<b>{ins['model_name']}</b> — N={ins['sample_size']} ({ins['confidence']} confidence)"
            story.append(Paragraph(header, body_style))
            story.append(
                Paragraph(
                    f"Best Category: {ins['best_category']} | Weakest: {ins['weakest_category']} | "
                    f"Avg Latency: {_safe_str(ins['avg_latency_s'])}s | "
                    f"Avg Est. Cost: {_safe_str(ins['avg_est_cost'])}",
                    body_style,
                )
            )
            story.append(Paragraph("Strengths: " + "; ".join(ins["strengths"]), body_style))
            story.append(Paragraph("Weaknesses: " + "; ".join(ins["weaknesses"]), body_style))
            story.append(Spacer(1, 6))

    # Category Summary
    if category_df is not None and not category_df.empty:
        story.append(Paragraph("Category Breakdown", h2_style))
        c_cols = list(category_df.columns)[:6]
        c_data = [c_cols]
        for _, row in category_df[c_cols].head(30).iterrows():
            c_data.append([_safe_str(row[c]) for c in c_cols])
        c_width = (7.2 * inch) / max(1, len(c_cols))
        ctbl = Table(c_data, colWidths=[c_width] * len(c_cols), repeatRows=1)
        ctbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                    ("PADDING", (0, 0), (-1, -1), 3.5),
                ]
            )
        )
        story.append(ctbl)

    story.append(Spacer(1, 12))
    story.append(
        Paragraph(
            "Methodology Note: Measured metrics (latency, token usage, static quality, automated test pass rate) "
            "are kept strictly separate from subjective ratings (human evaluations, AI-as-a-Judge). "
            "Missing metrics are never silently treated as zero or full marks.",
            body_style,
        )
    )

    doc.build(story)
    return buffer.getvalue()
