from django.db import models


class DerivationRule(models.Model):
    """Каскад параметров от выбранной модели к зависимым типам оборудования.

    Срабатывает после выбора продукта в родительском компоненте (или по
    глобальным/собственным требованиям) и записывает значения в параметры
    требований дочернего типа.

    Единый механизм `condition + assignments`:

    - ``condition`` — полноценная грамматика `when` (операторы exact/not_exact/
      icontains/gte/lte/in/not_in/is_set + композиция all/any). null — всегда.
    - ``source_scope`` — откуда берём значение: поле продукта (`product`),
      глобальное требование сборки (`global`) или собственное требование
      родительского компонента (`own`).
    - ``source_product_field`` — путь к значению в выбранном scope.
    - ``assignments`` — мульти-назначение: {target_param: value_spec}.
      value_spec: ``{"source": "<field>"}`` (переопределить поле), ``{"map": {...}}``
      (маппинг), ``{"function": "<name>"}`` (именованная функция). Значения
      берутся ТОЛЬКО из БД (FK/функция/маппинг), без литералов в коде.

    Примеры:
        actuator.port_size_npt → solenoid.connection_size
        actuator.thread_size → cable_gland.thread_size
        global.ex_proof (is_set) → fitting.body_material (map → нерж)
    """

    SOURCE_SCOPE_CHOICES = [
        ("product", "Поле выбранного продукта"),
        ("global", "Глобальное требование сборки"),
        ("own", "Собственное требование компонента"),
    ]

    code = models.CharField(max_length=128, unique=True)

    source_type = models.ForeignKey(
        "core.EquipmentType",
        on_delete=models.CASCADE,
        related_name="derivations_from",
        help_text="Тип-источник (откуда берём значение)",
    )
    source_scope = models.CharField(
        max_length=16,
        choices=SOURCE_SCOPE_CHOICES,
        default="product",
        help_text=(
            "Где читается source_product_field: поле выбранного продукта, "
            "глобальное требование сборки или собственное требование компонента"
        ),
    )
    source_product_field = models.CharField(
        max_length=128,
        help_text=(
            "Путь к значению в выбранном scope (вложенные пути через __). "
            "Например, у модели PA есть поле port_size_npt — его значение "
            "пойдёт в target"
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
        help_text=(
            "Имя параметра требований дочернего типа (одиночное назначение; "
            "пусто, если используется assignments)"
        ),
    )

    # Трансформация значения (для одиночного назначения target_param)
    transform = models.JSONField(
        null=True,
        blank=True,
        help_text=(
            'null — прямое присваивание. '
            '{"map": {"G1/4": "1/4", "G1/2": "1/2"}} — словарь замены'
        ),
    )

    # Мульти-назначение: {target_param: value_spec}
    assignments = models.JSONField(
        null=True,
        blank=True,
        help_text=(
            'Мульти-назначение в пределах target_type: '
            '{"target_param": value_spec}. value_spec: '
            '{"source": "<field>"} — переопределить поле источника; '
            '{"map": {...}} — маппинг значения; '
            '{"function": "<name>"} — именованная функция. '
            'Если задано — target_param/transform игнорируются.'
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
            'not_exact, icontains, gte, lte, in, not_in, is_set.'
        ),
    )

    priority = models.IntegerField(
        default=0,
        help_text="Приоритет при нескольких правилах на одну пару типов",
    )
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "configurator_derivation_rule"
        verbose_name = "Derivation Rule"
        verbose_name_plural = "Derivation Rules"
        ordering = ["source_type", "target_type", "priority"]

    def __str__(self):
        if self.assignments:
            targets = ",".join(self.assignments.keys())
        else:
            targets = self.target_param
        return (
            f"{self.code}: "
            f"{self.source_type.code}.{self.source_product_field}"
            f" → {self.target_type.code}.{targets}"
        )
