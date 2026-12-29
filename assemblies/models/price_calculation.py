"""PriceCalculation / PriceCalculationItem — «Калькуляция цены» сборки.

Вкладка «Расчет цены» на странице сборки (/selector/complex/{id}):

* валюта КП и вид цены (PriceVariety) — справочная цена из БД;
* строки двух типов: SKU (в т.ч. добавленные вручную) и текстовая строка
  (номенклатура без SKU или произвольная сумма);
* редактируемые количество / «Цена без скидки» / «Скидка/наценка» %;
* себестоимость поставщика (цена + валюта) и наценка — «калькулятор»;
  значения калькулятора сохраняются вместе со строкой;
* снимок курсов ЦБ на дату (`cb_rates`) отдельно от действующих курсов
  (`exchange_rates`) — курсы можно менять вручную, кросс-курсы остальных
  валют пересчитываются пропорционально;
* «Цена для КП» (`quote_price`) — цена комплекта для КП, по умолчанию равна
  итогу, но хранится независимо от расчётной суммы.

«Цена» = «Цена без скидки» × (1 − discount_pct / 100).
Положительный discount_pct — скидка, отрицательный — наценка.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models


class PriceCalculation(models.Model):
    """Сохранённая «Калькуляция цены» сборки (валюта КП, вид цены, строки)."""

    assembly = models.ForeignKey(
        'assemblies.AssemblyRequirements',
        on_delete=models.CASCADE,
        related_name='price_calculations',
        verbose_name='Сборка',
    )
    name = models.CharField(
        max_length=255, blank=True, default='',
        verbose_name='Название расчёта',
    )
    document_date = models.DateField(
        null=True, blank=True,
        verbose_name='Дата калькуляции',
    )
    comment = models.TextField(
        blank=True, default='',
        verbose_name='Комментарий',
        help_text='Комментарий к формированию цены',
    )
    currency = models.ForeignKey(
        'price.Currency',
        on_delete=models.PROTECT,
        related_name='+',
        verbose_name='Валюта КП',
    )
    price_variety = models.ForeignKey(
        'price.PriceVariety',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='+',
        verbose_name='Вид цены',
    )
    rates_date = models.DateField(
        null=True, blank=True,
        verbose_name='Дата курса ЦБ',
    )
    # Действующие курсы калькуляции (с учётом ручных правок).
    exchange_rates = models.JSONField(
        default=dict, blank=True,
        verbose_name='Курсы (действующие)',
        help_text='{"RUB": "1", "USD": "82.7624", ...} — курс за 1 единицу валюты к RUB',
    )
    # Исходный снимок курсов ЦБ на дату калькуляции (до ручных правок).
    cb_rates = models.JSONField(
        default=dict, blank=True,
        verbose_name='Курсы ЦБ (снимок)',
        help_text='Исходные курсы ЦБ на дату калькуляции, отдельно от ручных курсов',
    )
    # «Цена для КП» — цена комплекта для КП. None означает «= Итого».
    quote_price = models.DecimalField(
        max_digits=16, decimal_places=2,
        null=True, blank=True,
        verbose_name='Цена для КП',
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='+',
        verbose_name='Создал',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'assemblies_price_calculation'
        verbose_name = 'Калькуляция цены сборки'
        verbose_name_plural = 'Калькуляции цены сборок'
        ordering = ['-updated_at', '-id']

    def __str__(self):
        return f'{self.name or "Калькуляция"} (#{self.pk})'


class PriceCalculationItem(models.Model):
    """Строка сохранённой калькуляции цены."""

    class Kind(models.TextChoices):
        SKU = 'sku', 'SKU'
        TEXT = 'text', 'Текстовая строка'

    class PriceSource(models.TextChoices):
        DB = 'db', 'Из БД'
        CALCULATOR = 'calculator', 'Калькулятор'
        MANUAL = 'manual', 'Вручную'

    class LeadTimeUnit(models.TextChoices):
        CALENDAR = 'calendar', 'календарных дней'
        WORKING = 'working', 'рабочих дней'

    calculation = models.ForeignKey(
        PriceCalculation,
        on_delete=models.CASCADE,
        related_name='items',
        verbose_name='Калькуляция',
    )
    n = models.PositiveIntegerField(default=0, verbose_name='№')
    kind = models.CharField(
        max_length=10,
        choices=Kind.choices,
        default=Kind.SKU,
        verbose_name='Тип строки',
    )
    # Строка, добавленная вручную в таблицу калькуляции (её можно удалить).
    # Строки из сборки не удаляются.
    is_manual = models.BooleanField(
        default=False,
        verbose_name='Добавлена вручную',
    )
    sku = models.ForeignKey(
        'sku.SKU',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='+',
        verbose_name='SKU',
    )
    code = models.CharField(max_length=255, blank=True, default='', verbose_name='Артикул')
    name = models.TextField(blank=True, default='', verbose_name='Наименование')
    path = models.CharField(max_length=256, blank=True, default='', verbose_name='Путь')

    quantity = models.PositiveIntegerField(default=1, verbose_name='Количество')

    # Цена SKU из PriceHistory (в валюте источника) — справочно.
    base_price = models.DecimalField(
        max_digits=14, decimal_places=2,
        null=True, blank=True,
        verbose_name='Цена из БД',
    )
    base_currency = models.ForeignKey(
        'price.Currency',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='+',
        verbose_name='Валюта цены из БД',
    )
    # Цена SKU из PriceHistory (в RUB) на момент расчёта — справочно.
    base_price_rub = models.DecimalField(
        max_digits=14, decimal_places=2,
        null=True, blank=True,
        verbose_name='Цена из БД, ₽',
    )
    # «Цена без скидки» в валюте КП.
    price_no_discount = models.DecimalField(
        max_digits=14, decimal_places=2,
        null=True, blank=True,
        verbose_name='Цена без скидки',
    )
    # Откуда взята «Цена без скидки»: БД / калькулятор / вручную.
    price_source = models.CharField(
        max_length=16,
        choices=PriceSource.choices,
        default=PriceSource.MANUAL,
        verbose_name='Источник цены',
    )
    # Скидка/наценка, %: 2 знака целая часть, 3 знака дробная (99.999).
    # Положительное значение — скидка, отрицательное — наценка.
    discount_pct = models.DecimalField(
        max_digits=5, decimal_places=3, default=Decimal('0'),
        verbose_name='Скидка/наценка, %',
    )
    # «Цена» = price_no_discount × (1 − discount_pct / 100).
    price = models.DecimalField(
        max_digits=14, decimal_places=2,
        null=True, blank=True,
        verbose_name='Цена',
    )
    sum = models.DecimalField(
        max_digits=16, decimal_places=2,
        null=True, blank=True,
        verbose_name='Сумма',
    )

    # ── Себестоимость поставщика (калькулятор) ──
    supplier_price = models.DecimalField(
        max_digits=14, decimal_places=2,
        null=True, blank=True,
        verbose_name='Цена поставщика',
    )
    supplier_currency = models.ForeignKey(
        'price.Currency',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='+',
        verbose_name='Валюта поставщика',
    )
    markup_pct = models.DecimalField(
        max_digits=6, decimal_places=3,
        null=True, blank=True,
        verbose_name='Наценка, %',
    )

    # ── Срок изготовления и скрытие в КП на позицию ──
    # Число + единица (календарные/рабочие дни). 0 — «в наличии».
    lead_time_value = models.PositiveSmallIntegerField(
        null=True, blank=True,
        verbose_name='Срок изготовления, кол-во',
        help_text='0 — в наличии; пусто — срок не указан',
    )
    lead_time_unit = models.CharField(
        max_length=10,
        choices=LeadTimeUnit.choices,
        default=LeadTimeUnit.CALENDAR,
        verbose_name='Единица срока изготовления',
    )
    # Флаги формирования КП на позицию. Калькуляция — внутренний документ,
    # в ней строки видны всегда; флаги читает только КП.
    hide_in_quotation = models.BooleanField(
        default=False,
        verbose_name='Не выводить в КП',
        help_text='Строка не выводится в КП на позицию (все секции)',
    )
    hide_article_in_quotation = models.BooleanField(
        default=False,
        verbose_name='Не показывать в КП артикул',
        help_text='Не выводить артикул в КП на позицию',
    )
    hide_brand_in_quotation = models.BooleanField(
        default=False,
        verbose_name='Не показывать в КП бренд',
        help_text='Не выводить бренд в КП на позицию',
    )

    class Meta:
        db_table = 'assemblies_price_calculation_item'
        verbose_name = 'Строка калькуляции цены'
        verbose_name_plural = 'Строки калькуляции цены'
        ordering = ['calculation', 'n', 'id']

    def __str__(self):
        return f'{self.code or self.sku_id or self.name[:30]} x{self.quantity}'
