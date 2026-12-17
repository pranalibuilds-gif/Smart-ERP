from decimal import Decimal
from html import escape
from io import BytesIO
from uuid import UUID

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, NotFoundError
from app.models.accounting import Ledger
from app.models.company import Company
from app.models.inventory import StockItem, Unit
from app.models.voucher import Voucher, VoucherItemLine, VoucherType


ZERO = Decimal("0")


def _pdf_text(value: object | None) -> str:
    if value is None:
        return ""
    text = escape(str(value))
    return text.encode("latin-1", errors="replace").decode("latin-1")


def _amount(value: Decimal) -> str:
    return f"{value:,.4f}"


def _watermark(canvas: Canvas, _document: SimpleDocTemplate) -> None:
    canvas.saveState()
    canvas.setFillColor(colors.HexColor("#B04040"))
    canvas.setFont("Helvetica-Bold", 52)
    canvas.translate(landscape(A4)[0] / 2, landscape(A4)[1] / 2)
    canvas.rotate(32)
    canvas.drawCentredString(0, 0, "REVERSED")
    canvas.restoreState()


def _no_watermark(_canvas: Canvas, _document: SimpleDocTemplate) -> None:
    return None


def generate_invoice_pdf(
    db: Session, company: Company, voucher_id: UUID
) -> bytes:
    voucher = db.scalar(
        select(Voucher).where(
            Voucher.id == voucher_id,
            Voucher.company_id == company.id,
        )
    )
    if voucher is None:
        raise NotFoundError("Voucher not found")
    if voucher.voucher_type not in {VoucherType.SALES, VoucherType.CREDIT_NOTE}:
        raise BusinessRuleError("PDF invoices are available for sales and credit notes only")

    party = None
    if voucher.party_ledger_id is not None:
        party = db.scalar(
            select(Ledger).where(
                Ledger.id == voucher.party_ledger_id,
                Ledger.company_id == company.id,
            )
        )
    if party is None:
        raise NotFoundError("Invoice party ledger not found")

    item_rows = db.execute(
        select(VoucherItemLine, StockItem.name, StockItem.hsn_code, Unit.symbol)
        .join(StockItem, StockItem.id == VoucherItemLine.item_id)
        .join(Unit, Unit.id == StockItem.unit_id)
        .where(
            VoucherItemLine.voucher_id == voucher.id,
            StockItem.company_id == company.id,
            Unit.company_id == company.id,
        )
        .order_by(VoucherItemLine.created_at, VoucherItemLine.id)
    )

    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        rightMargin=14 * mm,
        leftMargin=14 * mm,
        topMargin=13 * mm,
        bottomMargin=14 * mm,
        title=f"{voucher.voucher_type.value} {voucher.voucher_number}",
        author=company.name,
    )
    styles = getSampleStyleSheet()
    styles.add(
        ParagraphStyle(
            name="CompanyName",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=16,
            leading=19,
            alignment=TA_CENTER,
            spaceAfter=2,
        )
    )
    styles.add(
        ParagraphStyle(
            name="SmallCell",
            parent=styles["Normal"],
            fontSize=8,
            leading=10,
        )
    )

    story = [
        Paragraph(_pdf_text(company.name), styles["CompanyName"]),
        Paragraph(
            "<br/>".join(
                part
                for part in (
                    _pdf_text(company.address),
                    f"Tax ID: {_pdf_text(company.tax_id)}"
                    if company.tax_id
                    else "",
                    f"State: {_pdf_text(company.state)}" if company.state else "",
                    f"Phone: {_pdf_text(company.phone)}" if company.phone else "",
                    f"Email: {_pdf_text(company.email)}" if company.email else "",
                )
                if part
            ),
            styles["SmallCell"],
        ),
        Spacer(1, 5 * mm),
        Paragraph(
            "CREDIT NOTE" if voucher.voucher_type == VoucherType.CREDIT_NOTE else "SALES INVOICE",
            styles["Heading1"],
        ),
    ]
    metadata = [
        [
            Paragraph(
                f"<b>Voucher number:</b> {_pdf_text(voucher.voucher_number)}",
                styles["Normal"],
            ),
            Paragraph(
                f"<b>Date:</b> {voucher.voucher_date.isoformat()}",
                styles["Normal"],
            ),
            Paragraph(
                f"<b>Party:</b> {_pdf_text(party.name)}",
                styles["Normal"],
            ),
        ],
        [
            Paragraph(
                f"<b>Party tax ID:</b> {_pdf_text(party.gst_or_tax_id or 'N/A')}",
                styles["Normal"],
            ),
            Paragraph(
                f"<b>Address:</b> {_pdf_text(party.address or 'N/A')}",
                styles["Normal"],
            ),
            Paragraph(
                f"<b>Mobile:</b> {_pdf_text(party.mobile or 'N/A')}",
                styles["Normal"],
            ),
        ],
    ]
    metadata_table = Table(metadata, colWidths=[82 * mm, 92 * mm, 82 * mm])
    metadata_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F2F4F7")),
                ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#C7CDD4")),
                ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#D8DDE3")),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.extend([metadata_table, Spacer(1, 6 * mm)])

    table_data = [
        [
            "#",
            "Item / HSN",
            "Qty",
            "Unit",
            "Rate",
            "Taxable",
            "Tax %",
            "CGST",
            "SGST",
            "IGST",
            "Tax",
            "Total",
        ]
    ]
    taxable_total = ZERO
    tax_total = ZERO
    item_rows = list(item_rows)
    for index, (line, item_name, hsn_code, unit_symbol) in enumerate(item_rows, start=1):
        taxable = line.line_total - line.tax_amount
        taxable_total += taxable
        tax_total += line.tax_amount
        label = _pdf_text(item_name)
        if hsn_code:
            label += f"<br/><font size='7'>HSN: {_pdf_text(hsn_code)}</font>"
        table_data.append(
            [
                str(index),
                Paragraph(label, styles["SmallCell"]),
                _amount(line.quantity),
                _pdf_text(unit_symbol),
                _amount(line.rate),
                _amount(taxable),
                f"{_amount(line.tax_percent)}%",
                _amount(line.cgst_amount or ZERO)
                if line.supply_type and line.supply_type.value == "INTRA_STATE"
                else "",
                _amount(line.sgst_amount or ZERO)
                if line.supply_type and line.supply_type.value == "INTRA_STATE"
                else "",
                _amount(line.igst_amount or ZERO)
                if line.supply_type and line.supply_type.value == "INTER_STATE"
                else "",
                _amount(line.tax_amount),
                _amount(line.line_total),
            ]
        )
    if len(table_data) == 1:
        raise BusinessRuleError("Invoice has no item lines")

    item_table = Table(
        table_data,
        colWidths=[
            7 * mm, 38 * mm, 12 * mm, 10 * mm, 19 * mm, 22 * mm,
            13 * mm, 18 * mm, 18 * mm, 18 * mm, 20 * mm, 22 * mm,
        ],
        repeatRows=1,
        hAlign="LEFT",
    )
    item_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#263746")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#C7CDD4")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F6F8FA")]),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.extend([item_table, Spacer(1, 5 * mm)])
    totals = [
        ["Taxable total", _amount(taxable_total)],
        ["Tax total", _amount(tax_total)],
        ["Invoice total", _amount(voucher.total_amount)],
    ]
    totals_table = Table(totals, colWidths=[48 * mm, 36 * mm], hAlign="RIGHT")
    totals_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("LINEABOVE", (0, -1), (-1, -1), 0.8, colors.HexColor("#263746")),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(totals_table)
    if voucher.narration:
        story.extend(
            [
                Spacer(1, 4 * mm),
                Paragraph(
                    f"<b>Narration:</b> {_pdf_text(voucher.narration)}",
                    styles["Normal"],
                ),
            ]
        )

    page_callback = _watermark if voucher.is_reversed else _no_watermark
    document.build(
        story,
        onFirstPage=page_callback,
        onLaterPages=page_callback,
    )
    return buffer.getvalue()
