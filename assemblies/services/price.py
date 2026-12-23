"""Расчёт цены сборки (вкладка «Расчет цены» на странице сборки)."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from assemblies.services.goods import assembly_lines


def _to_decimal(value) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def build_assembly_price(assembly) -> dict:
    """Строки сборки с актуальными ценами SKU и итогом."""
    from cart.serializers import _resolve_sku_price

    lines = assembly_lines(assembly)
    items = []
    total = Decimal('0')
    missing_prices = 0

    for idx, line in enumerate(lines, start=1):
        sku_id = line.get('sku_id')
        price_raw = None
        try:
            price_raw = _resolve_sku_price(sku_id).get('price')
        except Exception:
            price_raw = None
        price = _to_decimal(price_raw)
        qty = int(line.get('quantity') or 0)
        if price is None:
            missing_prices += 1
            line_sum = None
        else:
            line_sum = price * qty
            total += line_sum

        items.append({
            'n': idx,
            'sku_id': sku_id,
            'code': line.get('code') or '',
            'name': line.get('name') or '',
            'quantity': qty,
            'price': float(price) if price is not None else None,
            'sum': float(line_sum) if line_sum is not None else None,
            'path': line.get('path') or '',
        })

    return {
        'assembly_id': assembly.id,
        'assembly_name': assembly.name,
        'items': items,
        'total': float(total),
        'lines_count': len(items),
        'missing_prices': missing_prices,
        'currency': 'RUB',
    }
