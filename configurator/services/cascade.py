"""
configurator/services/cascade.py

Каскад параметров после выбора продукта.

Единая точка входа: `cascade_after_select(component)`.

1. DerivationRule: пробрасывает значения полей выбранного продукта
   в cascade_params дочерних ComponentRequirement.
2. FittingPattern: создаёт новые ComponentRequirement для фитингов
   на основе контекста монтажа.

Ядро каскада — `resolve_derivation_params(...)` — чистая функция,
которая по паре (source_type, target_type) вычисляет словарь
{target_param: value}. Её переиспользуют оба дерева подбора:
- ComponentRequirement (configurator) — через cascade_after_select;
- SelectionNode (ai_assistant) — через TreeProcessor.select_product.
"""
from __future__ import annotations

import logging
from typing import Optional

from django.db import models

from assemblies.models import ComponentRequirement
from configurator.models import (
    DerivationRule,
    FittingPattern,
    AccessorySlot,
)
from configurator.services.registry import get_product_model_class
from configurator.services.resolver import resolve_effective_requirements
from configurator.services.condition import evaluate_condition
from configurator.services.derivation_functions import apply_function

logger = logging.getLogger(__name__)


def resolve_derivation_params(
    source_type,
    target_type,
    source_specs: dict,
    product_id: Optional[int] = None,
    global_specs: Optional[dict] = None,
    own_specs: Optional[dict] = None,
) -> dict:
    """
    Вычисляет cascade_params для пары типов (source_type → target_type).

    Это общее ядро каскада — не зависит от модели дерева (ComponentRequirement
    или SelectionNode). Переиспользуется обоими каскадами.

    Args:
        source_type: EquipmentType источника (родитель).
        target_type: EquipmentType приёмника (ребёнок).
        source_specs: dict характеристик выбранного продукта (плоский __dict__
            или вложенный по `__` путям).
        product_id: ID выбранного продукта — для fallback в БД, если значение
            не найдено в source_specs (только scope=product).
        global_specs: глобальные требования сборки (scope=global).
        own_specs: собственные требования компонента (scope=own).

    Returns:
        {target_param: value} — значения, проброшенные из источника. Пустой dict,
        если правил для пары нет или ни одно не сработало.
    """
    rules = DerivationRule.objects.filter(
        source_type=source_type,
        target_type=target_type,
        is_active=True,
    ).order_by("priority")

    source_specs = source_specs or {}
    global_specs = global_specs or {}
    own_specs = own_specs or {}

    # Контекст для condition: namespaces product/global/own + плоский фоллбэк
    # полей продукта (обратная совместимость с прежним форматом condition).
    context: dict = {}
    context.update(source_specs)
    context["product"] = source_specs
    context["global"] = global_specs
    context["own"] = own_specs

    params: dict[str, object] = {}
    for rule in rules:
        # Условие срабатывания (грамматика when)
        if rule.condition and not evaluate_condition(rule.condition, context):
            continue

        source_dict = _scope_dict(
            rule.source_scope, source_specs, global_specs, own_specs,
        )
        assignments = _build_assignments(rule)

        for target_param, spec in assignments.items():
            value = _resolve_source_value(
                rule, spec, source_dict, source_type, product_id,
            )
            if value is None:
                continue
            params[target_param] = _apply_value_spec(value, spec, context)

    return params


def cascade_after_select(component: ComponentRequirement) -> dict:
    """
    Выполняет каскад после выбора продукта в component.

    1. DerivationRule: source_type → target_type.
    2. FittingPattern: создаёт новые ComponentRequirement для фитингов.

    Returns:
        {'derived_params': {child_id: {param: value}}, 'fittings_created': N}
    """
    result = {
        'derived_params': {},
        'fittings_created': 0,
        'accessories_created': 0,
    }

    if not component.selected_sku_id or not component.equipment_type:
        return result

    # ── 1. DerivationRule cascade ──
    result['derived_params'] = _apply_derivation_rules(component)

    # ── 2. FittingPattern ──
    patterns = FittingPattern.objects.filter(
        applies_to=component.equipment_type,
        is_active=True,
    ).prefetch_related('items__equipment_type')

    if patterns:
        result['fittings_created'] = _apply_fitting_patterns(component, patterns)

    # ── 3. Accessory structure (get_ports / get_cable_gland_holes) ──
    result['accessories_created'] = _apply_accessory_structure(component)

    return result


def _apply_derivation_rules(component: ComponentRequirement) -> dict[int, dict]:
    """
    Применяет DerivationRule: для каждого дочернего компонента вычисляет
    cascade_params через resolve_derivation_params.
    """
    source_specs = component.selected_product_specs or {}
    product_id = _sku_product_id(component.selected_sku)
    assembly = component.assembly
    global_specs = assembly.global_requirements or {} if assembly else {}
    own_specs = component.own_requirements or {}

    child_crs = assembly.components.filter(
        parent=component,
        status__in=['pending', 'requirements_filled'],
    ).select_related('equipment_type')

    result = {}
    for child in child_crs:
        if not child.equipment_type:
            continue

        params = resolve_derivation_params(
            source_type=component.equipment_type,
            target_type=child.equipment_type,
            source_specs=source_specs,
            product_id=product_id,
            global_specs=global_specs,
            own_specs=own_specs,
        )
        if not params:
            continue

        child_cascade = child.cascade_params or {}
        child_cascade.update(params)
        child.cascade_params = child_cascade
        child.save(update_fields=['cascade_params'])
        result[child.id] = dict(params)

        # Пересчитываем effective_requirements
        resolve_effective_requirements(child)

    if result:
        logger.info(
            "Derivation cascade: CR #%d → %d children",
            component.id, len(result),
        )
    return result


def _apply_fitting_patterns(
    component: ComponentRequirement,
    patterns: list[FittingPattern],
) -> int:
    """
    Создаёт новые ComponentRequirement для фитингов.
    """
    assembly = component.assembly
    created_count = 0

    # Определяем максимальный order для новых компонентов
    max_order = assembly.components.aggregate(
        max_order=models.Max('order')
    )['max_order'] or 0

    for pattern in patterns:
        # Проверяем condition (контекст монтажа)
        context = component.selected_product_specs or {}
        if pattern.condition and not pattern.matches(context):
            continue

        for item in pattern.items.all():
            max_order += 1
            cr = ComponentRequirement.objects.create(
                assembly=assembly,
                equipment_type=item.equipment_type,
                composition_group_node=None,  # созданы динамически, а не из CG
                parent=component,
                path=f"{component.path}/F{max_order}",
                level=component.level + 1,
                order=max_order,
                status='pending',
                own_requirements=_resolve_fitting_config(item.config, component),
            )
            created_count += 1

    if created_count:
        logger.info(
            "FittingPattern: CR #%d → %d fitting CRs created",
            component.id, created_count,
        )
    return created_count


def _resolve_fitting_config(config: dict, component: ComponentRequirement) -> dict:
    """Разрешает ссылки на родительские параметры в конфиге фитинга."""
    resolved = {}
    source_specs = component.selected_product_specs or {}

    for key, value in config.items():
        if isinstance(value, str) and value.startswith('parent.'):
            # parent.port_size_npt → ищем в selected_product_specs
            field_path = value[7:]  # убираем 'parent.'
            resolved[key] = _get_nested_value(source_specs, field_path)
        else:
            resolved[key] = value

    return resolved


# ── Accessory structure (composite-selection.md п.1) ──

def _apply_accessory_structure(component: ComponentRequirement) -> int:
    """
    Разворачивает аксессуары из структуры выбранной модели в дерево
    «тип-слот → конкретные компоненты».

    - Тип-слот: CR с equipment_type аксессуара и accessory_meta.kind='slot'
      (галочка «нужно/не нужно» на слоте).
    - Конкретные компоненты: дети слота (порты/отверстия).

    Маппинг роль → тип оборудования и опциональность — из AccessorySlot.
    Возвращает число созданных конкретных компонентов (не слотов).
    """
    obj = _get_selected_product(component)
    if obj is None:
        return 0

    get_ports_fn = getattr(obj, 'get_ports', None)
    get_holes_fn = getattr(obj, 'get_cable_gland_holes', None)
    if not callable(get_ports_fn) and not callable(get_holes_fn):
        return 0

    slots = list(
        AccessorySlot.objects.filter(
            source_type=component.equipment_type,
            is_active=True,
        ).select_related('equipment_type')
    )
    if not slots:
        return 0

    slot_by_role = {s.role: s for s in slots}
    derived_type_ids = [s.equipment_type_id for s in slots]

    target_function = _resolve_target_function(component, obj)
    try:
        ports_list = get_ports_fn(target_function) if callable(get_ports_fn) else []
    except Exception:
        ports_list = []
    try:
        holes_list = get_holes_fn() if callable(get_holes_fn) else []
    except Exception:
        holes_list = []

    # role -> [{'thread_id': ..., 'meta': {...}}]
    grouped: dict[str, list] = {}
    for p in ports_list:
        role = p.get('role') or 'fitting'
        grouped.setdefault(role, []).append({
            'thread_id': p.get('thread_id'),
            'meta': {
                'kind': 'port',
                'role': role,
                'position': p.get('position'),
                'purpose': p.get('purpose'),
                'role_label': p.get('role_label'),
                'thread_code': p.get('thread_code'),
                'thread_name': p.get('thread_name'),
            },
        })
    for h in holes_list:
        grouped.setdefault('cable_gland', []).append({
            'thread_id': h.get('thread_id'),
            'meta': {
                'kind': 'cable_gland',
                'role': 'cable_gland',
                'position': h.get('position'),
                'purpose': h.get('purpose'),
                'thread_code': h.get('thread_code'),
                'thread_name': h.get('thread_name'),
            },
        })

    # Замена, а не дополнение: убираем прежние динамические аксессуары и
    # статичные CR производных типов. Если модель ничего не отдала —
    # статичные слоты тоже исчезают (состав модели авторитетен).
    component.children.filter(
        models.Q(accessory_meta__isnull=False)
        | models.Q(
            composition_group_node__isnull=False,
            equipment_type_id__in=derived_type_ids,
        )
    ).delete()

    assembly = component.assembly
    max_order = assembly.components.aggregate(
        max_order=models.Max('order')
    )['max_order'] or 0

    created = 0
    slots_created = 0
    for role, instances in grouped.items():
        slot = slot_by_role.get(role)
        if slot is None or not instances:
            continue

        # Тип-слот (галочка «нужно/не нужно» на нём)
        max_order += 1
        slot_cr = ComponentRequirement.objects.create(
            assembly=assembly,
            equipment_type=slot.equipment_type,
            composition_group_node=None,
            parent=component,
            path=f"{component.path}/S{max_order}",
            level=component.level + 1,
            order=max_order,
            status='pending',
            included=True,
            accessory_meta={
                'kind': 'slot',
                'slot_code': slot.code,
                'role': role,
                'group_type': slot.group_type,
            },
        )
        slots_created += 1

        # Конкретные компоненты — дети слота
        for inst in instances:
            max_order += 1
            # Резьба — производная от модели распределителя → cascade_params
            # (не own_requirements): фронт только отображает её, не редактирует.
            cascade = {}
            if inst['thread_id'] is not None:
                cascade['thread_id'] = inst['thread_id']
            meta = dict(inst['meta'])
            meta['slot_code'] = slot.code
            meta['group_type'] = slot.group_type
            ComponentRequirement.objects.create(
                assembly=assembly,
                equipment_type=slot.equipment_type,
                composition_group_node=None,
                parent=slot_cr,
                path=f"{slot_cr.path}/I{max_order}",
                level=slot_cr.level + 1,
                order=max_order,
                status='pending',
                own_requirements={},
                cascade_params=cascade,
                accessory_meta=meta,
            )
            created += 1

    if created:
        logger.info(
            "Accessory structure: CR #%d → %d slots, %d accessory CRs",
            component.id, slots_created, created,
        )
    return created


def _get_selected_product(component: ComponentRequirement):
    """Модель-инстанс выбранного продукта (по SKU или selected_product_specs)."""
    product_id = _sku_product_id(component.selected_sku)
    if product_id is None:
        specs = component.selected_product_specs or {}
        product_id = specs.get('id')
    if product_id is None or not component.equipment_type:
        return None

    try:
        model_class = get_product_model_class(component.equipment_type)
    except KeyError:
        return None
    try:
        return model_class.objects.filter(id=product_id).first()
    except Exception:
        return None


def _resolve_target_function(component: ComponentRequirement, obj) -> Optional[str]:
    """
    Целевая функция для get_ports (код '3/2'|'5/2'|'5/3').

    Требование хранится как function_id (FilterDefinition), а get_ports
    принимает код. Резолвим через тот же FK `function`, что у модели — без
    жёсткой привязки к DirectionValve.
    """
    req_id = (component.own_requirements or {}).get('function_id')
    if req_id is None:
        eff = component.effective_requirements or {}
        req_id = eff.get('function_id') or eff.get('function')

    own = getattr(obj, 'function', None)
    own_code = getattr(own, 'code', None) if own is not None else None

    if req_id is None or own is None:
        return own_code

    try:
        row = type(own).objects.filter(id=req_id).first()
        code = getattr(row, 'code', None) if row is not None else None
        return code or own_code
    except Exception:
        return own_code


# ── Helpers ──

def _scope_dict(scope: str, product: dict, global_: dict, own: dict) -> dict:
    """Выбирает словарь-источник значения по source_scope."""
    if scope == "global":
        return global_
    if scope == "own":
        return own
    return product


def _build_assignments(rule) -> dict[str, dict]:
    """Нормализует правило в {target_param: value_spec}.

    Приоритет: assignments (мульти-назначение) над одиночным
    target_param + transform (обратная совместимость).
    """
    if rule.assignments:
        return {k: (v or {}) for k, v in dict(rule.assignments).items()}
    if rule.target_param:
        spec = dict(rule.transform or {})
        return {rule.target_param: spec}
    return {}


def _resolve_source_value(rule, spec: dict, source_dict: dict, source_type, product_id) -> Optional[object]:
    """Значение из source scope по полю (spec.source переопределяет поле правила)."""
    field = spec.get("source") or rule.source_product_field
    if not field:
        return None
    value = _get_nested_value(source_dict, field)
    # Fallback: для scope=product добираем из БД продукта по id.
    if value is None and rule.source_scope == "product" and product_id is not None:
        value = _fetch_product_field(source_type, product_id, field)
    return value


def _apply_value_spec(value, spec: dict, context: dict) -> object:
    """Применяет value_spec: function > map > прямое присваивание."""
    if spec.get("function"):
        return apply_function(spec["function"], value, context)
    mapping = spec.get("map") or {}
    if mapping:
        return mapping.get(str(value), value)
    return value


def _sku_product_id(sku) -> Optional[int]:
    """Резолвит id продукта из SKU (через source_content_type + source_object_id)."""
    if sku and sku.source_content_type_id and sku.source_object_id:
        return sku.source_object_id
    return None


def _fetch_product_field(source_type, product_id: int, field_name: str) -> Optional[object]:
    """Получает значение поля напрямую из БД продукта."""
    try:
        model_class = get_product_model_class(source_type)
        if model_class is None:
            return None
        obj = model_class.objects.filter(id=product_id).first()
        if obj:
            return _get_nested_attr(obj, field_name)
    except Exception:
        pass
    return None


def _get_nested_attr(obj, path: str):
    """Traverse nested attributes via __ (e.g. 'body__max_work_torque')."""
    parts = path.split('__')
    value = obj
    for part in parts:
        value = getattr(value, part, None)
        if value is None:
            return None
    return value


def _get_nested_value(data: dict, path: str) -> Optional[object]:
    """Извлекает значение из вложенного словаря по пути через __ или ."""
    parts = path.replace('.', '__').split('__')
    value = data
    for part in parts:
        if isinstance(value, dict):
            value = value.get(part)
        elif hasattr(value, part):
            value = getattr(value, part)
        else:
            return None
        if value is None:
            return None
    return value
