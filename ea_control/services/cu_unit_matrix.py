# ea_control/services/cu_unit_matrix.py
"""
Редактируемая матрица профиля БУ (вкладка «Редактор доступных опций»
редактора БУ).

Профиль БУ — бесскоуповые строки матрицы (``brand``/``model_line``/``body``/
``model_line_item`` пусты, ``control_unit`` = тип БУ, ``mode`` = both). Здесь
пользователь для каждого слота помечает опции «стандарт / опция / недоступно»;
строка с конкретным напряжением (``power_supply``) перекрывает строку «любое
напряжение» (``power_supply=None``) — та же семантика, что в
``cu_matrix.resolve_slots``.

Семантика записи (``apply_unit_matrix_changes``):

- ``std``/``opt`` — создать/обновить профильную строку на выбранном
  напряжении; ``std`` помечает ``is_default``;
- ``na`` — «опция недоступна»: на «любом напряжении» удаляет профильную
  строку (нет строки = недоступно); на конкретном напряжении пишет явную
  ``na``-строку, перекрывающую унаследованную ``std``/``opt`` из базового
  профиля (тот же смысл, что в ``cu_matrix.resolve_slots``);
- ``inherit`` — «наследовать от базового профиля»: снять переопределение
  на конкретном напряжении (удалить строку) и вернуться к значению
  «любого напряжения». На «любом напряжении» действия не имеет.

В отличие от «Описания БУ» (``cu_report``, только чтение, агрегат std > opt),
этот сервис возвращает эффективную доступность с привязкой к строке
(``row_id``) и умеет перезаписывать профильные строки.
"""
from ea_control.models import (CuMatrixEntry, CuMatrixMode, CuSlot,
                               CuSlotOption, CuSlotRule)
from core.models import ConfigSlotKind
from core.utils.localization import localized_name


class MatrixValidationError(ValueError):
    """Ошибка валидации изменения матрицы (API возвращает 400)."""


def _option_name(option, locale=None):
    """Дружелюбное имя опции: из типизированной нагрузки по kind.

    ``CuSlotOption.localized_name`` раскрывает unit/local_control/unit_power/
    cable_gland/display, но для signal/heater/power/logic
    возвращает код — здесь берём имя физической сущности напрямую.
    """
    kind = option.kind
    if kind == 'signal':
        for fk in ('control_signal', 'feedback_signal', 'protocol'):
            obj = getattr(option, fk, None)
            if obj is not None:
                return localized_name(obj, locale)
    elif kind == 'heater' and option.heater_supply_id:
        return localized_name(option.heater_supply, locale)
    elif kind == 'power' and option.signal_power_id:
        return localized_name(option.signal_power, locale)
    elif kind == 'logic' and option.control_logic_id:
        return localized_name(option.control_logic, locale)
    return option.localized_name(locale)


def _profile_rows(control_unit):
    return (CuMatrixEntry.objects
            .filter(control_unit=control_unit,
                    brand__isnull=True, model_line__isnull=True,
                    body__isnull=True, model_line_item__isnull=True,
                    when_slot__isnull=True,
                    mode=CuMatrixMode.BOTH)
            .exclude(slot__slot_kind=ConfigSlotKind.SUBTYPE)
            .select_related('slot', 'option'))


def _profile_row_qs(control_unit, power_supply):
    """Базовый queryset профильных строк на выбранном напряжении.

    Условные строки (``when_slot`` задан, slots.md §6) сюда не входят: это
    переопределения по условию, редактируются в отдельной вкладке
    «Зависимости», а не в профиле типа БУ.
    """
    return CuMatrixEntry.objects.filter(
        control_unit=control_unit,
        brand__isnull=True, model_line__isnull=True,
        body__isnull=True, model_line_item__isnull=True,
        when_slot__isnull=True,
        power_supply=power_supply, mode=CuMatrixMode.BOTH)


def _conditional_rows(control_unit):
    """Условные строки матрицы (when_slot задан, slots.md §6) для БУ.

    Возвращает {option_id: [CuMatrixEntry, ...]} — профильные условные строки
    (скоуп пуст), где опция-цель получает доступность по условию
    (``when_slot``/``when_options``), отсортированные по ``-priority`` и ``id``.
    """
    rows = (CuMatrixEntry.objects
            .filter(control_unit=control_unit, when_slot__isnull=False,
                    is_active=True,
                    brand__isnull=True, model_line__isnull=True,
                    body__isnull=True, model_line_item__isnull=True)
            .exclude(slot__slot_kind=ConfigSlotKind.SUBTYPE)
            .select_related('when_slot')
            .prefetch_related('when_options'))
    out = {}
    for r in rows:
        if r.option_id:
            out.setdefault(r.option_id, []).append(r)
    for lst in out.values():
        lst.sort(key=lambda r: (-r.priority, r.id or 0))
    return out


def _control_unit_option_code(control_unit):
    """Код опции слота-селектора типа для типа БУ (значение в снимке/правилах)."""
    opt = (CuSlotOption.objects
           .filter(slot__slot_kind=ConfigSlotKind.SUBTYPE, control_unit=control_unit)
           .first())
    return opt.code if opt else None


def _unit_rules(control_unit):
    """Правила типа БУ для каждого целевого слота (exact / in / not_in).

    Возвращает {target_slot_id: CuSlotRule} — применимое правило для этого
    БУ (exact по коду опции приоритетнее списка in/not_in, содержащего код).
    """
    opt_code = _control_unit_option_code(control_unit)
    if not opt_code:
        return {}
    rules = list(CuSlotRule.objects.filter(
        when_slot__slot_kind=ConfigSlotKind.SUBTYPE, is_active=True))
    out = {}
    for op in ('exact', 'in', 'not_in'):
        for r in rules:
            if r.target_slot_id in out or r.when_operator != op:
                continue
            if op == 'exact':
                if r.when_value == opt_code:
                    out[r.target_slot_id] = r
            else:
                if isinstance(r.when_value, list) and opt_code in r.when_value:
                    out[r.target_slot_id] = r
    return out


def build_unit_matrix(control_unit, power_supply=None, locale=None):
    """Эффективная матрица профиля БУ: слоты с опциями и доступностью.

    ``power_supply`` — координата напряжения (None = «любое»). Для каждой
    опции возвращается ``availability`` (std/opt/na), ``row_id`` (строка,
    определяющая доступность; None — строки нет), ``inherited`` (при просмотре
    конкретного напряжения у опции нет собственного переопределения — её
    значение наследуется из профиля «любое напряжение», включая случай
    «нет строки = na» и «перенаслоение» — строка, повторяющая базовое
    значение). Для просмотра «любое напряжение» также возвращается
    ``has_voltage_diff`` — есть ли хотя бы на одном конкретном напряжении
    строка с доступностью, отличной от базовой (фронт подсвечивает такую
    опцию как «есть отличия по напряжениям»).
    """
    rows = list(_profile_rows(control_unit))
    by_pair = {}
    for r in rows:
        if not r.option_id:
            continue
        by_pair.setdefault((r.slot_id, r.option_id), []).append(r)

    slots = list(CuSlot.objects.filter(is_active=True)
                 .exclude(slot_kind=ConfigSlotKind.SUBTYPE)
                 .select_related('section')
                 .prefetch_related('slot_options')
                 .order_by('sorting_order', 'code'))

    ps_id = power_supply.id if power_supply is not None else None
    rules_by_slot = _unit_rules(control_unit)
    conditions_by_option = _conditional_rows(control_unit)
    slots_payload = []
    for slot in slots:
        rule = rules_by_slot.get(slot.id)
        options = []
        for option in sorted(
                [o for o in slot.slot_options.all() if o.is_active],
                key=lambda o: (o.sorting_order, o.code)):
            pairs = by_pair.get((slot.id, option.id), [])
            exact = None
            fallback = None
            for r in pairs:
                if ps_id is not None and r.power_supply_id == ps_id:
                    exact = r
                elif r.power_supply_id is None:
                    fallback = r
            effective = exact or fallback
            base_av = fallback.availability if fallback else 'na'
            # строка на конкретном напряжении, повторяющая базовое значение, —
            # перенаслоение: считаем её наследуемой (без собственного выбора)
            redundant = (exact is not None and fallback is not None
                         and exact.availability == fallback.availability)
            inherited = (ps_id is not None and (exact is None or redundant))
            has_voltage_diff = False
            if ps_id is None:
                # на «любом напряжении»: есть ли на каком-то конкретном
                # напряжении строка с доступностью, отличной от базовой
                has_voltage_diff = any(
                    r.power_supply_id is not None and r.availability != base_av
                    for r in pairs)
            options.append({
                'id': option.id,
                'code': option.code,
                'name': _option_name(option, locale),
                'kind': option.kind,
                'availability': effective.availability if effective else 'na',
                'is_default': effective.is_default if effective else False,
                'row_id': None if inherited else (effective.id if effective else None),
                'inherited': inherited,
                'has_voltage_diff': has_voltage_diff,
                'conditions': [
                    {
                        'id': r.id,
                        'when_slot': r.when_slot_id,
                        'when_slot_code': r.when_slot.code,
                        'when_operator': r.when_operator,
                        'when_options': [o.id for o in r.when_options.all()],
                        'availability': r.availability,
                        'priority': r.priority,
                    }
                    for r in conditions_by_option.get(option.id, [])
                ],
            })
        slots_payload.append({
            'id': slot.id,
            'code': slot.code,
            'name': localized_name(slot, locale),
            'section_id': slot.section_id,
            'section_code': slot.section.code if slot.section_id else None,
            'selection_mode': slot.selection_mode,
            'required': slot.required,
            'options': options,
            'rule': {
                'action': rule.action if rule else None,
                'action_value': rule.action_value if rule else None,
                'operator': rule.when_operator if rule else None,
                'when_value': rule.when_value if rule else None,
            },
        })

    control_unit_options = [
        {'code': o.code, 'name': o.localized_name(locale) or o.name or o.code}
        for o in CuSlotOption.objects.filter(
            slot__slot_kind=ConfigSlotKind.SUBTYPE, is_active=True).order_by(
            'sorting_order', 'code')]

    return {
        'unit': {
            'id': control_unit.id,
            'code': control_unit.code,
            'name': localized_name(control_unit, locale) or control_unit.name,
            'option_code': _control_unit_option_code(control_unit),
        },
        'power_supply': ps_id,
        'slots': slots_payload,
        'control_unit_options': control_unit_options,
    }


def _validate_single_default(control_unit, power_supply, slots, valid):
    """single/xor-слот: не более одной std-опции на выбранном напряжении.

    Проверяем итоговое множество std после применения изменений: текущие
    std-строки слота (кроме изменяемых опций) плюс опции, переключаемые в
    std. Для multi-слотов несколько std допустимы.

    Bare-строки (``option=None``, наследие старой структуры «нет сигнала»)
    не считаются std-опциями: редактор и резолверы их игнорируют, а SQL
    ``NOT IN`` не отсеивает NULL — иначе одна такая строка превращала бы
    любое изменение слота в ложную ошибку «две std».
    """
    by_slot = {}
    for slot, option, availability in valid:
        if slot.selection_mode in ('single', 'xor'):
            by_slot.setdefault(slot.id, []).append((option.id, availability))

    for slot_id, items in by_slot.items():
        slot = slots[slot_id]
        changed_ids = {oid for oid, _ in items}
        existing_std = set(
            _profile_row_qs(control_unit, power_supply)
            .filter(slot_id=slot_id, availability='std',
                    option_id__isnull=False)
            .exclude(option_id__in=changed_ids)
            .values_list('option_id', flat=True))
        new_std = {oid for oid, avail in items if avail == 'std'}
        if len(existing_std | new_std) > 1:
            raise MatrixValidationError(
                f'Слот «{slot.name or slot.code}» (одиночный выбор): '
                f'только одна опция может быть стандартной (std).')


def apply_unit_matrix_changes(control_unit, power_supply, changes):
    """Перезаписать профильные строки матрицы из редактора.

    ``changes`` — список ``{slot_id, option_id, availability}``.
    ``std``/``opt`` upsert строку на заданном напряжении; ``na`` на «любом
    напряжении» удаляет строку (опция недоступна), на конкретном — пишет
    явную na-строку (перекрывает базовую std/opt); ``inherit`` на конкретном
    напряжении удаляет переопределение (возврат к «любому напряжению»).
    На конкретном напряжении значение, совпадающее с базовым, отдельной
    строкой не пишется (перенаслоение) — применяется как наследование.
    Возвращает число изменённых строк.
    """
    slot_ids = {c.get('slot_id') for c in changes}
    option_ids = {c.get('option_id') for c in changes}
    slots = {s.id: s for s in CuSlot.objects.filter(id__in=slot_ids)}
    options = {o.id: o for o in CuSlotOption.objects.filter(id__in=option_ids)}

    valid = []
    for change in changes:
        slot = slots.get(change.get('slot_id'))
        option = options.get(change.get('option_id'))
        if slot is None or option is None or option.slot_id != slot.id:
            continue
        availability = change.get('availability')
        if availability not in ('std', 'opt', 'na', 'inherit'):
            continue
        valid.append((slot, option, availability))

    _validate_single_default(control_unit, power_supply, slots, valid)

    saved = 0
    for slot, option, availability in valid:
        row = _profile_row_qs(control_unit, power_supply).filter(
            slot=slot, option=option).first()
        if availability == 'inherit':
            # «наследовать от базового профиля»: снять переопределение на
            # конкретном напряжении. На «любом напряжении» наследовать не
            # от чего — действие без эффекта.
            if power_supply is not None and row is not None:
                row.delete()
                saved += 1
            continue
        if power_supply is not None:
            # перенаслоение: значение на конкретном напряжении совпадает с
            # базовым — отдельную строку не пишем, наследуем базовое
            base_row = _profile_row_qs(control_unit, None).filter(
                slot=slot, option=option).first()
            base_av = base_row.availability if base_row else 'na'
            if availability == base_av:
                if row is not None:
                    row.delete()
                    saved += 1
                continue
        if availability == 'na':
            if power_supply is None:
                # базовый профиль: «нет строки» = опция недоступна для БУ
                if row is not None:
                    row.delete()
                    saved += 1
            else:
                # конкретное напряжение: явная na-строка перекрывает
                # унаследованную std/opt из базового профиля
                if row is None:
                    CuMatrixEntry.objects.create(
                        slot=slot, option=option, control_unit=control_unit,
                        power_supply=power_supply, mode=CuMatrixMode.BOTH,
                        availability='na', is_default=False)
                elif row.availability != 'na':
                    row.availability = 'na'
                    row.is_default = False
                    row.save(update_fields=['availability', 'is_default'])
                saved += 1
            continue
        if row is None:
            CuMatrixEntry.objects.create(
                slot=slot, option=option, control_unit=control_unit,
                power_supply=power_supply, mode=CuMatrixMode.BOTH,
                availability=availability,
                is_default=(availability == 'std'))
        else:
            row.availability = availability
            row.is_default = (availability == 'std')
            row.save(update_fields=['availability', 'is_default'])
        saved += 1
    return saved


def apply_unit_rule_changes(control_unit, rule_changes):
    """Перезаписать правила типа БУ (show/hide/block/require/set_default).

    ``rule_changes`` — список ``{slot_id, action, action_value, operator,
    when_value}``. Правило привязывается к типу БУ через
    ``when_slot=control_unit``; ``operator`` — exact (только этот БУ), in
    (список кодов опций control_unit), not_in (кроме списка). ``action=None``
    удаляет правило; ``set_default`` требует ``action_value``.
    """
    opt_code = _control_unit_option_code(control_unit)
    if not opt_code:
        return 0
    control_slot = CuSlot.objects.filter(
        slot_kind=ConfigSlotKind.SUBTYPE).first()
    if not control_slot:
        return 0
    current = _unit_rules(control_unit)  # target_slot_id -> правило
    slots = {s.id: s for s in CuSlot.objects.filter(
        id__in=[c.get('slot_id') for c in rule_changes])}

    saved = 0
    for change in rule_changes:
        slot = slots.get(change.get('slot_id'))
        if slot is None:
            continue
        action = change.get('action') or None
        action_value = change.get('action_value') or None
        if action not in (None, 'show', 'hide', 'block', 'require',
                          'set_default'):
            continue
        if action == 'set_default' and not action_value:
            continue

        operator = change.get('operator') or 'exact'
        raw_wv = change.get('when_value')
        if operator == 'exact':
            when_value = opt_code
        elif operator in ('in', 'not_in'):
            when_value = raw_wv if isinstance(raw_wv, list) else (
                [raw_wv] if raw_wv else [])
            if operator == 'in' and opt_code not in when_value:
                when_value = when_value + [opt_code]
            elif operator == 'not_in' and opt_code in when_value:
                when_value = [x for x in when_value if x != opt_code]
        else:
            continue

        old = current.get(slot.id)
        if action is None:
            if old is not None:
                old.delete()
                saved += 1
            continue
        priority = old.priority if old is not None else 0
        description = old.description if old is not None else ''
        if old is not None and (old.when_operator != operator
                                or old.when_value != when_value):
            old.delete()
            old = None
        if old is None:
            CuSlotRule.objects.create(
                when_slot=control_slot, target_slot=slot,
                when_operator=operator, when_value=when_value,
                action=action, action_value=action_value,
                priority=priority, description=description, is_active=True)
        else:
            old.action = action
            old.action_value = action_value
            old.is_active = True
            old.save(update_fields=['action', 'action_value', 'is_active'])
        saved += 1
    return saved


def apply_option_conditions(control_unit, condition_changes):
    """Перезаписать условные строки матрицы (when_*) для опций-целей БУ.

    ``condition_changes`` — список ``{option_id, conditions: [...]}``; правила
    опции заменяются целиком (отсутствующие удаляются). Каждое условие:
    ``{id, when_slot, when_operator, when_options: [ids], availability,
    priority}``; ``id`` привязывает к существующей строке, без ``id`` —
    создаётся новая.

    Условие: ``when_slot`` (не subtype и не слот самой опции), ``when_operator``
    (in/not_in/is_set), ``when_options`` (опции when_slot; для is_set — пусто),
    ``availability`` (std/opt/na), ``priority`` (больше — сильнее).
    """
    option_ids = {c.get('option_id') for c in condition_changes}
    options = {o.id: o for o in CuSlotOption.objects.filter(id__in=option_ids)}
    when_slot_ids = {item.get('when_slot')
                     for c in condition_changes
                     for item in (c.get('conditions') or [])
                     if isinstance(item, dict) and item.get('when_slot')}
    when_slots = {s.id: s for s in CuSlot.objects.filter(id__in=when_slot_ids)}
    subtype_id = (CuSlot.objects
                  .filter(slot_kind=ConfigSlotKind.SUBTYPE)
                  .values_list('id', flat=True).first())

    saved = 0
    for change in condition_changes:
        option = options.get(change.get('option_id'))
        if option is None:
            continue

        desired = []
        keep_ids = set()
        for item in (change.get('conditions') or []):
            if not isinstance(item, dict):
                continue
            when_slot = when_slots.get(item.get('when_slot'))
            if when_slot is None or when_slot.id == subtype_id:
                continue
            if when_slot.id == option.slot_id:
                continue
            operator = item.get('when_operator')
            if operator not in ('in', 'not_in', 'is_set'):
                continue
            raw_options = item.get('when_options') or []
            if not isinstance(raw_options, list):
                raw_options = [raw_options]
            if operator in ('in', 'not_in'):
                opt_ids = {o.id for o in CuSlotOption.objects.filter(
                    id__in=[x for x in raw_options if isinstance(x, int)])}
                if not opt_ids:
                    continue
                if CuSlotOption.objects.filter(
                        id__in=opt_ids).exclude(slot_id=when_slot.id).exists():
                    continue
                when_options = sorted(opt_ids)
            else:
                when_options = []
            availability = item.get('availability')
            if availability not in ('std', 'opt', 'na'):
                continue
            priority = item.get('priority')
            priority = priority if isinstance(priority, int) else 0

            d = {
                'id': item.get('id'),
                'when_slot': when_slot,
                'when_operator': operator,
                'when_options': when_options,
                'availability': availability,
                'priority': priority,
            }
            desired.append(d)
            if d['id'] is not None:
                keep_ids.add(d['id'])

        existing = list(CuMatrixEntry.objects.filter(
            control_unit=control_unit, option=option, when_slot__isnull=False,
            brand__isnull=True, model_line__isnull=True,
            body__isnull=True, model_line_item__isnull=True, is_active=True))
        existing_by_id = {r.id: r for r in existing}
        for r in existing:
            if r.id not in keep_ids:
                r.delete()
                saved += 1

        for d in desired:
            rid = d['id']
            if rid in existing_by_id:
                r = existing_by_id[rid]
                r.when_slot = d['when_slot']
                r.when_operator = d['when_operator']
                r.availability = d['availability']
                r.priority = d['priority']
                r.is_default = (d['availability'] == 'std')
                r.is_active = True
                r.save()
                r.when_options.set(d['when_options'])
            else:
                r = CuMatrixEntry.objects.create(
                    slot=option.slot, option=option, control_unit=control_unit,
                    availability=d['availability'], mode=CuMatrixMode.BOTH,
                    when_slot=d['when_slot'],
                    when_operator=d['when_operator'],
                    priority=d['priority'], is_active=True)
                r.when_options.set(d['when_options'])
            saved += 1
    return saved


# ── Артикульные кодировки опций (вкладка «Кодировки» редактора БУ) ────────

def _base_profile_rows(control_unit):
    """Строки базового профиля БУ (power_supply=None) для кодировок.

    Артикульная кодировка задаётся на базовом профиле (без напряжения):
    это вклад опции в артикул типа БУ, а не в конкретное напряжение.
    """
    return (_profile_rows(control_unit)
            .filter(power_supply__isnull=True))


def build_unit_codes(control_unit, locale=None):
    """Редактируемые артикульные кодировки опций БУ (вкладка «Кодировки»).

    Для каждой активной опции слота отдаёт доступность (std/opt/na) из
    базового профиля, кодировку (``encoding``) и ext-кодировку
    (``ext_encoding``) строки матрицы (пусто — позиция не кодируется),
    ``system_encoding`` (кодировка опции в системном коде — справочное
    значение, копируется в ext для опций-«не std») и ``row_id`` (куда
    писать при сохранении; None — строки нет, опция не кодируется).
    """
    by_pair = {}
    for r in _base_profile_rows(control_unit):
        if r.option_id:
            by_pair[(r.slot_id, r.option_id)] = r

    slots = list(CuSlot.objects.filter(is_active=True)
                 .exclude(slot_kind=ConfigSlotKind.SUBTYPE)
                 .select_related('section')
                 .prefetch_related('slot_options')
                 .order_by('sorting_order', 'code'))

    slots_payload = []
    for slot in slots:
        options = []
        for option in sorted(
                [o for o in slot.slot_options.all() if o.is_active],
                key=lambda o: (o.sorting_order, o.code)):
            row = by_pair.get((slot.id, option.id))
            options.append({
                'id': option.id,
                'code': option.code,
                'name': _option_name(option, locale),
                'kind': option.kind,
                'availability': row.availability if row else 'na',
                'encoding': (row.encoding or '') if row else '',
                'ext_encoding': (row.ext_encoding or '') if row else '',
                'system_encoding': option.encoding or '',
                'row_id': row.id if row else None,
            })
        slots_payload.append({
            'id': slot.id,
            'code': slot.code,
            'name': localized_name(slot, locale),
            'section_id': slot.section_id,
            'section_code': slot.section.code if slot.section_id else None,
            'options': options,
        })

    return {
        'unit': {
            'id': control_unit.id,
            'code': control_unit.code,
            'name': localized_name(control_unit, locale) or control_unit.name,
            'article_code_template': control_unit.article_code_template or '',
            'ext_article_code_template': (
                control_unit.ext_article_code_template or ''),
        },
        'slots': slots_payload,
    }


def apply_unit_code_changes(control_unit, changes):
    """Перезаписать артикульные кодировки строк базового профиля БУ.

    ``changes`` — список ``{slot_id, option_id, encoding, ext_encoding}``.
    Пишет только в существующие строки базового профиля (power_supply=None):
    у опции без строки (na) кодировки нет. Возвращает число изменённых строк.
    """
    by_slot = {}
    for c in changes:
        slot_id = c.get('slot_id')
        option_id = c.get('option_id')
        if slot_id is None or option_id is None:
            continue
        by_slot.setdefault(slot_id, []).append((option_id, c))

    by_pair = {}
    for r in _base_profile_rows(control_unit).filter(slot_id__in=by_slot.keys()):
        if r.option_id:
            by_pair[(r.slot_id, r.option_id)] = r

    def _norm(v):
        return (v or '').strip()

    saved = 0
    for slot_id, opts in by_slot.items():
        for option_id, c in opts:
            row = by_pair.get((slot_id, option_id))
            if row is None:
                continue
            encoding = _norm(c.get('encoding'))
            ext_encoding = _norm(c.get('ext_encoding'))
            changed = False
            if (row.encoding or '') != encoding:
                row.encoding = encoding
                changed = True
            if (row.ext_encoding or '') != ext_encoding:
                row.ext_encoding = ext_encoding
                changed = True
            if changed:
                row.save(update_fields=['encoding', 'ext_encoding'])
                saved += 1
    return saved
