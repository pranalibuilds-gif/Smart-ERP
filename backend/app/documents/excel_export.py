from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from app.schemas.reports import (
    BalanceSheetResponse,
    ProfitAndLossResponse,
    ReportType,
    StockSummaryResponse,
    TrialBalanceResponse,
)


ReportData = (
    TrialBalanceResponse
    | ProfitAndLossResponse
    | BalanceSheetResponse
    | StockSummaryResponse
)
NUMBER_FORMAT = '#,##0.0000;[Red](#,##0.0000)'
HEADER_FILL = PatternFill(fill_type="solid", fgColor="263746")


def _write_rows(
    sheet: Worksheet, headers: list[str], rows: list[list[object]]
) -> None:
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(vertical="center")

    for row in rows:
        sheet.append(row)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions

    for column in sheet.columns:
        letter = get_column_letter(column[0].column)
        width = max(
            (len(str(cell.value)) if cell.value is not None else 0 for cell in column),
            default=0,
        )
        sheet.column_dimensions[letter].width = min(max(width + 2, 12), 42)

    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top")
            if isinstance(cell.value, (int, float, Decimal)):
                cell.number_format = NUMBER_FORMAT


def generate_report_excel(report_type: ReportType, report_data: ReportData) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    if report_type == ReportType.TRIAL_BALANCE:
        if not isinstance(report_data, TrialBalanceResponse):
            raise TypeError("Trial balance export requires TrialBalanceResponse")
        sheet.title = "Trial Balance"
        rows = [
            [
                row.ledger_name,
                row.group_name,
                row.nature.value,
                row.debit,
                row.credit,
            ]
            for row in report_data.rows
        ]
        rows.append(["Total", "", "", report_data.total_debit, report_data.total_credit])
        _write_rows(sheet, ["Ledger", "Group", "Nature", "Debit", "Credit"], rows)
    elif report_type == ReportType.PROFIT_LOSS:
        if not isinstance(report_data, ProfitAndLossResponse):
            raise TypeError("Profit and loss export requires ProfitAndLossResponse")
        sheet.title = "Profit and Loss"
        rows = [["Opening stock", "", report_data.opening_stock]]
        rows.extend(
            ["Income", group.group_name, group.amount]
            for group in report_data.income_groups
        )
        rows.append(["Closing stock", "", report_data.closing_stock])
        rows.append(["Total income side", "", report_data.total_income_side])
        rows.extend(
            ["Expense", group.group_name, group.amount]
            for group in report_data.expense_groups
        )
        rows.append(["Total expense side", "", report_data.total_expense_side])
        rows.extend(
            [
                ["Gross profit", "", report_data.gross_profit],
                ["Net profit", "", report_data.net_profit],
                ["Net loss", "", report_data.net_loss],
            ]
        )
        _write_rows(sheet, ["Section", "Group", "Amount"], rows)
    elif report_type == ReportType.BALANCE_SHEET:
        if not isinstance(report_data, BalanceSheetResponse):
            raise TypeError("Balance sheet export requires BalanceSheetResponse")
        sheet.title = "Balance Sheet"
        rows = [
            ["Assets", group.group_name, group.amount]
            for group in report_data.asset_groups
        ]
        rows.append(["Asset", "Closing stock", report_data.closing_stock])
        if report_data.net_profit_or_loss < 0:
            rows.append(["Asset", "Net loss", -report_data.net_profit_or_loss])
        rows.append(["Total assets", "", report_data.total_assets])
        rows.extend(
            ["Liability / equity", group.group_name, group.amount]
            for group in report_data.liability_groups
        )
        if report_data.net_profit_or_loss > 0:
            rows.append(["Equity", "Net profit", report_data.net_profit_or_loss])
        rows.extend(
            [
                [
                    "Opening balance difference",
                    "",
                    report_data.opening_balance_difference,
                ],
                [
                    "Total liabilities and equity",
                    "",
                    report_data.total_liabilities_and_equity,
                ],
            ]
        )
        _write_rows(sheet, ["Section", "Group", "Amount"], rows)
    elif report_type == ReportType.STOCK_SUMMARY:
        if not isinstance(report_data, StockSummaryResponse):
            raise TypeError("Stock summary export requires StockSummaryResponse")
        sheet.title = "Stock Summary"
        rows = [
            [
                row.name,
                row.sku,
                row.unit_symbol,
                row.opening_qty,
                row.opening_value,
                row.inward_qty,
                row.inward_value,
                row.outward_qty,
                row.outward_value,
                row.closing_qty,
                row.closing_value,
                row.reorder_level,
                "Yes" if row.is_low_stock else "No",
            ]
            for row in report_data.rows
        ]
        rows.append(
            ["Total", "", "", "", "", "", "", "", "", "", report_data.total_closing_value]
        )
        _write_rows(
            sheet,
            [
                "Item",
                "SKU",
                "Unit",
                "Opening qty",
                "Opening value",
                "Inward qty",
                "Inward value",
                "Outward qty",
                "Outward value",
                "Closing qty",
                "Closing value",
                "Reorder level",
                "Low stock",
            ],
            rows,
        )
    else:
        raise ValueError(f"Unsupported report type: {report_type}")

    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
