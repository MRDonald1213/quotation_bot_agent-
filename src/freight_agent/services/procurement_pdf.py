"""Printable report driven by the same confirmed totals as the Excel export."""
from datetime import date
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import LongTable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, TableStyle

NAVY = colors.HexColor("#0B1017")
VIOLET = colors.HexColor("#6D3ED2")
SURFACE = colors.HexColor("#F4F2F9")


def export_procurement_pdf(report: dict, arrival: date, observations: list[str]) -> bytes:
    output = BytesIO()
    title = "Freight quotation comparison"
    document = SimpleDocTemplate(output, pagesize=A4, title=title, leftMargin=42, rightMargin=42,
                                 topMargin=48, bottomMargin=48)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle("Report cell", fontSize=9, leading=13, textColor=NAVY,
                              alignment=TA_LEFT, splitLongWords=True))
    styles.add(ParagraphStyle("Report header", parent=styles["Report cell"], textColor=colors.white,
                              fontName="Helvetica-Bold"))

    from .commercial import report_font
    font = report_font()
    for key in ("Normal", "Report cell", "Report header"):
        styles[key].fontName = font

    def para(value, style="Normal"):
        return Paragraph(escape(str(value if value not in (None, "") else "Not stated")), styles[style])

    def text(value):
        return para(value, "Report cell")

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 9)
        canvas.setFillColor(NAVY)
        canvas.drawString(42, 29, "Freight AI Agent   /   Internal procurement report")
        canvas.drawRightString(A4[0]-42, 29, str(doc.page))

    def cover(canvas, doc):
        canvas.setFillColor(NAVY)
        canvas.rect(0, 0, *A4, fill=1, stroke=0)
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 16)
        brand = report.get("brand") or "FREIGHT AI AGENT"
        from reportlab.pdfbase.pdfmetrics import stringWidth
        canvas.setFont(font, min(16, 500*16/max(1, stringWidth(brand, font, 16))))
        canvas.drawString(42, A4[1]-95, brand)
        canvas.setFont("Helvetica-Bold", 30)
        canvas.drawString(42, A4[1]-175, title)
        canvas.setFillColor(VIOLET)
        canvas.roundRect(42, A4[1]-302, doc.width, 88, 12, fill=1, stroke=0)
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica", 16)
        canvas.drawString(60, A4[1]-251, arrival.strftime("%d %B %Y"))
        canvas.setFont("Helvetica", 12)
        canvas.drawString(60, A4[1]-278, f"{len(report['quotes'])} offers  /  {len(report['groups'])} compatible groups")
        canvas.drawString(42, 55, "INTERNAL PROCUREMENT REPORT")

    story = [Spacer(1, 1), PageBreak(), para("Buying summary", "Title")]
    story.extend(para(line) for line in observations)
    if not observations:
        story.append(para("No compatible pair of valid offers for this date."))
    story.extend([Spacer(1, 16), para("Offers", "Heading2")])
    columns = ["Supplier / reference", "Route / mode", "Confirmed total", "Transit", "Validity"]
    rows = [[para(column, "Report header") for column in columns]]
    accepted = set(report.get("accepted_ids", []))
    for quote in report["quotes"]:
        price = quote.get("confirmed_total")
        supplier = " · ".join(filter(None, (quote.get("Supplier_Name"), quote.get("Quotation_Reference"))))
        if quote["Quotation_ID"] in accepted:
            supplier += " · Accepted"
        route = " to ".join(filter(None, (quote.get("Origin_City"), quote.get("Destination_City"))))
        mode = quote.get("Transport_Mode")
        rows.append([text(supplier), text(" · ".join(filter(None, (route, mode)))),
                     text(f"{quote['Currency']} {price}" if price is not None else "Unconfirmed"),
                     text(quote.get("Delivery_Time")), text(quote.get("Quotation_Valid_Until"))])
    table = LongTable(rows, colWidths=[142, 131, 83, 69, 86], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SURFACE]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.append(table)
    story.extend([Spacer(1, 14), para("Charges and sources", "Heading2")])
    for quote in report["quotes"]:
        story.append(para(quote.get("Supplier_Name") or quote["Quotation_ID"], "Heading3"))
        story.append(text(f"Fuel surcharge: {quote.get('Fuel_Surcharge') or 'Not stated'}"))
        story.append(text(f"Additional charges: {quote.get('Additional_Charges') or 'Not stated'}"))
        story.append(text(f"Source: {quote.get('Data_Source') or 'Not recorded'}"))
        for field in ("Quoted_Price", "Additional_Charges", "Fuel_Surcharge"):
            entries = quote.get("evidence", {}).get(field)
            if isinstance(entries, list):
                for item in entries[:2]:
                    if isinstance(item, dict) and item.get("snippet"):
                        story.append(text(f"{item.get('filename') or 'Recorded source'} · {item['snippet'][:600]}"))
    document.build(story, onFirstPage=cover, onLaterPages=footer)
    return output.getvalue()
