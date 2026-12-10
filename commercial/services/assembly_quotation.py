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
from commercial.services.quotation import (
    TEMPLATE_PATH,
    _fmt_money,
    _to_decimal,
    _append_table,
    _append_specs,
    _extract_spec_rows,
)
from commercial.services.numbering import generate_quotation_number
from cart.serializers import _resolve_sku_price
from sku.models import SKU


def build_assembly_quotation(assembly) -> bytes:
    """Собрать КП по строкам сборки и вернуть байты .docx."""
    lines = assembly_lines(assembly)

    sku_ids = [line["sku_id"] for line in lines]
    sku_map = {
        s.id: s
        for s in SKU.objects.filter(id__in=sku_ids)
        .select_related("equipment_type", "brand")
    }

    items = []
    specs = []
    specs_seen = set()
    total = Decimal("0")

    for idx, line in enumerate(lines, start=1):
        price = _to_decimal(_resolve_sku_price(line["sku_id"]).get("price"))
        qty = int(line["quantity"] or 0)
        line_sum = price * qty
        total += line_sum

        article = line["code"] or ""
        description = line["name"] or ""

        items.append({
            "n": idx,
            "article": article,
            "description": description,
            "qty": qty,
            "price": _fmt_money(price),
            "sum": _fmt_money(line_sum),
        })

        if line["sku_id"] not in specs_seen:
            specs_seen.add(line["sku_id"])
            specs.append({
                "article": article,
                "name": description,
                "rows": _extract_spec_rows(sku_map.get(line["sku_id"]), []),
            })

    context = {
        "number": generate_quotation_number(None, None),
        "date": timezone.now().strftime("%d.%m.%Y"),
        "customer": "",
        "cart_name": assembly.name or f"Сборка #{assembly.id}",
        "items": items,
        "total": _fmt_money(total),
        "specs": specs,
    }

    doc = DocxTemplate(str(TEMPLATE_PATH))
    doc.render(context)
    _append_table(doc, context)
    _append_specs(doc, context)

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
