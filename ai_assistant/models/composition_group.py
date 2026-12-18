# ai_assistant/models/composition_group.py
from django.db import models
from django.utils.translation import gettext_lazy as _


class CompositionGroup(models.Model):
    """Группа композиции — правило объединения типов оборудования в спецификации.

    Определяет, как EquipmentType объединяются в составе изделия:
    - required: обязательный компонент
    - optional: опциональный компонент
    - xor: ровно один из нескольких вариантов

    Поддерживает вложенность: CompositionGroup может содержать другие
    CompositionGroup (через parent self-FK).
    """

    GROUP_TYPE_CHOICES = [
        ("required", _("Обязательный")),
        ("optional", _("Опциональный")),
        ("xor", _("XOR — ровно один из")),
    ]

    name = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        verbose_name=_("Название"),
        help_text=_("Символьное обозначение группы композиции"),
    )
    code = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        verbose_name=_("Код"),
        help_text=_("Код группы композиции"),
    )
    description = models.TextField(
        blank=True,
        verbose_name=_("Описание"),
    )
    sorting_order = models.IntegerField(
        default=0,
        verbose_name=_("Порядок сортировки"),
        help_text=_("Порядок сортировки в списке"),
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name=_("Активно"),
        help_text=_("Активно свойство или нет"),
    )

    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="children",
        db_index=True,
        verbose_name=_("Родительская группа"),
        help_text=_("Родительская CompositionGroup для вложенности"),
    )


    references = models.ManyToManyField(
        "self",
        through="CompositionGroupReference",
        through_fields=("from_group", "to_group"),
        blank=True,
        symmetrical=False,
        related_name="referenced_by",
        verbose_name="Ссылки на группы",
        help_text="CompositionGroup, на которые ссылается эта группа (не вложенность)",
    )

    equipment_types = models.ManyToManyField(
        "core.EquipmentType",
        blank=True,
        related_name="composition_groups",
        verbose_name=_("Типы оборудования"),
        help_text=_("EquipmentType, входящие в эту группу"),
    )

    main_equipment_type = models.ForeignKey(
        "core.EquipmentType",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="main_composition_groups",
        verbose_name=_("Главный тип оборудования"),
        help_text=_(
            "Явно заданный главный компонент сборки (для автоназвания и «первого"
            " компонента»). Если пусто — берётся первый не-slot узел в порядке дерева."
        ),
    )

    group_type = models.CharField(
        max_length=16,
        choices=GROUP_TYPE_CHOICES,
        default="required",
        verbose_name=_("Тип группы"),
        help_text=_("required / optional / xor"),
    )

    default_global_requirements = models.JSONField(
        default=dict,
        blank=True,
        verbose_name=_("Глобальные требования по умолчанию"),
        help_text=_(
            "Дефолты глобальных требований сборки (канонические ключи exd/ip/"
            "temp_min/temp_max). Сидятся в AssemblyRequirements.global_requirements "
            "при разворачивании группы (существующие значения не перетираются)."
        ),
    )


    output_schema = models.ForeignKey(
        "JSONSchema", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="composition_groups",
        verbose_name=_("JSON Schema"),
        help_text=_("JSON-схема выходного формата для этой группы (MBOM/подбор)"),
    )

    prompt_template = models.ForeignKey(
        "AIPromptTemplate", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="composition_groups",
        verbose_name=_("Prompt Template"),
        help_text=_("Шаблон промпта для этой группы (MBOM/подбор)"),
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("Создано"))
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("Обновлено"))

    class Meta:
        db_table = "ai_composition_group"
        verbose_name = _("Composition Group")
        verbose_name_plural = _("Composition Groups")
        ordering = ["sorting_order", "name"]

    def __str__(self):
        return self.name or self.code or f"CG #{self.id}"

    def get_descendants_ids(self):
        """Получить ID всех потомков (итеративно, с защитой от циклов)."""
        seen = {self.id}
        level = list(
            CompositionGroup.objects.filter(parent_id=self.id)
            .values_list("id", flat=True)
        )
        result = []
        while level:
            next_level = []
            for child_id in level:
                if child_id in seen:
                    continue
                seen.add(child_id)
                result.append(child_id)
            if result:
                next_level = list(
                    CompositionGroup.objects.filter(parent_id__in=level)
                    .values_list("id", flat=True)
                )
            level = next_level
        return result

    def get_ancestors(self):
        """Получить всех предков (путь от корня)."""
        ancestors = []
        current = self.parent
        while current:
            ancestors.insert(0, current)
            current = current.parent
        return ancestors


class CompositionGroupReference(models.Model):
    """Ссылка одной CompositionGroup на другую (модуль) + переопределение типа.

    ``group_type=None`` — наследовать тип модуля; иначе — тип при вставке
    именно в этой ссылке (напр. модуль required сам по себе, но optional
    внутри pa-kit).
    """

    from_group = models.ForeignKey(
        "CompositionGroup",
        on_delete=models.CASCADE,
        related_name="reference_out",
        verbose_name="Группа-источник",
    )
    to_group = models.ForeignKey(
        "CompositionGroup",
        on_delete=models.CASCADE,
        related_name="reference_in",
        verbose_name="Группа-ссылка (модуль)",
    )
    group_type = models.CharField(
        max_length=16,
        choices=CompositionGroup.GROUP_TYPE_CHOICES,
        null=True,
        blank=True,
        verbose_name="Тип группы при вставке",
        help_text="None — наследовать тип модуля; иначе переопределяет тип ссылки",
    )
    sorting_order = models.IntegerField(default=0, verbose_name="Порядок сортировки")

    class Meta:
        db_table = "ai_composition_group_reference"
        verbose_name = "Ссылка CompositionGroup"
        verbose_name_plural = "Ссылки CompositionGroup"
        ordering = ["sorting_order", "to_group__sorting_order", "to_group__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["from_group", "to_group"],
                name="uq_compositiongroup_reference",
            ),
        ]

    def __str__(self):
        return f"{self.from_group} → {self.to_group}"
