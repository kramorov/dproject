"""
configurator/services/derivation_functions.py

Реестр именованных функций-преобразований для правил каскада (DerivationRule).

Значение назначаемого параметра может быть получено не только прямым
переносом/маппингом, но и функцией от исходного значения и контекста.
Функции детерминированы и не содержат доменных литералов — они преобразуют
уже извлечённое из БД значение.

Регистрация:

    from configurator.services.derivation_functions import register_function

    def tube_d(value, context):
        ...  # вычисление из DB-значений контекста
        return result

    register_function("tube_d", tube_d)
"""
from __future__ import annotations

from typing import Any, Callable, Optional

_FUNCTIONS: dict[str, Callable] = {}


def register_function(name: str, fn: Callable) -> None:
    """Зарегистрировать именованную функцию преобразования."""
    _FUNCTIONS[name] = fn


def get_function(name: str) -> Optional[Callable]:
    return _FUNCTIONS.get(name)


def apply_function(name: str, value: Any, context: Optional[dict] = None) -> Any:
    """Применить именованную функцию к значению.

    Неизвестное имя — возвращает значение без изменений (не падает).
    """
    fn = _FUNCTIONS.get(name)
    if fn is None:
        return value
    try:
        return fn(value, context or {})
    except Exception:
        return value


# ── Встроенные функции ──────────────────────────────────────────────────────

def _lower(value, context=None):
    return str(value).lower() if value is not None else value


def _upper(value, context=None):
    return str(value).upper() if value is not None else value


def _strip(value, context=None):
    return str(value).strip() if value is not None else value


def _none_if_empty(value, context=None):
    return None if value in (None, "", []) else value


def _nominal_inch_from_code(code) -> float | None:
    """Номинальный размер резьбы в дюймах из кода ThreadSize.

    Коды вида 'G-1_4', 'NPT-1_4', 'R-1_4', 'NPT_1_1_2':
      '1_4' → 0.25, '3_8' → 0.375, '1_2' → 0.5, '1' → 1.0,
      '1_1_4' → 1.25, '1_1_2' → 1.5, '2' → 2.0.

    Метрические ('M12x1.5'), PG и прочие без дробной дюймовой части → None.
    """
    if not code:
        return None
    import re
    m = re.search(r"[-_](\d(?:_\d+)*)$", str(code))
    if not m:
        return None
    try:
        parts = [int(p) for p in m.group(1).split('_')]
    except (ValueError, TypeError):
        return None
    if len(parts) == 1:
        return float(parts[0])
    if len(parts) == 2:
        return parts[0] / parts[1]
    if len(parts) == 3:
        return parts[0] + parts[1] / parts[2]
    return None


def thread_to_pipe_diameter(thread_id, context=None):
    """Диаметр трубки по номинальному размеру резьбы.

    Бизнес-правило: резьба <= 1/4" → трубка 8 мм; > 1/4" → 10 мм.
    Принимает ThreadSize.id (или объект). Тип резьбы не важен — только размер.
    """
    if thread_id is None:
        return None
    from params.models import ThreadSize
    try:
        ts = ThreadSize.objects.filter(id=int(thread_id)).first()
    except (ValueError, TypeError):
        return None
    if ts is None:
        return None
    nominal = _nominal_inch_from_code(ts.code)
    if nominal is None:
        return None
    return 8 if nominal <= 0.25 else 10


register_function("lower", _lower)
register_function("upper", _upper)
register_function("strip", _strip)
register_function("none_if_empty", _none_if_empty)
register_function("thread_to_pipe_diameter", thread_to_pipe_diameter)
