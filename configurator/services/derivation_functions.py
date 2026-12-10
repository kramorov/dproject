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


register_function("lower", _lower)
register_function("upper", _upper)
register_function("strip", _strip)
register_function("none_if_empty", _none_if_empty)
