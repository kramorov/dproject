"""Калькуляция цены сборки (вкладка «Расчет цены» на странице сборки).

Цены хранятся в PriceHistory в разных валютах и видах цен. Для расчёта КП:
* все выбранные позиции сборки попадают в таблицу, даже если цены в БД нет;
* строки двух типов: SKU (в т.ч. добавленные вручную) и текстовая строка;
* «Цена без скидки» — цена из PriceHistory (выбранный вид цены), приведённая
  к валюте КП по действующим курсам калькуляции; цена из БД сохраняется
  справочно (`base_price`, `base_currency`);
* «Скидка/наценка, %» — 2 знака целой, 3 знака дробной части (99.999);
  положительное значение — скидка, отрицательное — наценка;
* «Цена» = «Цена без скидки» × (1 − Скидка/наценка / 100);
* «Сумма» = «Цена» × Количество;
* «Цена для КП» — отдельное поле калькуляции, по умолчанию равна итогу;
* калькулятор поставщика: цена поставщика в его валюте → рубли → наценка →
  валюта КП → «Цена без скидки»; значения калькулятора сохраняются;
* курсы: снимок ЦБ (`cb_rates`) + действующие (`exchange_rates`), ручная
  правка курса пересчитывает кросс-курсы остальных валют пропорционально.
"""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Count, Sum
from django.utils import timezone
from django.utils.dateparse import parse_date

from assemblies.models import PriceCalculation, PriceCalculationItem
from assemblies.services.goods import assembly_lines

MONEY_QUANT = Decimal('0.01')
PCT_QUANT = Decimal('0.001')
HUNDRED = Decimal('100')
MAX_PCT = Decimal('99.999')
MAX_MARKUP = Decimal('999.999')
# Границы DecimalField: quote_price/line_sum — (16, 2), строки — (14, 2).
MAX_QUOTE_PRICE = Decimal('99999999999999.99')
MAX_ROW_MONEY = Decimal('999999999999.99')
DEFAULT_COST_VARIETY_CODE = 'sc-with-vat'
DEFAULT_RETAIL_VARIETY_CODE = 'rrp-with-vat'
MAX_LEAD_TIME = 9999
LEAD_TIME_UNITS = ('calendar', 'working')


def _plural_days(n):
    """Русское склонение слова «день»."""
    n = abs(int(n or 0))
    if n % 10 == 1 and n % 100 != 11:
        return 'день'
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return 'дня'
    return 'дней'


def lead_time_to_calendar_days(value, unit='calendar', start_date=None):
    """Срок изготовления в календарные дни.

    Рабочие дни считаются по календарю Пн–Пт (без производственного
    календаря праздников — в проекте его нет). 0 — «в наличии».
    """
    if value is None or value == '':
        return None
    days = int(value)
    if days <= 0:
        return 0
    if unit != 'working':
        return days
    start = start_date or timezone.localdate()
    current = start
    remaining = days
    while remaining > 0:
        current += timedelta(days=1)
        if current.weekday() < 5:
            remaining -= 1
    return (current - start).days


def format_lead_time(value, unit='calendar'):
    """Подпись срока изготовления строки: «в наличии» / «5 рабочих дней»."""
    if value is None or value == '':
        return ''
    days = int(value)
    if days <= 0:
        return 'в наличии'
    unit = unit if unit in LEAD_TIME_UNITS else 'calendar'
    adj = _lead_time_adjective(days, unit)
    return f'{days} {adj} {_plural_days(days)}'


def _lead_time_adjective(days, unit='calendar'):
    """Согласование прилагательного с «день/дня/дней»."""
    form = _plural_days(days)
    if unit == 'working':
        return 'рабочий' if form == 'день' else 'рабочих'
    return 'календарный' if form == 'день' else 'календарных'


def format_calendar_days(days):
    """Подпись общего срока (всегда в календарных днях)."""
    if days is None:
        return ''
    days = int(days)
    if days <= 0:
        return 'в наличии'
    adj = _lead_time_adjective(days, 'calendar')
    return f'{days} {adj} {_plural_days(days)}'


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


def _to_bool(value):
    """Bool из JSON/формы/строки: «false»/«0»/«нет» → False (не bool('false'))."""
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in ('1', 'true', 'on', 'yes', 'да')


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


def _rate_q(value):
    value = _to_decimal(value)
    if value is None:
        return None
    return value.quantize(Decimal('0.000001'), rounding=ROUND_HALF_UP)


def normalize_rates(rates):
    """Привести словарь курсов к {КОД: положительный Decimal}; RUB всегда 1."""
    out = {}
    for code, value in (rates or {}).items():
        rate = _rate_q(value)
        if rate is not None and rate > 0:
            out[str(code).upper()] = rate
    if out:
        out['RUB'] = Decimal('1')
    return out


def apply_rate_change(rates, code, new_rate):
    """Пересчитать кросс-курсы пропорционально при изменении курса валюты.

    Курсы — стоимость 1 единицы валюты в рублях. При изменении курса ``code``
    на ``new_rate`` остальные валюты масштабируются сохранением кросс-курса
    к ``code``. RUB всегда равен 1.
    """
    code = str(code or '').upper()
    current = normalize_rates(rates)
    new_rate = _rate_q(new_rate)
    if new_rate is None or new_rate <= 0:
        raise ValueError('Курс должен быть положительным числом')
    if code == 'RUB':
        return current
    if not current:
        return {code: new_rate, 'RUB': Decimal('1')}
    old = current.get(code)
    if old is None or old <= 0:
        out = dict(current)
        out[code] = new_rate
        return out
    factor = new_rate / old
    out = {}
    for cur_code, rate in current.items():
        if cur_code == 'RUB':
            out['RUB'] = Decimal('1')
        elif cur_code == code:
            out[code] = new_rate
        else:
            out[cur_code] = _rate_q(rate * factor)
    return out


def rates_are_manual(rates, cb_rates):
    """Отличаются ли действующие курсы от исходного снимка ЦБ."""
    a = normalize_rates(rates)
    b = normalize_rates(cb_rates)
    if set(a) != set(b):
        return True
    for code in a:
        if code == 'RUB':
            continue
        if abs(a[code] - b[code]) > Decimal('0.000001'):
            return True
    return False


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


def _make_item(*, n, sku_id, code, name, path, quantity, kind='sku',
               is_manual=False, base_price=None, base_currency_id=None,
               base_currency_code=None, base_price_rub=None,
               price_no_discount=None, price_source='manual', discount_pct=None,
               supplier_price=None, supplier_currency_id=None,
               supplier_currency_code=None, markup_pct=None,
               lead_time_value=None, lead_time_unit='calendar',
               hide_in_quotation=False, hide_article_in_quotation=False,
               hide_brand_in_quotation=False):
    discount = _clamp_pct(discount_pct)
    lead_time_value = _to_int(lead_time_value)
    if lead_time_value is not None:
        lead_time_value = max(0, min(MAX_LEAD_TIME, lead_time_value))
    if lead_time_unit not in LEAD_TIME_UNITS:
        lead_time_unit = 'calendar'
    pnd = _q(_to_decimal(price_no_discount))
    price = _compute_price(pnd, discount)
    line_sum = _q(price * int(quantity or 0)) if price is not None else None
    markup = _clamp_markup(markup_pct)
    if kind not in ('sku', 'text'):
        kind = 'sku' if sku_id else 'text'
    if price_source not in ('db', 'calculator', 'manual'):
        price_source = 'manual'
    return {
        'n': n,
        'kind': kind,
        'is_manual': bool(is_manual),
        'sku_id': sku_id,
        'code': code or '',
        'name': name or '',
        'path': path or '',
        'quantity': int(quantity or 0),
        'base_price': _f(_q(_to_decimal(base_price))),
        'base_currency_id': base_currency_id,
        'base_currency_code': base_currency_code,
        'base_price_rub': _f(_q(_to_decimal(base_price_rub))),
        'price_no_discount': _f(pnd),
        'price_source': price_source,
        'discount_pct': float(discount),
        'price': _f(price),
        'sum': _f(line_sum),
        'supplier_price': _f(_q(_to_decimal(supplier_price))),
        'supplier_currency_id': supplier_currency_id,
        'supplier_currency_code': supplier_currency_code,
        'markup_pct': float(markup) if markup is not None else None,
        'lead_time_value': lead_time_value,
        'lead_time_unit': lead_time_unit,
        'lead_time_label': format_lead_time(lead_time_value, lead_time_unit),
        'hide_in_quotation': bool(hide_in_quotation),
        'hide_article_in_quotation': bool(hide_article_in_quotation),
        'hide_brand_in_quotation': bool(hide_brand_in_quotation),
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


def lookup_prices(sku_ids, price_variety, target_currency, rates):
    """Справочные цены SKU из PriceHistory по виду цены в валюту КП."""
    from price.models import PriceHistory

    sku_ids = {int(s) for s in (sku_ids or []) if s}
    if not sku_ids or price_variety is None:
        return {}
    records_by_sku = {}
    qs = (PriceHistory.objects
          .filter(sku_id__in=sku_ids, price_variety=price_variety,
                  is_current=True, is_active=True)
          .select_related('currency'))
    for rec in qs:
        records_by_sku.setdefault(rec.sku_id, []).append(rec)
    target_code = target_currency.code if target_currency else 'RUB'
    out = {}
    for sku_id in sku_ids:
        rec = _pick_price_record(records_by_sku.get(sku_id), target_code)
        if rec is None or rec.price is None:
            out[sku_id] = None
            continue
        rec_code = rec.currency.code if rec.currency_id and rec.currency else 'RUB'
        base_price = _q(rec.price)
        out[sku_id] = {
            'base_price': base_price,
            'base_currency_id': rec.currency_id,
            'base_currency_code': rec_code,
            'base_price_rub': _q(convert_amount(base_price, rec_code, 'RUB', rates)),
            'price_no_discount': _q(convert_amount(base_price, rec_code, target_code, rates)),
        }
    return out


def _build_fresh_items(assembly, currency, price_variety, rates):
    """Построить строки по текущему составу сборки и актуальным ценам БД."""
    lines = assembly_lines(assembly)
    if not lines:
        return []

    sku_ids = [l['sku_id'] for l in lines if l.get('sku_id')]
    prices = lookup_prices(sku_ids, price_variety, currency, rates)
    items = []
    for idx, line in enumerate(lines, start=1):
        sku_id = line.get('sku_id')
        qty = int(line.get('quantity') or 0)
        price = prices.get(sku_id) or {}
        items.append(_make_item(
            n=idx,
            kind='sku',
            is_manual=False,
            sku_id=sku_id,
            code=line.get('code') or '',
            name=line.get('name') or '',
            path=line.get('path') or '',
            quantity=qty,
            base_price=price.get('base_price'),
            base_currency_id=price.get('base_currency_id'),
            base_currency_code=price.get('base_currency_code'),
            base_price_rub=price.get('base_price_rub'),
            price_no_discount=price.get('price_no_discount'),
            price_source='db' if price.get('base_price') is not None else 'manual',
            discount_pct=Decimal('0'),
        ))
    return items


def _saved_items(calculation):
    items = []
    qs = calculation.items.select_related(
        'supplier_currency', 'base_currency',
    ).order_by('n', 'id')
    for idx, it in enumerate(qs, start=1):
        supplier_code = it.supplier_currency.code if it.supplier_currency else None
        base_code = it.base_currency.code if it.base_currency else None
        items.append(_make_item(
            n=it.n or idx,
            kind=it.kind,
            is_manual=it.is_manual,
            sku_id=it.sku_id,
            code=it.code,
            name=it.name,
            path=it.path,
            quantity=it.quantity,
            base_price=it.base_price,
            base_currency_id=it.base_currency_id,
            base_currency_code=base_code,
            base_price_rub=it.base_price_rub,
            price_no_discount=it.price_no_discount,
            price_source=it.price_source,
            discount_pct=it.discount_pct,
            supplier_price=it.supplier_price,
            supplier_currency_id=it.supplier_currency_id,
            supplier_currency_code=supplier_code,
            markup_pct=it.markup_pct,
            lead_time_value=it.lead_time_value,
            lead_time_unit=it.lead_time_unit,
            hide_in_quotation=it.hide_in_quotation,
            hide_article_in_quotation=it.hide_article_in_quotation,
            hide_brand_in_quotation=it.hide_brand_in_quotation,
        ))
    return items


def _items_total(items):
    total = Decimal('0')
    for it in items:
        if it.get('sum') is not None:
            total += Decimal(str(it['sum']))
    return _q(total)


def _parse_document_date(value):
    raw = str(value or '').strip()
    if not raw:
        return None
    try:
        parsed = parse_date(raw)
    except ValueError:
        parsed = None
    if parsed is None:
        raise ValueError('Некорректная дата калькуляции')
    return parsed


def _calculation_list(assembly):
    qs = (assembly.price_calculations
          .select_related('currency', 'price_variety')
          .annotate(items_count=Count('items'), items_sum=Sum('items__sum'))
          .order_by('-updated_at', '-id')[:50])
    out = []
    for c in qs:
        out.append({
            'id': c.id,
            'name': c.name or f'Калькуляция #{c.id}',
            'document_date': c.document_date.isoformat() if c.document_date else None,
            'comment': c.comment or '',
            'currency_code': c.currency.code if c.currency else 'RUB',
            'currency_symbol': c.currency.symbol if c.currency else '',
            'price_variety_id': c.price_variety_id,
            'price_variety_name': c.price_variety.name if c.price_variety else None,
            'items_count': c.items_count,
            'total': float(c.items_sum) if c.items_sum is not None else 0.0,
            'quote_price': float(c.quote_price) if c.quote_price is not None else None,
            'updated_at': c.updated_at.isoformat() if c.updated_at else None,
        })
    return out


def build_assembly_price(assembly, *, calculation=None, currency=None,
                         price_variety=None) -> dict:
    """Строки сборки с ценами, скидкой и итогом.

    Без ``calculation`` строится свежий расчёт по составу сборки и актуальным
    ценам PriceHistory в выбранной валюте/виде цены. С ``calculation`` —
    отдаётся сохранённый снимок калькуляции (цены из БД не перезаписывают
    сохранённые значения).
    """
    from price.models import Currency, PriceVariety

    currencies = list(Currency.objects.filter(is_active=True).order_by('sorting_order', 'id'))
    varieties = list(PriceVariety.objects.filter(is_active=True).order_by('sorting_order', 'id'))

    if calculation is not None:
        currency = calculation.currency
        price_variety = calculation.price_variety
        rates = _rates_from_json(calculation.exchange_rates)
        cb_rates = _rates_from_json(calculation.cb_rates) or rates
        rates_date = calculation.rates_date
        if not rates:
            rates_date, rates = get_latest_rates()
            cb_rates = cb_rates or rates
        items = _saved_items(calculation)
        calc_id = calculation.id
        calc_name = calculation.name or ''
        document_date = calculation.document_date
        comment = calculation.comment or ''
        quote_price = calculation.quote_price
    else:
        if currency is None:
            currency = _get_currency(code='RUB')
        if price_variety is None:
            price_variety = _get_variety()
        rates_date, rates = get_latest_rates()
        cb_rates = dict(rates)
        items = _build_fresh_items(assembly, currency, price_variety, rates)
        calc_id = None
        calc_name = ''
        document_date = timezone.localdate()
        comment = ''
        quote_price = None

    # Срок изготовления: по строкам и общий (максимум) в календарных днях.
    lead_start = document_date or timezone.localdate()
    lead_days_values = []
    for it in items:
        days = lead_time_to_calendar_days(
            it.get('lead_time_value'), it.get('lead_time_unit') or 'calendar', lead_start,
        )
        it['lead_time_calendar_days'] = days
        if days is not None:
            lead_days_values.append(days)
    lead_time_total_days = max(lead_days_values) if lead_days_values else None

    total = _items_total(items)
    missing = sum(1 for it in items if it['price_no_discount'] is None)
    retail_default = _preferred_variety(DEFAULT_RETAIL_VARIETY_CODE)
    cost_default = _preferred_variety(DEFAULT_COST_VARIETY_CODE)
    quote_effective = _q(quote_price) if quote_price is not None else total

    return {
        'assembly_id': assembly.id,
        'assembly_name': assembly.name,
        'calculation_id': calc_id,
        'name': calc_name,
        'document_date': document_date.isoformat() if document_date else None,
        'comment': comment,
        'currency': currency.code if currency else 'RUB',
        'currency_id': currency.id if currency else None,
        'currency_code': currency.code if currency else 'RUB',
        'currency_symbol': (currency.symbol or currency.code) if currency else '₽',
        'price_variety_id': price_variety.id if price_variety else None,
        'price_variety_name': price_variety.name if price_variety else None,
        'rates_date': rates_date.isoformat() if rates_date else None,
        'rates': {code: float(rate) for code, rate in rates.items()},
        'cb_rates': {code: float(rate) for code, rate in cb_rates.items()},
        'rates_manual': rates_are_manual(rates, cb_rates),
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
        'quote_price': float(_q(quote_price)) if quote_price is not None else None,
        'quote_price_effective': float(quote_effective),
        'lines_count': len(items),
        'missing_prices': missing,
        'lead_time_total_days': lead_time_total_days,
        'lead_time_total_label': format_calendar_days(lead_time_total_days),
        'calculations': _calculation_list(assembly),
    }


# ── Сохранение расчёта ──────────────────────────────────────────────────────

def _resolve_rates(cb_rates, raw_rates):
    """Действующие курсы из снимка ЦБ и ручных значений.

    * Полный набор валют (ключи покрывают снимок ЦБ) — абсолютные значения
      курсов (кросс-курсы уже посчитаны, например, на фронте).
    * Частичный набор — ручные курсы, наложенные на снимок ЦБ через
      apply_rate_change (остальные кросс-курсы пересчитываются).
    """
    base = normalize_rates(cb_rates) or {'RUB': Decimal('1')}
    if raw_rates is None:
        return base
    if not isinstance(raw_rates, dict):
        raise ValueError('rates должен быть объектом')
    provided = {}
    for code, value in raw_rates.items():
        code = str(code).strip().upper()
        if not code or code == 'RUB':
            continue
        rate = _rate_q(value)
        if rate is None or rate <= 0:
            raise ValueError(f'Некорректный курс валюты {code}')
        provided[code] = rate
    if not provided:
        return base
    base_codes = set(base) - {'RUB'}
    provided_codes = set(provided)
    if base_codes and provided_codes < base_codes:
        out = base
        for code, rate in provided.items():
            out = apply_rate_change(out, code, rate)
        out['RUB'] = Decimal('1')
        return out
    out = dict(provided)
    out['RUB'] = Decimal('1')
    return out


@transaction.atomic
def save_price_calculation(assembly, data, user=None):
    """Создать/обновить «Калькуляцию цены» (снимок строк и параметров).

    * Строки из сборки (`is_manual=False`) нельзя удалить — только строки,
      добавленные вручную.
    * При создании курсы берутся на дату калькуляции из БД (снимок ЦБ),
      их можно переопределить вручную (`rates`).
    * Значения калькулятора (цена поставщика, валюта, наценка), скидка,
      источник цены и «Цена для КП» сохраняются.
    """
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

    name = str(data.get('name') or '').strip()[:255]
    comment = str(data.get('comment') or '')[:5000]

    # Дата калькуляции: из тела, иначе сохранённая (или дата курса), иначе сегодня.
    raw_date = data.get('document_date')
    if raw_date not in (None, ''):
        parsed_date = _parse_document_date(raw_date)
        document_date = parsed_date or (calc.document_date if calc is not None else None)
    elif calc is not None:
        document_date = calc.document_date or calc.rates_date
    else:
        document_date = None
    if document_date is None:
        document_date = timezone.localdate()

    date_changed = calc is None or calc.document_date != document_date
    if date_changed:
        cb_snapshot_date, cb_rates = get_latest_rates(date=document_date)
        cb_rates = normalize_rates(cb_rates)
        if not cb_rates:
            cb_rates = {'RUB': Decimal('1')}
    else:
        cb_snapshot_date = calc.rates_date
        cb_rates = normalize_rates(calc.cb_rates) or normalize_rates(calc.exchange_rates)
        if not cb_rates:
            cb_snapshot_date, cb_rates = get_latest_rates(date=document_date)
            cb_rates = normalize_rates(cb_rates)

    if 'rates' in data:
        rates = _resolve_rates(cb_rates, data.get('rates'))
    elif date_changed:
        rates = cb_rates
    else:
        rates = normalize_rates(calc.exchange_rates) or cb_rates

    # «Цена для КП»: пусто/None — по умолчанию равна итогу.
    quote_price = None
    if data.get('quote_price') not in (None, ''):
        quote_price = _q(_to_decimal(data.get('quote_price')))
        if quote_price is None or quote_price < 0:
            raise ValueError('Некорректная цена для КП')
        if quote_price > MAX_QUOTE_PRICE:
            raise ValueError('Цена для КП слишком большая')

    created_by = None
    is_new = calc is None
    if is_new:
        if (user is not None and getattr(user, 'is_authenticated', False)
                and getattr(user, 'pk', None)):
            created_by = user
        calc = PriceCalculation.objects.create(
            assembly=assembly,
            name=name,
            document_date=document_date,
            comment=comment,
            currency=currency,
            price_variety=price_variety,
            rates_date=cb_snapshot_date,
            exchange_rates=_rates_to_json(rates),
            cb_rates=_rates_to_json(cb_rates),
            quote_price=quote_price,
            created_by=created_by,
        )
    else:
        calc.name = name
        calc.document_date = document_date
        calc.comment = comment
        calc.currency = currency
        calc.price_variety = price_variety
        calc.rates_date = cb_snapshot_date
        calc.exchange_rates = _rates_to_json(rates)
        calc.cb_rates = _rates_to_json(cb_rates)
        calc.quote_price = quote_price
        calc.save()

    raw_items = data.get('items')
    if raw_items is None:
        raw_items = []
    if not isinstance(raw_items, list):
        raise ValueError('items должен быть списком')

    sku_ids = set()
    cur_ids = set()
    base_cur_ids = set()
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        for key, target in (('sku_id', sku_ids),
                            ('supplier_currency_id', cur_ids),
                            ('base_currency_id', base_cur_ids)):
            parsed_id = _to_int(raw.get(key))
            if parsed_id:
                target.add(parsed_id)
    existing_skus = set(
        SKU.objects.filter(pk__in=sku_ids).values_list('pk', flat=True)
    ) if sku_ids else set()
    existing_currencies = set(
        Currency.objects.filter(pk__in=cur_ids | base_cur_ids).values_list('pk', flat=True)
    ) if (cur_ids or base_cur_ids) else set()
    currency_codes = dict(Currency.objects.values_list('id', 'code'))
    target_currency_code = currency.code if currency else 'RUB'

    # Строки из сборки не удаляются; удалять можно только добавленные вручную.
    assembly_lines_map = {}
    for line in assembly_lines(assembly):
        if line.get('sku_id'):
            assembly_lines_map[line['sku_id']] = line.get('code') or str(line['sku_id'])
    assembly_sku_ids = set(assembly_lines_map)
    prev_non_manual = {}
    if calc is not None:
        for old in calc.items.all():
            if not old.is_manual and old.sku_id:
                prev_non_manual[old.sku_id] = old.code or str(old.sku_id)
    payload_sku_ids = {
        _to_int(raw.get('sku_id'))
        for raw in raw_items if isinstance(raw, dict) and raw.get('sku_id')
    }
    missing = sorted(set(prev_non_manual) - payload_sku_ids)
    if not missing and is_new:
        # Первое сохранение: строки из сборки тоже не должны пропадать.
        missing = sorted(assembly_sku_ids - payload_sku_ids)
    if missing:
        labels = ', '.join(
            prev_non_manual.get(sid) or assembly_lines_map.get(sid) or str(sid)
            for sid in missing[:5]
        )
        raise ValueError(f'Нельзя удалить строки из сборки: {labels}')

    calc.items.all().delete()
    to_create = []
    for idx, raw in enumerate(raw_items, start=1):
        if not isinstance(raw, dict):
            continue
        qty_dec = _to_decimal(raw.get('quantity'))
        qty = int(qty_dec) if qty_dec is not None else 1
        if qty < 0:
            qty = 0
        raw_sku_id = _to_int(raw.get('sku_id'))
        sku_id = raw_sku_id if raw_sku_id in existing_skus else None
        kind = str(raw.get('kind') or '').strip().lower()
        if kind not in ('sku', 'text'):
            kind = 'sku' if sku_id else 'text'
        if kind == 'sku' and not sku_id:
            kind = 'text'
        code = str(raw.get('code') or '')[:255]
        row_name = str(raw.get('name') or '')
        if kind == 'text' and not row_name.strip():
            raise ValueError(f'Строка {idx}: укажите наименование текстовой строки')
        # Признак «ручная строка» вычисляется только на сервере по составу
        # сборки (первое сохранение) или по предыдущей записи; клиентский
        # is_manual игнорируется, иначе строку сборки можно было бы выдать
        # за ручную и затем удалить.
        if kind == 'text':
            is_manual = True
        elif is_new:
            is_manual = not (sku_id and sku_id in assembly_sku_ids)
        else:
            is_manual = not (sku_id and sku_id in prev_non_manual)

        base_currency_id = _to_int(raw.get('base_currency_id'))
        base_currency_id = (base_currency_id
                            if base_currency_id in existing_currencies else None)
        sup_cur_id = _to_int(raw.get('supplier_currency_id'))
        sup_cur_id = sup_cur_id if sup_cur_id in existing_currencies else None

        price_no_discount = _q(_to_decimal(raw.get('price_no_discount')))
        source = str(raw.get('price_source') or '').strip().lower()
        if source not in ('db', 'calculator', 'manual'):
            source = 'manual'
        base_price = _q(_to_decimal(raw.get('base_price')))
        base_code = currency_codes.get(base_currency_id) if base_currency_id else None
        supplier_price = _q(_to_decimal(raw.get('supplier_price')))
        supplier_code = currency_codes.get(sup_cur_id) if sup_cur_id else None
        markup = _clamp_markup(raw.get('markup_pct'))
        lead_time_raw = raw.get('lead_time_value')
        lead_time_value = None
        if lead_time_raw not in (None, ''):
            lead_time_value = _to_int(lead_time_raw)
            if lead_time_value is None or lead_time_value < 0:
                raise ValueError(f'Строка {idx}: некорректный срок изготовления')
            if lead_time_value > MAX_LEAD_TIME:
                raise ValueError(f'Строка {idx}: срок изготовления слишком большой')
        lead_time_unit = str(raw.get('lead_time_unit') or 'calendar').strip().lower()
        if lead_time_unit not in LEAD_TIME_UNITS:
            lead_time_unit = 'calendar'
        hide_in_quotation = _to_bool(raw.get('hide_in_quotation'))
        has_new_flags = (
            'hide_article_in_quotation' in raw or 'hide_brand_in_quotation' in raw
        )
        if has_new_flags:
            hide_article_in_quotation = _to_bool(raw.get('hide_article_in_quotation'))
            hide_brand_in_quotation = _to_bool(raw.get('hide_brand_in_quotation'))
        else:
            # Совместимость со старым единым флагом: «не показывать артикул и бренд».
            legacy = _to_bool(raw.get('hide_article_brand'))
            hide_article_in_quotation = legacy
            hide_brand_in_quotation = legacy
        if base_price is not None and abs(base_price) > MAX_ROW_MONEY:
            raise ValueError(f'Строка {idx}: цена из БД слишком большая')
        if price_no_discount is not None and abs(price_no_discount) > MAX_ROW_MONEY:
            raise ValueError(f'Строка {idx}: цена без скидки слишком большая')
        if supplier_price is not None and abs(supplier_price) > MAX_ROW_MONEY:
            raise ValueError(f'Строка {idx}: цена поставщика слишком большая')
        base_price_rub = _q(_to_decimal(raw.get('base_price_rub')))
        if base_price_rub is not None and abs(base_price_rub) > MAX_ROW_MONEY:
            raise ValueError(f'Строка {idx}: цена из БД в ₽ слишком большая')
        # Пересчёт по действующим курсам: строки, пришедшие из БД или
        # калькулятора, перечитываются из исходных цен. Ручные строки заданы
        # в валюте КП и от курсов не зависят — их не трогаем.
        if source == 'db' and base_price is not None and base_code:
            converted = _q(convert_amount(base_price, base_code, target_currency_code, rates))
            if converted is not None:
                price_no_discount = converted
        elif source == 'calculator' and supplier_price is not None and supplier_code:
            computed = compute_price_no_discount(
                supplier_price, supplier_code, target_currency_code, markup, rates,
            )
            if computed is not None:
                price_no_discount = computed
        discount = _clamp_pct(raw.get('discount_pct'))
        price = _compute_price(price_no_discount, discount)
        if price is not None and abs(price) > MAX_ROW_MONEY:
            raise ValueError(f'Строка {idx}: цена слишком большая')
        line_sum = _q(price * qty) if price is not None else None
        if line_sum is not None and abs(line_sum) > MAX_QUOTE_PRICE:
            raise ValueError(f'Строка {idx}: сумма слишком большая')
        to_create.append(PriceCalculationItem(
            calculation=calc,
            n=idx,
            kind=kind,
            is_manual=is_manual,
            sku_id=sku_id,
            code=code,
            name=row_name,
            path=str(raw.get('path') or '')[:256],
            quantity=qty,
            base_price=base_price,
            base_currency_id=base_currency_id,
            base_price_rub=base_price_rub,
            price_no_discount=price_no_discount,
            price_source=source,
            discount_pct=discount,
            price=price,
            sum=line_sum,
            supplier_price=supplier_price,
            supplier_currency_id=sup_cur_id,
            markup_pct=markup,
            lead_time_value=lead_time_value,
            lead_time_unit=lead_time_unit,
            hide_in_quotation=hide_in_quotation,
            hide_article_in_quotation=hide_article_in_quotation,
            hide_brand_in_quotation=hide_brand_in_quotation,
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
