"""DerivationRule → плоская форма: transform_mode/transform_config.

Одно правило = одно назначение. Старый `assignments` (мульти-назначение)
разбирается на отдельные правила; старый `transform` конвертируется в
`transform_mode`/`transform_config`.
"""
from django.db import migrations, models


TRANSFORM_MODE_CHOICES = [
    ("copy", "Прямое значение"),
    ("map", "Словарь замены"),
    ("function", "Именованная функция"),
]


def _mode_config(spec):
    """Из value_spec старого assignments/transform → (mode, config)."""
    if not isinstance(spec, dict):
        spec = {}
    if spec.get('function'):
        return 'function', spec['function']
    if spec.get('map'):
        return 'map', spec['map']
    return 'copy', None


def migrate_flat(apps, schema_editor):
    DerivationRule = apps.get_model('configurator', 'DerivationRule')

    for rule in list(DerivationRule.objects.all()):
        assignments = rule.assignments
        if assignments and isinstance(assignments, dict) and assignments:
            # Разбор мульти-назначения на отдельные правила.
            for param, spec in assignments.items():
                mode, config = _mode_config(spec)
                source_field = (spec or {}).get('source') or rule.source_product_field
                DerivationRule.objects.create(
                    code=f"{rule.code}__{param}",
                    source_type_id=rule.source_type_id,
                    source_scope=rule.source_scope,
                    source_product_field=source_field,
                    target_type_id=rule.target_type_id,
                    target_param=param,
                    transform_mode=mode,
                    transform_config=config,
                    condition=rule.condition,
                    priority=rule.priority,
                    is_active=rule.is_active,
                )
            rule.delete()
        else:
            # Одиночное назначение: конвертируем старый transform.
            mode, config = _mode_config(rule.transform)
            rule.transform_mode = mode
            rule.transform_config = config
            rule.save(update_fields=['transform_mode', 'transform_config'])


class Migration(migrations.Migration):
    dependencies = [
        ('configurator', '0019_seed_cable_gland_thread_rule'),
    ]

    operations = [
        migrations.AddField(
            model_name='derivationrule',
            name='transform_mode',
            field=models.CharField(
                choices=TRANSFORM_MODE_CHOICES,
                default='copy',
                max_length=16,
                help_text='copy — прямое значение; map — словарь замены; function — именованная функция',
            ),
        ),
        migrations.AddField(
            model_name='derivationrule',
            name='transform_config',
            field=models.JSONField(
                blank=True,
                help_text='Для map — словарь замены {"G1/4": "1/4"}; для function — имя функции "thread_to_pipe_diameter"; для copy — null',
                null=True,
            ),
        ),
        migrations.RunPython(migrate_flat, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name='derivationrule',
            name='transform',
        ),
        migrations.RemoveField(
            model_name='derivationrule',
            name='assignments',
        ),
    ]
