"""
configurator/services/filter_engine.py

FilterEngine: требования → FilterDefinition → кандидаты (exact/compatible).

Вызывается при подборе:
    filter_by_requirements(component) → dict с candidates
    (в БД результаты не сохраняются: кандидаты живут в памяти фронта,
     в БД остаётся только выбранный продукт).
"""
from __future__ import annotations

import logging
from typing import Any

from django.db.models import Model
from django.utils.functional import Promise

from assemblies.models import ComponentRequirement
from configurator.services.registry import get_product_model_class

logger = logging.getLogger(__name__)


def get_filter_definitions_for_model(model_class) -> list:
    """FilterDefinition-список для модели — из класса или wizard-реестра.

    Это единый источник правды для опций и отбора каталога.
    """
    if hasattr(model_class, 'FILTER_DEFINITIONS') and model_class.FILTER_DEFINITIONS:
        return list(model_class.FILTER_DEFINITIONS)

    from django.contrib.contenttypes.models import ContentType
    from core.wizard_filter_registry import get_filter_definitions_for_ct
    try:
        ct_id = ContentType.objects.get_for_model(model_class).id
    except Exception:
        return []
    return list(get_filter_definitions_for_ct(ct_id) or [])


_EMPTY_PARAM_STRINGS = {'', '— Не указано —', 'Не указано', 'None', 'null'}


def _is_empty_filter_param(value: Any) -> bool:
    """Пустое/служебное значение параметра подбора (UI-заглушка, null, '')."""
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() in _EMPTY_PARAM_STRINGS
    if isinstance(value, (list, tuple)):
        return len(value) == 0 or all(_is_empty_filter_param(v) for v in value)
    if isinstance(value, dict):
        return len(value) == 0
    return False


def is_empty_filter_param(value: Any) -> bool:
    """Публичный helper: пустое/служебное значение параметра подбора."""
    return _is_empty_filter_param(value)


def build_filter_params(component: ComponentRequirement) -> dict:
    """Публичный helper: params для фильтра из требований компонента."""
    return _build_filter_params(component)


def _build_filter_params(component: ComponentRequirement) -> dict:
    """Собирает params для apply_filters_and_split из требований компонента.

    Приоритет (низкий → высокий):
      1. cascade_params    — производные значения (DerivationRule от родителя);
      2. глобальные правила — явные null-source правила из global_requirements
         сборки (source_type=null, scope=global);
      3. own_requirements   — явное требование пользователя (высший).
    """
    params: dict[str, Any] = {}

    # 1. Производные параметры (DerivationRule от родителя) — самые низкие.
    params.update(component.cascade_params or {})

    # 2. Глобальные требования сборки — через явные null-source правила.
    #    Вычисляются на лету, чтобы отражать актуальные global_requirements
    #    без отдельного пересчёта каскада. Constant-правила не зависят от g.
    g = component.assembly.global_requirements or {} if component.assembly else {}
    if component.equipment_type:
        try:
            from configurator.services.cascade import resolve_derivation_params
            global_params = resolve_derivation_params(
                source_type=None,
                target_type=component.equipment_type,
                source_specs={},
                product_id=None,
                global_specs=g,
                own_specs={},
                composition_group_id=(
                    component.assembly.composition_group_id if component.assembly else None
                ),
            )
            params.update(global_params)
        except Exception as exc:
            # Незарегистрированный тип или отсутствие правил — пропускаем;
            # own/cascade всё равно попадут ниже.
            logger.warning(
                "_build_filter_params: global rules skipped for %s: %s",
                getattr(component.equipment_type, 'code', '?'), exc,
            )

    # Точный id взрывозащиты из глобального каскада — hint для разделения
    # exact/compatible (не FilterDefinition-параметр; читается в
    # apply_filters_and_split как {param_name}_exact). Не применяем, если
    # компонент переопределил exd собственным требованием — иначе hint устарел бы.
    exd_exact = g.get('exd_exact_id')
    own = component.own_requirements or {}
    if exd_exact is not None and 'exd_id' not in own:
        params['exd_id_exact'] = exd_exact

    # 3. Собственные требования — высший приоритет.
    # Пустые UI-заглушки («— Не указано —») не должны перекрывать cascade/global
    # и не должны попадать в ORM-фильтр (ValueError: Field 'id' expected a number).
    clean_own = {k: v for k, v in own.items() if not _is_empty_filter_param(v)}
    params.update(clean_own)
    params = {k: v for k, v in params.items() if not _is_empty_filter_param(v)}
    return params


def _serialize_catalog_candidate(obj) -> dict:
    """Сериализация кандидата для карточки (как в «Инженерном подборе»).

    Возвращает базовые поля + данные для EngineerProductCard/PaModelInfoBlock:
    list_title, list_params, images, sku_id и т.д.
    """
    result = {
        'id': obj.id,
        'name': getattr(obj, 'name', '') or str(obj),
        'code': getattr(obj, 'code', '') or '',
    }
    data = {}
    try:
        if hasattr(obj, 'to_values_dict'):
            data = _json_safe(obj.to_values_dict())
        elif hasattr(obj, 'to_dict'):
            data = _json_safe(obj.to_dict())
    except Exception as exc:
        logger.warning("_serialize_catalog_candidate: serialize failed: %s", exc)
    if isinstance(data, dict):
        for key in ('code', 'name', 'title', 'list_title', 'list_params', 'images', 'image_alt'):
            if data.get(key) is not None:
                result[key] = data[key]
        sku = data.get('sku')
        if isinstance(sku, dict) and sku.get('id'):
            result['sku_id'] = sku['id']
    if 'sku_id' not in result:
        sku_id = getattr(obj, 'sku_id', None)
        if sku_id:
            result['sku_id'] = sku_id
    return result


def filter_by_requirements(
    component: ComponentRequirement,
    max_results: int = 100,
) -> dict:
    """
    Подбирает продукты по требованиям компонента через каталожный механизм.

    Для pneumatic-actuator — делегирует в PA selector
    (TorqueSelectorService + find_suitable_actuators).
    Для остальных типов — FilterDefinition + apply_filters_and_split
    (тот же отбор, что на страницах каталога).

    Returns:
        {'candidates': [...], 'total': N, 'relaxed': bool, 'relaxation_detail': str}
    """
    if not component.equipment_type:
        return _empty_result("No equipment_type")

    # ── Спец-путь для пневмопривода: делегируем в PA selector ──
    if component.equipment_type.code == 'pneumatic-actuator':
        return _filter_pa_selector(component)

    try:
        model_class = get_product_model_class(component.equipment_type)
    except KeyError as e:
        return _empty_result(str(e))

    filter_defs = get_filter_definitions_for_model(model_class)
    if not filter_defs:
        return _empty_result(
            f"No filter definitions registered for '{component.equipment_type.code}'"
        )

    if not hasattr(model_class, 'apply_filters_and_split'):
        return _empty_result(
            f"Model '{model_class.__name__}' does not support catalog filtering"
        )

    params = _build_filter_params(component)
    if not params:
        return _empty_result("No requirements to filter by")

    params['limit'] = max_results
    params['offset'] = 0
    # Точное/совместимое разделение (как в инженерном подборе каталога):
    # THREAD_COMPATIBLE/FUNCTION_COMPATIBLE отдают exact + compatible списками.
    params['show_compatible'] = 'true'

    result = model_class.apply_filters_and_split(
        params=params,
        filter_definitions=filter_defs,
        base_queryset=model_class.objects.filter(is_active=True),
        split_mode='auto',
        serializer=_serialize_catalog_candidate,
    )

    candidates = result.get('data', [])
    compatible = result.get('compatible_data', [])

    # Рейтинг «чем ближе к требованию, тем выше» (единая семантика matching):
    # exact остаются сверху, среди compatible первыми идут ближайшие к требованию.
    try:
        from configurator.services.matching import rank_model_items
        candidates = rank_model_items(model_class, filter_defs, params, candidates)
        compatible = rank_model_items(model_class, filter_defs, params, compatible)
    except Exception as exc:
        logger.warning("filter_by_requirements: ranking skipped: %s", exc, exc_info=True)

    from configurator.services.provenance import build_requirement_sources
    try:
        all_sources = build_requirement_sources(component)
        param_sources = {k: v for k, v in all_sources.items() if k in params}
    except Exception as exc:
        logger.warning("filter_by_requirements: provenance skipped: %s", exc)
        param_sources = {}
    # Результаты подбора НЕ храним в БД: кандидаты живут в памяти фронта
    # до выбора; в БД остаётся только выбранный продукт (selected_sku/specs).
    return {
        'candidates': candidates,
        'compatible_candidates': compatible,
        'total': result.get('total', len(candidates)),
        'exact_count': result.get('exact_count', len(candidates)),
        'compatible_count': result.get('compatible_count', len(compatible)),
        'split_filter': result.get('split_filter'),
        'split_value': result.get('split_value'),
        'relaxed': False,
        'relaxation_detail': '',
        'filters_applied': result.get('filters_applied', {}),
        'param_sources': param_sources,
    }


def select_product(
    component: ComponentRequirement,
    product_id: int,
    *,
    model_line_id: int | None = None,
    actuator_variety: str | None = None,
) -> dict:
    """
    Выбирает продукт из кандидатов и сохраняет выбор.

    Для pneumatic-actuator: product_id = body_id из PA selector.
    Для остальных: product_id = ID записи в product model.

    Args:
        component: ComponentRequirement.
        product_id: ID выбранного продукта.
        model_line_id: для PA — серия выбранной карточки (уточняет MLI).
        actuator_variety: для PA — код вида привода (DA/SR) выбранной карточки.

    Returns:
        selected_product_specs или пустой dict.
    """
    # ── PA: product_id = body_id (корпус привода); кандидаты не храним в БД ──
    if component.equipment_type and component.equipment_type.code == 'pneumatic-actuator':
        from pneumatic_actuators.models import PneumaticActuatorModelLineItem
        qs = (
            PneumaticActuatorModelLineItem.objects
            .filter(body_id=product_id, is_active=True)
            .select_related('body', 'model_line', 'pneumatic_actuator_variety')
        )
        # У одного корпуса может быть несколько активных MLI (DA/SR, разные
        # серии), поэтому без подсказки от карточки выбор недетерминирован
        # (.first() вернёт произвольную запись). Сначала пробуем уточнить
        # по серии и виду привода из кандидата; затем — по виду из требований.
        hints = {}
        if model_line_id:
            hints['model_line_id'] = model_line_id
        if actuator_variety:
            hints['pneumatic_actuator_variety__code'] = actuator_variety
        mli = qs.filter(**hints).order_by('id').first() if hints else None
        if mli is None and hints:
            # Частичное совпадение: серия могла не совпасть, вид — да (и наоборот).
            for key in ('model_line_id', 'pneumatic_actuator_variety__code'):
                if key in hints:
                    mli = qs.filter(**{key: hints[key]}).order_by('id').first()
                    if mli is not None:
                        break
        if mli is None:
            # Фолбэк для старых вызовов без подсказки: вид привода из
            # effective/own требований компонента (если задан).
            own = component.own_requirements or {}
            effective = component.effective_requirements or {}
            variety_code = (
                own.get('actuator_variety_code')
                or effective.get('actuator_variety_code')
            )
            variety_id = (
                own.get('actuator_variety_id')
                or effective.get('actuator_variety_id')
            )
            if variety_code:
                mli = qs.filter(
                    pneumatic_actuator_variety__code=variety_code,
                ).order_by('id').first()
            elif variety_id:
                mli = qs.filter(
                    pneumatic_actuator_variety_id=variety_id,
                ).order_by('id').first()
        if mli is None:
            mli = qs.order_by('id').first()
        if not mli or not mli.body:
            return {}
        body = mli.body
        variety_code = ''
        if mli.pneumatic_actuator_variety_id:
            variety_code = getattr(mli.pneumatic_actuator_variety, 'code', '') or ''
        model_line_name = mli.model_line.name if mli.model_line else ''
        specs = {
            'id': body.id,
            'name': f"{model_line_name} {body.name or ''}".strip(),
            'code': body.code or '',
            'body_id': body.id,
            'body_code': body.code or '',
            'variety': variety_code,
            'model_line': model_line_name,
        }
        component.selected_sku = _resolve_sku(code=specs.get('code') or specs.get('body_code'))
        component.selected_product_specs = specs
        component.status = 'selected'
        component.save(update_fields=[
            'selected_sku', 'selected_product_specs', 'status',
        ])
        return specs

    # ── Generic path ──
    try:
        model_class = get_product_model_class(component.equipment_type)
    except KeyError:
        return {}

    try:
        obj = model_class.objects.get(id=product_id, is_active=True)
    except model_class.DoesNotExist:
        return {}

    specs = _serialize_candidate(obj, [])
    component.selected_sku = _resolve_sku(obj)
    component.selected_product_specs = specs
    component.status = 'selected'
    component.save(update_fields=[
        'selected_sku', 'selected_product_specs', 'status',
    ])
    return specs


# ── Private helpers ──


def _resolve_sku(obj=None, *, code=None):
    """Резолвит SKU для выбранного продукта: через .sku (SKUMixin) или по коду."""
    from sku.models import SKU
    sku = None
    if obj is not None:
        sku = getattr(obj, 'sku', None)
        if sku and getattr(sku, 'id', None):
            return sku
        code = code or getattr(obj, 'code', None)
    if code:
        return SKU.objects.filter(code=code).first()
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


def _json_safe(value: Any) -> Any:
    """Рекурсивно приводит lazy-переводы и структуры к JSON-сериализуемому виду.

    JSONField не умеет сериализовать gettext-lazy (__proxy__) — при сохранении
    спек/снапшотов в JSON это давало TypeError.
    """
    if isinstance(value, Promise):
        return str(value)
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


def _serialize_candidate(obj: Model, soft_params: list) -> dict:
    """Сериализует продукт в словарь для фронта."""
    result = {
        'id': obj.id,
        'name': getattr(obj, 'name', str(obj)),
        'code': getattr(obj, 'code', '') or '',
    }
    # Добавляем значения полей, участвовавших в подборе
    for binding, _, _ in soft_params:
        try:
            result[binding.param_name] = str(_get_nested_attr(obj, binding.param_name))
        except Exception:
            result[binding.param_name] = None

    # Пытаемся вызвать to_dict() если есть
    if hasattr(obj, 'to_dict'):
        try:
            result.update(_json_safe(obj.to_dict()))
        except Exception:
            pass

    return result


# ── PA Selector delegation ──

def _build_pa_reverse_map(equipment_type) -> dict[str, str]:
    """Строит обратную карту: field_path → param_name для EquipmentTypeParameter."""
    from configurator.models import EquipmentTypeParameter as ETP
    params = ETP.objects.filter(
        equipment_type=equipment_type,
        is_active=True,
    ).values('param_name', 'field_path')
    return {p['field_path']: p['param_name'] for p in params if p['field_path']}


def _get_value(effective: dict, own: dict, rev_map: dict, param: str, default=None):
    """
    Ищет значение параметра в effective и own с учётом трансляции ключей.

    Пробует: own[param], effective[param], effective[rev_mapped_param].
    """
    if param in own and own[param] is not None:
        return own[param]
    if param in effective and effective[param] is not None:
        return effective[param]
    # Обратная трансляция: field_path → param_name
    for field_path, param_name in rev_map.items():
        if param_name == param and field_path in effective:
            return effective[field_path]
    return default


def _filter_pa_selector(component: ComponentRequirement) -> dict:
    """
    Делегирует подбор пневмопривода в PA selector.

    Преобразует effective_requirements в формат, ожидаемый
    process_selection_params(), и вызывает find_suitable_actuators().
    """
    from pneumatic_actuators.actuator_selector_handler import process_selection_params

    effective = component.effective_requirements or {}
    own = component.own_requirements or {}
    rev_map = _build_pa_reverse_map(component.equipment_type)

    # Момент с запасом: как на /selector/pa — torque_without_safety × safety_factor.
    # Допускаем и готовый torque_with_safety / legacy torque_nm.
    def _f(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    tws = _f(_get_value(effective, own, rev_map, 'torque_without_safety'))
    sf = _f(_get_value(effective, own, rev_map, 'safety_factor'))
    if tws and sf:
        torque_with_safety = tws * sf
    else:
        torque_with_safety = _f(
            _get_value(effective, own, rev_map, 'torque_with_safety')
            or _get_value(effective, own, rev_map, 'torque_nm', 0)
        )
    if not torque_with_safety or torque_with_safety <= 0:
        return _empty_result(
            "Не указан момент с запасом (заполните «Момент без запаса» и «Коэффициент запаса»)."
        )

    # Резолвим actuator_variety_code из ID
    variety_code = _get_value(effective, own, rev_map, 'actuator_variety_code', 'DA')
    variety_id = _get_value(effective, own, rev_map, 'actuator_variety_id') or own.get('actuator_variety_id')
    if variety_id and not effective.get('actuator_variety_code'):
        variety_code = _resolve_variety_code(variety_id)

    payload = {
        'torque_with_safety': torque_with_safety,
        'torque_without_safety': tws if tws else None,
        'safety_factor': sf if sf else None,
        'air_pressure_id': _get_value(effective, own, rev_map, 'air_pressure_id'),
        'actuator_variety_id': variety_id,
        'actuator_variety_code': variety_code,
        'safety_position_id': _get_value(effective, own, rev_map, 'safety_position_id'),
        'ip_id': _get_value(effective, own, rev_map, 'ip_id') or _get_value(effective, own, rev_map, 'ip'),
        'exd_id': _resolve_exd_id(_get_value(effective, own, rev_map, 'exd')),
        'coating_id': _get_value(effective, own, rev_map, 'coating_id'),
        'manual_override_id': _get_value(effective, own, rev_map, 'manual_override_id'),
        'body_material_id': _get_value(effective, own, rev_map, 'body_material_id'),
        'shaft_material_id': _get_value(effective, own, rev_map, 'shaft_material_id'),
        'shaft_material_specified_id': _get_value(effective, own, rev_map, 'shaft_material_specified_id'),
        'temp_min': int(_get_value(effective, own, rev_map, 'temp_min', 0) or 0),
        'temp_max': int(_get_value(effective, own, rev_map, 'temp_max', 0) or 0),
    }
    # Убираем None-значения — PA selector сам подставит дефолты
    payload = {k: v for k, v in payload.items() if v is not None}

    result = process_selection_params(payload)

    if not result.get('success'):
        return _empty_result(result.get('error', 'PA selector failed'))

    # Преобразуем результаты PA selector в формат FilterEngine
    candidates = []
    for ml in result.get('search_results', []):
        for item in ml.get('model_line_items', []):
            candidates.append({
                'id': item.get('body_id'),
                'pa_body_id': item.get('body_id'),
                'pa_body_code': item.get('body_code'),
                'name': f"{ml.get('model_line_name', '')} {item.get('body_name', '')}",
                'code': item.get('body_code', ''),
                'variety': item.get('actuator_variety_code', ''),
                'score': item.get('score'),
                'spring_margin': item.get('spring_margin'),
                'model_line': ml.get('model_line_name'),
                'model_line_code': ml.get('model_line_code'),
                'model_line_id': ml.get('model_line_id'),
                'exd_option_id': ml.get('exd_option_id'),
                'exd_encoding': ml.get('exd_encoding'),
                'exd_short': ml.get('exd_short'),
            })

    # Результаты подбора не храним в БД (только в памяти фронта).
    # Контракт ответа тот же, что у generic-ветки (пустые значения для полей,
    # которые PA-селектор не вычисляет).
    return {
        'candidates': candidates,
        'compatible_candidates': [],
        'total': len(candidates),
        'exact_count': len(candidates),
        'compatible_count': 0,
        'split_filter': None,
        'split_value': None,
        'relaxed': False,
        'relaxation_detail': '',
        'filters_applied': {},
        'param_sources': {},
    }


def _resolve_variety_code(variety_id) -> str:
    """Резолвит actuator_variety_code (DA/SR) из ID."""
    try:
        from pneumatic_actuators.models import PneumaticActuatorVariety
        v = PneumaticActuatorVariety.objects.filter(id=int(variety_id)).first()
        return v.code if v else 'DA'
    except Exception:
        return 'DA'


def _resolve_exd_id(exd_value) -> int | None:
    """Преобразует exd значение в ID ExdOption."""
    if exd_value is None:
        return None
    if isinstance(exd_value, int):
        return exd_value
    try:
        from params.exd_models import ExdOption
        opt = ExdOption.objects.filter(
            name__icontains=str(exd_value), is_active=True
        ).first()
        return opt.id if opt else None
    except Exception:
        return None


def _empty_result(reason: str) -> dict:
    return {
        'candidates': [],
        'compatible_candidates': [],
        'total': 0,
        'exact_count': 0,
        'compatible_count': 0,
        'split_filter': None,
        'split_value': None,
        'relaxed': False,
        'relaxation_detail': reason,
    }
