"""
assemblies/services/goods.py

Мост «сборка → таблица товаров (корзина) → КП».

Сборка раскладывается в плоские строки товаров по включённым компонентам с
выбранным SKU; вложенные сборки-модули (assembly_ref) разворачиваются
рекурсивно с умножением количества.
"""
from __future__ import annotations

from django.db import models, transaction

from assemblies.models import AssemblyRequirements


def iter_assembly_lines(assembly: AssemblyRequirements):
    """Yield (component, quantity, path) для включённых компонентов сборки.

    Вложенные сборки-модули (assembly_ref) разворачиваются с умножением
    количества (родитель × ребёнок); путь инлайн-компонента префиксуется
    путём узла-модуля. Узел-модуль сам в выдачу не попадает.
    """
    seen = {assembly.id}

    def walk(components, multiplier: int, prefix: str):
        for cr in components.filter(included=True).order_by("order", "path"):
            qty = (cr.quantity or 1) * multiplier
            path = f"{prefix}{cr.path}"
            if cr.assembly_ref_id and cr.assembly_ref_id not in seen:
                # Вложенная сборка — рекурсия в её дерево (защита от циклов).
                seen.add(cr.assembly_ref_id)
                yield from walk(cr.assembly_ref.components, qty, f"{path}/")
                seen.discard(cr.assembly_ref_id)
                continue
            yield cr, qty, path

    yield from walk(assembly.components, 1, "")


def assembly_lines(assembly: AssemblyRequirements) -> list[dict]:
    """Плоские строки товаров сборки (включённые компоненты с selected_sku).

    Returns:
        [{'sku_id', 'code', 'name', 'quantity', 'path'}, ...]
        Вложенные сборки-модули разворачиваются с quantity = родитель × ребёнок.
    """
    lines: list[dict] = []
    for cr, qty, path in iter_assembly_lines(assembly):
        if cr.selected_sku_id:
            sku = cr.selected_sku
            lines.append({
                "sku_id": sku.id,
                "code": getattr(sku, "code", "") or "",
                "name": getattr(sku, "name", "") or "",
                "quantity": qty,
                "path": path,
            })
    return lines


def assembly_to_request_goods(assembly, request, *, replace: bool = False) -> tuple[int, list[dict]]:
    """Добавляет строки сборки в таблицу товаров заявки (RequestGoodsItem).

    Returns:
        (created_count, lines) — число созданных строк и их описание.
    """
    from client_requests.models import RequestGoodsItem

    lines = assembly_lines(assembly)

    with transaction.atomic():
        if replace:
            # Только строки, добавленные из этой сборки — не трогаем ручные позиции.
            request.goods.filter(assembly=assembly).delete()

        max_position = request.goods.aggregate(
            _max=models.Max("position")
        )["_max"] or 0

        created = 0
        for line in lines:
            max_position += 1
            RequestGoodsItem.objects.create(
                request=request,
                sku_id=line["sku_id"],
                assembly=assembly,
                quantity=line["quantity"],
                position=max_position,
            )
            created += 1

    return created, lines


def assembly_to_cart(
    assembly: AssemblyRequirements,
    *,
    cart=None,
    client_request=None,
    replace: bool = False,
):
    """Добавляет строки сборки в корзину (создаёт её, если не передана).

    Returns:
        (cart, lines) — корзина и добавленные строки.
    """
    from cart.models import Cart, CartItem

    lines = assembly_lines(assembly)

    with transaction.atomic():
        if cart is None:
            cart = Cart.objects.create(
                cart_type=Cart.CartType.CART,
                name=assembly.name or f"Сборка #{assembly.id}",
                status=Cart.Status.ACTIVE,
                client_request=client_request,
            )
        elif replace:
            # Только позиции, добавленные из этой сборки — не трогаем ручные.
            cart.items.filter(assembly=assembly).delete()

        for line in lines:
            CartItem.objects.create(
                cart=cart,
                sku_id=line["sku_id"],
                quantity=line["quantity"],
                assembly=assembly,
            )

    return cart, lines
