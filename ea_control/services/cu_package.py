# ea_control/services/cu_package.py
"""
Пакет данных конфигуратора БУ для фронта (контракт slots.md §5).

Бэкенд — источник истины: доступность (Паттерн А), дефолты профиля и правила
(Паттерн В) резолвятся здесь; фронт отрисовывает дерево секций, слоты и
опции, применяет правила к видимости и отправляет выбор обратно.

Состав пакета: ``unit`` (тип БУ + сгенерированные тексты), ``sections``
(дерево узлов-секций), ``slots`` (слоты с опциями и доступностью),
``defaults`` (дефолты профиля), ``rules`` (активные правила).
"""
from core.utils.localization import pick_i18n

from ea_control.models import (CuSectionNode, CuSlot, CuSlotRule)
from core.models import ConfigSlotKind
from ea_control.services.cu_description import (_product_type_option,
                                                 build_description,
                                                 _slot_options_prefetch)
from ea_control.services.cu_code import build_codes
from ea_control.services.cu_matrix import (get_product_type_slot,
                                           get_profile_defaults, resolve_slots)

def _slot_payload(slot, options_payloads, locale=None):
    """Слот + его опции с доступностью (или None — недоступно)."""
    return {
        'code': slot.code,
        'name': pick_i18n(slot.name_i18n, locale, fallback=slot.name),
        'selection_mode': slot.selection_mode,
        'slot_kind': slot.slot_kind,
        'required': slot.required,
        'section_code': slot.section.code if slot.section_id else None,
        'options': options_payloads,
    }


def build_package(control_unit, *, model_line=None, body=None,
                  model_line_item=None, power_supply=None, mode='both',
                  snapshot=None, locale=None):
    """Собрать пакет конфигуратора для выбранного типа БУ.

    ``snapshot`` — {slot_code: option_code}: условные строки (slots.md §6)
    оцениваются по эффективному значению слота (снимок перекрывает
    std-дефолт).
    """
    resolved = resolve_slots(
        control_unit, model_line=model_line, body=body,
        model_line_item=model_line_item, power_supply=power_supply,
        mode=mode, snapshot=snapshot, locale=locale)

    product_type_slot = get_product_type_slot()
    product_type_code = product_type_slot.code if product_type_slot else None
    unit_opt = _product_type_option(control_unit)
    unit_option_code = unit_opt.code if unit_opt else ''
    defaults = get_profile_defaults(control_unit, power_supply=power_supply,
                                    mode=mode, snapshot=snapshot)

    # Статическая структура (слоты/узлы/правила/опция типа) — один набор
    # запросов. Ниже передаётся в build_description/build_codes как ``memo``,
    # чтобы visible_slots и структурный код не перечитывали её повторно.
    slots = list(CuSlot.objects.filter(is_active=True)
                 .exclude(slot_kind=ConfigSlotKind.SUBTYPE)
                 .select_related('section')
                 .prefetch_related(_slot_options_prefetch())
                 .order_by('sorting_order', 'code'))
    all_nodes = list(CuSectionNode.objects.all()
                     .order_by('sorting_order', 'code'))
    rules = list(CuSlotRule.objects.filter(is_active=True)
                 .select_related('when_slot', 'target_slot')
                 .order_by('-priority', 'id'))
    memo = {
        'slots': slots,
        'all_nodes': all_nodes,
        'rules': rules,
        'unit_opt': unit_opt,
        'product_type_slot': product_type_slot,
    }

    # опции слотов: каталог + доступность из матрицы
    slots_payload = []
    for slot in slots:
        slot_resolved = resolved.get(slot.code, {})
        by_code = {p['option_code']: p for p in slot_resolved}
        options_payload = []
        active_options = sorted(
            [o for o in slot.slot_options.all() if o.is_active],
            key=lambda o: (o.sorting_order, o.code))
        for option in active_options:
            matrix = by_code.get(option.code)
            options_payload.append({
                'code': option.code,
                'name': option.localized_name(locale),
                'kind': option.kind,
                'availability': matrix['availability'] if matrix else None,
                'is_default': matrix['is_default'] if matrix else False,
                'bundle': matrix['bundle'] if matrix else None,
                'conflicts': matrix['conflicts'] if matrix else [],
                'encoding': matrix['encoding'] if matrix else option.encoding,
                'ext_encoding': (matrix['ext_encoding'] if matrix
                                 else option.ext_encoding),
                'row_id': matrix['row_id'] if matrix else None,
            })
        slots_payload.append(_slot_payload(slot, options_payload, locale))

    # узлы-секции (дерево) — из уже загруженных all_nodes (активные), без
    # отдельного запроса; parent_code резолвится по id (включая неактивных
    # родителей — как раньше через node.parent.code).
    code_by_id = {n.id: n.code for n in all_nodes}
    sections = [
        {
            'code': node.code,
            'name': pick_i18n(node.name_i18n, locale, fallback=node.name),
            'parent_code': (code_by_id.get(node.parent_id)
                            if node.parent_id else None),
        }
        for node in all_nodes
        if node.is_active
    ]

    slot_codes = {s['code'] for s in slots_payload}
    rules_payload = []
    for rule in rules:
        if rule.when_slot.code not in slot_codes \
                and rule.when_slot.code != product_type_code:
            continue
        if rule.target_slot.code not in slot_codes:
            continue
        rules_payload.append({
            'id': rule.id,
            'when_slot': rule.when_slot.code,
            'operator': rule.when_operator,
            'when_value': rule.when_value,
            'action': rule.action,
            'scope': rule.scope,
            'target_slot': rule.target_slot.code,
            'action_value': rule.action_value,
            'priority': rule.priority,
        })

    return {
        'unit': {
            'id': control_unit.id,
            'code': control_unit.code,
            # код ОПЦИИ слота-селектора типа (CU_BASIC…) — значение для правил/снимка
            'option_code': unit_option_code,
            'name': control_unit.generate_name(locale=locale) or control_unit.name,
            'kind': control_unit.kind_id,
            'kind_display': (pick_i18n(control_unit.kind.name_i18n, locale,
                                       fallback=control_unit.kind.name)
                             if control_unit.kind_id else ''),
            # описание модификации — на той же точке резолва (напряжение/снимок),
            # что слоты/дефолты/коды (slots.md §6.6 п.2/п.5)
            'description': build_description(
                control_unit, snapshot=snapshot, locale=locale,
                power_supply=power_supply, mode=mode,
                resolved=resolved, defaults=defaults, memo=memo),
            'brand_name': str(control_unit.brand) if control_unit.brand_id else '',
        },
        'sections': sections,
        'slots': slots_payload,
        'product_type_slot': product_type_code,
        'defaults': defaults,
        'rules': rules_payload,
        **build_codes(control_unit, snapshot=snapshot,
                      power_supply=power_supply, mode=mode,
                      model_line=model_line,
                      body=body, model_line_item=model_line_item,
                      resolved=resolved, defaults=defaults, memo=memo),
    }
