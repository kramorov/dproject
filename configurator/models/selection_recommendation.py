# configurator/models/selection_recommendation.py
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from core.utils.localization import sync_ru, pick_i18n


class SelectionRecommendation(models.Model):
    """Текстовая рекомендация по выбору опций приёмника для пары «источник → приёмник».

    Хранится в Markdown. Пара ключей — (source_type, target_type):
    - source_type — тип-источник (родитель), null = для любого источника;
    - target_type — тип-приёмник (ребёнок), для которого подсказка.

    Отображается в сборке попапом «Рекомендация» в панели фильтров приёмника;
    пользователь смотрит рекомендацию и меняет фильтры сам (рекомендация —
    инженерная инструкция, а не набор автоматически применяемых значений).
    """

    source_type = models.ForeignKey(
        "core.EquipmentType",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="selection_recommendations_from",
        verbose_name=_("Источник"),
        help_text=_("Тип-источник (родитель); пусто — для любого источника."),
    )
    target_type = models.ForeignKey(
        "core.EquipmentType",
        on_delete=models.CASCADE,
        related_name="selection_recommendations_to",
        verbose_name=_("Приёмник"),
        help_text=_("Тип-приёмник, для которого даётся рекомендация."),
    )

    title = models.CharField(
        max_length=255, blank=True, default="",
        verbose_name=_("Заголовок"),
        help_text=_("Короткий заголовок (показывается в шапке попапа)."),
    )
    text = models.TextField(
        blank=True, default="",
        verbose_name=_("Текст (Markdown)"),
        help_text=_("Рекомендация в формате Markdown."),
    )

    title_i18n = models.JSONField(
        default=dict, blank=True,
        verbose_name=_("Переводы заголовка (ru/en/cn)"),
        help_text=_('JSON: {"ru": ..., "en": ..., "cn": ...}. "ru" синхронизируется с заголовком.'),
    )
    text_i18n = models.JSONField(
        default=dict, blank=True,
        verbose_name=_("Переводы текста (ru/en/cn)"),
        help_text=_('JSON: {"ru": ..., "en": ..., "cn": ...}. "ru" синхронизируется с текстом.'),
    )

    sorting_order = models.IntegerField(default=0, verbose_name=_("Сортировка"))
    is_active = models.BooleanField(default=True, db_index=True, verbose_name=_("Активно"))

    class Meta:
        db_table = "configurator_selection_recommendation"
        verbose_name = _("Рекомендация по выбору")
        verbose_name_plural = _("Рекомендации по выбору")
        ordering = ["sorting_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["source_type", "target_type"],
                name="uq_selection_recommendation_source_target",
            ),
        ]

    def __str__(self):
        src = self.source_type.code if self.source_type else "*"
        tgt = self.target_type.code if self.target_type else "?"
        return f"{src} → {tgt}"

    def save(self, *args, **kwargs):
        # UniqueConstraint(source_type, target_type) не ловит дубликаты при
        # source_type=NULL (SQLite/Postgres считают NULL различным). Глобальная
        # рекомендация (source=*) должна быть одна на приёмник — проверяем вручную.
        if self.source_type_id is None and self.target_type_id is not None:
            dup = (
                SelectionRecommendation.objects
                .filter(source_type__isnull=True, target_type_id=self.target_type_id)
                .exclude(pk=self.pk)
                .exists()
            )
            if dup:
                raise ValidationError(
                    "Глобальная рекомендация (источник = «любой») для приёмника "
                    f"'{self.target_type}' уже существует."
                )

        self.title_i18n = sync_ru(self.title_i18n, self.title)
        self.text_i18n = sync_ru(self.text_i18n, self.text)
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = set(update_fields) | {"title_i18n", "text_i18n"}
        super().save(*args, **kwargs)

    def get_title(self, locale=None) -> str:
        return pick_i18n(self.title_i18n, locale, fallback=self.title)

    def get_text(self, locale=None) -> str:
        return pick_i18n(self.text_i18n, locale, fallback=self.text)
