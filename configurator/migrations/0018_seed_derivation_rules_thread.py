"""Seed DerivationRule для резьбы распределителя → фитинги.

Резьба портов распределителя (DirectionValve.pneumatic_connection_thread) —
одно значение на все порты. Пробрасывается в фитинги:
  - thread_id      — прямая копия (источник pneumatic_connection_thread_id);
  - pipe_diameter  — производная функция thread_to_pipe_diameter
                     (<= 1/4" → 8 мм, > 1/4" → 10 мм).

Кабельные вводы остаются структурными (резьба на отверстие — per-hole),
поэтому для них правила не создаются.
"""
from django.db import migrations


def seed(apps, schema_editor):
    EquipmentType = apps.get_model('core', 'EquipmentType')
    DerivationRule = apps.get_model('configurator', 'DerivationRule')

    def et(code):
        return EquipmentType.objects.filter(code=code).first()

    src = et('directional-valve')
    if src is None:
        return

    rules = [
        {
            'code': 'dv-thread-to-fitting-pipe',
            'target': 'fitting-thread-pipe',
            'assignments': {
                'thread_id': {'source': 'pneumatic_connection_thread_id'},
                'pipe_diameter': {
                    'function': 'thread_to_pipe_diameter',
                },
            },
        },
        {
            'code': 'dv-thread-to-fitting-silencer',
            'target': 'fitting-silencer',
            'assignments': {
                'thread_id': {'source': 'pneumatic_connection_thread_id'},
            },
        },
        {
            'code': 'dv-thread-to-fitting-plug',
            'target': 'fitting-plug',
            'assignments': {
                'thread_id': {'source': 'pneumatic_connection_thread_id'},
            },
        },
    ]

    for r in rules:
        tgt = et(r['target'])
        if tgt is None:
            continue
        DerivationRule.objects.update_or_create(
            code=r['code'],
            defaults={
                'source_type_id': src.id,
                'source_scope': 'product',
                'source_product_field': 'pneumatic_connection_thread_id',
                'target_type_id': tgt.id,
                'assignments': r['assignments'],
                'priority': 10,
                'is_active': True,
            },
        )


def unseed(apps, schema_editor):
    DerivationRule = apps.get_model('configurator', 'DerivationRule')
    DerivationRule.objects.filter(
        code__startswith='dv-thread-to-fitting-',
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('configurator', '0017_derivationrule_assignments_and_more'),
    ]

    operations = [
        migrations.RunPython(seed, unseed),
    ]
