"""
configurator/services/matching.py

Единая семантика сравнения «требование vs факт» и рейтинга соответствия.

Здесь живёт то, что раньше было разбросано по трём местам:
  * configurator/services/compliance.py — оценка exact/compatible/mismatch
    для «Анализа соответствия»;
  * configurator/services/filter_engine.py — мёртвый скоринг soft-параметров;
  * pneumatic_actuators/services/torque_selector.py — рейтинг пневмопривода
    (calculate_score_da / calculate_score_sr), перенесён сюда без изменения
    логики.

Результат сравнения — MatchResult:
  assessment  — 'exact' | 'compatible' | 'mismatch' | 'no_data' | 'no_selection'
  reason      — человекочитаемое пояснение (тултип в таблице);
  margin      — численный запас со знаком: >0 лучше требуемого, <0 хуже,
                0 — точное совпадение (None, если запас не определенён);
  margin_kind — в чём измеряется запас ('°C', 'IP-ранг', 'класс Ex', ...);
  penalty     — нормализованное неотрицательное отклонение для сортировки
                кандидатов (0 у exact, растёт с запасом у compatible);
  fit         — производная 0..1 (1.0 — exact, 1/(1+penalty) — compatible).

Модуль намеренно не импортирует Django-модели на уровне модуля: его
импортируют также модели pneumatic_actuators на этапе загрузки приложений.

Задел под вариант C (вес параметра из ParameterRule.priority): функции
score_candidate / rank_items принимают weights={param_name: weight};
helper rule_weights(equipment_type) читает приоритеты из ParameterBinding.
По умолчанию веса единичные (вариант B — «минимальное отклонение»).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# ── Значения FilterType (строками, чтобы не тянуть core.models на импорте) ──
FT_EXACT = 'exact'
FT_CONTAINS = 'icontains'
FT_MIN = 'gte'
FT_MAX = 'lte'
FT_CHOICE = 'choice'
FT_BOOLEAN = 'boolean'
FT_TEMP_MIN = 'temp_min'
FT_TEMP_MAX = 'temp_max'
FT_IP_RANK = 'ip_rank'
FT_EXD_COMPATIBLE = 'exd_compatible'
FT_FK_CASCADE = 'fk_cascade'
FT_COMPATIBLE_CASCADE = 'compatible_cascade'
FT_CLIMATE_CASCADE = 'climate_cascade'
FT_THREAD_COMPATIBLE = 'thread_compatible'
FT_FUNCTION_COMPATIBLE = 'function_compatible'
FT_PARAMETER_RULE = 'parameter_rule'

_NON_COMPARABLE = (FT_FK_CASCADE, FT_COMPATIBLE_CASCADE, FT_CLIMATE_CASCADE)

# ── Шкала материалов «чем больше, тем лучше» (эвристика) ──
# Доменное решение не окончательное: «лучше» зависит от требований
# (например, коррозионная стойкость → нерж.; прочность → сталь).
MATERIAL_RANKS = {
    'plast': 0,
    'anodized-aluminium': 10,
    'cast-iron': 20,
    'brass': 30,
    'BRONZE-NI': 35,
    'bronze': 35,
    'steel': 40,
    'stainless-steel': 50,
}
# Коды из локальных справочников материалов (например, cable_glands) → канон.
MATERIAL_CODE_ALIASES = {
    'BR': 'brass',
    'NI': 'BRONZE-NI',
    'SS': 'stainless-steel',
}
MATERIAL_FIELD_MARKERS = ('material',)

# ── Масштабы для нормализации penalty (чем меньше, тем «дешевле» запас) ──
_TEMP_SCALE = 10.0          # 10 °C запаса = 1.0 penalty
_IP_SCALE = 4.0             # 4 ранга IP = 1.0 penalty
_MATERIAL_SCALE = 10.0      # один шаг шкалы материалов = 1.0 penalty
_EXD_GROUP_SCALE = 1.0
_EXD_TEMP_SCALE = 2.0
_MISMATCH_PENALTY = 1e6
_COMPATIBLE_MIN_PENALTY = 0.25
_MISSING_OBJECT_PENALTY = 1e9

_EMPTY_STRINGS = {'', '— Не указано —', 'Не указано', 'None', 'null'}
_EPS = 1e-9


@dataclass
class MatchResult:
    """Результат сравнения одного параметра."""

    assessment: str
    reason: str = ''
    margin: float | None = None
    margin_kind: str | None = None
    penalty: float = 0.0

    @property
    def fit(self) -> float:
        if self.assessment == 'exact':
            return 1.0
        if self.assessment == 'compatible':
            return fit_score(self.penalty)
        return 0.0


def fit_score(penalty: float | None) -> float:
    """Нормализованный 0..1 для сортировки (1.0 — идеально).

    Ни один compatible-результат не должен получать fit=1.0: даже если
    формальный запас равен нулю (например, Exd-совместимость по той же
    группе/классу), это всё ещё «совместимо», а не точное совпадение.
    """
    return 1.0 / (1.0 + max(penalty or 0.0, 0.0))


# ── Маленькие helpers ──

def _ft_code(value) -> str:
    """FilterType (Enum) → строка; строку возвращает как есть."""
    return str(getattr(value, 'value', value) or '')


def _is_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() in _EMPTY_STRINGS
    if isinstance(value, (list, tuple)):
        return len(value) == 0 or all(_is_empty(v) for v in value)
    if isinstance(value, dict):
        return len(value) == 0
    return False


def _raw_id(value):
    return getattr(value, 'pk', value)


def _raw_name(value) -> str:
    if value is None:
        return ''
    if hasattr(value, 'name'):
        return str(getattr(value, 'name') or getattr(value, 'code') or value)
    return str(value)


def _norm(value) -> str:
    return str(value).strip() if value is not None else ''


def _to_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    s = str(value).strip().lower()
    if s in ('true', '1', 'yes', 'on'):
        return True
    if s in ('false', '0', 'no', 'off'):
        return False
    return None


def _penalty_for(margin: float | None, scale: float | None) -> float:
    """penalty из знакового запаса (margin>0 — лучше требования)."""
    if margin is None:
        return 0.0
    if abs(margin) <= _EPS:
        return 0.0
    if margin < 0:
        return _MISMATCH_PENALTY
    return margin / (scale or 1.0)


def _semantics(fd) -> str:
    """Эффективная семантика фильтра с учётом parameter_rule_code.

    У части каталогов (например, cable_glands) фильтр объявлен как EXACT,
    но через ParameterRule ('ip', 'temperature_min', 'exd') несёт
    направленную семантику — для сравнения используем её.
    """
    ft = _ft_code(getattr(fd, 'filter_type', None))
    rule = getattr(fd, 'parameter_rule_code', None)
    if rule == 'ip':
        return FT_IP_RANK
    if rule == 'exd':
        return FT_EXD_COMPATIBLE
    if rule == 'temperature_min':
        return FT_TEMP_MIN
    if rule == 'temperature_max':
        return FT_TEMP_MAX
    return ft


# ── Числовые / IP / материалы ──

def numeric_match(required, actual, *, le: bool, kind: str | None = None,
                  scale: float | None = None) -> MatchResult:
    """Направленное числовое сравнение.

    le=True  — требование «не более» (TEMP_MIN, MAX): actual <= required OK.
    le=False — требование «не менее» (TEMP_MAX, MIN): actual >= required OK.
    """
    try:
        rv = float(required)
        av = float(actual)
    except (ValueError, TypeError):
        return MatchResult('no_data', 'Невозможно сравнить числовые значения')

    if scale is None:
        scale = max(abs(rv) * 0.1, 1.0)

    if abs(av - rv) < _EPS:
        return MatchResult('exact', f'Точно {av:g}', margin=0.0, margin_kind=kind,
                           penalty=0.0)

    better = av < rv if le else av > rv
    margin = (rv - av) if le else (av - rv)
    if better:
        return MatchResult(
            'compatible',
            f'{av:g} лучше требуемого {rv:g} (запас)',
            margin=float(margin),
            margin_kind=kind,
            penalty=_penalty_for(float(margin), scale),
        )
    return MatchResult(
        'mismatch',
        f'{av:g} хуже требуемого {rv:g}',
        margin=float(margin),
        margin_kind=kind,
        penalty=_MISMATCH_PENALTY,
    )


def _resolve_ip(value, cache=None):
    if value is None:
        return None
    if hasattr(value, 'ip_rank'):
        return value
    try:
        pk = int(value)
    except (TypeError, ValueError):
        return None
    if cache is not None and pk in cache:
        return cache[pk]
    from params.models import IpOption
    obj = IpOption.objects.filter(pk=pk).first()
    if cache is not None:
        cache[pk] = obj
    return obj


def ip_match(req_value, actual_raw, *, cache=None) -> MatchResult:
    """IP по рангу (ip_rank): чем выше ранг, тем лучше."""
    try:
        req = _resolve_ip(req_value, cache)
        act = _resolve_ip(actual_raw, cache)
        if not req or not act:
            return MatchResult('no_data', 'Справочник IP не найден')
        req_rank = getattr(req, 'ip_rank', None)
        act_rank = getattr(act, 'ip_rank', None)
        if req_rank is None or act_rank is None:
            return MatchResult('no_data', 'Нет IP-ранга у записи')
        diff = int(act_rank) - int(req_rank)
        if diff == 0:
            return MatchResult(
                'exact', f'IP-ранг {act_rank} = требуемому',
                margin=0.0, margin_kind='IP-ранг', penalty=0.0,
            )
        if diff > 0:
            return MatchResult(
                'compatible', f'IP-ранг {act_rank} выше требуемого {req_rank}',
                margin=float(diff), margin_kind='IP-ранг',
                penalty=_penalty_for(float(diff), _IP_SCALE),
            )
        return MatchResult(
            'mismatch', f'IP-ранг {act_rank} ниже требуемого {req_rank}',
            margin=float(diff), margin_kind='IP-ранг', penalty=_MISMATCH_PENALTY,
        )
    except Exception as e:
        return MatchResult('no_data', f'Ошибка сравнения IP: {e}')


def _material_code(value, opt_map=None, fd=None, raw_obj=None, source_model=None) -> str | None:
    """Код материала из значения требования или объекта материала."""
    if raw_obj is not None and getattr(raw_obj, 'code', None):
        return raw_obj.code
    if value is None:
        return None
    if source_model is None and fd is not None:
        source_model = getattr(fd, 'source_model', None)
    if source_model is not None:
        try:
            m = source_model.objects.filter(pk=int(value)).first()
            if m is not None:
                return getattr(m, 'code', None) or str(m)
        except (ValueError, TypeError):
            pass
        except Exception:
            pass
    try:
        from materials.models import MaterialGeneral
        m = MaterialGeneral.objects.filter(pk=int(value)).first()
        if m is not None:
            return m.code
    except Exception:
        pass
    if isinstance(value, str) and (value in MATERIAL_RANKS or value in MATERIAL_CODE_ALIASES):
        return value
    return None


def material_match(fd, req_value, actual_raw, opt_map=None) -> MatchResult | None:
    """Сравнение материалов по шкале MATERIAL_RANKS (если поле — материал).

    Возвращает None, если поле не является материалом.
    """
    field_name = (getattr(fd, 'model_field', '') or '') + ' ' + (getattr(fd, 'param_name', '') or '')
    if not any(marker in field_name.lower() for marker in MATERIAL_FIELD_MARKERS):
        return None

    opt_map = opt_map or {}
    source_model = getattr(fd, 'source_model', None)
    req_code = _material_code(req_value, opt_map, fd=fd, source_model=source_model)
    act_code = _material_code(_raw_id(actual_raw), None, raw_obj=actual_raw, fd=fd)
    if not req_code or not act_code:
        return None
    req_code = MATERIAL_CODE_ALIASES.get(req_code, req_code)
    act_code = MATERIAL_CODE_ALIASES.get(act_code, act_code)
    r_req = MATERIAL_RANKS.get(req_code)
    r_act = MATERIAL_RANKS.get(act_code)
    if r_req is None or r_act is None:
        # неизвестная позиция — только точное совпадение
        if req_code == act_code:
            return MatchResult('exact', 'Точное совпадение материала',
                               margin=0.0, margin_kind='шкала материалов')
        return MatchResult(
            'mismatch',
            f'Материал {act_code} не совпадает с требуемым {req_code}',
            margin=None, margin_kind='шкала материалов',
            penalty=_MISMATCH_PENALTY,
        )

    req_name = opt_map.get(str(req_value)) or req_code
    act_name = _raw_name(actual_raw) or act_code
    if req_code == act_code:
        return MatchResult(
            'exact', f'Точное совпадение материала ({act_name})',
            margin=0.0, margin_kind='шкала материалов', penalty=0.0,
        )
    diff = r_act - r_req
    if diff > 0:
        return MatchResult(
            'compatible',
            f'{act_name} не хуже требуемого {req_name} (по шкале материалов)',
            margin=float(diff), margin_kind='шкала материалов',
            penalty=_penalty_for(float(diff), _MATERIAL_SCALE),
        )
    return MatchResult(
        'mismatch',
        f'{act_name} хуже требуемого {req_name} (по шкале материалов)',
        margin=float(diff), margin_kind='шкала материалов',
        penalty=_MISMATCH_PENALTY,
    )


# ── Exd / слой FilterDefinition ──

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


def _load_exd_options(ids, cache=None):
    """ExdOption по id с кэшем на вызов (устраняет N+1)."""
    if not ids:
        return []
    if cache is None:
        cache = {}
    missing = [i for i in ids if i not in cache]
    if missing:
        from params.exd_models import ExdOption
        loaded = list(ExdOption.objects.filter(id__in=missing).select_related(
            'hazardous_group', 'temperature_class'))
        by_id = {o.id: o for o in loaded}
        cache.update(by_id)
    return [cache[i] for i in ids if i in cache]


def exd_margin(req_value, actual_raw, exact_value=None, cache=None) -> tuple[float | None, str | None]:
    """Численная оценка запаса по Exd (группа + температурный класс).

    Для compatible-вариантов: насколько фактический вид «строже» требуемого.
    Возвращает (margin, kind) или (None, None), если посчитать не удалось.
    """
    try:
        req_ids = set(_as_int_list(req_value))
        if exact_value not in (None, ''):
            try:
                req_ids = {int(exact_value)}
            except (TypeError, ValueError):
                pass
        act_ids = set(_as_int_list(actual_raw))
        if not req_ids or not act_ids:
            return None, None
        req_opts = _load_exd_options(req_ids, cache)
        act_opts = _load_exd_options(act_ids, cache)
        if not req_opts or not act_opts:
            return None, None
        best = None
        for ro in req_opts:
            r_group = getattr(getattr(ro, 'hazardous_group', None), 'rating', None)
            r_temp = getattr(ro, 'temperature_rating', None)
            for ao in act_opts:
                a_group = getattr(getattr(ao, 'hazardous_group', None), 'rating', None)
                a_temp = getattr(ao, 'temperature_rating', None)
                score = 0.0
                if r_group is not None and a_group is not None:
                    score += (a_group - r_group) / _EXD_GROUP_SCALE
                if r_temp is not None and a_temp is not None:
                    score += (a_temp - r_temp) / _EXD_TEMP_SCALE
                if best is None or score < best:
                    best = score
        if best is None:
            return None, None
        return float(best), 'класс Ex'
    except Exception:
        return None, None


def match_by_lookup(fd, req_value, actual_raw) -> MatchResult | None:
    actual_id = getattr(actual_raw, 'pk', actual_raw)
    try:
        actual_id_int = int(actual_id)
    except (ValueError, TypeError):
        return None
    try:
        _lookup, converted = fd.build_filter_lookup(req_value)
    except Exception:
        return None
    if isinstance(converted, (list, tuple, set)):
        ids = set()
        for v in converted:
            try:
                ids.add(int(v))
            except (ValueError, TypeError):
                continue
        if actual_id_int in ids:
            return MatchResult('compatible', 'Совместимое присоединение/исполнение')
    elif converted is not None:
        try:
            if int(converted) == actual_id_int:
                return MatchResult('compatible', 'Совместимое присоединение/исполнение')
        except (ValueError, TypeError):
            pass
    return None


def extract_actual_raw(fd, obj):
    """Фактическое значение параметра из объекта продукта (raw)."""
    if obj is None:
        return None
    sem = _semantics(fd)
    if sem == FT_EXD_COMPATIBLE:
        try:
            ids = fd.get_m2m_ids(obj)
        except Exception:
            ids = set()
        return set(ids)
    try:
        return fd.get_nested_attr(obj)
    except Exception:
        return None


def evaluate_filter(fd, req_value, actual_raw, obj=None, *, opt_map=None,
                    exact_value=None, exd_cache=None, ip_cache=None) -> MatchResult:
    """Единая оценка соответствия по FilterDefinition."""
    if obj is None:
        return MatchResult('no_selection', 'Компонент не выбран — сравнение невозможно')
    if actual_raw is None:
        return MatchResult('no_data', 'У выбранного продукта нет значения для этого параметра')

    sem = _semantics(fd)

    if sem == FT_EXD_COMPATIBLE:
        try:
            cls = fd.classify_match(obj, req_value, exact_value)
        except Exception:
            cls = None
        if cls == 'exact':
            return MatchResult('exact', 'Точное совпадение вида взрывозащиты',
                               margin=0.0, margin_kind='класс Ex', penalty=0.0)
        if cls == 'compatible':
            margin, kind = exd_margin(
                req_value, actual_raw, exact_value, cache=exd_cache)
            penalty = _penalty_for(margin, 1.0) if margin is not None else 0.0
            # compatible не может иметь нулевой штраф (иначе fit=1.0 как у exact)
            penalty = max(penalty, _COMPATIBLE_MIN_PENALTY)
            return MatchResult(
                'compatible', 'Вид взрывозащиты совместим с требованием',
                margin=margin, margin_kind=kind, penalty=penalty,
            )
        return MatchResult('mismatch', 'Вид взрывозащиты не входит в совместимые',
                           margin=None, margin_kind='класс Ex',
                           penalty=_MISMATCH_PENALTY)

    if sem in (FT_THREAD_COMPATIBLE, FT_FUNCTION_COMPATIBLE):
        try:
            cls = fd.classify_match(obj, req_value, None)
        except Exception:
            cls = None
        if cls == 'exact':
            return MatchResult('exact', 'Точное совпадение', margin=0.0, penalty=0.0)
        if cls == 'compatible':
            return MatchResult('compatible', 'Совместимое присоединение/исполнение',
                               margin=None, penalty=0.5)
        fallback = match_by_lookup(fd, req_value, actual_raw)
        if fallback:
            return fallback
        return MatchResult('mismatch', 'Не совпадает с требованием',
                           penalty=_MISMATCH_PENALTY)

    if sem == FT_IP_RANK:
        return ip_match(req_value, actual_raw, cache=ip_cache)

    if sem == FT_TEMP_MIN:
        return numeric_match(req_value, actual_raw, le=True, kind='°C', scale=_TEMP_SCALE)
    if sem == FT_MAX:
        return numeric_match(req_value, actual_raw, le=True, kind=None)
    if sem == FT_TEMP_MAX:
        return numeric_match(req_value, actual_raw, le=False, kind='°C', scale=_TEMP_SCALE)
    if sem == FT_MIN:
        return numeric_match(req_value, actual_raw, le=False, kind=None)

    if sem == FT_BOOLEAN:
        rv = _to_bool(req_value)
        av = _to_bool(actual_raw)
        if rv is None or av is None:
            return MatchResult('no_data', 'Невозможно сравнить булевы значения')
        if rv == av:
            return MatchResult('exact', 'Совпадает', margin=0.0, penalty=0.0)
        return MatchResult('mismatch', 'Не совпадает', penalty=_MISMATCH_PENALTY)

    if sem == FT_CONTAINS:
        if _norm(req_value).lower() in _raw_name(actual_raw).lower():
            return MatchResult('exact', 'Совпадает', margin=0.0, penalty=0.0)
        return MatchResult('mismatch',
                           f"Ожидалось вхождение «{req_value}», фактически «{_raw_name(actual_raw)}»",
                           penalty=_MISMATCH_PENALTY)

    if sem in _NON_COMPARABLE:
        return MatchResult('no_data', 'Тип фильтра не поддерживает оценку соответствия')

    # EXACT / CHOICE / MATERIAL / прочее
    m = material_match(fd, req_value, actual_raw, opt_map)
    if m is not None:
        return m

    if _norm(req_value) == _norm(_raw_id(actual_raw)):
        return MatchResult('exact', 'Точное совпадение', margin=0.0, penalty=0.0)
    req_name = (opt_map or {}).get(str(req_value)) or str(req_value)
    if hasattr(actual_raw, 'name') and str(getattr(actual_raw, 'name', '')) == req_name:
        return MatchResult('exact', 'Точное совпадение', margin=0.0, penalty=0.0)
    return MatchResult(
        'mismatch',
        f"Ожидалось «{req_name}», фактически «{_raw_name(actual_raw)}»",
        penalty=_MISMATCH_PENALTY,
    )


# ── Рейтинг кандидатов ──

def score_candidate(obj, filter_defs, params, *, weights=None, exd_cache=None,
                    ip_cache=None):
    """Суммарный penalty кандидата по активным фильтрам (+ детали по параметрам)."""
    weights = weights or {}
    total = 0.0
    details: dict[str, MatchResult] = {}
    for fd in filter_defs or []:
        pname = getattr(fd, 'param_name', None)
        if not pname:
            continue
        req = (params or {}).get(pname)
        if _is_empty(req):
            continue
        if _semantics(fd) in _NON_COMPARABLE:
            continue
        actual = extract_actual_raw(fd, obj)
        exact_value = (params or {}).get(f'{pname}_exact')
        res = evaluate_filter(fd, req, actual, obj, opt_map=None,
                              exact_value=exact_value, exd_cache=exd_cache,
                              ip_cache=ip_cache)
        w = float(weights.get(pname, 1.0) or 1.0)
        total += (res.penalty or 0.0) * w
        details[pname] = res
    return total, details


def rank_items(items, objects_by_id, filter_defs, params, *, weights=None,
               penalty_field: str = 'match_penalty', fit_field: str = 'match_fit'):
    """Сортирует сериализованные кандидаты по минимальному отклонению.

    items — список dict (сериализованные кандидаты, есть ключ 'id');
    objects_by_id — {id: объект продукта}. Точное соответствие (penalty=0)
    остаётся первым, среди compatible первыми идут ближайшие к требованию.
    ties сохраняют исходный порядок.
    """
    if not items:
        return items
    scored = []
    exd_cache: dict = {}
    ip_cache: dict = {}
    for idx, item in enumerate(items):
        obj = (objects_by_id or {}).get(item.get('id'))
        if obj is None:
            # Объект не загрузился: не притворяемся «точным совпадением» —
            # отправляем в конец, сохраняя исходный порядок внутри группы.
            enriched = dict(item)
            enriched[penalty_field] = _MISSING_OBJECT_PENALTY
            enriched[fit_field] = 0.0
            scored.append((_MISSING_OBJECT_PENALTY, idx, enriched))
            continue
        penalty, _details = score_candidate(
            obj, filter_defs, params, weights=weights, exd_cache=exd_cache,
            ip_cache=ip_cache)
        enriched = dict(item)
        enriched[penalty_field] = round(penalty, 4)
        enriched[fit_field] = round(fit_score(penalty), 4)
        scored.append((penalty, idx, enriched))
    scored.sort(key=lambda t: (t[0], t[1]))
    return [t[2] for t in scored]


def _ranking_queryset(model_class, filter_defs, ids):
    """Догрузка связей, которые читает evaluate_filter (убирает N+1).

    Путь разбирается по `_meta`: FK-переходы → select_related, M2M/обратные
    связи → prefetch_related. Скалярные поля не трогаем (select_related на них
    падает и откатывал бы весь запрос к plain).
    """
    qs = model_class.objects.filter(id__in=ids)
    scalar = []
    prefetch = []
    for fd in filter_defs or []:
        field = (getattr(fd, 'model_field', '') or '').strip()
        if not field:
            continue
        if _semantics(fd) == FT_EXD_COMPATIBLE:
            prefetch.append(field)
            continue
        kind = _path_kind(model_class, field)
        if kind == 'scalar':
            scalar.append(field)
        elif kind == 'prefetch':
            prefetch.append(field)
    try:
        if scalar:
            qs = qs.select_related(*scalar)
    except Exception:
        qs = model_class.objects.filter(id__in=ids)
    try:
        if prefetch:
            qs = qs.prefetch_related(*prefetch)
    except Exception:
        pass
    return qs


def _path_kind(model_class, path: str) -> str:
    """'scalar' | 'prefetch' | 'skip' для пути вида model_field (a__b)."""
    current = model_class
    try:
        for part in path.split('__'):
            fld = current._meta.get_field(part)
            if getattr(fld, 'many_to_many', False) or getattr(fld, 'one_to_many', False):
                return 'prefetch'
            if not getattr(fld, 'is_relation', False):
                return 'skip'
            current = fld.related_model
    except Exception:
        return 'skip'
    return 'scalar'


def rank_model_items(model_class, filter_defs, params, items, *, weights=None):
    """rank_items с загрузкой объектов модели по id кандидатов."""
    if not items:
        return items
    ids = [it.get('id') for it in items if it.get('id') is not None]
    if not ids:
        return items
    try:
        objects = {o.id: o for o in _ranking_queryset(model_class, filter_defs, ids)}
    except Exception:
        try:
            objects = {o.id: o for o in model_class.objects.filter(id__in=ids)}
        except Exception:
            return items
    return rank_items(items, objects, filter_defs, params, weights=weights)


def rule_weights(equipment_type) -> dict[str, float]:
    """Задел под вариант C: веса параметров из ParameterRule.priority.

    Сейчас не подключается в filter_engine по умолчанию (B = равные веса).
    """
    try:
        from configurator.models import ParameterBinding
        out = {}
        qs = ParameterBinding.objects.filter(
            equipment_type=equipment_type, is_active=True,
        ).select_related('rule')
        for b in qs:
            prio = getattr(b.rule, 'priority', 0) if b.rule else 0
            out[b.param_name] = float(prio) if prio else 1.0
        return out
    except Exception:
        return {}


# ── Пневмопривод: перенесено из torque_selector без изменения логики ──

def torque_score_sr(spring: dict, pressure: dict, torque_with_sf: float) -> dict:
    """Рассчитывает рейтинг для SR привода (было TorqueSelectorService.calculate_score_sr)."""
    spring_min = min(spring['bto'], spring['eto'])
    spring_max = max(spring['bto'], spring['eto'])
    spring_center = (spring['bto'] + spring['eto']) / 2

    pressure_min = min(pressure['bto'], pressure['eto'])
    pressure_max = max(pressure['bto'], pressure['eto'])
    pressure_center = (pressure['bto'] + pressure['eto']) / 2

    if torque_with_sf >= spring_min:
        return {'total_score': 999, 'is_valid': False}

    if torque_with_sf >= pressure_min:
        return {'total_score': 999, 'is_valid': False}

    spring_deviation = abs(torque_with_sf - spring_center)
    pressure_deviation = abs(torque_with_sf - pressure_center)
    total_score = spring_deviation + pressure_deviation

    return {
        'total_score': total_score,
        'is_valid': True,
        'spring_deviation': spring_deviation,
        'pressure_deviation': pressure_deviation,
        'spring_center': spring_center,
        'pressure_center': pressure_center,
        'spring_margin': spring_min - torque_with_sf,
        'pressure_margin': pressure_min - torque_with_sf,
        'spring_min': spring_min,
        'spring_max': spring_max,
        'pressure_min': pressure_min,
        'pressure_max': pressure_max,
    }


def torque_score_da(da_record: dict, torque_with_sf: float) -> dict:
    """Рассчитывает рейтинг для DA привода (было TorqueSelectorService.calculate_score_da)."""
    bto_value = da_record['value']

    if torque_with_sf >= bto_value:
        return {'total_score': 999, 'is_valid': False}

    deviation = bto_value - torque_with_sf

    return {
        'total_score': deviation,
        'is_valid': True,
        'bto_value': bto_value,
        'margin': deviation,
    }
