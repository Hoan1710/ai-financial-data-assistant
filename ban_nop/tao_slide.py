"""Dựng bản trình chiếu PDF 16:9 từ nội dung có thể sửa trong JSON."""

import argparse
import json
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor
from reportlab.platypus import Paragraph, Table, TableStyle
from reportlab.lib.styles import ParagraphStyle


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--font-dir", default="C:/Windows/Fonts")
    args = parser.parse_args()
    font_dir = Path(args.font_dir)
    pdfmetrics.registerFont(TTFont("Arial", str(font_dir / "arial.ttf")))
    pdfmetrics.registerFont(TTFont("ArialBold", str(font_dir / "arialbd.ttf")))
    noi = Path(__file__).resolve().parent
    slides = json.loads((noi / "slide_noi_dung.json").read_text(encoding="utf-8-sig"))
    c = canvas.Canvas(str(noi / "slide.pdf"), pagesize=(1280, 720))
    c.setTitle("AI Financial Data Assistant - Neuro-Symbolic v2")
    c.setAuthor("Nhom AI Financial Data Assistant")
    styles = {
        "title": ParagraphStyle("title", fontName="ArialBold", fontSize=34, leading=44, textColor=HexColor("#133641")),
        "sub": ParagraphStyle("sub", fontName="Arial", fontSize=20, leading=28, textColor=HexColor("#28656a")),
        "body": ParagraphStyle("body", fontName="Arial", fontSize=22, leading=32, textColor=HexColor("#233b49")),
        "source": ParagraphStyle("source", fontName="Arial", fontSize=12, leading=17, textColor=HexColor("#536776")),
    }

    def text(chu, style, y, width=1136):
        p = Paragraph(escape(chu), styles[style])
        _, h = p.wrap(width, 600)
        if y - h < 95:
            raise ValueError("Nội dung slide tràn vùng trình chiếu: " + chu)
        p.drawOn(c, 72, y - h)
        return y - h

    for i, s in enumerate(slides, 1):
        c.setFillColor(HexColor("#faf9f6"))
        c.rect(0, 0, 1280, 720, fill=1, stroke=0)
        c.setFillColor(HexColor("#1c686d"))
        c.rect(72, 660, 76, 5, fill=1, stroke=0)
        y = text(s["title"], "title", 628)
        y = text(s["subtitle"], "sub", y - 20) - 34
        if s.get("table"):
            n_cols = len(s["table"][0])
            if n_cols == 3:
                col_widths = [680, 220, 220]
            elif n_cols == 4:
                col_widths = [476, 220, 220, 220]
            else:
                col_widths = [int(1136 / n_cols)] * n_cols
            t = Table(s["table"], colWidths=col_widths, rowHeights=42)
            t.setStyle(TableStyle([
                ("FONTNAME", (0, 0), (-1, -1), "Arial"),
                ("FONTNAME", (0, 0), (-1, 0), "ArialBold"),
                ("FONTSIZE", (0, 0), (-1, -1), 19),
                ("TEXTCOLOR", (0, 0), (-1, -1), HexColor("#133641")),
                ("BACKGROUND", (0, 0), (-1, 0), HexColor("#e2eeeb")),
                ("LINEBELOW", (0, 0), (-1, -1), 0.5, HexColor("#c4d3d1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
            ]))
            _, h = t.wrap(1136, 600)
            t.drawOn(c, 72, y - h)
            y -= h + 24
        for p in s["body"]:
            y = text(p, "body", y) - 22
        src = Paragraph(escape("Nguồn: " + s["source"]), styles["source"])
        _, h = src.wrap(1020, 60)
        src.drawOn(c, 72, 38)
        c.setFont("Arial", 13)
        c.setFillColor(HexColor("#536776"))
        c.drawRightString(1208, 42, f"{i} / {len(slides)}")
        c.showPage()
    c.save()
    print("Da tao ban_nop/slide.pdf")


if __name__ == "__main__":
    main()
