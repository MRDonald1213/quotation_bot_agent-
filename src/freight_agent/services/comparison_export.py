"""Spreadsheet snapshot of the existing Supplier Master comparison."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

_DATE_FORMAT = "dd.mm.yyyy"
_MONEY_FORMAT = "#,##0.00"
_SUMMARY_FIELDS = (
    ("Quotation reference", "Quotation_Reference"),
    ("Route origin", "Origin_City"),
    ("Route destination", "Destination_City"),
    ("Transport mode", "Transport_Mode"),
    ("Cargo", "Cargo_Type"),
    ("Equipment", "Equipment_Type"),
    ("Quoted freight", "Quoted_Price"),
    ("Currency", "Currency"),
    ("Pricing basis", "Pricing_Basis"),
    ("Confirmed total", "confirmed_total"),
    ("Transit", "Delivery_Time"),
    ("Valid until", "Quotation_Valid_Until"),
    ("Payment terms", "Payment_Terms"),
    ("Total cost status", "total_cost_status"),
)
_AMOUNTS = {"Quoted_Price", "confirmed_total"}
_DATES = {"Quotation_Received_Date", "Quotation_Valid_From", "Quotation_Valid_Until"}


def _typed_value(field: str, raw: Any) -> Any:
    if raw is None or raw == "":
        return None
    try:
        if field in _AMOUNTS:
            amount = Decimal(str(raw).replace(",", ""))
            return amount if amount.is_finite() else None
        if field in _DATES:
            return date.fromisoformat(str(raw)[:10])
    except (InvalidOperation, ValueError):
        return raw
    return raw


def _write_row(sheet: Worksheet, row: int, values: list[Any], *, header: bool = False) -> None:
    for index, value in enumerate(values, 2):
        cell = sheet.cell(row, index, value)
        # Source text may begin with "=". A snapshot must preserve it as text.
        if isinstance(value, str):
            cell.data_type = "s"
        cell.font = Font(name="Helvetica Neue", size=10, bold=header,
                         color="233B50" if header else "17232D")
        cell.alignment = Alignment(vertical="center", wrap_text=True,
                                   horizontal="center" if header else None)
        if header:
            cell.fill = PatternFill("solid", fgColor="E6EFF5")
        if isinstance(value, Decimal):
            cell.number_format = _MONEY_FORMAT
        elif isinstance(value, date):
            cell.number_format = _DATE_FORMAT


def _sheet(workbook: Workbook, name: str, title: str) -> Worksheet:
    sheet = workbook.create_sheet(name)
    sheet.sheet_view.showGridLines = False
    sheet.column_dimensions["A"].width = 2.83
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    _write_row(sheet, 2, [title])
    sheet["B2"].font = Font(name="Helvetica Neue", size=14, bold=True, color="233B50")
    _write_row(sheet, 3, [name])
    return sheet


def comparison_filename(arrival_date: date, route: str | None) -> str:
    route_slug = re.sub(r"[^\w-]+", "_", route or "All_routes").strip("_")[:80]
    return f"Freight_Comparison_{arrival_date:%d.%m.%Y}_{route_slug or 'Route'}.xlsx"


def export_comparison(report: dict, arrival_date: date) -> bytes:
    workbook = Workbook()
    workbook.remove(workbook.active)
    workbook.iso_dates = False
    quotes = report["quotes"]
    groups = report["groups"]
    by_id = {quote["Quotation_ID"]: quote for quote in quotes}
    summary = _sheet(workbook, "Summary", "Daily freight comparison")
    _write_row(summary, 5, ["Arrival date", arrival_date])
    _write_row(summary, 6, ["Compatible groups", len(groups)])
    _write_row(summary, 7, ["Daily quotations", len(quotes)])
    _write_row(summary, 9, ["Field", *[q["Supplier_Name"] for q in quotes]], header=True)
    best = {group["lowest_confirmed_total_quote_id"] for group in groups}
    for row, (label, key) in enumerate(_SUMMARY_FIELDS, 10):
        _write_row(summary, row, [label, *[_typed_value(key, q.get(key)) for q in quotes]])
        if key == "confirmed_total":
            for column, quote in enumerate(quotes, 3):
                if quote["Quotation_ID"] in best:
                    summary.cell(row, column).fill = PatternFill("solid", fgColor="E7F7EE")
    _write_row(summary, 24, ["Confirmed charges above freight"])
    for column in range(3, 3 + len(quotes)):
        letter = get_column_letter(column)
        cell = summary.cell(24, column, f'=IF(COUNT({letter}16,{letter}19)=2,{letter}19-{letter}16,"Unconfirmed")')
        cell.number_format = _MONEY_FORMAT
    summary.freeze_panes = "C10"

    prices = _sheet(workbook, "Price Breakdown", "Quoted rates and documented charges")
    _write_row(prices, 5, ["Supplier", "Reference", "Charge", "Currency", "Amount or source wording"], header=True)
    row = 6
    for quote in quotes:
        for label, key in (("Quoted freight", "Quoted_Price"), ("Fuel surcharge", "Fuel_Surcharge"),
                           ("Additional charges", "Additional_Charges"), ("Included charges", "Included_Charges"),
                           ("Excluded charges", "Excluded_Charges"), ("Confirmed total", "confirmed_total")):
            _write_row(prices, row, [quote["Supplier_Name"], quote["Quotation_Reference"], label,
                                     quote["Currency"], _typed_value(key, quote.get(key))])
            row += 1
    prices.freeze_panes = "B6"

    advice = _sheet(workbook, "AI Recommendation", "Comparison results")
    _write_row(advice, 5, ["Calculated findings. The daily CSV includes the briefing shown on screen."])
    _write_row(advice, 7, ["Route", "Lowest confirmed total", "Fastest documented transit",
                            "Offers with unconfirmed totals"], header=True)
    for row, group in enumerate(groups, 8):
        lowest = by_id.get(group["lowest_confirmed_total_quote_id"], {})
        fastest = by_id.get(group["fastest_quote_id"], {})
        _write_row(advice, row, [group["route"], lowest.get("Supplier_Name"),
                                 fastest.get("Supplier_Name"), group["quotes_with_unknown_total"]])
    advice.freeze_panes = "B8"

    detail = _sheet(workbook, "Quotations", "Supplier quotations")
    fields = list(dict.fromkeys(key for quote in quotes for key, value in quote.items()
                                if not key.startswith("_") and not isinstance(value, (dict, list))))
    _write_row(detail, 5, [field.replace("_", " ") for field in fields], header=True)
    for row, quote in enumerate(quotes, 6):
        _write_row(detail, row, [_typed_value(key, quote.get(key)) for key in fields])
    detail.freeze_panes = "B6"

    if report.get("brand"):
        for sheet in workbook.worksheets:
            _write_row(sheet, 3, [report["brand"]])
    for sheet, header in ((prices, 5), (detail, 5), (advice, 7)):
        sheet.auto_filter.ref = f"B{header}:{get_column_letter(sheet.max_column)}{sheet.max_row}"
    for sheet in workbook.worksheets:
        for column in range(2, sheet.max_column + 1):
            widths = (max(map(len, str(sheet.cell(row, column).value or "").splitlines()), default=0)
                      for row in range(2, sheet.max_row + 1))
            sheet.column_dimensions[get_column_letter(column)].width = max(15, min(64, max(widths) + 3))
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()
