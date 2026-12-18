"""Деактивирует легаси DerivationRule, копирующие FK-объекты вместо id.

Проблема: правила вида
    directional-valve.pneumatic_connection        -> fitting-thread-pipe.thread_type_id (copy)
    directional-valve.pneumatic_connection_thread -> fitting-*.thread_id (copy)
копировали сам объект (PneumaticConnection / ThreadSize), а не его id. При
сохранении cascade_params (JSONField) это роняло каскад с
«Object of type ... is not JSON serializable», и подбор аксессуаров
(глушители/фитинги/заглушки/КВ) ломался.

Корректные правила уже есть и используют *_id поля:
    pneumatic_connection_thread_id -> fitting-*.thread_id (copy)
    cable_gland_thread_id           -> cable-gland.thread_id (copy)
    pneumatic_connection_thread_id -> fitting-thread-pipe.pipe_diameter (function)

Команда идемпотентна: деактивирует только легаси-правила (по сигнатуре, а не по
id), поэтому безопасна для повторного запуска.

Run: python manage.py cleanup_legacy_derivation_rules
"""
from django.core.management.base import BaseCommand

from configurator.models import DerivationRule

# copy-правила с полем без суффикса _id — копируют FK-объект (не id).
LEGACY_OBJECT_FIELDS = (
    "pneumatic_connection",
    "pneumatic_connection_thread",
)


class Command(BaseCommand):
    help = "Deactivate legacy DerivationRules that copy FK objects instead of ids"

    def handle(self, *args, **options):
        qs = DerivationRule.objects.filter(
            transform_mode="copy",
            source_scope="product",
            source_product_field__in=LEGACY_OBJECT_FIELDS,
            is_active=True,
        )
        rows = list(qs)
        for r in rows:
            self.stdout.write(
                f"  - {r.code}  "
                f"({r.source_type.code if r.source_type else '?'}."
                f"{r.source_product_field} -> "
                f"{r.target_type.code if r.target_type else '?'}."
                f"{r.target_param})"
            )

        updated = qs.update(is_active=False)
        self.stdout.write(self.style.SUCCESS(f"Deactivated: {updated}"))
