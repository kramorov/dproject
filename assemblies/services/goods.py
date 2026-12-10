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


def assembly_lines(assembly: AssemblyRequirements) -> list[dict]:
    """Плоские строки товаров сборки (включённые компоненты с selected_sku).

    Returns:
        [{'sku_id', 'code', 'name', 'quantity', 'path'}, ...]
        Вложенные сборки-модули разворачиваются с quantity = родитель × ребёнок.
    """
    lines: list[dict] = []

    def walk(components, multiplier: int, seen: set):
        for cr in components.filter(included=True).order_by("order", "path"):
            qty = (cr.quantity or 1) * multiplier

            if cr.assembly_ref_id and cr.assembly_ref_id not in seen:
                # Вложенная сборка — рекурсия в её дерево (защита от циклов).
                seen.add(cr.assembly_ref_id)
                walk(cr.assembly_ref.components, qty, seen)
                seen.discard(cr.assembly_ref_id)
                continue

            if cr.selected_sku_id:
                sku = cr.selected_sku
                lines.append({
                    "sku_id": sku.id,
                    "code": getattr(sku, "code", "") or "",
                    "name": getattr(sku, "name", "") or "",
                    "quantity": qty,
                    "path": cr.path,
                })

    walk(assembly.components, 1, {assembly.id})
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
            request.goods.all().delete()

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
            cart.items.all().delete()

        for line in lines:
            CartItem.objects.create(
                cart=cart,
                sku_id=line["sku_id"],
                quantity=line["quantity"],
            )

    return cart, lines
