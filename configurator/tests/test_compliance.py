"""Тесты «Анализа соответствия», расчёта цены и удаления сборок.

Запуск: python configurator/tests/runtests.py [-v]
"""
import os
import sys
import unittest

if not os.environ.get('DJANGO_SETTINGS_MODULE'):
    _PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    sys.path.insert(0, _PROJECT_ROOT)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'djangoProject1.settings')
    import django
    django.setup()

from django.db import transaction

from ai_assistant.models import CompositionGroup
from assemblies.models import AssemblyRequirements, ComponentRequirement
from assemblies.services.delete import delete_assemblies
from assemblies.services.price import build_assembly_price
from core.models import EquipmentType
from configurator.services.compliance import (
    _eval_numeric,
    _eval_material,
    _source_label,
    build_assembly_compliance,
    build_component_compliance,
)


class _ComplianceBase(unittest.TestCase):
    def setUp(self):
        self.cg = CompositionGroup.objects.first()
        self._tx = transaction.atomic()
        self._tx.__enter__()
        self.assemblies = []

    def tearDown(self):
        transaction.set_rollback(True)
        self._tx.__exit__(None, None, None)

    def _assembly(self):
        a = AssemblyRequirements.objects.create(
            composition_group=self.cg, name='__compliance_test', status='draft',
        )
        self.assemblies.append(a)
        return a


class NumericDirectionTest(unittest.TestCase):
    def test_temp_min_le(self):
        a, r = _eval_numeric(-60, -196, le=True)
        self.assertEqual(a, 'compatible')
        self.assertIn('-196', r)

        a, _ = _eval_numeric(-60, -60, le=True)
        self.assertEqual(a, 'exact')

        a, _ = _eval_numeric(-60, -20, le=True)
        self.assertEqual(a, 'mismatch')

    def test_temp_max_ge(self):
        a, _ = _eval_numeric(80, 100, le=False)
        self.assertEqual(a, 'compatible')
        a, _ = _eval_numeric(80, 60, le=False)
        self.assertEqual(a, 'mismatch')


class MaterialRankTest(unittest.TestCase):
    def _fd(self, model_field='body_material_id', param_name='body_material_id'):
        class FD:
            filter_type = None
            source_model = None
        fd = FD()
        fd.model_field = model_field
        fd.param_name = param_name
        # FilterType.EXACT
        from core.models.filter_definition import FilterType
        fd.filter_type = FilterType.EXACT
        return fd

    def test_stainless_better_than_steel(self):
        # Коды MaterialGeneral: stainless-steel (5) vs steel (4)
        from materials.models import MaterialGeneral
        ss = MaterialGeneral.objects.filter(code='stainless-steel').first()
        st = MaterialGeneral.objects.filter(code='steel').first()
        if not ss or not st:
            self.skipTest('нет MaterialGeneral steel/stainless-steel')
        fd = self._fd()
        result = _eval_material(fd, st.pk, ss, {str(st.pk): 'Сталь'})
        self.assertEqual(result[0], 'compatible')

    def test_aluminium_worse_than_steel(self):
        from materials.models import MaterialGeneral
        al = MaterialGeneral.objects.filter(code__icontains='alum').first()
        st = MaterialGeneral.objects.filter(code='steel').first()
        if not al or not st:
            self.skipTest('нет MaterialGeneral aluminium/steel')
        fd = self._fd()
        result = _eval_material(fd, st.pk, al, {str(st.pk): 'Сталь'})
        self.assertEqual(result[0], 'mismatch')


class ComplianceBranchTest(_ComplianceBase):
    def test_generic_component_rows(self):
        # Берём любую сборку с выбранным компонентом (или создаём минимальную).
        et = EquipmentType.objects.filter(code='directional-valve').first()
        if not et:
            self.skipTest('нет equipment_type directional-valve')
        a = self._assembly()
        cr = ComponentRequirement.objects.create(
            assembly=a, equipment_type=et, status='requirements_filled',
            own_requirements={'ip_id': 5},
        )
        rows = build_component_compliance(cr)
        # пусто, если нет фильтров/значений — главное, что не падает
        self.assertIsInstance(rows, list)

    def test_pa_branch_returns_rows(self):
        from pneumatic_actuators.models import PneumaticActuatorCatalogItem
        et = EquipmentType.objects.filter(code='pneumatic-actuator').first()
        ci = PneumaticActuatorCatalogItem.objects.select_related('sku').filter(sku__isnull=False).first()
        if not et or not ci:
            self.skipTest('нет PA-данных')
        a = self._assembly()
        cr = ComponentRequirement.objects.create(
            assembly=a, equipment_type=et, status='selected',
            selected_sku=ci.sku,
            selected_product_specs={
                'id': ci.sku_id,
                'body_id': ci.body_id,
                'variety': ci.pneumatic_actuator_variety.code if ci.pneumatic_actuator_variety else None,
                'code': ci.code,
            },
            own_requirements={
                'torque_without_safety': 100,
                'safety_factor': 1.5,
                'air_pressure_id': 13,
                'actuator_variety_id': ci.pneumatic_actuator_variety_id,
            },
        )
        rows = build_component_compliance(cr)
        names = {r['param_name'] for r in rows}
        self.assertIn('torque_without_safety', names)
        self.assertIn('actuator_variety_id', names)
        self.assertTrue(any(r['assessment'] in ('exact', 'compatible', 'mismatch') for r in rows))

    def test_component_requires_bulk_delete(self):
        a = self._assembly()
        res = delete_assemblies([a.id])
        self.assertEqual(res, {'deleted': 1})
        self.assertFalse(AssemblyRequirements.objects.filter(pk=a.id).exists())
        self.assemblies.remove(a)


class PriceServiceTest(_ComplianceBase):
    def test_price_on_empty_assembly(self):
        a = self._assembly()
        data = build_assembly_price(a)
        self.assertEqual(data['assembly_id'], a.id)
        self.assertEqual(data['items'], [])
        self.assertEqual(data['total'], 0.0)


class SourceLabelTest(unittest.TestCase):
    def test_derivation_uses_parent_code(self):
        self.assertEqual(
            _source_label('derivation', {'parent_code': 'SV-A-P521-FG12P2-T53-C3H-24VDC-Exia'}),
            'Из параметров SV-A-P521-FG12P2-T53-C3H-24VDC-Exia',
        )

    def test_derivation_without_code_falls_back(self):
        self.assertEqual(_source_label('derivation', {}), 'Из параметров родителя')

    def test_other_sources_unchanged(self):
        self.assertEqual(_source_label('own', {}), 'Фильтр компонента')
        self.assertEqual(_source_label('global', {}), 'Глобальные требования')


def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite()
    for tc in (
        NumericDirectionTest, MaterialRankTest, ComplianceBranchTest, PriceServiceTest,
        SourceLabelTest,
    ):
        suite.addTests(loader.loadTestsFromTestCase(tc))
    return suite
