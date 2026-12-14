"""Seed DerivationRule для резьбы отверстий КВ → кабельные вводы.

Резьба отверстий КВ модели (напр. DirectionValve.cable_gland_thread_id) — одна
на все отверстия; разворачивается в N вводов ради количества. Пробрасывается
в кабельный ввод: thread_id — прямая копия источника.
"""
from django.db import migrations


def seed(apps, schema_editor):
    EquipmentType = apps.get_model('core', 'EquipmentType')
    DerivationRule = apps.get_model('configurator', 'DerivationRule')

    src = EquipmentType.objects.filter(code='directional-valve').first()
    tgt = EquipmentType.objects.filter(code='cable-gland').first()
    if src is None or tgt is None:
        return

    DerivationRule.objects.update_or_create(
        code='dv-thread-to-cable-gland',
        defaults={
            'source_type_id': src.id,
            'source_scope': 'product',
            'source_product_field': 'cable_gland_thread_id',
            'target_type_id': tgt.id,
            'assignments': {
                'thread_id': {'source': 'cable_gland_thread_id'},
            },
            'priority': 10,
            'is_active': True,
        },
    )


def unseed(apps, schema_editor):
    DerivationRule = apps.get_model('configurator', 'DerivationRule')
    DerivationRule.objects.filter(code='dv-thread-to-cable-gland').delete()


class Migration(migrations.Migration):
    dependencies = [
        ('configurator', '0018_seed_derivation_rules_thread'),
    ]

    operations = [
        migrations.RunPython(seed, unseed),
    ]
