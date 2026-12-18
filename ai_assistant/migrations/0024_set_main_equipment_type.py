# ai_assistant/migrations/0024_set_main_equipment_type.py
"""Проставляет main_equipment_type на китовых группах композиции.

Главный тип — «ведущее» устройство сборки, его model_code попадает в
автоназвание «{model_code} · ASM-{номер}».
"""
from django.db import migrations


def forwards(apps, schema_editor):
    CompositionGroup = apps.get_model("ai_assistant", "CompositionGroup")
    EquipmentType = apps.get_model("core", "EquipmentType")

    mapping = {
        "pa-kit": "pneumatic-actuator",
        "directional-valve-cable-glands": "directional-valve",
        "positioner-kit": "pa-posi",
    }
    name_mapping = {
        "Ручной дублер с МК": "manual-override",
    }

    for code, et_code in mapping.items():
        et = EquipmentType.objects.filter(code=et_code).first()
        if et is None:
            continue
        CompositionGroup.objects.filter(code=code, is_active=True).update(
            main_equipment_type_id=et.id
        )

    for name, et_code in name_mapping.items():
        et = EquipmentType.objects.filter(code=et_code).first()
        if et is None:
            continue
        CompositionGroup.objects.filter(name=name, is_active=True).update(
            main_equipment_type_id=et.id
        )


def backwards(apps, schema_editor):
    CompositionGroup = apps.get_model("ai_assistant", "CompositionGroup")
    CompositionGroup.objects.all().update(main_equipment_type_id=None)


class Migration(migrations.Migration):
    dependencies = [
        ("ai_assistant", "0023_compositiongroup_main_equipment_type"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
