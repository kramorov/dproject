# client_requests/models/request_goods_item.py
from django.db import models
from django.utils.translation import gettext_lazy as _


class RequestGoodsItem(models.Model):
    """Строка таблицы товаров заявки — номенклатура (SKU) с количеством.

    Источник строки — либо прямое добавление SKU, либо сборка (assembly) —
    тогда сохраняется ссылка на сборку-источник для provenance.
    """

    request = models.ForeignKey(
        "ClientRequest",
        on_delete=models.CASCADE,
        related_name="goods",
        verbose_name=_("Заявка"),
    )

    sku = models.ForeignKey(
        "sku.SKU",
        on_delete=models.PROTECT,
        related_name="request_goods_items",
        verbose_name=_("SKU"),
    )

    assembly = models.ForeignKey(
        "assemblies.AssemblyRequirements",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="request_goods_items",
        verbose_name=_("Сборка-источник"),
        help_text=_("Сборка, из которой добавлена строка (provenance)"),
    )

    quantity = models.PositiveIntegerField(
        default=1,
        verbose_name=_("Количество"),
    )

    position = models.PositiveIntegerField(
        default=0,
        verbose_name=_("Позиция"),
    )

    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("Добавлено"))

    class Meta:
        verbose_name = _("Товар заявки")
        verbose_name_plural = _("Товары заявки")
        ordering = ["position", "created_at", "id"]
        indexes = [
            models.Index(fields=["request", "position"]),
        ]

    def __str__(self):
        code = self.sku.code if self.sku else "?"
        return f"{code} ×{self.quantity}"
