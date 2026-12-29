"""
commercial/services/assembly_quotation.py

Формирование КП (.docx) напрямую из закреплённой/рабочей сборки —
без промежуточной корзины. Переиспользует рендеринг из quotation.py.
"""
from __future__ import annotations

import io
from decimal import Decimal

from docxtpl import DocxTemplate
from django.utils import timezone

from assemblies.services.goods import assembly_lines
from assemblies.services.price import build_assembly_price
from commercial.services.quotation import (
    TEMPLATE_PATH,
    _fmt_money,
    _fmt_pct,
    _to_decimal,
    _append_table,
    _append_specs,
)
from commercial.services.numbering import generate_quotation_number
from sku.models import SKU


def build_assembly_quotation(assembly, calculation=None) -> bytes:
    """Собрать КП по строкам сборки и вернуть байты .docx.

    ``calculation`` — сохранённый ``PriceCalculation`` (необязательный).
    Без него берётся свежий расчёт цены сборки (``build_assembly_price``).
    В таблицу попадают все позиции сборки, включая позиции без цены в БД.
    """
    lines = assembly_lines(assembly)

    price_data = build_assembly_price(assembly, calculation=calculation)
    currency_code = price_data.get("currency_code") or "RUB"
    currency_symbol = price_data.get("currency_symbol") or "₽"
    price_items = price_data.get("items") or []

    sku_ids = {line["sku_id"] for line in lines if line.get("sku_id")}
    sku_ids |= {row.get("sku_id") for row in price_items if row.get("sku_id")}
    sku_map = {
        s.id: s
        for s in SKU.objects.filter(id__in=sku_ids)
        .select_related("equipment_type", "brand")
    }

    from commercial.services.assembly_quotation_preview import (
        _build_specifications, _row_hide_flags, _sku_quotation_flags,
        sku_description,
    )

    sku_flags = _sku_quotation_flags(price_items)
    hidden_sku_ids = {sku_id for sku_id, f in sku_flags.items() if f.get('hide_in')}

    items = []
    total = Decimal("0")

    for row in price_items:
        hide_in, hide_article, hide_brand = _row_hide_flags(row)
        if hide_in:
            continue
        qty = int(row.get("quantity") or 0)
        raw_pnd = row.get("price_no_discount")
        raw_price = row.get("price")
        raw_sum = row.get("sum")

        price_no_discount = _to_decimal(raw_pnd) if raw_pnd is not None else None
        price = _to_decimal(raw_price) if raw_price is not None else None
        if raw_sum is not None:
            line_sum = _to_decimal(raw_sum)
        elif price is not None:
            line_sum = price * qty
        else:
            line_sum = None
        if line_sum is not None:
            total += line_sum

        sku_id = row.get("sku_id") or row.get("sku") or None
        sku = sku_map.get(sku_id) if sku_id else None
        article = "" if hide_article else (row.get("code") or "")
        if sku is not None:
            description = sku_description(
                sku, hide_article=hide_article, hide_brand=hide_brand,
            ) or row.get("name") or ""
        else:
            description = row.get("name") or ""

        items.append({
            "n": len(items) + 1,
            "article": article,
            "description": description,
            "qty": qty,
            "price_no_discount": _fmt_money(price_no_discount) if price_no_discount is not None else "",
            "discount_pct": _fmt_pct(row.get("discount_pct") or 0),
            "price": _fmt_money(price) if price is not None else "",
            "sum": _fmt_money(line_sum) if line_sum is not None else "",
        })

    specs = [
        {
            "article": spec["article"],
            "name": spec.get("description") or spec.get("name") or "",
            "rows": spec["rows"],
        }
        for spec in _build_specifications(price_items, hidden_sku_ids, sku_flags)
    ]

    context = {
        "number": generate_quotation_number(None, None),
        "date": timezone.now().strftime("%d.%m.%Y"),
        "customer": "",
        "cart_name": assembly.name or f"Сборка #{assembly.id}",
        "items": items,
        "total": _fmt_money(total) if items else _fmt_money(Decimal("0")),
        "specs": specs,
        "extended_table": True,
        "currency_code": currency_code,
        "currency_symbol": currency_symbol,
        "table_headers": [
            "№ подпункта",
            "Артикул",
            "Описание",
            "Количество",
            f"Цена без скидки, {currency_code}",
            "Скидка/наценка, %",
            f"Цена, {currency_code}",
            f"Сумма, {currency_code}",
        ],
    }

    doc = DocxTemplate(str(TEMPLATE_PATH))
    doc.render(context)
    _append_table(doc, context)
    _append_specs(doc, context)

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
