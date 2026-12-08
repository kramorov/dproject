from django.db import models
from django.utils.translation import gettext_lazy as _


class AccessorySlot(models.Model):
    """Маппинг «роль аксессуара → тип оборудования» + опциональность.

    Конфигурация для разворачивания аксессуаров из структуры модели
    (`get_ports()` / `get_cable_gland_holes()`) — вместо хардкода в коде.

    Роли портов: fitting | silencer | plug.
    Отверстия под кабельный ввод: cable_gland.

    group_type:
      - required — аксессуар всегда нужен (галочка «нужно» зафиксирована);
      - optional — включён по умолчанию, но пользователь может отключить.
    """

    GROUP_TYPE_CHOICES = [
        ("required", _("Обязательный")),
        ("optional", _("Опциональный")),
    ]

    code = models.CharField(max_length=128, unique=True)
    source_type = models.ForeignKey(
        "core.EquipmentType",
        on_delete=models.CASCADE,
        related_name="accessory_slots",
        help_text="Тип оборудования, чья модель отдаёт состав (напр. directional-valve)",
    )
    role = models.CharField(
        max_length=32,
        help_text="Роль аксессуара: fitting | silencer | plug | cable_gland",
    )
    equipment_type = models.ForeignKey(
        "core.EquipmentType",
        on_delete=models.PROTECT,
        related_name="accessory_slot_targets",
        help_text="Тип оборудования для этой роли (напр. fitting-silencer)",
    )
    group_type = models.CharField(
        max_length=16,
        choices=GROUP_TYPE_CHOICES,
        default="optional",
    )
    sorting_order = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "configurator_accessory_slot"
        verbose_name = "Accessory Slot"
        verbose_name_plural = "Accessory Slots"
        ordering = ["source_type", "sorting_order", "role"]
        constraints = [
            models.UniqueConstraint(
                fields=["source_type", "role"],
                name="uq_accessory_slot_source_role",
            ),
        ]

    def __str__(self):
        return (
            f"{self.source_type.code}.{self.role}"
            f" → {self.equipment_type.code} ({self.group_type})"
        )
