# ea_control/services/cu_description.py
"""
Генератор описания, спецификации и артикула модификации БУ (2026-11-02).

Вместо шаблонов с плейсхолдерами (TemplateMixin) описание и спецификация
считаются из живых данных конфигуратора:

- **видимость** — правила: в описание/спецификацию входят все активные
  слоты, кроме тех, где для выбранного БУ сработало правило ``hide``
  (решение пользователя 2026-11-02: «всё, кроме hide»; ``show`` —
  переопределение, побеждает по priority). Профильные правила
  (``when_slot=control_unit``) применяются всегда; универсальные
  (например, «общий кабель → скрыть вводы БУ») — когда в снимке
  модификации есть значение слота-условия;
- **узел** видим, если в нём есть хотя бы один видимый слот;
- **значение слота** — из снимка модификации (опция выбрана) или
  std-дефолт профиля; устаревшие/чужие коды в снимке игнорируются —
  рассинхрон снимка с составом БУ не ломает генерацию;
- **артикул** (``assemble_article``) — делегирует в
  ``cu_code.build_system_code`` (системный код из плейсхолдеров);
  ``encoding``/``ext_encoding`` здесь не используются — они только в
  артикульном коде БУ (``cu_code.build_article_code``);
- **локализация** — узлы/слоты: ``name_i18n``/``description_i18n``;
  текстовые опции (value/none): ``description_i18n`` → имя; объектные
  опции — локализованное имя справочной записи (``localized_name``).

Хранения нет: всё считается на лету — рассинхрон между JSON и настройками
БУ невозможен по построению. Если позже добавим хранение сгенерированного
JSON на модификации — потребуется либо FK на опции, либо перегенерация
при изменении настроек (см. slots.md §4).
"""
from django.db.models import Prefetch

from core.utils.localization import pick_i18n

from ea_control.models import (CU_SLOT_OPTION_PAYLOAD_FKS, CuSectionNode,
                               CuSlot, CuSlotOption, CuSlotRule)
from core.models import ConfigSlotKind
from ea_control.services.cu_matrix import (get_product_type_slot,
                                           get_profile_defaults, resolve_slots)
from ea_control.services.cu_rules import apply_rules

# FK полезных нагрузок CuSlotOption — единый список в models/cu_config.py
# (CU_SLOT_OPTION_PAYLOAD_FKS).


def _slot_options_prefetch():
    """Префетч опций с полезными нагрузками (FK + display M2M)."""
    return Prefetch(
        'slot_options',
        queryset=(CuSlotOption.objects.select_related(
            *CU_SLOT_OPTION_PAYLOAD_FKS)
                  .prefetch_related('display_types')))


def _product_type_option(control_unit):
    """Опция слота-селектора типа изделия для данного типа (ControlUnit)."""
    return (CuSlotOption.objects
            .filter(slot__slot_kind=ConfigSlotKind.SUBTYPE,
                    control_unit=control_unit)
            .select_related('slot')
            .first())


def hidden_slot_codes(control_unit, snapshot=None, *, memo=None, scope='spec'):
    """Коды слотов, скрытых правилами для БУ (+ выбор из снимка).

    Профильные правила срабатывают всегда (``control_unit`` в селекции);
    универсальные — когда снимок содержит значение слота-условия.

    ``scope`` — ось видимости ('configurator' | 'spec'): здесь по умолчанию
    'spec' (спецификация/описание/отчёт/экспорт); форма конфигуратора
    резолвится на фронте.

    ``memo`` — словарь предвычисленной статической структуры (slots/all_nodes/
    rules/unit_opt), чтобы не перечитывать её несколько раз внутри одного
    ``build_package``; результат кешируется в ``memo['hidden']``.
    """
    m = memo or {}
    cache_key = f'hidden:{scope}'
    if cache_key in m:
        return m[cache_key]
    unit_opt = m['unit_opt'] if 'unit_opt' in m else _product_type_option(control_unit)
    if unit_opt is None:
        m[cache_key] = set()
        return m[cache_key]
    selection = {unit_opt.slot.code: unit_opt.code}
    selection.update(snapshot or {})
    rules = m['rules'] if 'rules' in m else (
        CuSlotRule.objects.filter(is_active=True)
        .select_related('when_slot', 'target_slot'))
    state = apply_rules(rules, selection, scope=scope)
    hidden = {code for code, st in state.items() if not st['visible']}
    m[cache_key] = hidden
    return hidden


def visible_slots(control_unit, snapshot=None, *, memo=None, scope='spec'):
    """Активные видимые слоты БУ в порядке дерева: (nodes, slots).

    Узлы идут depth-first (родитель → дети по ``sorting_order``), как в
    cu_report — порядок в описании/спеке совпадает с деревом конфигуратора.
    В узлы попадают ВСЕ узлы видимых слотов, включая выключенные
    (``is_active=False``): выключенная секция не прячет слоты и не роняет
    артикул; флаг передаётся в спецификации.

    ``scope`` — ось видимости (см. ``hidden_slot_codes``), по умолчанию 'spec'.

    ``memo`` — см. ``hidden_slot_codes``; результат кешируется в
    ``memo['visible']``/``memo['visible_nodes']``.
    """
    m = memo or {}
    vis_key = f'visible:{scope}'
    nodes_key = f'visible_nodes:{scope}'
    if vis_key in m:
        return m[nodes_key], m[vis_key]
    hidden = hidden_slot_codes(control_unit, snapshot, memo=m, scope=scope)
    slots = m.get('slots')
    if slots is None:
        slots = list(CuSlot.objects.filter(is_active=True)
                     .exclude(slot_kind=ConfigSlotKind.SUBTYPE)
                     .select_related('section')
                     .prefetch_related(_slot_options_prefetch())
                     .order_by('sorting_order', 'code'))
    visible = [s for s in slots if s.code not in hidden]
    slot_node_ids = {s.section_id for s in visible}

    all_nodes = m.get('all_nodes')
    if all_nodes is None:
        all_nodes = list(CuSectionNode.objects.all()
                         .order_by('sorting_order', 'code'))
    by_parent = {}
    for n in all_nodes:
        by_parent.setdefault(n.parent_id or 0, []).append(n)

    nodes = []

    def walk(parent_id):
        for n in by_parent.get(parent_id, []):
            if n.id in slot_node_ids:
                nodes.append(n)
            walk(n.id)

    walk(0)
    m[vis_key] = visible
    m[nodes_key] = nodes
    return nodes, visible


def _option_text(option, locale=None):
    """Текст значения опции: для value/none — описание (i18n) → имя."""
    if option.kind in ('value', 'none'):
        text = pick_i18n(option.description_i18n, locale, fallback='')
        if text:
            return text
    if option.kind == 'none':
        # явное «Нет»: none-опция всегда выводится текстом, не кодом
        return option.localized_name(locale) or 'Нет'
    return option.localized_name(locale)


def _payload_description(obj, locale=None):
    """Описание справочной записи: description_i18n → description → ''."""
    return pick_i18n(getattr(obj, 'description_i18n', None), locale,
                     fallback=getattr(obj, 'description', '') or '')


def _option_description(option, locale=None):
    """Описание опции для колонки спецификации.

    - none — явное «Нет» (у none-опций нет описания, пусто не выводим);
    - value — собственное описание опции (description_i18n → description);
    - объектные (типизированные полезные нагрузки) — описание справочной
      записи; display — объединение описаний видов отображения через «+».
    """
    if option.kind == 'none':
        return option.localized_name(locale) or 'Нет'
    if option.kind == 'value':
        return pick_i18n(option.description_i18n, locale,
                         fallback=option.description or '')
    if option.kind == 'display':
        descs = [_payload_description(d, locale)
                 for d in sorted(option.display_types.all(),
                                 key=lambda d: d.sorting_order)]
        return ' + '.join(x for x in descs if x)
    for fk in CU_SLOT_OPTION_PAYLOAD_FKS:
        obj = getattr(option, fk, None)
        if obj is not None:
            return _payload_description(obj, locale)
    return pick_i18n(option.description_i18n, locale,
                     fallback=option.description or '')


def _effective_snapshot(control_unit, snapshot, *, power_supply=None,
                        mode='both', defaults=None, product_type_slot=None):
    """(снимок+дефолты, дефолты): снимок перекрывает дефолты профиля.

    ``defaults`` — предвычисленные дефолты профиля (get_profile_defaults);
    если переданы, повторный резолв пропускается (slots.md §6.6 п.2).
    ``product_type_slot`` — предвычисленный слот-селектор типа изделия
    (мемоизация внутри build_package).
    """
    if defaults is None:
        defaults = get_profile_defaults(control_unit, power_supply=power_supply,
                                        mode=mode, snapshot=snapshot)
    if product_type_slot is None:
        product_type_slot = get_product_type_slot()
    pt_code = product_type_slot.code if product_type_slot else None
    merged = dict(defaults)
    merged.update({k: v for k, v in (snapshot or {}).items()
                   if k != pt_code})
    return merged, defaults


def _slot_chosen_options(slot, options_by_slot, merged, defaults):
    """Объекты выбранных опций слота: снимок → профильный std; чужие
    коды — отброшены."""
    options = options_by_slot.get(slot.id, [])
    codes = [o.code for o in options]
    chosen = merged.get(slot.code)
    if isinstance(chosen, (list, tuple)):
        chosen = [c for c in chosen if c in codes] or None
    else:
        chosen = [chosen] if chosen in codes else None
    if not chosen:
        d = defaults.get(slot.code)
        chosen = [d] if d and d in codes else []
    return [o for o in options if o.code in chosen]


def _slot_value(slot, options_by_slot, merged, defaults, locale=None):
    """Выбранное значение слота: код(ы) → локализованный текст(ы)."""
    chosen = _slot_chosen_options(slot, options_by_slot, merged, defaults)
    if not chosen:
        return None
    texts = [_option_text(o, locale) for o in chosen]
    if len(texts) > 1:
        return texts
    return texts[0]


def _slot_value_description(slot, options_by_slot, merged, defaults,
                            locale=None):
    """Описание выбранной опции слота (колонка «Описание» спецификации)."""
    chosen = _slot_chosen_options(slot, options_by_slot, merged, defaults)
    if not chosen:
        return None
    descs = [_option_description(o, locale) for o in chosen]
    if len(descs) > 1:
        return descs
    return descs[0]


def _slot_value_name(slot, options_by_slot, merged, defaults, locale=None):
    """Короткое имя выбранной опции для спецификации (key-value).

    Для multi — всегда список имён (даже один элемент), чтобы фронт и docx
    рендерили выбор единообразно; для single/xor — строка.
    """
    chosen = _slot_chosen_options(slot, options_by_slot, merged, defaults)
    if not chosen:
        return None
    names = [o.localized_name(locale) for o in chosen]
    if slot.selection_mode == 'multi':
        return names
    return names[0]


def build_specification(control_unit, *, snapshot=None, locale=None,
                        power_supply=None, mode='both', resolved=None,
                        defaults=None, memo=None):
    """Спецификация модификации БУ: видимые узлы → слоты → значения.

    ``resolved``/``defaults`` — предвычисленные результаты resolve_slots/
    get_profile_defaults для той же точки (power_supply/mode/snapshot);
    ``resolved`` должен быть собран с тем же ``locale`` (он несёт
    локализованные имена опций). Если переданы, повторный резолв
    пропускается (slots.md §6.6 п.2).

    Возвращает {unit, sections: [{code, name, description, slots:
    [{code, name, description, selection_mode, value, value_description,
    options: [{code, name, availability}]}]}]}.
    """
    m = memo or {}
    merged, defaults = _effective_snapshot(
        control_unit, snapshot, power_supply=power_supply, mode=mode,
        defaults=defaults,
        product_type_slot=(m['product_type_slot']
                           if 'product_type_slot' in m else None))
    if resolved is None:
        resolved = resolve_slots(control_unit, power_supply=power_supply,
                                 mode=mode, snapshot=snapshot, locale=locale)

    nodes, visible = visible_slots(control_unit, snapshot, memo=m)
    options_by_slot = {}
    for s in visible:
        options_by_slot[s.id] = sorted(
            [o for o in s.slot_options.all() if o.is_active],
            key=lambda o: (o.sorting_order, o.code))

    # Видимость слота (slots.md 2026-11-13): показываем только слоты, у
    # которых есть значение к выводу — std-дефолт или выбор из снимка.
    # Слоты без предвыбора (все na / только opt без выбора) не выводим.
    visible = [s for s in visible
               if _slot_chosen_options(s, options_by_slot, merged, defaults)]

    slots_by_node = {}
    for s in visible:
        slots_by_node.setdefault(s.section_id, []).append(s)
    # Узел выводится, только если в нём остался хотя бы один слот со значением
    # (пустые секции не выводим — как в текстовом описании и в cu_report).
    nodes = [n for n in nodes if slots_by_node.get(n.id)]

    unit_opt = m['unit_opt'] if 'unit_opt' in m else _product_type_option(control_unit)
    sections = []
    for node in nodes:
        slot_payloads = []
        for s in slots_by_node.get(node.id, []):
            by_code = {p['option_code']: p
                       for p in resolved.get(s.code, [])}
            options_payload = []
            for o in options_by_slot[s.id]:
                matrix = by_code.get(o.code)
                options_payload.append({
                    'code': o.code,
                    'name': _option_text(o, locale),
                    'availability': matrix['availability'] if matrix else 'na',
                })
            slot_payloads.append({
                'code': s.code,
                'name': pick_i18n(s.name_i18n, locale,
                                  fallback=s.name or s.code),
                'description': pick_i18n(s.description_i18n, locale,
                                         fallback=''),
                'selection_mode': s.selection_mode,
                'value': _slot_value(s, options_by_slot, merged, defaults,
                                     locale),
                'value_description': _slot_value_description(
                    s, options_by_slot, merged, defaults, locale),
                'value_name': _slot_value_name(
                    s, options_by_slot, merged, defaults, locale),
                'options': options_payload,
            })
        sections.append({
            'code': node.code,
            'name': pick_i18n(node.name_i18n, locale,
                              fallback=node.name or node.code),
            'description': pick_i18n(node.description_i18n, locale,
                                     fallback=''),
            'is_active': node.is_active,
            'slots': slot_payloads,
        })

    return {
        'unit': {
            'code': control_unit.code,
            'name': (pick_i18n(control_unit.name_i18n, locale,
                               fallback=control_unit.name)
                     or control_unit.code),
            'kind_display': (pick_i18n(control_unit.kind.name_i18n, locale,
                                       fallback=control_unit.kind.name)
                             if control_unit.kind_id else ''),
            'option_code': unit_opt.code if unit_opt else '',
        },
        'sections': sections,
    }


def build_description(control_unit, *, snapshot=None, locale=None,
                      power_supply=None, mode='both', include_name=True,
                      resolved=None, defaults=None, memo=None):
    """Текстовое описание модификации БУ (локализованное).

    Структура: имя БУ (если ``include_name``), затем строки
    «Узел: Слот: значение; Слот: значение; …». Разделитель слотов — «; ».
    ``include_name=False`` — для шаблона привода, где шапку формируют
    плейсхолдеры ``{cu_code}``/``{cu_description}``.
    """
    spec = build_specification(control_unit, snapshot=snapshot, locale=locale,
                               power_supply=power_supply, mode=mode,
                               resolved=resolved, defaults=defaults, memo=memo)
    lines = [spec['unit']['name']] if include_name else []
    for section in spec['sections']:
        parts = []
        for s in section['slots']:
            value = s['value']
            if isinstance(value, list):
                value = ', '.join(value)
            parts.append(f"{s['name']}: {value or '—'}")
        if parts:
            lines.append(section['name'] + ': ' + '; '.join(parts))
    return '\n'.join(lines)


def assemble_article(control_unit, *, snapshot=None, power_supply=None,
                     mode='both'):
    """Артикул модификации — системный код (cu_code.build_system_code).

    Фолбэк без шаблона — ``model_code/узел.слот+кодировки`` через «/».
    Кодировки ``encoding``/``ext_encoding`` производителя здесь не
    используются — они только в артикульном коде БУ
    (``cu_code.build_article_code``).
    """
    from ea_control.services.cu_code import build_system_code
    return build_system_code(control_unit, snapshot, power_supply=power_supply,
                             mode=mode)
