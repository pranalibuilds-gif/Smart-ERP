from sqlalchemy import String, cast, func, literal, select, union_all
from sqlalchemy.orm import Session

from app.models.accounting import Ledger
from app.models.inventory import StockItem
from app.models.sales_document import SalesDocument
from app.models.voucher import Voucher


def search_company(
    db: Session,
    company_id,
    *,
    query: str,
    limit: int = 5,
) -> list[dict]:
    search_term = query.strip()
    pattern = f"%{search_term}%"

    queries = [
        select(
            literal("ledger").label("entity_type"),
            Ledger.id.label("id"),
            Ledger.name.label("title"),
            Ledger.gst_or_tax_id.label("subtitle"),
            (literal("/masters?ledger_id=") + cast(Ledger.id, String)).label(
                "route"
            ),
            func.lower(Ledger.name)
            .startswith(search_term.lower())
            .label("prefix_match"),
        ).where(
            Ledger.company_id == company_id,
            Ledger.is_active.is_(True),
            Ledger.name.ilike(pattern) | Ledger.gst_or_tax_id.ilike(pattern),
        ),
        select(
            literal("stock_item").label("entity_type"),
            StockItem.id.label("id"),
            StockItem.name.label("title"),
            StockItem.sku.label("subtitle"),
            (literal("/masters?item_id=") + cast(StockItem.id, String)).label(
                "route"
            ),
            func.lower(StockItem.name)
            .startswith(search_term.lower())
            .label("prefix_match"),
        ).where(
            StockItem.company_id == company_id,
            StockItem.is_active.is_(True),
            StockItem.name.ilike(pattern)
            | StockItem.sku.ilike(pattern)
            | StockItem.hsn_code.ilike(pattern),
        ),
        select(
            literal("voucher").label("entity_type"),
            Voucher.id.label("id"),
            Voucher.voucher_number.label("title"),
            Voucher.narration.label("subtitle"),
            (literal("/vouchers/") + cast(Voucher.id, String)).label("route"),
            func.lower(Voucher.voucher_number)
            .startswith(search_term.lower())
            .label("prefix_match"),
        ).where(
            Voucher.company_id == company_id,
            Voucher.voucher_number.ilike(pattern)
            | Voucher.narration.ilike(pattern),
        ),
        select(
            literal("sales_document").label("entity_type"),
            SalesDocument.id.label("id"),
            SalesDocument.document_number.label("title"),
            SalesDocument.notes.label("subtitle"),
            (
                literal("/sales-documents/")
                + cast(SalesDocument.id, String)
            ).label("route"),
            func.lower(SalesDocument.document_number)
            .startswith(search_term.lower())
            .label("prefix_match"),
        ).where(
            SalesDocument.company_id == company_id,
            SalesDocument.document_number.ilike(pattern)
            | SalesDocument.notes.ilike(pattern),
        ),
    ]
    results = union_all(*queries).subquery()
    rows = db.execute(
        select(
            results.c.entity_type,
            results.c.id,
            results.c.title,
            results.c.subtitle,
            results.c.route,
        )
        .order_by(results.c.prefix_match.desc(), results.c.title)
        .limit(limit)
    )
    return [
        {
            "entity_type": row.entity_type,
            "id": row.id,
            "title": row.title,
            "subtitle": row.subtitle,
            "route": row.route,
        }
        for row in rows
    ]
