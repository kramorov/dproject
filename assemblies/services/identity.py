"""Идентичность сборки: отпечаток состава, главный компонент, автоназвание.

Отпечаток (fingerprint) — детерминированный SHA-256 конфигурации сборки
(composition_group + global_requirements + выбранные SKU/требования компонентов).
Используется для дедупликации закреплённых сборок: одинаковый состав = один
отпечаток = одна запись в БД, сборки переиспользуются в разных проектах.

Автоназвание — «{model_code главного} · ASM-{номер}»; номер берётся из
DocumentNumerator (префикс «ASM»).
"""
from __future__ import annotations

import hashlib
import json

from assemblies.models import AssemblyRequirements
from assemblies.services.snapshot import build_assembly_snapshot

# Поля компонента, входящие в отпечаток состава: конфигурация, а не жизненный
# цикл (status) и не идентичность записи (id/path/assembly_ref_id/timestamps).
_COMPONENT_FINGERPRINT_FIELDS = (
    "equipment_type",
    "included",
    "quantity",
    "own_requirements",
    "selected_sku_id",
    "group_type",
    "accessory_meta",
)


def compute_assembly_fingerprint(assembly: AssemblyRequirements) -> str:
    """SHA-256 канонического состава сборки (включая вложенные модули).

    Две одинаковые по составу сборки дают одинаковый отпечаток — независимо от
    id/названия/ревизии/времени/статусов узлов.
    """
    snap = build_assembly_snapshot(assembly)
    canonical = {
        "composition_group": snap.get("composition_group"),
        "global_requirements": snap.get("global_requirements") or {},
        "components": [
            {k: c.get(k) for k in _COMPONENT_FINGERPRINT_FIELDS}
            for c in snap.get("components", [])
        ],
    }
    payload = json.dumps(canonical, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def get_assembly_main_component(assembly: AssemblyRequirements):
    """Главный компонент сборки (для автоназвания и «первого компонента»).

    Приоритет:
      1. composition_group.main_equipment_type — явно заданный главный тип;
      2. иначе — первый включённый не-slot узел с equipment_type в порядке дерева.
    """
    cg = assembly.composition_group
    main_et = cg.main_equipment_type if cg else None
    qs = assembly.components.filter(included=True).select_related("selected_sku")

    if main_et:
        cr = qs.filter(equipment_type=main_et).order_by("order").first()
        if cr is not None:
            return cr

    for cr in qs.filter(equipment_type__isnull=False).order_by("order"):
        if (cr.accessory_meta or {}).get("kind") != "slot":
            return cr
    return None


def _component_model_code(cr) -> str:
    specs = cr.selected_product_specs or {}
    for key in ("code", "body_code", "sku_code"):
        value = specs.get(key)
        if value:
            return str(value)
    if cr.selected_sku_id and cr.selected_sku:
        return cr.selected_sku.code or ""
    return ""


def generate_assembly_name(assembly: AssemblyRequirements) -> str:
    """«{model_code главного} · ASM-{номер}» (формат B, префикс ASM)."""
    from documents.models import DocumentNumerator

    main = get_assembly_main_component(assembly)
    model_code = _component_model_code(main) if main else ""
    number = DocumentNumerator.get_next_code("ASM")
    base = model_code or f"Сборка-{assembly.id}"
    return f"{base} · {number}"
