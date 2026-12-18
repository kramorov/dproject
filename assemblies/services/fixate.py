"""Сервис fixate — закрепление сборки (draft → fixed).

Guard: все узлы должны быть в терминальном статусе (selected или skipped).
revision = глубина цепочки состава (parent_assembly) + 1:
    первая сборка линии → 1, следующий fork состава → 2, ...
    смена требований (parent_assembly=None) сбрасывает к 1.
"""
from __future__ import annotations

from django.utils import timezone

from assemblies.models import AssemblyRequirements
from assemblies.services.snapshot import build_assembly_snapshot
from assemblies.services.identity import compute_assembly_fingerprint, generate_assembly_name

TERMINAL_STATUSES = ("selected", "skipped")


def fixate(assembly: AssemblyRequirements, *, user=None, comment: str = "") -> AssemblyRequirements:
    """Закрепляет draft → fixed (смена статуса той же записи, без копии).

    Перед закреплением считает отпечаток состава и ищет уже закреплённую
    сборку с тем же составом. Если такая есть — возвращает её (дедупликация),
    а текущий draft НЕ переводится в fixed (вызывающий код должен использовать
    возвращённую сборку).

    Raises:
        ValueError: если не все узлы в терминальном статусе.
    """
    if assembly.status == "fixed":
        return assembly  # идемпотентно — повторный вызов не создаёт дубль revision

    unresolved = assembly.components.exclude(status__in=TERMINAL_STATUSES).count()
    if unresolved:
        raise ValueError(
            f"Нельзя закрепить сборку #{assembly.id}: "
            f"{unresolved} узлов не в терминальном статусе ({'/'.join(TERMINAL_STATUSES)})"
        )

    unfixed_modules = [
        m for m in _collect_module_assemblies(assembly) if m.status != "fixed"
    ]
    if unfixed_modules:
        raise ValueError(
            f"Нельзя закрепить сборку #{assembly.id}: "
            f"{len(unfixed_modules)} вложенных сборок-модулей не закреплены "
            f"(сначала закрепите их): "
            + ", ".join(f"#{m.id}" for m in unfixed_modules)
        )

    fingerprint = compute_assembly_fingerprint(assembly)

    # Дедупликация: только для «содержательных» сборок (есть выбранный SKU).
    # Пустые/полностью пропущенные сборки не дедуплицируются — это рабочие черновики.
    has_selected = assembly.components.filter(selected_sku_id__isnull=False).exists()
    if has_selected:
        existing = (
            AssemblyRequirements.objects
            .filter(fingerprint=fingerprint, status="fixed")
            .exclude(pk=assembly.pk)
            .first()
        )
        if existing is not None:
            return existing  # та же сборка уже закреплена — переиспользуем

    assembly.status = "fixed"
    assembly.revision = _chain_depth(assembly) + 1
    assembly.fixed_at = timezone.now()
    assembly.fixed_by = user
    assembly.fixation_comment = comment
    # Отпечаток ставим только для «содержательных» сборок; у пустых он None,
    # чтобы не конфликтовать с partial unique-констрейнтом (NULL уникальностью
    # не считается, а пустые сборки одного кита дают одинаковый fingerprint).
    assembly.fingerprint = fingerprint if has_selected else None
    # Полный снимок результата на момент закрепления.
    assembly.snapshot = build_assembly_snapshot(assembly)
    # Автоназвание: «{model_code главного} · ASM-{номер}».
    assembly.name = generate_assembly_name(assembly)
    assembly.save(
        update_fields=[
            "status", "revision", "fixed_at", "fixed_by",
            "fixation_comment", "fingerprint", "snapshot", "name", "updated_at",
        ]
    )
    return assembly


def _chain_depth(assembly: AssemblyRequirements) -> int:
    """Глубина цепочки состава (число предков через parent_assembly)."""
    depth = 0
    current = assembly
    seen = set()
    while current.parent_assembly_id and current.parent_assembly_id not in seen:
        seen.add(current.parent_assembly_id)
        current = current.parent_assembly
        depth += 1
    return depth


def _collect_module_assemblies(assembly: AssemblyRequirements) -> list[AssemblyRequirements]:
    """Все вложенные сборки-модули (assembly_ref) транзитивно, без дублей и циклов.

    Закрепление родителя допустимо только когда все модули по цепочке уже
    закреплены — иначе snapshot разойдётся с живым деревом модуля.
    """
    modules: list[AssemblyRequirements] = []
    seen: set[int] = set()
    stack: list[AssemblyRequirements] = [assembly]
    while stack:
        current = stack.pop()
        if current.id in seen:
            continue
        seen.add(current.id)
        ref_ids = list(
            current.components.exclude(assembly_ref_id=None)
            .values_list("assembly_ref_id", flat=True)
        )
        for ref_id in ref_ids:
            if ref_id in seen:
                continue
            seen.add(ref_id)
            ref = AssemblyRequirements.objects.filter(id=ref_id).first()
            if ref is None:
                continue
            modules.append(ref)
            stack.append(ref)
    return modules
