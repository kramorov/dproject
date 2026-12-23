"""
configurator/services/condition.py

Полноценная грамматика условия `when` для правил каскада (DerivationRule).

Условие — декларативный JSON (данные, не код):

    null / {}                                  — срабатывает всегда
    {"field": "x", "operator": "exact", "value": "SR"}   — одно условие
    {"all": [c1, c2], "any": [c3]}              — композиция AND/OR

Операторы (промоушн ConfigRuleOperator из slots-системы core/models/
config_pattern.py):

    exact, not_exact, icontains, gte, lte, in, not_in, is_set, is_not_set

``field`` — путь к значению в контексте (разделитель ``.`` или ``__``).
Контекст строится из трёх пространств имён плюс плоский фоллбэк продукта:

    product.<field>   — характеристика выбранного продукта;
    global.<field>    — глобальное требование сборки;
    own.<field>       — собственное требование родительского компонента;
    <field>           — плоский доступ к полям продукта (обратная совместимость).

Сравнение строково-снисходительное: числовые значения приводятся к float
для gte/lte, списки — для in/not_in.
"""
from __future__ import annotations

from typing import Any, Optional

# Операторы, поддерживаемые грамматикой when.
OPERATORS = {
    "exact", "not_exact", "icontains", "gte", "lte",
    "in", "not_in", "is_set", "is_not_set",
}

# Логические ключи композиции.
_LOGIC_KEYS = ("all", "any")

# Sentinel'ы «пусто» для списковых глобальных требований (напр. exd):
# значение `_none_`/`_empty_` означает «не задано / нет совместимых».
_SENTINELS = ("_none_", "_empty_")


def evaluate_condition(condition: Optional[dict], context: dict) -> bool:
    """Выполнено ли условие для текущего контекста.

    Args:
        condition: декларативное условие (см. модульный docstring).
        context: плоский словарь значений (product/global/own + плоские
            поля продукта).

    Returns:
        True, если условие выполнено (или условие пустое).
    """
    if not condition:
        return True

    # ── Композиция AND/OR ──
    if any(key in condition for key in _LOGIC_KEYS):
        if "all" in condition:
            clauses = condition["all"] or []
            if not all(evaluate_condition(c, context) for c in clauses):
                return False
        if "any" in condition:
            clauses = condition["any"] or []
            if not any(evaluate_condition(c, context) for c in clauses):
                return False
        return True

    field = condition.get("field") or condition.get("param") or ""
    operator = condition.get("operator") or "exact"
    expected = condition.get("value")
    if not field:
        return True

    actual = _get_nested(context, field)
    return compare(operator, actual, expected)


def compare(operator: str, actual: Any, expected: Any) -> bool:
    """Сравнить значение с ожидаемым по оператору грамматики when.

    Списочные значения ``actual`` (напр. ``global.exd = [2, 4, 16]``)
    сравниваются поэлементно (совпадение любого элемента), а sentinel'ы
    ``_none_``/``_empty_`` (скалярно или списком) считаются «пусто».
    """
    op = operator or "exact"

    if op == "is_set":
        return not _is_blank(actual)

    if op == "is_not_set":
        return _is_blank(actual)

    if op == "not_exact":
        return not _eq(actual, expected)

    if op == "icontains":
        if expected is None:
            return False
        if isinstance(actual, (list, tuple)):
            return any(str(expected) in str(v) for v in actual)
        return str(expected) in str(actual or "")

    if op == "gte":
        a, e = _to_float(actual), _to_float(expected)
        return a is not None and e is not None and a >= e

    if op == "lte":
        a, e = _to_float(actual), _to_float(expected)
        return a is not None and e is not None and a <= e

    if op == "in":
        if expected is None:
            return False
        return _contains(actual, expected)

    if op == "not_in":
        if expected is None:
            return True
        return not _contains(actual, expected)

    # exact (default)
    return _eq(actual, expected)


def _is_blank(value: Any) -> bool:
    """Пусто ли значение: None/''/[]/{} либо sentinel'ы exd (_none_/_empty_).

    Sentinel'ы допустимы и скалярно (как фильтр-параметр ``exd_id``), и
    списком (как ``global_requirements.exd`` из ExdFilter).
    """
    if value is None:
        return True
    if isinstance(value, (list, tuple)):
        return all(_is_blank(v) for v in value)
    if isinstance(value, dict):
        return len(value) == 0
    if isinstance(value, str):
        return value == "" or value in _SENTINELS
    return False


def _eq(actual: Any, expected: Any) -> bool:
    """Сравнение на равенство с поэлементной поддержкой списков actual."""
    if isinstance(actual, (list, tuple)):
        return any(_coerce(v) == _coerce(expected) for v in actual)
    return _coerce(actual) == _coerce(expected)


def _contains(actual: Any, expected: Any) -> bool:
    """Проверка ``actual in expected`` с поэлементной поддержкой списков actual."""
    expected_list = _as_list(expected)
    if isinstance(actual, (list, tuple)):
        return any(_coerce(v) in expected_list for v in actual)
    return _coerce(actual) in expected_list


def _coerce(value: Any) -> Any:
    """Нормализация для строкового сравнения (id ↔ строка id)."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value
    if value is None:
        return None
    s = str(value)
    try:
        return int(s)
    except (ValueError, TypeError):
        pass
    try:
        return float(s)
    except (ValueError, TypeError):
        return s


def _to_float(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def _as_list(value: Any) -> list:
    if isinstance(value, (list, tuple, set)):
        return [_coerce(v) for v in value]
    return [_coerce(value)]


def _get_nested(context: dict, field: str) -> Any:
    """Извлекает значение по пути ``a.b.c`` / ``a__b__c`` из плоского словаря.

    Поддерживает вложенные dict (namespaces product/global/own) и плоские
    ключи (обратная совместимость для полей продукта).
    """
    parts = str(field).replace(".", "__").split("__")
    value: Any = context
    for part in parts:
        if isinstance(value, dict):
            if part not in value:
                return None
            value = value[part]
        else:
            return None
        if value is None:
            return None
    return value
