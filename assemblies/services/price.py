"""Расчёт цены сборки (вкладка «Расчет цены» на странице сборки).

Цены хранятся в PriceHistory в разных валютах и видах цен. Для расчёта КП:
* все выбранные позиции сборки попадают в таблицу, даже если цены в БД нет;
* «Цена без скидки» — цена из PriceHistory (выбранный вид цены), приведённая
  к валюте КП по курсу ЦБ (ExchangeRate, курс за 1 единицу к RUB);
* «Скидка/наценка, %» — 2 знака целой, 3 знака дробной части (99.999);
  положительное значение — скидка, отрицательное — наценка;
* «Цена» = «Цена без скидки» × (1 − Скидка/наценка / 100);
* «Сумма» = «Цена» × Количество;
* калькулятор поставщика: цена поставщика в его валюте → рубли → наценка →
  валюта КП → «Цена без скидки»;
* сохранение расчёта (PriceCalculation) и запись цен в PriceHistory
  (себестоимость в валюте поставщика, розничная — в валюте КП и в рублях).
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from assemblies.models import PriceCalculation, PriceCalculationItem
from assemblies.services.goods import assembly_lines

MONEY_QUANT = Decimal('0.01')
PCT_QUANT = Decimal('0.001')
HUNDRED = Decimal('100')
MAX_PCT = Decimal('99.999')
MAX_MARKUP = Decimal('999.999')
DEFAULT_COST_VARIETY_CODE = 'sc-with-vat'
DEFAULT_RETAIL_VARIETY_CODE = 'rrp-with-vat'


# ── Базовые helpers ─────────────────────────────────────────────────────────

def _to_decimal(value):
    if value is None or value == '':
        return None
    try:
        return Decimal(str(value).replace(',', '.').strip())
    except (InvalidOperation, TypeError, ValueError):
        return None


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


def _f(value):
    return float(value) if value is not None else None


def _clamp_pct(value):
    """Скидка/наценка: 2 знака целой части, 3 — дробной (макс. 99.999)."""
    pct = _to_decimal(value)
    if pct is None:
        return Decimal('0')
    pct = pct.quantize(PCT_QUANT, rounding=ROUND_HALF_UP)
    if pct > MAX_PCT:
        pct = MAX_PCT
    if pct < -MAX_PCT:
        pct = -MAX_PCT
    return pct


def _clamp_markup(value):
    if value is None or value == '':
        return None
    pct = _to_decimal(value)
    if pct is None:
        return None
    pct = pct.quantize(PCT_QUANT, rounding=ROUND_HALF_UP)
    if pct > MAX_MARKUP:
        pct = MAX_MARKUP
    if pct < -MAX_MARKUP:
        pct = -MAX_MARKUP
    return pct


# ── Курсы ЦБ ────────────────────────────────────────────────────────────────

def get_latest_rates(date=None):
    """Вернуть (rates_date, {код валюты: курс за 1 единицу к RUB}).

    Для каждой валюты берётся её последняя дата ≤ date (или самая свежая):
    если курс по одной валюте не обновился, она не выпадает из словаря.
    RUB всегда присутствует с курсом 1. rates_date — самая свежая из дат.
    """
    from price.models import ExchangeRate

    qs = ExchangeRate.objects.all()
    if date is not None:
        qs = qs.filter(date__lte=date)
    rows = (qs.exclude(date__isnull=True)
            .order_by('currency', '-date')
            .values_list('currency', 'date', 'rate', 'nominal'))
    rates = {'RUB': Decimal('1')}
    latest = None
    seen = set()
    for code, rate_date, rate, nominal in rows:
        if code in seen:
            continue
        seen.add(code)
        if latest is None or rate_date > latest:
            latest = rate_date
        if rate is None:
            continue
        rates[code] = rate / (nominal or 1)
    return latest, rates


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


def convert_amount(amount, from_code, to_code, rates):
    """Перевести сумму из валюты from_code в to_code по курсам к RUB."""
    if amount is None:
        return None
    from_code = (from_code or 'RUB').upper()
    to_code = (to_code or 'RUB').upper()
    if from_code == to_code:
        return amount
    rates = rates or {}
    r_from = Decimal('1') if from_code == 'RUB' else rates.get(from_code)
    r_to = Decimal('1') if to_code == 'RUB' else rates.get(to_code)
    if not r_from or not r_to:
        return None
    return amount * r_from / r_to


# ── Справочники ─────────────────────────────────────────────────────────────

def _get_currency(currency_id=None, code=None):
    from price.models import Currency

    if currency_id:
        cur = Currency.objects.filter(pk=_to_int(currency_id)).first()
        if cur:
            return cur
    if code:
        cur = Currency.objects.filter(code=code).first()
        if cur:
            return cur
    cur = Currency.objects.filter(code='RUB').first()
    if cur:
        return cur
    return Currency.objects.filter(is_active=True).order_by('sorting_order', 'id').first()


def _get_variety(variety_id=None):
    from price.models import PriceVariety

    if variety_id:
        v = PriceVariety.objects.filter(pk=_to_int(variety_id)).first()
        if v:
            return v
    return PriceVariety.objects.filter(is_active=True).order_by('sorting_order', 'id').first()


def _preferred_variety(code):
    from price.models import PriceVariety

    qs = PriceVariety.objects.filter(is_active=True)
    return (qs.filter(code=code).order_by('sorting_order', 'id').first()
            or qs.order_by('sorting_order', 'id').first())


# ── Расчёт строк ────────────────────────────────────────────────────────────

def _compute_price(price_no_discount, discount_pct):
    if price_no_discount is None:
        return None
    discount_pct = discount_pct if discount_pct is not None else Decimal('0')
    factor = Decimal('1') - discount_pct / HUNDRED
    return _q(price_no_discount * factor)


def _make_item(*, n, sku_id, code, name, path, quantity, base_price_rub=None,
               price_no_discount=None, discount_pct=None,
               supplier_price=None, supplier_currency_id=None,
               supplier_currency_code=None, markup_pct=None):
    discount = _clamp_pct(discount_pct)
    pnd = _q(_to_decimal(price_no_discount))
    price = _compute_price(pnd, discount)
    line_sum = _q(price * quantity) if price is not None else None
    markup = _clamp_markup(markup_pct)
    return {
        'n': n,
        'sku_id': sku_id,
        'code': code or '',
        'name': name or '',
        'path': path or '',
        'quantity': int(quantity or 0),
        'base_price_rub': _f(_q(_to_decimal(base_price_rub))),
        'price_no_discount': _f(pnd),
        'discount_pct': float(discount),
        'price': _f(price),
        'sum': _f(line_sum),
        'supplier_price': _f(_q(_to_decimal(supplier_price))),
        'supplier_currency_id': supplier_currency_id,
        'supplier_currency_code': supplier_currency_code,
        'markup_pct': float(markup) if markup is not None else None,
    }


def _pick_price_record(records, preferred_code):
    """Выбрать актуальную запись цены: сначала в валюте КП, затем в RUB."""
    if not records:
        return None
    if preferred_code:
        for rec in records:
            if rec.currency_id and rec.currency.code == preferred_code:
                return rec
    for rec in records:
        if rec.currency_id and rec.currency.code == 'RUB':
            return rec
    return records[0]


def _build_fresh_items(assembly, currency, price_variety, rates):
    """Построить строки по текущему составу сборки и актуальным ценам БД."""
    from price.models import PriceHistory

    lines = assembly_lines(assembly)
    if not lines:
        return []

    sku_ids = [l['sku_id'] for l in lines if l.get('sku_id')]
    records_by_sku = {}
    if price_variety is not None and sku_ids:
        qs = (PriceHistory.objects
              .filter(sku_id__in=sku_ids, price_variety=price_variety,
                      is_current=True, is_active=True)
              .select_related('currency'))
        for rec in qs:
            records_by_sku.setdefault(rec.sku_id, []).append(rec)

    target_code = currency.code if currency else 'RUB'
    items = []
    for idx, line in enumerate(lines, start=1):
        sku_id = line.get('sku_id')
        qty = int(line.get('quantity') or 0)
        rec = _pick_price_record(records_by_sku.get(sku_id), target_code)
        base_price_rub = None
        price_no_discount = None
        if rec is not None and rec.price is not None:
            rec_code = rec.currency.code if rec.currency_id and rec.currency else 'RUB'
            base_price_rub = _q(convert_amount(rec.price, rec_code, 'RUB', rates))
            price_no_discount = _q(convert_amount(rec.price, rec_code, target_code, rates))
        items.append(_make_item(
            n=idx,
            sku_id=sku_id,
            code=line.get('code') or '',
            name=line.get('name') or '',
            path=line.get('path') or '',
            quantity=qty,
            base_price_rub=base_price_rub,
            price_no_discount=price_no_discount,
            discount_pct=Decimal('0'),
        ))
    return items


def _saved_items(calculation):
    items = []
    qs = calculation.items.select_related('supplier_currency').order_by('n', 'id')
    for idx, it in enumerate(qs, start=1):
        supplier_code = it.supplier_currency.code if it.supplier_currency else None
        items.append(_make_item(
            n=it.n or idx,
            sku_id=it.sku_id,
            code=it.code,
            name=it.name,
            path=it.path,
            quantity=it.quantity,
            base_price_rub=it.base_price_rub,
            price_no_discount=it.price_no_discount,
            discount_pct=it.discount_pct,
            supplier_price=it.supplier_price,
            supplier_currency_id=it.supplier_currency_id,
            supplier_currency_code=supplier_code,
            markup_pct=it.markup_pct,
        ))
    return items


def _items_total(items):
    total = Decimal('0')
    for it in items:
        if it.get('sum') is not None:
            total += Decimal(str(it['sum']))
    return _q(total)


def _calculation_list(assembly):
    qs = (assembly.price_calculations
          .select_related('currency', 'price_variety')
          .annotate(items_count=Count('items'))
          .order_by('-updated_at', '-id')[:50])
    out = []
    for c in qs:
        out.append({
            'id': c.id,
            'name': c.name or f'Расчёт #{c.id}',
            'currency_code': c.currency.code if c.currency else 'RUB',
            'currency_symbol': c.currency.symbol if c.currency else '',
            'price_variety_id': c.price_variety_id,
            'price_variety_name': c.price_variety.name if c.price_variety else None,
            'items_count': c.items_count,
            'updated_at': c.updated_at.isoformat() if c.updated_at else None,
        })
    return out


def build_assembly_price(assembly, *, calculation=None, currency=None,
                         price_variety=None) -> dict:
    """Строки сборки с ценами, скидкой и итогом.

    Без ``calculation`` строится свежий расчёт по составу сборки и актуальным
    ценам PriceHistory в выбранной валюте/виде цены. С ``calculation`` —
    отдаётся сохранённый снимок расчёта.
    """
    from price.models import Currency, PriceVariety

    currencies = list(Currency.objects.filter(is_active=True).order_by('sorting_order', 'id'))
    varieties = list(PriceVariety.objects.filter(is_active=True).order_by('sorting_order', 'id'))

    if calculation is not None:
        currency = calculation.currency
        price_variety = calculation.price_variety
        rates = _rates_from_json(calculation.exchange_rates)
        rates_date = calculation.rates_date
        if not rates:
            rates_date, rates = get_latest_rates()
        items = _saved_items(calculation)
        calc_id = calculation.id
        calc_name = calculation.name or ''
    else:
        if currency is None:
            currency = _get_currency(code='RUB')
        if price_variety is None:
            price_variety = _get_variety()
        rates_date, rates = get_latest_rates()
        items = _build_fresh_items(assembly, currency, price_variety, rates)
        calc_id = None
        calc_name = ''

    total = _items_total(items)
    missing = sum(1 for it in items if it['price_no_discount'] is None)
    retail_default = _preferred_variety(DEFAULT_RETAIL_VARIETY_CODE)
    cost_default = _preferred_variety(DEFAULT_COST_VARIETY_CODE)

    return {
        'assembly_id': assembly.id,
        'assembly_name': assembly.name,
        'calculation_id': calc_id,
        'name': calc_name,
        'currency': currency.code if currency else 'RUB',
        'currency_id': currency.id if currency else None,
        'currency_code': currency.code if currency else 'RUB',
        'currency_symbol': (currency.symbol or currency.code) if currency else '₽',
        'price_variety_id': price_variety.id if price_variety else None,
        'price_variety_name': price_variety.name if price_variety else None,
        'rates_date': rates_date.isoformat() if rates_date else None,
        'rates': {code: float(rate) for code, rate in rates.items()},
        'currencies': [
            {'id': c.id, 'code': c.code, 'symbol': c.symbol, 'name': c.name}
            for c in currencies
        ],
        'varieties': [
            {'id': v.id, 'name': v.name, 'code': v.code or ''}
            for v in varieties
        ],
        'default_retail_variety_id': retail_default.id if retail_default else None,
        'default_cost_variety_id': cost_default.id if cost_default else None,
        'items': items,
        'total': float(total),
        'lines_count': len(items),
        'missing_prices': missing,
        'calculations': _calculation_list(assembly),
    }


# ── Сохранение расчёта ──────────────────────────────────────────────────────

@transaction.atomic
def save_price_calculation(assembly, data, user=None):
    """Создать/обновить сохранённый расчёт цены (снимок строк)."""
    from price.models import Currency, PriceVariety
    from sku.models import SKU

    data = data or {}
    raw_calc_id = data.get('calculation_id')
    calc_id = _to_int(raw_calc_id)
    if raw_calc_id not in (None, '') and calc_id is None:
        raise ValueError('Расчёт не найден')
    calc = None
    if calc_id:
        calc = PriceCalculation.objects.filter(pk=calc_id, assembly=assembly).first()
        if calc is None:
            raise ValueError('Расчёт не найден')

    currency = None
    if data.get('currency_id'):
        currency = Currency.objects.filter(pk=_to_int(data.get('currency_id'))).first()
    if currency is None:
        raise ValueError('Валюта КП не найдена')

    price_variety = None
    if data.get('price_variety_id'):
        price_variety = PriceVariety.objects.filter(pk=_to_int(data.get('price_variety_id'))).first()
        if price_variety is None:
            raise ValueError('Вид цены не найден')
    if price_variety is None:
        price_variety = _get_variety()

    rates_date, rates = get_latest_rates()
    name = str(data.get('name') or '').strip()[:255]

    if calc is None:
        created_by = user if (
            user is not None
            and getattr(user, 'is_authenticated', False)
            and getattr(user, 'pk', None)
        ) else None
        calc = PriceCalculation.objects.create(
            assembly=assembly,
            name=name,
            currency=currency,
            price_variety=price_variety,
            rates_date=rates_date,
            exchange_rates=_rates_to_json(rates),
            created_by=created_by,
        )
    else:
        calc.name = name
        calc.currency = currency
        calc.price_variety = price_variety
        calc.rates_date = rates_date
        calc.exchange_rates = _rates_to_json(rates)
        calc.save()

    raw_items = data.get('items')
    if raw_items is None:
        raw_items = []
    if not isinstance(raw_items, list):
        raise ValueError('items должен быть списком')

    sku_ids = {_to_int(raw.get('sku_id')) for raw in raw_items
               if isinstance(raw, dict) and raw.get('sku_id')}
    sku_ids.discard(None)
    existing_skus = set(
        SKU.objects.filter(pk__in=sku_ids).values_list('pk', flat=True)
    ) if sku_ids else set()
    cur_ids = {_to_int(raw.get('supplier_currency_id')) for raw in raw_items
               if isinstance(raw, dict) and raw.get('supplier_currency_id')}
    cur_ids.discard(None)
    existing_currencies = set(
        Currency.objects.filter(pk__in=cur_ids).values_list('pk', flat=True)
    ) if cur_ids else set()

    calc.items.all().delete()
    to_create = []
    for idx, raw in enumerate(raw_items, start=1):
        if not isinstance(raw, dict):
            continue
        qty_dec = _to_decimal(raw.get('quantity'))
        qty = int(qty_dec) if qty_dec is not None else 1
        if qty < 0:
            qty = 0
        price_no_discount = _q(_to_decimal(raw.get('price_no_discount')))
        discount = _clamp_pct(raw.get('discount_pct'))
        price = _compute_price(price_no_discount, discount)
        line_sum = _q(price * qty) if price is not None else None
        sku_id = _to_int(raw.get('sku_id'))
        sku_id = sku_id if sku_id in existing_skus else None
        sup_cur_id = _to_int(raw.get('supplier_currency_id'))
        sup_cur_id = sup_cur_id if sup_cur_id in existing_currencies else None
        to_create.append(PriceCalculationItem(
            calculation=calc,
            n=idx,
            sku_id=sku_id,
            code=str(raw.get('code') or '')[:255],
            name=str(raw.get('name') or ''),
            path=str(raw.get('path') or '')[:256],
            quantity=qty,
            base_price_rub=_q(_to_decimal(raw.get('base_price_rub'))),
            price_no_discount=price_no_discount,
            discount_pct=discount,
            price=price,
            sum=line_sum,
            supplier_price=_q(_to_decimal(raw.get('supplier_price'))),
            supplier_currency_id=sup_cur_id,
            markup_pct=_clamp_markup(raw.get('markup_pct')),
        ))
    if to_create:
        PriceCalculationItem.objects.bulk_create(to_create)

    return calc


# ── Калькулятор поставщика ──────────────────────────────────────────────────

def compute_price_no_discount(supplier_price, supplier_currency_code,
                              target_currency_code, markup_pct, rates=None):
    """Цена поставщика (в его валюте) + наценка → «Цена без скидки» в валюте КП."""
    supplier_price = _q(_to_decimal(supplier_price))
    if supplier_price is None:
        return None
    if rates is None:
        _, rates = get_latest_rates()
    markup = _clamp_markup(markup_pct)
    if markup is None:
        markup = Decimal('0')
    rub = convert_amount(supplier_price, supplier_currency_code, 'RUB', rates)
    if rub is None:
        return None
    rub = rub * (Decimal('1') + markup / HUNDRED)
    target = convert_amount(rub, 'RUB', target_currency_code, rates)
    return _q(target)


# ── Запись цен в БД (PriceHistory) ──────────────────────────────────────────

def write_current_price(sku, price_variety, currency, price, *, price_date=None):
    """Записать актуальную цену SKU в PriceHistory (вариация: sku+вид+валюта)."""
    from price.models import PriceHistory

    price = _q(_to_decimal(price))
    if price is None:
        return None
    price_date = price_date or timezone.localdate()
    PriceHistory.objects.filter(
        sku_id=sku.pk,
        price_variety=price_variety,
        currency=currency,
        is_current=True,
        is_active=True,
    ).update(is_current=False)
    return PriceHistory.objects.create(
        sku=sku,
        name=(sku.name or '')[:200],
        code=(sku.code or '')[:100],
        price_variety=price_variety,
        currency=currency,
        price=price,
        price_date=price_date,
        is_current=True,
        is_active=True,
    )


@transaction.atomic
def apply_prices_to_db(assembly, data):
    """Записать в PriceHistory цены из расчёта.

    * себестоимость — цена поставщика в валюте поставщика (вид цены
      ``cost_variety_id``, по умолчанию «Закупочная с НДС»);
    * розничная цена («Цена без скидки») — в валюте КП и в рублях по курсу ЦБ
      (вид цены ``retail_variety_id``, по умолчанию «Розничная с НДС»).
      Если «Цена без скидки» не задана, но есть цена поставщика — считается
      из неё с наценкой.
    """
    from price.models import Currency, PriceVariety
    from sku.models import SKU

    data = data or {}

    # Валюта КП обязательна и должна существовать: никакого молчаливого RUB.
    currency_id = _to_int(data.get('currency_id'))
    calc_currency = Currency.objects.filter(pk=currency_id).first() if currency_id else None
    if calc_currency is None:
        raise ValueError('Валюта КП не найдена')

    # Вид цены можно не передавать (тогда — предпочтительный по умолчанию),
    # но переданный несуществующий id — ошибка.
    retail_variety = None
    retail_raw = data.get('retail_variety_id')
    if retail_raw not in (None, ''):
        retail_id = _to_int(retail_raw)
        retail_variety = PriceVariety.objects.filter(pk=retail_id).first() if retail_id else None
        if retail_variety is None:
            raise ValueError('Вид розничной цены не найден')
    if retail_variety is None:
        retail_variety = _preferred_variety(DEFAULT_RETAIL_VARIETY_CODE)

    cost_variety = None
    cost_raw = data.get('cost_variety_id')
    if cost_raw not in (None, ''):
        cost_id = _to_int(cost_raw)
        cost_variety = PriceVariety.objects.filter(pk=cost_id).first() if cost_id else None
        if cost_variety is None:
            raise ValueError('Вид закупочной цены не найден')
    if cost_variety is None:
        cost_variety = _preferred_variety(DEFAULT_COST_VARIETY_CODE)

    rub_currency = Currency.objects.filter(code='RUB').first()
    rates_date, rates = get_latest_rates()

    raw_items = data.get('items')
    if raw_items is None:
        raw_items = []
    if not isinstance(raw_items, list):
        raise ValueError('items должен быть списком')

    # Записывать цены можно только для SKU, входящих в эту сборку.
    allowed_sku_ids = {
        line.get('sku_id') for line in assembly_lines(assembly) if line.get('sku_id')
    }

    written = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        sku_id = _to_int(raw.get('sku_id'))
        sku = (SKU.objects.filter(pk=sku_id).first()
               if sku_id and sku_id in allowed_sku_ids else None)
        if sku is None:
            continue

        supplier_price = _q(_to_decimal(raw.get('supplier_price')))
        supplier_currency = None
        supplier_currency_id = _to_int(raw.get('supplier_currency_id'))
        if supplier_currency_id:
            supplier_currency = Currency.objects.filter(pk=supplier_currency_id).first()
        markup = _clamp_markup(raw.get('markup_pct'))
        if markup is None:
            markup = Decimal('0')

        price_no_discount = _q(_to_decimal(raw.get('price_no_discount')))
        if price_no_discount is None and supplier_price is not None and supplier_currency is not None:
            price_no_discount = compute_price_no_discount(
                supplier_price, supplier_currency.code,
                calc_currency.code, markup, rates,
            )

        result = {
            'sku_id': sku.id,
            'code': sku.code or '',
            'name': sku.name or '',
            'retail': [],
            'retail_rub': None,
            'cost': None,
        }

        # Розничная цена: в валюте КП и (если валюта не RUB) в рублях.
        if price_no_discount is not None and retail_variety is not None:
            write_current_price(sku, retail_variety, calc_currency, price_no_discount)
            result['retail'].append({
                'variety_id': retail_variety.id,
                'variety': retail_variety.name,
                'currency_code': calc_currency.code,
                'currency_symbol': calc_currency.symbol,
                'price': float(price_no_discount),
            })
            if calc_currency.code != 'RUB' and rub_currency is not None:
                rub_price = _q(convert_amount(price_no_discount, calc_currency.code, 'RUB', rates))
                if rub_price is not None:
                    write_current_price(sku, retail_variety, rub_currency, rub_price)
                    result['retail'].append({
                        'variety_id': retail_variety.id,
                        'variety': retail_variety.name,
                        'currency_code': 'RUB',
                        'currency_symbol': rub_currency.symbol,
                        'price': float(rub_price),
                    })
                    result['retail_rub'] = float(rub_price)
            else:
                result['retail_rub'] = float(price_no_discount)

        # Себестоимость: в валюте поставщика.
        if supplier_price is not None and supplier_currency is not None and cost_variety is not None:
            write_current_price(sku, cost_variety, supplier_currency, supplier_price)
            result['cost'] = {
                'variety_id': cost_variety.id,
                'variety': cost_variety.name,
                'currency_code': supplier_currency.code,
                'currency_symbol': supplier_currency.symbol,
                'price': float(supplier_price),
            }

        if result['retail'] or result['cost']:
            written.append(result)

    return {
        'written': written,
        'count': len(written),
        'rates_date': rates_date.isoformat() if rates_date else None,
        'currency_code': calc_currency.code,
        'retail_variety': retail_variety.name if retail_variety else None,
        'cost_variety': cost_variety.name if cost_variety else None,
    }
