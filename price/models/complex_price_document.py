# price/models/complex_price_document.py
"""ComplexPriceDocument / ComplexPriceDocumentItem — комплексный документ установки цен.

Один документ задаёт цены для произвольного набора «SKU × вид цены × валюта»:
* строки могут быть разных видов цен и валют (розничная в валюте КП и RUB,
  себестоимость в валюте поставщика);
* при проведении каждая строка становится записью PriceHistory с датой
  документа; актуальной (is_current=True) она становится, только если её дата
  не старше уже действующей цены той же комбинации (SKU × вид цены × валюта),
  иначе запись сохраняется в истории как неактуальная;
* отмена проведения удаляет записи этого документа и восстанавливает
  предыдущие актуальные цены (по каждой валюте отдельно);
* документ может быть привязан к сборке (assembly, SET_NULL) и к расчёту
  цены (calculation, SET_NULL) — при удалении сборки документ сохраняется.
"""
from django.db import models, transaction
from django.utils.translation import gettext_lazy as _

from documents.models import AbstractDocument, AbstractDocumentItem

from .price_history import PriceHistory


class ComplexPriceDocument(AbstractDocument):
    """Комплексный документ установки цен — заголовок."""

    NUMERATOR_PREFIX = 'ЦЕНА-К'

    assembly = models.ForeignKey(
        'assemblies.AssemblyRequirements',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='price_documents',
        verbose_name=_('Сборка'),
        help_text=_('Сборка, из которой сформирован документ (необязательно)'),
    )
    calculation = models.ForeignKey(
        'assemblies.PriceCalculation',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='+',
        verbose_name=_('Расчёт цены'),
        help_text=_('Сохранённый расчёт, из которого сформирован документ'),
    )

    # Значения по умолчанию для новых строк (розничная цена КП).
    default_price_variety = models.ForeignKey(
        'price.PriceVariety',
        on_delete=models.PROTECT,
        null=True, blank=True,
        related_name='+',
        verbose_name=_('Тип цены по умолчанию'),
    )
    default_currency = models.ForeignKey(
        'price.Currency',
        on_delete=models.PROTECT,
        null=True, blank=True,
        related_name='+',
        verbose_name=_('Валюта по умолчанию'),
    )

    # Значения по умолчанию для строк себестоимости.
    cost_price_variety = models.ForeignKey(
        'price.PriceVariety',
        on_delete=models.PROTECT,
        null=True, blank=True,
        related_name='+',
        verbose_name=_('Тип цены себестоимости'),
    )
    cost_currency = models.ForeignKey(
        'price.Currency',
        on_delete=models.PROTECT,
        null=True, blank=True,
        related_name='+',
        verbose_name=_('Валюта себестоимости'),
    )

    # Снимок курсов ЦБ на момент формирования документа.
    rates_date = models.DateField(
        null=True, blank=True,
        verbose_name=_('Дата курса ЦБ'),
    )
    exchange_rates = models.JSONField(
        default=dict, blank=True,
        verbose_name=_('Курсы ЦБ (снимок)'),
        help_text='{"RUB": "1", "USD": "82.7624", ...} — курс за 1 единицу валюты к RUB',
    )

    class Meta:
        verbose_name = _('Комплексный документ установки цен')
        verbose_name_plural = _('Комплексные документы установки цен')
        ordering = ['-document_date', '-id']

    def __str__(self):
        return f'{self.code or "ЦЕНА-К"} {self.name}'

    def get_items_related_name(self):
        return 'items'

    def get_compact_data(self):
        data = super().get_compact_data()
        data.update({
            'assembly_id': self.assembly_id,
            'assembly_name': self.assembly.name if self.assembly_id else None,
            'calculation_id': self.calculation_id,
            'default_price_variety_id': self.default_price_variety_id,
            'default_price_variety_name': (
                self.default_price_variety.name if self.default_price_variety else None
            ),
            'default_currency_id': self.default_currency_id,
            'default_currency_code': (
                self.default_currency.code if self.default_currency else None
            ),
            'cost_price_variety_id': self.cost_price_variety_id,
            'cost_price_variety_name': (
                self.cost_price_variety.name if self.cost_price_variety else None
            ),
            'cost_currency_id': self.cost_currency_id,
            'cost_currency_code': (
                self.cost_currency.code if self.cost_currency else None
            ),
            'items_count': self._items_count(),
        })
        return data

    def _items_count(self):
        """Число активных строк без лишнего запроса, если есть аннотация."""
        annotated = getattr(self, 'items_active_count', None)
        if annotated is not None:
            return annotated
        return self.items.filter(is_active=True).count()

    @transaction.atomic
    def register_changes(self):
        """Провести документ: записать строки в PriceHistory как актуальные цены."""
        if self.status == self.Status.POSTED:
            return

        doc_date = self.document_date
        for item in self.items.filter(is_active=True).select_related('sku'):
            if not item.sku_id:
                continue

            # Деактивируем только прошлую цену той же валюты: у SKU может быть
            # несколько актуальных валют (например, RUB и USD).
            current_qs = PriceHistory.objects.filter(
                sku_id=item.sku_id,
                price_variety_id=item.price_variety_id,
                currency_id=item.currency_id,
                is_current=True,
                is_active=True,
            )
            # Документ задним числом не должен перекрывать более свежую цену:
            # такая строка попадёт в историю, но не станет актуальной.
            has_newer = bool(
                doc_date and current_qs.filter(price_date__gt=doc_date).exists()
            )
            make_current = not has_newer
            if make_current:
                current_qs.update(is_current=False)

            PriceHistory.objects.create(
                sku_id=item.sku_id,
                name=(item.sku.name or '')[:200],
                code=(item.sku.code or '')[:100],
                price_variety_id=item.price_variety_id,
                currency_id=item.currency_id,
                price=item.price,
                price_date=self.document_date,
                source_complex_document=self,
                is_current=make_current,
                is_active=True,
            )

        self.status = self.Status.POSTED
        self.save(update_fields=['status', 'updated_at'])

    @transaction.atomic
    def unregister_changes(self):
        """Отменить проведение: удалить записи документа и вернуть прошлые цены."""
        if self.status != self.Status.POSTED:
            return

        affected = list(
            PriceHistory.objects
            .filter(source_complex_document=self)
            .values('sku_id', 'price_variety_id', 'currency_id')
            .distinct()
        )

        PriceHistory.objects.filter(source_complex_document=self).delete()

        # Восстанавливаем последнюю активную запись отдельно по каждой валюте,
        # но только если у комбинации нет другой действующей актуальной цены.
        for row in affected:
            triple = {
                'sku_id': row['sku_id'],
                'price_variety_id': row['price_variety_id'],
                'currency_id': row['currency_id'],
            }
            has_current = PriceHistory.objects.filter(
                is_current=True, is_active=True, **triple,
            ).exists()
            if has_current:
                continue
            last = (
                PriceHistory.objects
                .filter(is_active=True, **triple)
                .order_by('-price_date', '-id')
                .first()
            )
            if last and not last.is_current:
                last.is_current = True
                last.save(update_fields=['is_current'])

        self.status = self.Status.DRAFT
        self.save(update_fields=['status', 'updated_at'])


class ComplexPriceDocumentItem(AbstractDocumentItem):
    """Строка комплексного документа установки цен: SKU × вид цены × валюта × цена."""

    document = models.ForeignKey(
        ComplexPriceDocument,
        on_delete=models.CASCADE,
        related_name='items',
        verbose_name=_('Документ'),
    )
    sku = models.ForeignKey(
        'sku.SKU',
        on_delete=models.PROTECT,
        verbose_name=_('SKU'),
    )
    price_variety = models.ForeignKey(
        'price.PriceVariety',
        on_delete=models.PROTECT,
        verbose_name=_('Тип цены'),
    )
    currency = models.ForeignKey(
        'price.Currency',
        on_delete=models.PROTECT,
        verbose_name=_('Валюта'),
    )
    price = models.DecimalField(
        max_digits=12, decimal_places=2,
        verbose_name=_('Цена'),
    )

    class Meta:
        verbose_name = _('Строка комплексного документа установки цен')
        verbose_name_plural = _('Строки комплексных документов установки цен')
        ordering = ['sorting_order', 'id']
        constraints = [
            models.UniqueConstraint(
                fields=['document', 'sku', 'price_variety', 'currency'],
                condition=models.Q(is_active=True),
                name='complex_price_item_uniq',
            ),
        ]

    def __str__(self):
        sku_code = self.sku.code if self.sku_id else '?'
        return f'{sku_code}: {self.price} {self.currency_id}'
