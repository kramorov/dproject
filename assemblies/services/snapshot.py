"""
assemblies/services/snapshot.py

Сериализация закреплённой сборки в самодостаточный снимок (JSON).

Снимок — производная копия результата подбора на момент fixate:
используется для портируемости (КП/счёт), истории и «отката» без обращения
к живым FK. Источник истины — дерево ComponentRequirement.

Вложенные сборки-модули (assembly_ref) инлайнятся рекурсивно: их компоненты
попадают в тот же плоский список с префиксованным ``path`` и ``module_ref_id``,
поэтому снимок самодостаточен (не требует живых ссылок на модули).
"""
from __future__ import annotations

from assemblies.models import AssemblyRequirements


def build_assembly_snapshot(assembly: AssemblyRequirements) -> dict:
    """Полный сериализованный снимок сборки (без изменения БД).

    Returns:
        dict с глобальными требованиями, метаданными и плоским списком
        компонентов в порядке дерева (order), включая вложенные модули.
    """
    components = []
    seen = {assembly.id}

    def walk(components_qs, root_parent, path_prefix="", module_ref_id=None):
        qs = components_qs.select_related("equipment_type", "selected_sku").order_by("order", "path")
        for cr in qs:
            # Модульные корни (parent_id=None внутри модуля) вешаем на узел-ссылку.
            parent = cr.parent_id if cr.parent_id is not None else root_parent
            path = f"{path_prefix}{cr.path}"
            components.append({
                "id": cr.id,
                "path": path,
                "level": cr.level,
                "order": cr.order,
                "parent": parent,
                "equipment_type": cr.equipment_type.code if cr.equipment_type else None,
                "composition_group_node_id": cr.composition_group_node_id,
                "included": cr.included,
                "quantity": cr.quantity,
                "assembly_ref_id": cr.assembly_ref_id,
                "module_ref_id": module_ref_id,
                "status": cr.status,
                "own_requirements": cr.own_requirements or {},
                "effective_requirements": cr.effective_requirements or {},
                "cascade_params": cr.cascade_params or {},
                "selected_sku_id": cr.selected_sku_id,
                "selected_sku_code": cr.selected_sku.code if cr.selected_sku else None,
                "selected_product_specs": cr.selected_product_specs or {},
                "accessory_meta": cr.accessory_meta or {},
                "group_type": cr.group_type,
            })

            if cr.assembly_ref_id and cr.assembly_ref_id not in seen:
                seen.add(cr.assembly_ref_id)
                walk(
                    cr.assembly_ref.components,
                    root_parent=cr.id,
                    path_prefix=f"{path}/",
                    module_ref_id=cr.assembly_ref_id,
                )

    walk(assembly.components, root_parent=None)

    return {
        "assembly_id": assembly.id,
        "name": assembly.name,
        "revision": assembly.revision,
        "status": assembly.status,
        "is_template": assembly.is_template,
        "composition_group": (
            assembly.composition_group.code if assembly.composition_group else None
        ),
        "requirement_version_id": str(assembly.requirement_version_id)
        if assembly.requirement_version_id else None,
        "global_requirements": assembly.global_requirements or {},
        "components": components,
        "total_components": len(components),
    }
