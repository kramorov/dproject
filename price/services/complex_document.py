# price/services/complex_document.py
"""Сервис комплексного документа установки цен (ComplexPriceDocument).

* ``build_document_from_assembly`` — сформировать черновик из расчёта цены сборки:
  розничная цена в валюте КП и (если валюта ≠ RUB) в рублях;
  себестоимость — цена поставщика в валюте поставщика;
* ``save_document`` — «Записать»: атомарно сохранить шапку и строки без
  проведения (PriceHistory не меняется);
* ``post_document`` — «Провести»: сохранить (если переданы данные) и провести
  документ — строки становятся актуальными записями PriceHistory;
* ``unpost_document`` — отменить проведение;
* ``serialize_document`` / ``document_list`` — представления для API.
"""
from __future__ import annotations

from collections import Counter
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.dateparse import parse_date

from price.models import (
    ComplexPriceDocument,
    ComplexPriceDocumentItem,
    Currency,
    PriceVariety,
)
from sku.models import SKU

MONEY_QUANT = Decimal('0.01')
DEFAULT_RETAIL_VARIETY_CODE = 'rrp-with-vat'
DEFAULT_COST_VARIETY_CODE = 'sc-with-vat'


# ── helpers ─────────────────────────────────────────────────────────────────

def _to_decimal(value):
    if value is None or value == '':
        return None
    try:
        dec = Decimal(str(value).replace(',', '.').strip())
    except (InvalidOperation, TypeError, ValueError):
        return None
    return dec if dec.is_finite() else None


def _to_int(value):
    if value is None or value == '':
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _q(value, quant=MONEY_QUANT):
    if value is None:
        return None
    value = _to_decimal(value)
    if value is None:
        return None
    return value.quantize(quant, rounding=ROUND_HALF_UP)


def _rates_to_json(rates):
    return {code: str(rate) for code, rate in (rates or {}).items()}


def _rates_from_json(data):
    if not isinstance(data, dict) or not data:
        return {}
    out = {}
    for code, value in data.items():
        rate = _to_decimal(value)
        if rate is not None and rate > 0:
            out[str(code)] = rate
    if out and 'RUB' not in out:
        out['RUB'] = Decimal('1')
    return out


def _get_latest_rates(date=None):
    from assemblies.services.price import get_latest_rates
    return get_latest_rates(date=date)


def _convert_amount(amount, from_code, to_code, rates):
    from assemblies.services.price import convert_amount
    return convert_amount(amount, from_code, to_code, rates)


def _currency(currency_id):
    pk = _to_int(currency_id)
    return Currency.objects.filter(pk=pk).first() if pk else None


def _currency_by_code(code):
    return Currency.objects.filter(code=code).first()


def _variety(variety_id):
    pk = _to_int(variety_id)
    return PriceVariety.objects.filter(pk=pk).first() if pk else None


def _preferred_variety(code):
    qs = PriceVariety.objects.filter(is_active=True)
    return (qs.filter(code=code).order_by('sorting_order', 'id').first()
            or qs.order_by('sorting_order', 'id').first())


def _parse_document_date(value):
    """Разобрать дату документа; пустое значение → None, мусор → ValueError."""
    raw = str(value or '').strip()
    if not raw:
        return None
    try:
        parsed = parse_date(raw)
    except ValueError:
        parsed = None
    if parsed is None:
        raise ValueError('Некорректная дата документа')
    return parsed


def _require_ref(value, getter, error):
    obj = getter(value)
    if obj is None:
        raise ValueError(error)
    return obj


def _optional_ref(value, getter, error):
    if value in (None, ''):
        return None
    return _require_ref(value, getter, error)


def _lock_document(doc):
    """Заблокировать строку документа в текущей транзакции и перечитать её."""
    locked = (ComplexPriceDocument.objects.select_for_update()
              .select_related('assembly', 'calculation')
              .filter(pk=doc.pk).first())
    if locked is None:
        raise ValueError('Документ не найден')
    return locked


def _row_sort_key(sku_map, var_map, cur_map):
    """Ключ сортировки строк «SKU → тип цены → валюта»."""
    def key(triple):
        sku_id, vid, cid = triple
        sku = sku_map.get(sku_id)
        var = var_map.get(vid)
        cur = cur_map.get(cid)
        return (
            (sku.code if sku else '').casefold(),
            var.sorting_order if var else 0,
            var.id if var else 0,
            cur.sorting_order if cur else 0,
            cur.id if cur else 0,
            sku_id,
        )
    return key


# ── Формирование из сборки ──────────────────────────────────────────────────

@transaction.atomic
def build_document_from_assembly(assembly, data=None, user=None):
    """Сформировать черновик комплексного документа из калькуляции цены сборки.

    ``data`` — состояние таблицы «Расчет цены» или ссылка на сохранённую
    калькуляцию (`calculation_id`). Если передана калькуляция — документ
    строится из её снимка (цены, валюта, курсы), текстовые строки
    пропускаются; иначе — из переданных `items`.
    """
    from assemblies.models import PriceCalculation

    data = data or {}
    calculation = None
    raw_calc_id = data.get('calculation_id')
    calc_id = _to_int(raw_calc_id)
    if raw_calc_id not in (None, '') and calc_id is None:
        raise ValueError('Расчёт не найден')
    if calc_id:
        calculation = PriceCalculation.objects.select_related(
            'currency', 'price_variety',
        ).filter(pk=calc_id, assembly=assembly).first()
        if calculation is None:
            raise ValueError('Расчёт не найден')

    if calculation is not None:
        raw_items = [
            {
                'sku_id': it.sku_id,
                'price_no_discount': it.price_no_discount,
                'supplier_price': it.supplier_price,
                'supplier_currency_id': it.supplier_currency_id,
            }
            for it in calculation.items.select_related('supplier_currency').order_by('n', 'id')
            if it.sku_id and it.kind != 'text'
        ]
    else:
        raw_items = data.get('items')
        if raw_items is None:
            raw_items = []
    if not isinstance(raw_items, list):
        raise ValueError('items должен быть списком')

    if calculation is not None and calculation.currency_id:
        currency = calculation.currency
    else:
        currency = None
        raw_currency_id = data.get('currency_id')
        if raw_currency_id not in (None, ''):
            currency = _currency(raw_currency_id)
            if currency is None:
                raise ValueError('Валюта КП не найдена')
        if currency is None:
            currency = _currency_by_code('RUB')
    if currency is None:
        raise ValueError('Валюта КП не найдена')

    if calculation is not None and calculation.price_variety_id:
        variety = calculation.price_variety
    else:
        variety = None
        raw_variety_id = data.get('price_variety_id')
        if raw_variety_id not in (None, ''):
            variety = _variety(raw_variety_id)
            if variety is None:
                raise ValueError('Вид цены не найден')
    if variety is None:
        variety = _preferred_variety(DEFAULT_RETAIL_VARIETY_CODE)
    if variety is None:
        raise ValueError('Вид цены не найден')
    cost_variety = _preferred_variety(DEFAULT_COST_VARIETY_CODE)
    rub = _currency_by_code('RUB')

    # Курсы: из снимка калькуляции (если есть), иначе — свежие ЦБ.
    if calculation is not None:
        rates = _rates_from_json(calculation.exchange_rates)
        rates_date = calculation.rates_date
        if not rates:
            rates_date, rates = _get_latest_rates()
    else:
        rates_date, rates = _get_latest_rates()

    # Сначала собираем пары SKU/валюты, чтобы отфильтровать несуществующие.
    sku_ids = set()
    currency_ids = set()
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        sku_id = _to_int(raw.get('sku_id'))
        if sku_id:
            sku_ids.add(sku_id)
        sup_cur_id = _to_int(raw.get('supplier_currency_id'))
        if sup_cur_id:
            currency_ids.add(sup_cur_id)
    known_skus = set(
        SKU.objects.filter(pk__in=sku_ids).values_list('pk', flat=True)
    ) if sku_ids else set()
    known_currencies = set(
        Currency.objects.filter(pk__in=currency_ids).values_list('pk', flat=True)
    ) if currency_ids else set()

    # (sku_id, price_variety_id, currency_id) -> Decimal
    rows = {}
    supplier_currency_counter = Counter()

    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        sku_id = _to_int(raw.get('sku_id'))
        if not sku_id or sku_id not in known_skus:
            continue

        # Розничная цена: валюта КП + RUB (если валюта КП не RUB).
        pnd = _q(_to_decimal(raw.get('price_no_discount')))
        if pnd is not None:
            rows[(sku_id, variety.id, currency.id)] = pnd
            if currency.code != 'RUB' and rub is not None:
                rub_price = _convert_amount(pnd, currency.code, 'RUB', rates)
                if rub_price is not None:
                    rows[(sku_id, variety.id, rub.id)] = _q(rub_price)

        # Себестоимость: цена поставщика в его валюте.
        supplier_price = _q(_to_decimal(raw.get('supplier_price')))
        sup_cur_id = _to_int(raw.get('supplier_currency_id'))
        if (supplier_price is not None and cost_variety is not None
                and sup_cur_id in known_currencies):
            rows[(sku_id, cost_variety.id, sup_cur_id)] = supplier_price
            supplier_currency_counter[sup_cur_id] += 1

    if not rows:
        raise ValueError(
            'Нечего формировать: в калькуляции нет ни одной SKU-строки с ценой '
            '(текстовые строки в документ установки цен не включаются)'
        )

    cost_currency = None
    if supplier_currency_counter:
        top_id = supplier_currency_counter.most_common(1)[0][0]
        cost_currency = Currency.objects.filter(pk=top_id).first()
    if cost_currency is None:
        cost_currency = rub

    sku_map = {s.id: s for s in SKU.objects.filter(pk__in={k[0] for k in rows})}
    var_map = {v.id: v for v in PriceVariety.objects.filter(
        pk__in={k[1] for k in rows})}
    cur_map = {c.id: c for c in Currency.objects.filter(
        pk__in={k[2] for k in rows})}
    sort_key = _row_sort_key(sku_map, var_map, cur_map)

    name = str(data.get('name') or '').strip()[:200]
    if not name and calculation is not None and calculation.name:
        name = calculation.name[:200]
    if not name:
        base = assembly.name or f'сборка #{assembly.id}'
        name = f'Установка цен — {base}'[:200]
    doc_date = _parse_document_date(data.get('document_date')) or timezone.localdate()

    doc = ComplexPriceDocument.objects.create(
        name=name,
        document_date=doc_date,
        description=str(data.get('description') or '')[:2000],
        assembly=assembly,
        calculation=calculation,
        default_price_variety=variety,
        default_currency=currency,
        cost_price_variety=cost_variety,
        cost_currency=cost_currency,
        rates_date=rates_date,
        exchange_rates=_rates_to_json(rates),
    )

    to_create = []
    for idx, key in enumerate(sorted(rows, key=sort_key), start=1):
        sku_id, vid, cid = key
        to_create.append(ComplexPriceDocumentItem(
            document=doc,
            sku_id=sku_id,
            price_variety_id=vid,
            currency_id=cid,
            price=rows[key],
            sorting_order=idx,
        ))
    if to_create:
        ComplexPriceDocumentItem.objects.bulk_create(to_create)

    return doc


# ── Сохранение / проведение / отмена ────────────────────────────────────────

def _apply_header(doc, data):
    """Применить реквизиты шапки из data к черновику doc (без save)."""
    if 'name' in data:
        name = str(data.get('name') or '').strip()[:200]
        if not name:
            raise ValueError('Название документа обязательно')
        doc.name = name
    if 'description' in data:
        doc.description = str(data.get('description') or '')[:2000]
    if 'document_date' in data:
        parsed = _parse_document_date(data.get('document_date'))
        if parsed and parsed != doc.document_date:
            doc.document_date = parsed
            # Дата документа изменилась — обновляем снимок курсов ЦБ на новую дату.
            rates_date, rates = _get_latest_rates(date=parsed)
            doc.rates_date = rates_date
            doc.exchange_rates = _rates_to_json(rates)
    if 'default_price_variety_id' in data:
        doc.default_price_variety = _optional_ref(
            data.get('default_price_variety_id'), _variety,
            'Тип цены по умолчанию не найден',
        )
    if 'default_currency_id' in data:
        doc.default_currency = _optional_ref(
            data.get('default_currency_id'), _currency,
            'Валюта по умолчанию не найдена',
        )
    if 'cost_price_variety_id' in data:
        doc.cost_price_variety = _optional_ref(
            data.get('cost_price_variety_id'), _variety,
            'Тип цены себестоимости не найден',
        )
    if 'cost_currency_id' in data:
        doc.cost_currency = _optional_ref(
            data.get('cost_currency_id'), _currency,
            'Валюта себестоимости не найдена',
        )


def _row_ref(raw, key, label):
    """ID ссылки строки: пусто → None, мусор → ValueError."""
    value = raw.get(key)
    if value in (None, ''):
        return None
    parsed = _to_int(value)
    if parsed is None:
        raise ValueError(f'У строки некорректный идентификатор: {label}')
    return parsed


def _replace_items(doc, raw_items):
    """Пересоздать строки документа по списку из редактора."""
    if not isinstance(raw_items, list):
        raise ValueError('items должен быть списком')

    parsed = []
    seen = set()
    for idx, raw in enumerate(raw_items, start=1):
        if not isinstance(raw, dict):
            raise ValueError(f'Строка {idx}: некорректные данные')
        sku_id = _to_int(raw.get('sku_id'))
        if not sku_id:
            raise ValueError(f'Строка {idx}: не указан SKU')
        price = _q(_to_decimal(raw.get('price')))
        if price is None:
            raise ValueError(f'Строка {idx}: не указана цена')
        vid = _row_ref(raw, 'price_variety_id', 'тип цены') or doc.default_price_variety_id
        cid = _row_ref(raw, 'currency_id', 'валюта') or doc.default_currency_id
        if not vid:
            raise ValueError(f'Строка {idx}: не указан тип цены')
        if not cid:
            raise ValueError(f'Строка {idx}: не указана валюта')
        triple = (sku_id, vid, cid)
        if triple in seen:
            raise ValueError(
                f'Строка {idx}: повторяющаяся комбинация SKU × тип цены × валюта'
            )
        seen.add(triple)
        parsed.append({
            'sku_id': sku_id,
            'price_variety_id': vid,
            'currency_id': cid,
            'price': price,
            'comment': str(raw.get('comment') or '')[:200],
        })

    sku_map = var_map = cur_map = {}
    if parsed:
        sku_set = {r['sku_id'] for r in parsed}
        var_set = {r['price_variety_id'] for r in parsed}
        cur_set = {r['currency_id'] for r in parsed}
        sku_map = {s.id: s for s in SKU.objects.filter(pk__in=sku_set)}
        var_map = {v.id: v for v in PriceVariety.objects.filter(pk__in=var_set)}
        cur_map = {c.id: c for c in Currency.objects.filter(pk__in=cur_set)}
        if len(sku_map) != len(sku_set):
            raise ValueError('В документе есть несуществующий SKU')
        if len(var_map) != len(var_set):
            raise ValueError('В документе есть несуществующий тип цены')
        if len(cur_map) != len(cur_set):
            raise ValueError('В документе есть несуществующая валюта')

    sort_key = _row_sort_key(sku_map, var_map, cur_map)
    parsed.sort(key=lambda r: sort_key(
        (r['sku_id'], r['price_variety_id'], r['currency_id'])
    ))

    doc.items.all().delete()
    ComplexPriceDocumentItem.objects.bulk_create([
        ComplexPriceDocumentItem(
            document=doc,
            sku_id=row['sku_id'],
            price_variety_id=row['price_variety_id'],
            currency_id=row['currency_id'],
            price=row['price'],
            comment=row['comment'],
            sorting_order=idx,
        )
        for idx, row in enumerate(parsed, start=1)
    ])


@transaction.atomic
def save_document(doc, data):
    """«Записать»: сохранить шапку и строки черновика (без проведения)."""
    data = data or {}
    doc = _lock_document(doc)
    if doc.status != doc.Status.DRAFT:
        raise ValueError(f'Редактировать можно только черновик (статус: {doc.get_status_display()})')
    _apply_header(doc, data)
    doc.save()
    if 'items' in data:
        _replace_items(doc, data.get('items') or [])
    return doc


@transaction.atomic
def post_document(doc, data=None):
    """«Провести»: сохранить переданные данные и провести документ."""
    doc = _lock_document(doc)
    if doc.status == doc.Status.POSTED:
        raise ValueError('Документ уже проведён')
    if doc.status != doc.Status.DRAFT:
        raise ValueError(f'Провести можно только черновик (статус: {doc.get_status_display()})')
    if data:
        doc = save_document(doc, data)
    if not doc.items.filter(is_active=True).exists():
        raise ValueError('В документе нет строк для проведения')
    doc.register_changes()
    return doc


@transaction.atomic
def unpost_document(doc):
    """Отменить проведение документа."""
    doc = _lock_document(doc)
    if doc.status != doc.Status.POSTED:
        raise ValueError('Документ не проведён')
    doc.unregister_changes()
    return doc


# ── Представления для API ───────────────────────────────────────────────────

def serialize_item(item):
    sku = item.sku
    var = item.price_variety
    cur = item.currency
    return {
        'id': item.id,
        'sku_id': item.sku_id,
        'sku_code': sku.code if sku else '',
        'sku_name': sku.name if sku else '',
        'price_variety_id': item.price_variety_id,
        'price_variety_name': var.name if var else '',
        'currency_id': item.currency_id,
        'currency_code': cur.code if cur else '',
        'currency_symbol': cur.symbol if cur else '',
        'price': float(item.price),
        'comment': item.comment,
        'sorting_order': item.sorting_order,
    }


def serialize_document(doc):
    """Полное представление документа для редактора."""
    items_qs = (doc.items.filter(is_active=True)
                .select_related('sku', 'price_variety', 'currency')
                .order_by('sorting_order', 'id'))
    items = [serialize_item(it) for it in items_qs]

    rates = {code: float(rate) for code, rate in _rates_from_json(doc.exchange_rates).items()}
    currencies = [
        {'id': c.id, 'code': c.code, 'symbol': c.symbol, 'name': c.name}
        for c in Currency.objects.filter(is_active=True).order_by('sorting_order', 'id')
    ]
    varieties = [
        {'id': v.id, 'name': v.name, 'code': v.code or ''}
        for v in PriceVariety.objects.filter(is_active=True).order_by('sorting_order', 'id')
    ]

    def _fk(obj, attr):
        return getattr(obj, f'{attr}_id', None)

    return {
        'id': doc.id,
        'code': doc.code or '',
        'name': doc.name,
        'description': doc.description,
        'document_date': doc.document_date.isoformat() if doc.document_date else None,
        'status': doc.status,
        'status_label': doc.get_status_display(),
        'is_posted': doc.is_posted,
        'is_deleted': doc.is_deleted,
        'assembly_id': doc.assembly_id,
        'assembly_name': doc.assembly.name if doc.assembly_id else None,
        'calculation_id': doc.calculation_id,
        'default_price_variety_id': _fk(doc, 'default_price_variety'),
        'default_currency_id': _fk(doc, 'default_currency'),
        'cost_price_variety_id': _fk(doc, 'cost_price_variety'),
        'cost_currency_id': _fk(doc, 'cost_currency'),
        'rates_date': doc.rates_date.isoformat() if doc.rates_date else None,
        'rates': rates,
        'currencies': currencies,
        'varieties': varieties,
        'items': items,
        'created_at': doc.created_at.isoformat() if doc.created_at else None,
        'updated_at': doc.updated_at.isoformat() if doc.updated_at else None,
    }


def serialize_compact(doc):
    return {
        'id': doc.id,
        'code': doc.code or '',
        'name': doc.name,
        'document_date': doc.document_date.isoformat() if doc.document_date else None,
        'status': doc.status,
        'status_label': doc.get_status_display(),
        'is_posted': doc.is_posted,
        'assembly_id': doc.assembly_id,
        'assembly_name': doc.assembly.name if doc.assembly_id else None,
        'items_count': doc._items_count(),
    }


def document_list(*, assembly_id=None, status=None, search=None,
                  limit=50, offset=0):
    """Список комплексных документов (по сборке / статусу / поиску)."""
    qs = (ComplexPriceDocument.objects
          .filter(is_active=True)
          .exclude(status=ComplexPriceDocument.Status.DELETED)
          .select_related('assembly')
          .annotate(items_active_count=Count(
              'items', filter=Q(items__is_active=True),
          )))
    if assembly_id is not None:
        qs = qs.filter(assembly_id=assembly_id)
    if status:
        qs = qs.filter(status=status)
    if search:
        qs = qs.filter(Q(name__icontains=search) | Q(code__icontains=search))
    total = qs.count()
    limit = max(1, min(int(limit or 50), 200))
    offset = max(0, int(offset or 0))
    rows = list(qs.order_by('-document_date', '-id')[offset:offset + limit])
    data = [serialize_compact(doc) for doc in rows]
    return {'total': total, 'count': len(data), 'data': data}
