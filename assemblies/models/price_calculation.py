"""PriceCalculation / PriceCalculationItem — сохранённый расчёт цены сборки.

Вкладка «Расчет цены» на странице сборки (/selector/complex/{id}):

* валюта КП и вид цены (PriceVariety) — из БД по курсу ЦБ пересчёт в валюту КП;
* редактируемые количество / «Цена без скидки» / «Скидка/наценка» %;
* себестоимость поставщика (цена + валюта) и наценка — «калькулятор»;
* снимок курсов ЦБ на дату расчёта (exchange_rates).

«Цена» = «Цена без скидки» × (1 − discount_pct / 100).
Положительный discount_pct — скидка, отрицательный — наценка.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models


class PriceCalculation(models.Model):
    """Сохранённый расчёт цены сборки (валюта КП, вид цены, строки)."""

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
    exchange_rates = models.JSONField(
        default=dict, blank=True,
        verbose_name='Курсы ЦБ (снимок)',
        help_text='{"RUB": "1", "USD": "82.7624", ...} — курс за 1 единицу валюты к RUB',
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
        verbose_name = 'Расчёт цены сборки'
        verbose_name_plural = 'Расчёты цены сборок'
        ordering = ['-updated_at', '-id']

    def __str__(self):
        return f'{self.name or "Расчёт"} (#{self.pk})'


class PriceCalculationItem(models.Model):
    """Строка сохранённого расчёта цены."""

    calculation = models.ForeignKey(
        PriceCalculation,
        on_delete=models.CASCADE,
        related_name='items',
        verbose_name='Расчёт',
    )
    n = models.PositiveIntegerField(default=0, verbose_name='№')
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

    class Meta:
        db_table = 'assemblies_price_calculation_item'
        verbose_name = 'Строка расчёта цены'
        verbose_name_plural = 'Строки расчёта цены'
        ordering = ['calculation', 'n', 'id']

    def __str__(self):
        return f'{self.code or self.sku_id} x{self.quantity}'
