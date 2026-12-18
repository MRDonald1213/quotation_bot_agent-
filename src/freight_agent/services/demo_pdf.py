"""Branded internal report for the credential-free demonstration."""
from io import BytesIO


def export_demo_pdf(data: dict) -> bytes:
    from reportlab.lib.colors import HexColor, white
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen.canvas import Canvas

    navy, violet, muted = map(HexColor, ("#0b1017", "#6d3ed2", "#606978"))
    stream = BytesIO()
    pdf = Canvas(stream, pagesize=A4)
    pdf.setTitle("Freight AI Agent | Synthetic procurement report")
    width, height = A4

    def label(text, x, y, size=11, color=navy, bold=False):
        pdf.setFillColor(color)
        pdf.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        pdf.drawString(x, y, text)

    def footer(page, color):
        label(f"FREIGHT AI AGENT   /   DEMONSTRATION DATA   /   {page}", 48, 34, 9, color)

    selected = next(row for row in data["rows"] if row["id"] == data["selected"])
    recommended = next(row for row in data["rows"] if row["id"] == data["recommended"])
    pdf.setFillColor(navy)
    pdf.rect(0, 0, width, height, fill=1, stroke=0)
    label("FREIGHT AI AGENT", 48, height-68, 13, white, True)
    label("Procurement decision", 48, height-175, 35, white, True)
    label("Guangzhou to Baku  /  DEMO-RFQ-001", 48, height-220, 15, white)
    pdf.setFillColor(violet)
    pdf.roundRect(48, height-430, width-96, 154, 15, fill=1, stroke=0)
    label("SIMULATED SELECTION", 70, height-308, 11, white, True)
    label(selected["supplier"], 70, height-347, 22, white, True)
    label(f"USD {selected['total']:,} per 40HC container", 70, height-386, 15, white)
    label("Fictional offers and actions. No shipment was booked.", 48, height-484, 12, white)
    footer(1, white)
    pdf.showPage()

    label("Supplier comparison", 48, height-72, 28, navy, True)
    label("Confirmed USD totals per 40HC container", 48, height-100, 12, muted)
    maximum = max(row["total"] for row in data["rows"])
    for index, row in enumerate(data["rows"]):
        y = height-155-index*66
        label(row["supplier"], 48, y, 12, navy, True)
        label(f"USD {row['total']:,}  /  {row['days']} days", 386, y, 11, navy)
        pdf.setFillColor(violet if row["id"] == recommended["id"] else HexColor("#bcc5d6"))
        pdf.roundRect(48, y-22, 410*row["total"]/maximum, 10, 4, fill=1, stroke=0)
    label("Why this offer?", 48, height-391, 17, navy, True)
    label(f"{recommended['supplier']} has the lowest confirmed cost.", 48, height-417)
    label(f"The revised offer from Supplier B is USD {data['difference']:,} higher.", 48, height-437)
    label("Evidence and decision log", 48, height-495, 17, navy, True)
    label("DEMO-B: base offer USD 2,200, destination handling initially unknown.", 48, height-521)
    label(data["reply"], 48, height-541)
    label("Operator approved the simulated draft and confirmed the selection.", 48, height-561)
    footer(2, muted)
    pdf.showPage()
    pdf.save()
    return stream.getvalue()
