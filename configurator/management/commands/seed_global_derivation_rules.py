"""Seed глобальных DerivationRule (source_type=null) из FilterDefinition.global_key.

Глобальные требования сборки (exd / ip / temp_min / temp_max) пробрасываются в
фильтр компонента явными правилами «любой источник → тип: параметр» (copy).

Заменяет прежний auto-mapping по global_key в filter_engine._build_filter_params:
теперь то, какой глобальный параметр куда идёт, видно и правится в админке/UI
Derivation Rules.

Run: python manage.py seed_global_derivation_rules
"""
from django.core.management.base import BaseCommand

from core.models import EquipmentType
from configurator.models import DerivationRule
from configurator.services.registry import get_product_model_class
from configurator.services.filter_engine import get_filter_definitions_for_model


class Command(BaseCommand):
    help = "Seed global (null-source) DerivationRule from FilterDefinition.global_key"

    def handle(self, *args, **options):
        created = 0
        updated = 0

        for et in EquipmentType.objects.filter(is_active=True).order_by('code'):
            try:
                model_class = get_product_model_class(et)
            except KeyError:
                continue

            for fd in get_filter_definitions_for_model(model_class):
                global_key = getattr(fd, 'global_key', None)
                param_name = getattr(fd, 'param_name', None)
                if not global_key or not param_name:
                    continue

                code = f"global->{et.code}:{param_name}"
                rule, was_created = DerivationRule.objects.update_or_create(
                    code=code,
                    defaults={
                        'source_type': None,
                        'source_scope': 'global',
                        'source_product_field': global_key,
                        'target_type': et,
                        'target_param': param_name,
                        'transform_mode': 'copy',
                        'priority': 0,
                        'is_active': True,
                    },
                )
                if was_created:
                    created += 1
                else:
                    updated += 1
                self.stdout.write(
                    f"  {'+' if was_created else '~'} {code} "
                    f"(global.{global_key} → {et.code}.{param_name})"
                )

        self.stdout.write(self.style.SUCCESS(
            f"Done: created={created}, updated={updated}"
        ))
