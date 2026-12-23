from django.db import models


class DerivationRule(models.Model):
    """Каскад параметров от выбранной модели к зависимым типам оборудования.

    Одно правило = одно назначение (плоская форма, по образцу слотовой
    системы): из ``source_type`` (поле ``source_product_field`` в
    ``source_scope``) в ``target_type.`` ``target_param``, с преобразованием
    ``transform_mode``. Несколько назначений — несколько правил.

    - ``condition`` — грамматика `when` (exact/not_exact/icontains/gte/lte/
      in/not_in/is_set + all/any). null — всегда.
    - ``source_scope`` — product (поле продукта) / global (требование сборки)
      / own (требование родителя).
    - ``transform_mode`` — copy (прямое значение) / map (словарь замены) /
      function (именованная функция). ``transform_config`` — для map — словарь,
      для function — имя функции; для copy — null.

    Примеры:
        directional-valve.pneumatic_connection_thread_id → fitting-thread-pipe.thread_id (copy)
        directional-valve.pneumatic_connection_thread_id → fitting-thread-pipe.pipe_diameter (function)
        global.ex_proof → fitting.body_material (map → нерж)
    """

    SOURCE_SCOPE_CHOICES = [
        ("product", "Поле продукта-источника"),
        ("global", "Глобальное требование сборки"),
        ("own", "Собственное требование родителя"),
    ]

    TRANSFORM_MODE_CHOICES = [
        ("copy", "Прямое значение"),
        ("map", "Словарь замены"),
        ("function", "Именованная функция"),
        ("constant", "Константа (фиксированное значение)"),
        ("switch", "Цепочка условий"),
    ]

    code = models.CharField(
        max_length=128,
        unique=True,
        blank=True,
        help_text="Автогенерируется при сохранении, если пусто: source->target:param.",
    )

    source_type = models.ForeignKey(
        "core.EquipmentType",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="derivations_from",
        help_text=(
            "Тип-источник (откуда берём значение). null — глобальное/константное "
            "правило без привязки к родителю (действует для любого источника; "
            "доступен только source_scope=global/constant)."
        ),
    )
    source_scope = models.CharField(
        max_length=16,
        choices=SOURCE_SCOPE_CHOICES,
        default="product",
        help_text=(
            "Где читается source_product_field: поле выбранного продукта, "
            "глобальное требование сборки или собственное требование родителя"
        ),
    )
    source_product_field = models.CharField(
        max_length=128,
        blank=True,
        default="",
        help_text=(
            "Путь к значению в выбранном scope (вложенные пути через __). "
            "Например, у модели PA есть поле port_size_npt — его значение "
            "пойдёт в target. Для constant/switch может быть пустым."
        ),
    )

    target_type = models.ForeignKey(
        "core.EquipmentType",
        on_delete=models.CASCADE,
        related_name="derivations_to",
        help_text="Тип-приёмник (куда пробрасываем значение)",
    )
    target_param = models.CharField(
        max_length=128,
        blank=True,
        default="",
        help_text="Имя параметра требований дочернего типа (строгий выбор из каталога)",
    )

    # Преобразование значения (одно на правило)
    transform_mode = models.CharField(
        max_length=16,
        choices=TRANSFORM_MODE_CHOICES,
        default="copy",
        help_text="copy — прямое значение; map — словарь замены; function — именованная функция",
    )
    transform_config = models.JSONField(
        null=True,
        blank=True,
        help_text=(
            'Для map — словарь замены {"G1/4": "1/4"}; '
            'для function — имя функции "thread_to_pipe_diameter"; '
            'для constant — фиксированное значение; '
            'для switch — список [{"condition": {...}, "value": ...}] '
            '(первая сработавшая ветка); для copy — null'
        ),
    )

    # Условие срабатывания (грамматика when)
    condition = models.JSONField(
        null=True,
        blank=True,
        help_text=(
            'null — срабатывает всегда. Одно условие: '
            '{"field": "actuator_variety", "operator": "exact", "value": "SR"}. '
            'Композиция: {"all": [...], "any": [...]}. Операторы: exact, '
            'not_exact, icontains, gte, lte, in, not_in, is_set, is_not_set.'
        ),
    )

    priority = models.IntegerField(
        default=0,
        help_text="Приоритет при нескольких правилах на одну пару типов",
    )
    sorting_order = models.IntegerField(
        default=0,
        help_text="Порядок сортировки правил в списке (отображение)",
    )
    composition_group = models.ForeignKey(
        "ai_assistant.CompositionGroup",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_index=True,
        related_name="derivation_rules",
        help_text=(
            "Скоуп правила на CompositionGroup. null — действует во всех группах; "
            "иначе — только когда сборка развёрнута из этой группы."
        ),
    )
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "configurator_derivation_rule"
        verbose_name = "Derivation Rule"
        verbose_name_plural = "Derivation Rules"
        ordering = ["source_type", "target_type", "priority"]

    def save(self, *args, **kwargs):
        if not self.code:
            src = self.source_type.code if self.source_type_id else "src"
            tgt = self.target_type.code if self.target_type_id else "tgt"
            base = f"{src}->{tgt}:{self.target_param or '?'}"
            self.code = base
            n = 2
            while DerivationRule.objects.filter(code=self.code).exclude(pk=self.pk).exists():
                self.code = f"{base}-{n}"
                n += 1
        super().save(*args, **kwargs)

    def __str__(self):
        return (
            f"{self.code}: "
            f"{self.source_type.code}.{self.source_product_field}"
            f" → {self.target_type.code}.{self.target_param}"
            f" ({self.transform_mode})"
        )
