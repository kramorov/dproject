"""Seed AccessorySlot для распределителя (directional-valve).

Маппинг «роль аксессуара → тип оборудования» + опциональность.
Заменяет хардкод ROLE_EQUIPMENT_TYPE в cascade.py.

Run: python manage.py seed_accessory_slots
"""
from django.core.management.base import BaseCommand

from core.models import EquipmentType
from configurator.models import AccessorySlot


class Command(BaseCommand):
    help = "Seed AccessorySlot mapping for directional-valve"

    def handle(self, *args, **options):
        try:
            dv = EquipmentType.objects.get(code="directional-valve")
        except EquipmentType.DoesNotExist:
            self.stderr.write("EquipmentType 'directional-valve' not found")
            return

        slots = [
            {
                "code": "dv-port-fitting",
                "role": "fitting",
                "equipment_type": "fitting-thread-pipe",
            },
            {
                "code": "dv-port-silencer",
                "role": "silencer",
                "equipment_type": "fitting-silencer",
            },
            {
                "code": "dv-port-plug",
                "role": "plug",
                "equipment_type": "fitting-plug",
            },
            {
                "code": "dv-cable-gland",
                "role": "cable_gland",
                "equipment_type": "cable-gland",
            },
        ]

        for sd in slots:
            try:
                target = EquipmentType.objects.get(code=sd["equipment_type"])
            except EquipmentType.DoesNotExist:
                self.stderr.write(
                    f"EquipmentType '{sd['equipment_type']}' not found — skip {sd['code']}"
                )
                continue

            slot, created = AccessorySlot.objects.update_or_create(
                source_type=dv,
                role=sd["role"],
                defaults={
                    "code": sd["code"],
                    "equipment_type": target,
                    "group_type": "optional",
                    "is_active": True,
                },
            )
            verb = "Created" if created else "Updated"
            self.stdout.write(f"  {verb} AccessorySlot: {slot}")

        self.stdout.write(self.style.SUCCESS("Done"))
