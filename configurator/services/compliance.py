"""
configurator/services/compliance.py

«Анализ соответствия»: таблица по каждому компоненту сборки —
требование фильтра vs фактическое значение выбранного продукта.

Сравнение опирается на семантику FilterDefinition (те же типы, что в
подборе): exact / temp_min / temp_max / min / max / ip_rank /
thread_compatible / function_compatible / exd_compatible.
Для материалов применяется эвристическая шкала «не хуже» (см. MATERIAL_RANKS).

Пневмопривод (pneumatic-actuator) имеет собственный набор параметров формы
(_get_pa_filter_schema) и отдельную модель-каталог PneumaticActuatorCatalogItem —
для него строится отдельная ветка.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from configurator.services.filter_engine import (
    build_filter_params,
    is_empty_filter_param,
    get_filter_definitions_for_model,
)
from configurator.services.matching import (
    evaluate_filter,
    ip_match,
    material_match,
    numeric_match,
)
from configurator.services.provenance import build_requirement_sources
from configurator.services.registry import get_product_model_class
from core.models.filter_definition import FilterType

ASSESSMENT_LABELS = {
    'exact': 'Соответствует',
    'compatible': 'Совместимо',
    'mismatch': 'Не соответствует',
    'no_selection': 'Компонент не выбран',
    'no_data': 'Нет данных',
}

SOURCE_LABELS = {
    'own': 'Фильтр компонента',
    'global': 'Глобальные требования',
    'derivation': 'Из параметров родителя',
    'unknown': 'Источник не определён',
}

# ── PA: описание параметров формы (как _get_pa_filter_schema) ──

_PA_FIELD_SPECS = [
    {'param_name': 'model_line_id', 'label': 'Серия моделей', 'filter_type': FilterType.EXACT},
    {'param_name': 'air_pressure_id', 'label': 'Давление в пневмосистеме', 'filter_type': FilterType.EXACT},
    {'param_name': 'torque_without_safety', 'label': 'Момент без запаса, Нм', 'filter_type': FilterType.MIN},
    {'param_name': 'safety_factor', 'label': 'Коэффициент запаса', 'filter_type': FilterType.MIN},
    {'param_name': 'actuator_variety_id', 'label': 'Вид привода', 'filter_type': FilterType.EXACT},
    {'param_name': 'safety_position_id', 'label': 'Положение безопасности', 'filter_type': FilterType.EXACT},
    {'param_name': 'coating_id', 'label': 'Покрытие корпуса', 'filter_type': FilterType.EXACT},
    {'param_name': 'manual_override_id', 'label': 'Ручной дублёр', 'filter_type': FilterType.EXACT},
    {'param_name': 'body_material_id', 'label': 'Материал корпуса', 'filter_type': FilterType.EXACT},
    {'param_name': 'shaft_material_id', 'label': 'Материал штока', 'filter_type': FilterType.EXACT},
    {'param_name': 'shaft_material_specified_id', 'label': 'Материал штока (уточн.)', 'filter_type': FilterType.EXACT},
    {'param_name': 'ip_id', 'label': 'IP защита', 'filter_type': FilterType.IP_RANK},
    {'param_name': 'exd_id', 'label': 'Взрывозащита (из глобальных)', 'filter_type': FilterType.EXD_COMPATIBLE},
    {'param_name': 'temp_min', 'label': 'Мин. температура (из глобальных)', 'filter_type': FilterType.TEMP_MIN},
    {'param_name': 'temp_max', 'label': 'Макс. температура (из глобальных)', 'filter_type': FilterType.TEMP_MAX},
]


# ── Public API ──

def build_assembly_compliance(assembly) -> dict:
    """Таблица соответствия по всем активным компонентам сборки."""
    components = (
        assembly.components
        .select_related('equipment_type', 'selected_sku', 'parent')
        .order_by('level', 'path', 'id')
    )
    # Узлы-контейнеры: тип-слот аксессуаров (`accessory_meta.kind='slot'`)
    # и узлы с дочерними компонентами без собственного выбора
    # (selected_sku/selected_product_specs пусты). Анализ таких узлов ведётся
    # по детям — иначе карточка «Компонент не выбран» дублирует результат
    # вложенных компонентов и уходит в предпросмотр КП.
    all_components = list(components)
    parent_ids = {cr.parent_id for cr in all_components if cr.parent_id is not None}
    cache: dict = {}
    options_cache: dict = {}
    result = []
    for cr in all_components:
        if cr.status == 'skipped' or not cr.equipment_type_id:
            continue
        has_selection = bool(cr.selected_sku_id or cr.selected_product_specs)
        if not has_selection and (
            (cr.accessory_meta or {}).get('kind') == 'slot' or cr.id in parent_ids
        ):
            continue
        obj = _get_selected_object(cr)
        rows = _component_rows(cr, obj=obj, cache=cache, options_cache=options_cache)
        result.append({
            'component_id': cr.id,
            'equipment_type_code': cr.equipment_type.code,
            'equipment_type_name': cr.equipment_type.name,
            'status': cr.status,
            'selected': _selected_info(obj),
            'has_selection': has_selection,
            'rows': rows,
            'summary': _summarize_rows(rows),
        })
    return {
        'assembly_id': assembly.id,
        'components': result,
    }


def build_component_compliance(cr, obj=None, cache=None, options_cache=None) -> list[dict]:
    """Строки таблицы «Требование / Откуда / В фильтре / В выбранном / Оценка»."""
    if obj is None and cache is None and options_cache is None:
        # одиночный вызов (без общего кэша) — поведение как раньше
        if _is_pa(cr):
            return _pa_rows(cr, _get_pa_object(cr))
        return _generic_rows(cr, _get_selected_object(cr), {}, {})
    return _component_rows(cr, obj=obj, cache=cache or {}, options_cache=options_cache or {})


# ── Internal orchestration ──

def _component_rows(cr, *, obj, cache, options_cache) -> list[dict]:
    if _is_pa(cr):
        return _pa_rows(cr, obj if obj is not None else _get_pa_object(cr), cache=cache, options_cache=options_cache)
    return _generic_rows(cr, obj, cache, options_cache)


def _is_pa(cr) -> bool:
    return bool(cr.equipment_type_id and cr.equipment_type and cr.equipment_type.code == 'pneumatic-actuator')


def _generic_rows(cr, obj, cache, options_cache) -> list[dict]:
    et = cr.equipment_type
    try:
        model_class = get_product_model_class(et)
        filter_defs = get_filter_definitions_for_model(model_class)
    except KeyError:
        return []

    fdmap = {fd.param_name: fd for fd in filter_defs}
    params = build_filter_params(cr)
    if not params:
        return []
    sources = build_requirement_sources(cr, cache=cache)

    rows = []
    for param_name, req_value in params.items():
        fd = fdmap.get(param_name)
        if fd is None or is_empty_filter_param(req_value):
            continue

        opt_key = (et.code, param_name)
        opt_map = options_cache.get(opt_key)
        if opt_map is None:
            opt_map = _build_option_map(fd, model_class)
            options_cache[opt_key] = opt_map

        src = sources.get(param_name) or {}
        source = src.get('source') or 'unknown'
        detail = src.get('detail') or {}
        exact_value = params.get(f'{param_name}_exact')

        actual_raw, actual_display = _extract_actual(fd, obj)
        match = evaluate_filter(
            fd, req_value, actual_raw, obj, opt_map=opt_map, exact_value=exact_value,
        )
        assessment, reason = match.assessment, match.reason

        rows.append({
            'param_name': param_name,
            'label': fd.label or param_name,
            'source': source,
            'source_label': _source_label(source, detail),
            'source_detail': _source_detail(source, detail, param_name),
            'filter_value': _display_required(fd, req_value, opt_map),
            'filter_value_raw': req_value,
            'actual_value': actual_display,
            'assessment': assessment,
            'assessment_label': ASSESSMENT_LABELS.get(assessment, assessment),
            'reason': reason,
            'margin': match.margin,
            'margin_kind': match.margin_kind,
        })
    return rows


def _selected_info(obj) -> dict | None:
    if obj is None:
        return None
    return {
        'id': getattr(obj, 'pk', None),
        'code': getattr(obj, 'code', '') or '',
        'name': getattr(obj, 'name', '') or str(obj),
    }


def _get_selected_object(cr):
    """Объект продукта, выбранный для компонента (или None)."""
    if _is_pa(cr):
        pa_obj = _get_pa_object(cr)
        if pa_obj is not None:
            return pa_obj
    if cr.selected_sku_id:
        sku = cr.selected_sku
        if sku is not None:
            obj = getattr(sku, 'source_object', None)
            if obj is not None:
                return obj
    specs = cr.selected_product_specs or {}
    product_id = specs.get('id') or specs.get('body_id')
    if product_id and cr.equipment_type_id:
        try:
            model_class = get_product_model_class(cr.equipment_type)
            return model_class.objects.filter(pk=product_id).first()
        except Exception:
            return None
    return None


def _get_pa_object(cr):
    """PneumaticActuatorCatalogItem для PA-компонента.

    У PA SKU source_object может быть не заполнен (битая GFK-ссылка),
    поэтому основной путь — по sku_id; запасной — по body_id + variety.
    """
    from pneumatic_actuators.models import PneumaticActuatorCatalogItem
    if cr.selected_sku_id:
        ci = PneumaticActuatorCatalogItem.objects.filter(sku_id=cr.selected_sku_id).first()
        if ci is not None:
            return ci
    specs = cr.selected_product_specs or {}
    body_id = specs.get('body_id') or specs.get('id')
    variety = specs.get('variety')
    if body_id:
        qs = PneumaticActuatorCatalogItem.objects.filter(body_id=body_id)
        if variety:
            qs = qs.filter(pneumatic_actuator_variety__code=variety)
        return qs.first()
    return None


# ── Provenance display ──

def _source_label(source: str, detail: dict) -> str:
    """Подпись источника: derivation — «Из параметров {артикул}»."""
    if source == 'derivation':
        code = (detail or {}).get('parent_code')
        if code:
            return f"Из параметров {code}"
    return SOURCE_LABELS.get(source, source)


def _source_detail(source: str, detail: dict, param_name: str) -> str:
    if source == 'own':
        return 'Задано в фильтре компонента'
    rule_code = detail.get('rule_code')
    if source == 'global':
        if rule_code:
            return f"Глобальное требование (правило {rule_code})"
        return 'Глобальное требование сборки'
    if source == 'derivation':
        origin = ''
        if detail.get('source_type'):
            origin = f"{detail['source_type']}.{detail.get('source_field') or ''}".rstrip('.')
        elif detail.get('source_field'):
            origin = str(detail['source_field'])
        parts = []
        if origin:
            parts.append(origin)
        if rule_code:
            parts.append(f"правило {rule_code}")
        if parts:
            return 'Проброшено: ' + ', '.join(parts)
        return 'Проброшено автоматически'
    return detail.get('note') or ''


# ── Options / display ──

def _build_option_map(fd, model_class) -> dict[str, str]:
    try:
        options = fd.get_options(model_class) or []
    except Exception:
        return {}
    out = {}
    for o in options:
        if isinstance(o, dict):
            out[str(o.get('id'))] = o.get('name') or o.get('code') or str(o.get('id'))
        else:
            out[str(getattr(o, 'id', o))] = str(o)
    return out


def _display_required(fd, value, opt_map: dict[str, str]) -> str:
    """Человекочитаемое значение требования в фильтре."""
    if isinstance(value, (list, tuple)):
        names = [_display_required(fd, v, opt_map) for v in value]
        return ', '.join(n for n in names if n) or '—'
    if value is None or value == '':
        return '—'
    if fd.filter_type == FilterType.EXD_COMPATIBLE:
        names = _exd_names(value)
        if names:
            return ', '.join(names)
    key = str(value)
    if key in opt_map:
        return opt_map[key]
    fallback = _fallback_option_name(fd, value)
    if fallback:
        return fallback
    return str(value)


def _fallback_option_name(fd, value) -> str | None:
    """Имя FK-значения из справочника, если его нет в опциях фильтра."""
    try:
        if fd.filter_type == FilterType.THREAD_COMPATIBLE:
            from params.models import ThreadSize
            obj = ThreadSize.objects.filter(pk=int(value)).first()
            if obj is not None:
                return str(obj)
        if fd.filter_type in (FilterType.IP_RANK, FilterType.EXACT) and 'ip' in (fd.param_name or '').lower():
            from params.models import IpOption
            obj = IpOption.objects.filter(pk=int(value)).first()
            if obj is not None:
                return str(obj)
    except Exception:
        return None
    return None


def _exd_names(value) -> list[str]:
    ids = _as_int_list(value)
    if not ids:
        return []
    try:
        from params.exd_models import ExdOption
        opts = ExdOption.objects.filter(id__in=ids)
        by_id = {o.id: (o.name or str(o)) for o in opts}
        return [by_id.get(i, str(i)) for i in ids]
    except Exception:
        return [str(i) for i in ids]


def _as_int_list(value) -> list[int]:
    if value is None:
        return []
    if isinstance(value, (int, float)):
        return [int(value)]
    if isinstance(value, str):
        raw = [p.strip() for p in value.split(',') if p.strip()]
    elif isinstance(value, (list, tuple, set)):
        raw = list(value)
    else:
        raw = [value]
    out = []
    for v in raw:
        try:
            out.append(int(str(v).strip()))
        except (ValueError, TypeError):
            continue
    return out


# ── Actual value extraction (generic) ──

def _extract_actual(fd, obj) -> tuple[Any, str]:
    """Фактическое значение параметра из выбранного продукта."""
    if obj is None:
        return None, '—'

    if fd.filter_type == FilterType.EXD_COMPATIBLE:
        try:
            ids = fd.get_m2m_ids(obj)
        except Exception:
            ids = set()
        if not ids:
            return set(), '—'
        names = _exd_names(sorted(ids))
        return set(ids), ', '.join(names) if names else '—'

    try:
        raw = fd.get_nested_attr(obj)
    except Exception:
        raw = None
    if raw is None:
        return None, '—'

    return _raw_value(raw)


def _raw_value(raw) -> tuple[Any, str]:
    if hasattr(raw, 'name'):
        name = getattr(raw, 'name', None) or getattr(raw, 'code', None) or str(raw)
        return raw, str(name)
    try:
        from django.db.models.manager import Manager
        if isinstance(raw, Manager):
            items = list(raw.all())
            names = [str(getattr(i, 'name', i)) for i in items]
            return items, ', '.join(names) if names else '—'
    except Exception:
        pass
    if isinstance(raw, Decimal):
        return raw, format(raw.normalize(), 'f')
    return raw, str(raw)


# ── Evaluation (generic) ──

def _eval_numeric(req_value, actual_raw, *, le: bool) -> tuple[str, str]:
    res = numeric_match(req_value, actual_raw, le=le)
    return res.assessment, res.reason


def _eval_material(fd, req_value, actual_raw, opt_map):
    res = material_match(fd, req_value, actual_raw, opt_map)
    if res is None:
        return None
    return res.assessment, res.reason


# PA branch

class _SimpleFD:
    """Минимальный дескриптор фильтра для PA-строк (совместим с evaluate_filter)."""

    def __init__(self, param_name, label, filter_type, model_field='', source_model=None):
        self.param_name = param_name
        self.label = label
        self.filter_type = filter_type
        self.model_field = model_field
        self.source_model = source_model


def _pa_option_map(param_name: str) -> dict[str, str]:
    models = {
        'model_line_id': ('pneumatic_actuators.models', 'PneumaticActuatorModelLine'),
        'air_pressure_id': ('params.models', 'PneumaticAirSupplyPressure'),
        'actuator_variety_id': ('pneumatic_actuators.models', 'PneumaticActuatorVariety'),
        'safety_position_id': ('params.models', 'SafetyPositionOption'),
        'coating_id': ('params.models', 'BodyCoatingOption'),
        'manual_override_id': ('params.models', 'HandWheelInstalledOption'),
        'body_material_id': ('materials.models', 'MaterialGeneral'),
        'shaft_material_id': ('materials.models', 'MaterialGeneral'),
        'shaft_material_specified_id': ('materials.models', 'MaterialSpecified'),
        'ip_id': ('params.models', 'IpOption'),
    }
    spec = models.get(param_name)
    if not spec:
        return {}
    try:
        from importlib import import_module
        mod = import_module(spec[0])
        model = getattr(mod, spec[1])
        return {str(o.pk): (str(o)) for o in model.objects.all()}
    except Exception:
        return {}


def _pa_requirement_values(cr, sources=None) -> dict:
    """Требования PA-компонента (те же ключи, что в фильтре PA)."""
    params = build_filter_params(cr)
    if sources is None:
        sources = build_requirement_sources(cr)
    # Добираем значения из provenance (глобальные/own/cascade), если generic-
    # билдер их не дал (например, глобальные temp/ip без null-source правила).
    for name in (
        'model_line_id', 'air_pressure_id', 'torque_without_safety', 'safety_factor',
        'actuator_variety_id', 'actuator_variety_code', 'safety_position_id',
        'coating_id', 'manual_override_id', 'body_material_id',
        'shaft_material_id', 'shaft_material_specified_id',
        'ip_id', 'exd_id', 'exd_exact_id', 'temp_min', 'temp_max',
    ):
        if name in params:
            continue
        src = sources.get(name)
        if src and not is_empty_filter_param(src.get('value')):
            params[name] = src['value']
    if 'ip_id' not in params and 'ip' in sources:
        v = sources['ip'].get('value')
        if not is_empty_filter_param(v):
            params['ip_id'] = v
    if 'exd_id' not in params and 'exd' in sources:
        v = sources['exd'].get('value')
        if not is_empty_filter_param(v):
            params['exd_id'] = v
    if 'exd_exact_id' in params and 'exd_id_exact' not in params:
        params['exd_id_exact'] = params['exd_exact_id']
    if 'exd_id_exact' in params and 'exd_exact_id' not in params:
        params['exd_exact_id'] = params['exd_id_exact']
    return {k: v for k, v in params.items() if not is_empty_filter_param(v)}


def _pa_rows(cr, obj, cache=None, options_cache=None) -> list[dict]:
    sources = build_requirement_sources(cr, cache=cache if cache is not None else {})
    params = _pa_requirement_values(cr, sources=sources)
    if not params:
        return []
    if options_cache is None:
        options_cache = {}
    rows = []
    for spec in _PA_FIELD_SPECS:
        param_name = spec['param_name']
        if param_name not in params:
            continue
        req_value = params[param_name]
        if is_empty_filter_param(req_value):
            continue
        fd = _SimpleFD(param_name, spec['label'], spec['filter_type'], model_field=param_name)
        opt_map = options_cache.get(param_name)
        if opt_map is None:
            opt_map = _pa_option_map(param_name)
            options_cache[param_name] = opt_map

        src = sources.get(param_name) or {}
        source = src.get('source') or 'unknown'
        detail = src.get('detail') or {}

        actual_raw, actual_display, actual_note = _pa_actual(param_name, obj, params)
        match = _pa_match(param_name, fd, req_value, actual_raw, obj, params, opt_map)
        assessment, reason = match.assessment, match.reason
        if actual_note and actual_display == '—':
            actual_display = actual_note

        rows.append({
            'param_name': param_name,
            'label': spec['label'],
            'source': source,
            'source_label': _source_label(source, detail),
            'source_detail': _source_detail(source, detail, param_name),
            'filter_value': _display_required(fd, req_value, opt_map),
            'filter_value_raw': req_value,
            'actual_value': actual_display,
            'assessment': assessment,
            'assessment_label': ASSESSMENT_LABELS.get(assessment, assessment),
            'reason': reason,
            'margin': match.margin,
            'margin_kind': match.margin_kind,
        })
    return rows


def _pa_raw_actual(raw) -> tuple[Any, str, str]:
    raw_value, display = _raw_value(raw)
    return raw_value, display, ''


def _pa_actual(param_name, obj, params):
    """Фактическое значение PA-параметра из CatalogItem → (raw, display, note)."""
    if obj is None:
        return None, '—', ''
    if param_name == 'model_line_id':
        return _pa_raw_actual(getattr(obj, 'model_line', None))
    if param_name == 'air_pressure_id':
        return None, '—', 'Условие подбора'
    if param_name in ('torque_without_safety', 'safety_factor'):
        pressure_id = params.get('air_pressure_id') or 13
        torque = _pa_max_torque(obj, pressure_id)
        if torque is None:
            return None, '—', ''
        if param_name == 'torque_without_safety':
            return torque, f'{torque:g}', ''
        tws = _safe_float(params.get('torque_without_safety'))
        # Для оценки запаса нужен сам доступный момент (raw); в колонке
        # «В выбранном» показываем фактический коэффициент запаса.
        if not tws:
            return torque, f'{torque:g}', ''
        return torque, f'{torque / tws:.2f}', ''
    if param_name == 'actuator_variety_id':
        return _pa_raw_actual(getattr(obj, 'pneumatic_actuator_variety', None))
    if param_name == 'safety_position_id':
        return _pa_raw_actual(getattr(obj, 'selected_safety_position', None))
    if param_name == 'coating_id':
        opt = getattr(obj, 'selected_body_coating', None)
        return _pa_raw_actual(getattr(opt, 'body_coating_option', None))
    if param_name == 'manual_override_id':
        return _pa_raw_actual(getattr(obj, 'selected_manual_override', None))
    if param_name == 'body_material_id':
        opt = getattr(obj, 'selected_body_coating', None)
        return _pa_raw_actual(getattr(opt, 'body_material', None))
    if param_name == 'shaft_material_id':
        opt = getattr(obj, 'selected_shaft_material', None)
        return _pa_raw_actual(getattr(opt, 'shaft_material', None))
    if param_name == 'shaft_material_specified_id':
        opt = getattr(obj, 'selected_shaft_material', None)
        return _pa_raw_actual(getattr(opt, 'shaft_material_specified', None))
    if param_name == 'ip_id':
        return _pa_raw_actual(getattr(obj, 'selected_ip', None))
    if param_name in ('exd', 'exd_id'):
        exd = getattr(obj, 'selected_exd', None)
        if exd is None:
            return set(), '—', ''
        try:
            ids = {o.id for o in exd.exd_options.all()}
        except Exception:
            ids = set()
        if not ids:
            return set(), '—', ''
        return ids, ', '.join(_exd_names(sorted(ids))), ''
    if param_name == 'temp_min':
        temp = getattr(obj, 'selected_temperature', None)
        v = getattr(temp, 'work_temp_min', None)
        return (v, str(v)) if v is not None else (None, '—', '')
    if param_name == 'temp_max':
        temp = getattr(obj, 'selected_temperature', None)
        v = getattr(temp, 'work_temp_max', None)
        return (v, str(v)) if v is not None else (None, '—', '')
    return None, '—', ''


def _pa_match(param_name, fd, req_value, actual_raw, obj, params, opt_map):
    """Единая оценка PA-параметра через configurator.services.matching."""
    from configurator.services.matching import MatchResult

    if obj is None:
        return MatchResult('no_selection', 'Компонент не выбран — сравнение невозможно')
    if param_name == 'air_pressure_id':
        return MatchResult('no_data', 'Условие подбора (не характеристика изделия)')
    if actual_raw is None:
        return MatchResult('no_data', 'У выбранного продукта нет значения для этого параметра')

    if param_name in ('torque_without_safety', 'safety_factor'):
        return _pa_match_torque(param_name, req_value, actual_raw, params)
    if param_name == 'ip_id':
        return ip_match(req_value, actual_raw)
    if param_name in ('exd', 'exd_id'):
        return _pa_match_exd(req_value, actual_raw, params)
    if param_name in ('temp_min', 'temp_max'):
        le = (param_name == 'temp_min')
        return numeric_match(req_value, actual_raw, le=le, kind='°C', scale=10.0)
    if param_name in ('body_material_id', 'shaft_material_id'):
        res = material_match(fd, req_value, actual_raw, opt_map)
        if res is not None:
            return res
        return _pa_match_exact(req_value, actual_raw, opt_map)
    return _pa_match_exact(req_value, actual_raw, opt_map)


def _pa_match_exact(req_value, actual_raw, opt_map):
    from configurator.services.matching import MatchResult
    if _norm(req_value) == _norm(_raw_id(actual_raw)):
        return MatchResult('exact', 'Точное совпадение', margin=0.0, penalty=0.0)
    req_name = opt_map.get(str(req_value)) or str(req_value)
    act_name = _raw_name(actual_raw) or str(_raw_id(actual_raw))
    if req_name == act_name:
        return MatchResult('exact', 'Точное совпадение', margin=0.0, penalty=0.0)
    return MatchResult('mismatch', f'Ожидалось «{req_name}», фактически «{act_name}»',
                       penalty=1e6)


def _pa_match_exd(req_value, actual_ids, params):
    from configurator.services.matching import MatchResult, exd_margin
    req_ids = set(_as_int_list(req_value))
    if not req_ids:
        return MatchResult('no_data', 'Не удалось разобрать требование взрывозащиты')
    actual_ids = set(actual_ids or [])
    exact_id = params.get('exd_exact_id')
    try:
        exact_int = int(exact_id) if exact_id not in (None, '') else None
    except (TypeError, ValueError):
        exact_int = None
    if exact_int is not None and exact_int in actual_ids:
        return MatchResult('exact', 'Точное совпадение вида взрывозащиты',
                           margin=0.0, margin_kind='класс Ex', penalty=0.0)
    if len(req_ids) == 1 and next(iter(req_ids)) in actual_ids:
        return MatchResult('exact', 'Точное совпадение вида взрывозащиты',
                           margin=0.0, margin_kind='класс Ex', penalty=0.0)
    if req_ids & actual_ids:
        margin, kind = exd_margin(req_value, actual_ids, exact_value=exact_int)
        penalty = max(penalty_from_margin(margin), 0.25) if margin is not None else 0.25
        return MatchResult('compatible', 'Вид взрывозащиты совместим с требованием',
                           margin=margin, margin_kind=kind, penalty=penalty)
    return MatchResult('mismatch', 'Вид взрывозащиты не входит в совместимые',
                       margin=None, margin_kind='класс Ex', penalty=1e6)


def penalty_from_margin(margin):
    if margin is None:
        return 0.0
    if margin < 0:
        return 1e6
    return float(margin)


def _pa_match_torque(param_name, req_value, actual_torque, params):
    from configurator.services.matching import MatchResult
    tws = _safe_float(params.get('torque_without_safety'))
    sf = _safe_float(params.get('safety_factor')) or 1.0
    torque_available = _safe_float(actual_torque)
    if torque_available is None:
        return MatchResult('no_data', 'Нет данных по моменту выбранного корпуса')
    if param_name == 'torque_without_safety':
        if tws is None:
            return MatchResult('no_data', 'Не задан момент без запаса')
        need = tws * sf
        margin = torque_available - need
        if torque_available + 1e-9 >= need:
            return MatchResult(
                'compatible',
                f'Макс. момент {torque_available:g} Нм ≥ требуемого {need:g} Нм',
                margin=float(margin), margin_kind='Нм',
                penalty=max(margin, 0.25) / 10.0,
            )
        return MatchResult('mismatch',
                           f'Макс. момент {torque_available:g} Нм < требуемого {need:g} Нм',
                           margin=float(margin), margin_kind='Нм', penalty=1e6)
    # safety_factor: фактический запас = доступный момент / требуемый без запаса
    if not tws:
        return MatchResult('no_data', 'Не задан момент без запаса')
    actual_sf = torque_available / tws
    if abs(actual_sf - sf) < 1e-6:
        return MatchResult('exact', f'Фактический запас {actual_sf:.2f} = требуемому {sf:g}',
                           margin=0.0, margin_kind='запас', penalty=0.0)
    margin = actual_sf - sf
    if actual_sf > sf:
        return MatchResult('compatible',
                           f'Фактический запас {actual_sf:.2f} ≥ требуемого {sf:g}',
                           margin=float(margin), margin_kind='запас',
                           penalty=max(margin, 0.25))
    return MatchResult('mismatch',
                       f'Фактический запас {actual_sf:.2f} < требуемого {sf:g}',
                       margin=float(margin), margin_kind='запас', penalty=1e6)


def _pa_max_torque(obj, pressure_id):
    """Максимальный момент корпуса при заданном давлении (BodyThrustTorqueTable)."""
    try:
        from pneumatic_actuators.models import BodyThrustTorqueTable
        from django.db.models import Max
        body_id = getattr(obj, 'body_id', None)
        if not body_id:
            return None
        val = BodyThrustTorqueTable.objects.filter(
            body_id=body_id, pressure_id=pressure_id,
        ).aggregate(m=Max('value'))['m']
        if val is None:
            return None
        return float(val)
    except Exception:
        return None


def _safe_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# ── Small helpers ──

def _raw_id(value):
    return getattr(value, 'pk', value)


def _raw_name(value):
    if value is None:
        return ''
    if hasattr(value, 'name'):
        return str(getattr(value, 'name') or getattr(value, 'code') or value)
    return str(value)


def _norm(value) -> str:
    return str(value).strip() if value is not None else ''


def _summarize_rows(rows: list[dict]) -> dict:
    counts = {}
    for row in rows:
        key = row.get('assessment') or 'unknown'
        counts[key] = counts.get(key, 0) + 1
    return {
        'total': len(rows),
        'exact': counts.get('exact', 0),
        'compatible': counts.get('compatible', 0),
        'mismatch': counts.get('mismatch', 0),
        'no_selection': counts.get('no_selection', 0),
        'no_data': counts.get('no_data', 0),
    }
