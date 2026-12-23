"""
configurator/tests/test_services.py

Тесты сервисов configurator на копии боевой базы.
БЕЗ Django TestCase — избегаем конфликтов с тестовой БД.

Запуск:
    python configurator/tests/runtests.py -v
"""
import os
import sys
import unittest

# ── Django setup (один раз, в runtests.py) ──
if not os.environ.get('DJANGO_SETTINGS_MODULE'):
    _PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    sys.path.insert(0, _PROJECT_ROOT)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'djangoProject1.settings')
    import django
    django.setup()

from core.models import EquipmentType
from ai_assistant.models import CompositionGroup
from assemblies.models import AssemblyRequirements, ComponentRequirement
from sku.models import SKU
from configurator.models import (
    ParameterRule,
    DerivationRule,
)
from configurator.services.registry import (
    get_product_model_class,
    PRODUCT_MODEL_REGISTRY,
)
from configurator.services.expander import expand_composition_group
from configurator.services.resolver import (
    resolve_effective_requirements,
    resolve_all_components,
)
from configurator.services.filter_engine import (
    filter_by_requirements,
    select_product,
)
from configurator.services.cascade import (
    cascade_after_select,
    resolve_derivation_params,
    recompute_all_derivations,
)


# ═══════════════════════════════════════════════════════════════════
# 1. Registry
# ═══════════════════════════════════════════════════════════════════

class RegistryTest(unittest.TestCase):
    """Тесты реестра EquipmentType → Model."""

    def test_all_registered_types_resolve(self):
        for code in PRODUCT_MODEL_REGISTRY:
            model_class = get_product_model_class(code)
            self.assertIsNotNone(model_class, f"Model for '{code}' is None")

    def test_lsb_resolves_to_limitswitchbox(self):
        from pa_controls.models import LimitSwitchBox
        self.assertEqual(get_product_model_class('lsb'), LimitSwitchBox)

    def test_manual_override_resolves_to_gearbox(self):
        from gearbox.models.gearbox import GearBox
        self.assertEqual(get_product_model_class('manual-override'), GearBox)

    def test_unregistered_raises_keyerror(self):
        with self.assertRaises(KeyError):
            get_product_model_class('nonexistent-type')

    def test_equipment_type_instance_resolves(self):
        et = EquipmentType.objects.get(code='lsb')
        self.assertIsNotNone(get_product_model_class(et))

    def test_cache_returns_same_instance(self):
        m1 = get_product_model_class('lsb')
        m2 = get_product_model_class('lsb')
        self.assertIs(m1, m2)


# ═══════════════════════════════════════════════════════════════════
# 2. Expander
# ═══════════════════════════════════════════════════════════════════

class ExpanderTest(unittest.TestCase):
    """Тесты expand_composition_group()."""

    def setUp(self):
        self.cg_pa_kit = CompositionGroup.objects.get(code='pa-kit', is_active=True)
        self.assemblies = []  # для cleanup

    def tearDown(self):
        for a in self.assemblies:
            try:
                a.delete()
            except Exception:
                pass

    def _make_assembly(self):
        a = AssemblyRequirements.objects.create(
            composition_group=self.cg_pa_kit, status='draft',
        )
        self.assemblies.append(a)
        return a

    def test_expand_pa_kit_creates_components(self):
        assembly = self._make_assembly()
        created = expand_composition_group(assembly)
        self.assertGreater(len(created), 0)
        self.assertEqual(assembly.components.count(), len(created))

    def test_expand_sets_equipment_type(self):
        assembly = self._make_assembly()
        expand_composition_group(assembly)
        for cr in assembly.components.all():
            self.assertTrue(
                cr.equipment_type is not None or cr.composition_group_node is not None,
                f"CR #{cr.id} p={cr.path} has no ET and no CG node",
            )

    def test_expand_creates_tree_structure(self):
        assembly = self._make_assembly()
        expand_composition_group(assembly)
        roots = assembly.components.filter(parent__isnull=True)
        self.assertGreater(roots.count(), 0)
        children = assembly.components.filter(parent__isnull=False)
        if children.exists():
            sample = children.first()
            self.assertIsNotNone(sample.parent)
            self.assertGreater(sample.level, sample.parent.level)

    def test_expand_replaces_existing_components(self):
        assembly = self._make_assembly()
        first = expand_composition_group(assembly)
        first_ids = {cr.id for cr in first}
        second = expand_composition_group(assembly)
        second_ids = {cr.id for cr in second}
        self.assertFalse(first_ids & second_ids)

    def test_expand_virtual_nodes(self):
        assembly = self._make_assembly()
        expand_composition_group(assembly)
        virtual = assembly.components.filter(equipment_type__isnull=True)
        if virtual.exists():
            vn = virtual.first()
            self.assertIsNotNone(vn.composition_group_node)


# ═══════════════════════════════════════════════════════════════════
# 3. Resolver
# ═══════════════════════════════════════════════════════════════════

class ResolverTest(unittest.TestCase):
    """Тесты resolve_effective_requirements."""

    def setUp(self):
        self.cg = CompositionGroup.objects.get(code='pa-kit', is_active=True)
        self.assembly = AssemblyRequirements.objects.create(
            composition_group=self.cg,
            global_requirements={'temp_min': -40, 'temp_max': 60, 'exd': 'Exd'},
            status='draft',
        )
        expand_composition_group(self.assembly)

    def tearDown(self):
        try:
            self.assembly.delete()
        except Exception:
            pass

    def test_resolve_without_rules(self):
        cr = self.assembly.components.filter(equipment_type__isnull=False).first()
        if not cr:
            self.skipTest("No component with equipment_type")
        cr.own_requirements = {'ip_id': 5, 'work_temp_min': -20}
        cr.save()
        result = resolve_effective_requirements(cr)
        self.assertIsInstance(result, dict)
        self.assertGreater(len(result), 0)

    def test_key_translation(self):
        et = EquipmentType.objects.get(code='lsb')
        cr = ComponentRequirement.objects.create(
            assembly=self.assembly, equipment_type=et,
            path='999', level=1, order=999,
            own_requirements={'ip_id': 5, 'sensor_variety_id': 1},
        )
        try:
            result = resolve_effective_requirements(cr)
            self.assertIsInstance(result, dict)
            # field_path translation works: ip_id → ip
            self.assertIn('ip', result)
            self.assertEqual(result['ip'], 5)
        finally:
            cr.delete()

    def test_cascade_params_added(self):
        et = EquipmentType.objects.get(code='lsb')
        cr = ComponentRequirement.objects.create(
            assembly=self.assembly, equipment_type=et,
            path='998', level=1, order=998,
            cascade_params={'connection_size': 'G1/4'},
        )
        try:
            result = resolve_effective_requirements(cr)
            self.assertIn('connection_size', result)
            self.assertEqual(result['connection_size'], 'G1/4')
        finally:
            cr.delete()

    def test_skip_no_equipment_type(self):
        cr = ComponentRequirement.objects.create(
            assembly=self.assembly, equipment_type=None,
            path='997', level=1, order=997,
        )
        try:
            result = resolve_effective_requirements(cr)
            self.assertEqual(result, {})
        finally:
            cr.delete()

    def test_resolve_all(self):
        self.assembly.global_requirements = {'temp_min': -60, 'pressure': 10}
        self.assembly.save()
        resolve_all_components(self.assembly)
        for cr in self.assembly.components.filter(equipment_type__isnull=False):
            self.assertIsNotNone(cr.effective_requirements,
                                 f"CR #{cr.id} should have effective_requirements")


# ═══════════════════════════════════════════════════════════════════
# 4. FilterEngine
# ═══════════════════════════════════════════════════════════════════

class FilterEngineTest(unittest.TestCase):
    """Тесты filter_by_requirements и select_product."""

    def setUp(self):
        self.lsb_et = EquipmentType.objects.get(code='lsb')
        self.cg = CompositionGroup.objects.get(code='pa-kit', is_active=True)
        self.assembly = AssemblyRequirements.objects.create(
            composition_group=self.cg, status='draft',
        )
        self.cr = ComponentRequirement.objects.create(
            assembly=self.assembly, equipment_type=self.lsb_et,
            path='1', level=1, order=1,
            own_requirements={'ip_id': 5, 'work_temp_min': -20},
        )

    def tearDown(self):
        try:
            self.assembly.delete()
        except Exception:
            pass

    def test_filter_returns_candidates(self):
        resolve_effective_requirements(self.cr)
        result = filter_by_requirements(self.cr)
        self.assertIn('candidates', result)
        self.assertIsInstance(result['candidates'], list)
        self.assertGreater(result['total'], 0, "Should find at least some LSB models")

    def test_filter_empty_effective(self):
        # Новый контракт: подбор идёт по own/global/cascade, а не по
        # effective_requirements. Пустые требования → пустой результат.
        self.cr.own_requirements = {}
        self.cr.cascade_params = None
        self.cr.save()
        result = filter_by_requirements(self.cr)
        self.assertEqual(result['total'], 0)

    def test_filter_does_not_store_results(self):
        # Новый дизайн: кандидаты не хранятся в БД, только возвращаются
        # вызывающему (живут в памяти фронта до выбора).
        resolve_effective_requirements(self.cr)
        result = filter_by_requirements(self.cr)
        self.cr.refresh_from_db()
        self.assertEqual(self.cr.status, 'pending')
        self.assertIn('candidates', result)
        self.assertFalse(hasattr(self.cr, 'filter_results'))

    def test_select_product(self):
        resolve_effective_requirements(self.cr)
        fr = filter_by_requirements(self.cr)
        if not fr['candidates']:
            self.skipTest("No candidates to select")
        first_id = fr['candidates'][0]['id']
        specs = select_product(self.cr, first_id)
        self.assertIsNotNone(specs)
        self.cr.refresh_from_db()
        self.assertEqual(self.cr.status, 'selected')

    def test_select_nonexistent(self):
        self.assertEqual(select_product(self.cr, 99999999), {})

    def test_candidates_have_required_fields(self):
        resolve_effective_requirements(self.cr)
        fr = filter_by_requirements(self.cr)
        for c in fr['candidates']:
            self.assertIn('id', c)
            self.assertIn('name', c)

    def test_multiple_hard_params(self):
        self.cr.own_requirements = {'ip_id': 5, 'sensor_variety_id': 1}
        self.cr.save()
        resolve_effective_requirements(self.cr)
        result = filter_by_requirements(self.cr)
        self.assertGreaterEqual(result['total'], 0)

    def test_relaxation(self):
        self.cr.own_requirements = {'ip_id': 5, 'work_temp_min': -500}
        self.cr.save()
        resolve_effective_requirements(self.cr)
        result = filter_by_requirements(self.cr)
        # Каталожный механизм релаксацию не делает — жёсткий фильтр.
        self.assertFalse(result['relaxed'])

    def test_global_rules_apply(self):
        """Глобальные требования (ip/temp) доходят до фильтра через явные
        null-source DerivationRule (source_type=null, scope=global), а не через
        FilterDefinition.global_key."""
        from params.models import IpOption
        from configurator.services.filter_engine import _build_filter_params

        ip = IpOption.objects.filter(is_active=True).first()
        if not ip:
            self.skipTest("No IpOption in DB")

        self.assembly.global_requirements = {
            'ip': ip.id, 'temp_min': -40, 'temp_max': 60,
        }
        self.assembly.save()
        self.cr.own_requirements = {}
        self.cr.cascade_params = None
        self.cr.save()

        params = _build_filter_params(self.cr)

        self.assertEqual(params.get('ip_id'), ip.id)
        self.assertEqual(params.get('work_temp_min'), -40)
        self.assertEqual(params.get('work_temp_max'), 60)


# ═══════════════════════════════════════════════════════════════════
# 5. Cascade
# ═══════════════════════════════════════════════════════════════════

class CascadeTest(unittest.TestCase):
    """Тесты cascade_after_select."""

    def setUp(self):
        self.lsb_et = EquipmentType.objects.get(code='lsb')
        self.cg_et = EquipmentType.objects.get(code='cable-gland')
        self.cg = CompositionGroup.objects.get(code='pa-kit', is_active=True)
        self.assembly = AssemblyRequirements.objects.create(
            composition_group=self.cg, status='draft',
        )
        self.sku, _ = SKU.objects.get_or_create(
            code='test-cascade-sku', defaults={'name': 'Test Cascade SKU'}
        )
        self._cleanup_rules = []

    def tearDown(self):
        for rule in self._cleanup_rules:
            try:
                rule.delete()
            except Exception:
                pass
        try:
            self.assembly.delete()
        except Exception:
            pass

    def _make_rule(self, **kwargs):
        rule = DerivationRule.objects.create(is_active=True, **kwargs)
        self._cleanup_rules.append(rule)
        return rule

    def test_no_selection_returns_empty(self):
        cr = ComponentRequirement.objects.create(
            assembly=self.assembly, equipment_type=self.lsb_et,
            path='1', level=1, order=1,
        )
        result = cascade_after_select(cr)
        self.assertEqual(result, {
            'derived_params': {}, 'fittings_created': 0, 'accessories_created': 0,
        })

    def test_no_rules_returns_empty(self):
        cr = ComponentRequirement.objects.create(
            assembly=self.assembly, equipment_type=self.lsb_et,
            path='1', level=1, order=1,
            selected_sku=self.sku,
            selected_product_specs={'name': 'Test'},
        )
        result = cascade_after_select(cr)
        self.assertEqual(result['derived_params'], {})

    def test_derivation_rule_cascade(self):
        rule = self._make_rule(
            code='test-cascade-1',
            source_type=self.lsb_et,
            source_product_field='name',
            target_type=self.cg_et,
            target_param='thread_size',
        )
        parent = ComponentRequirement.objects.create(
            assembly=self.assembly, equipment_type=self.lsb_et,
            path='1', level=1, order=1,
            selected_sku=self.sku,
            selected_product_specs={'name': 'LSB-Test'},
        )
        child = ComponentRequirement.objects.create(
            assembly=self.assembly, equipment_type=self.cg_et,
            parent=parent, path='1/1', level=2, order=2, status='pending',
        )
        result = cascade_after_select(parent)
        self.assertIn(child.id, result['derived_params'])
        child.refresh_from_db()
        self.assertEqual(child.cascade_params.get('thread_size'), 'LSB-Test')

    def test_condition_respected(self):
        self._make_rule(
            code='test-cascade-2',
            source_type=self.lsb_et,
            source_product_field='name',
            target_type=self.cg_et,
            target_param='thread_size',
            condition={'field': 'name', 'value': 'SPECIAL'},
        )
        parent = ComponentRequirement.objects.create(
            assembly=self.assembly, equipment_type=self.lsb_et,
            path='1', level=1, order=1,
            selected_sku=self.sku,
            selected_product_specs={'name': 'ORDINARY'},
        )
        ComponentRequirement.objects.create(
            assembly=self.assembly, equipment_type=self.cg_et,
            parent=parent, path='1/1', level=2, order=2, status='pending',
        )
        result = cascade_after_select(parent)
        self.assertEqual(result['derived_params'], {})

    def test_transform_applied(self):
        self._make_rule(
            code='test-cascade-3',
            source_type=self.lsb_et,
            source_product_field='name',
            target_type=self.cg_et,
            target_param='thread_size',
            transform_mode='map', transform_config={'G1/4': '1/4'},
        )
        parent = ComponentRequirement.objects.create(
            assembly=self.assembly, equipment_type=self.lsb_et,
            path='1', level=1, order=1,
            selected_sku=self.sku,
            selected_product_specs={'name': 'G1/4'},
        )
        child = ComponentRequirement.objects.create(
            assembly=self.assembly, equipment_type=self.cg_et,
            parent=parent, path='1/1', level=2, order=2, status='pending',
        )
        cascade_after_select(parent)
        child.refresh_from_db()
        self.assertEqual(child.cascade_params.get('thread_size'), '1/4')

    # ── Accessory structure (composite-selection.md п.1) ──

    def _make_dv_parent(self, dv):
        dv_et = EquipmentType.objects.get(code='directional-valve')
        return ComponentRequirement.objects.create(
            assembly=self.assembly, equipment_type=dv_et,
            path='20', level=1, order=20,
        )

    def _instances_under(self, parent):
        """Конкретные аксессуары (порты/отверстия), вложенные в слоты parent."""
        slots = parent.children.filter(accessory_meta__kind='slot')
        return ComponentRequirement.objects.filter(
            parent__in=slots,
            accessory_meta__kind__in=['port', 'cable_gland'],
        )

    def test_accessory_structure_from_ports(self):
        from solenoid_valves.models import DirectionValve
        dv = DirectionValve.objects.filter(
            is_active=True, function__isnull=False,
        ).first()
        if not dv:
            self.skipTest("No DirectionValve with function in DB")

        parent = self._make_dv_parent(dv)
        specs = select_product(parent, dv.id)
        self.assertTrue(specs, "select_product should return specs for DirectionValve")

        result = cascade_after_select(parent)
        self.assertGreater(result['accessories_created'], 0)

        slots = parent.children.filter(accessory_meta__kind='slot')
        instances = self._instances_under(parent)
        self.assertEqual(instances.count(), result['accessories_created'])
        self.assertGreater(slots.count(), 0)

        codes = {c.equipment_type.code for c in instances}
        self.assertTrue(
            codes.issubset({
                'fitting-thread-pipe', 'fitting-silencer',
                'fitting-plug', 'cable-gland',
            }),
            f"Unexpected accessory codes: {codes}",
        )
        for c in instances:
            self.assertIn('thread_id', (c.cascade_params or {}))
            self.assertTrue(c.accessory_meta.get('purpose'))
        for s in slots:
            self.assertEqual(s.accessory_meta.get('kind'), 'slot')
            self.assertIn(s.accessory_meta.get('group_type'), ['required', 'optional'])

    def test_accessory_thread_derivation(self):
        from solenoid_valves.models import DirectionValve
        dv = DirectionValve.objects.filter(
            is_active=True, function__isnull=False,
            pneumatic_connection_thread__isnull=False,
        ).first()
        if not dv:
            self.skipTest("No DirectionValve with function + port thread in DB")

        parent = self._make_dv_parent(dv)
        select_product(parent, dv.id)
        cascade_after_select(parent)

        instances = self._instances_under(parent)
        fitting = instances.filter(equipment_type__code='fitting-thread-pipe').first()
        if fitting:
            self.assertEqual(
                fitting.cascade_params.get('thread_id'),
                dv.pneumatic_connection_thread_id,
            )
            self.assertIn(fitting.cascade_params.get('pipe_diameter'), (8, 10))

        gland = instances.filter(equipment_type__code='cable-gland').first()
        if gland:
            self.assertIn('thread_id', (gland.cascade_params or {}))
            self.assertNotIn('pipe_diameter', (gland.cascade_params or {}))

    def test_accessory_structure_idempotent(self):
        from solenoid_valves.models import DirectionValve
        dv = DirectionValve.objects.filter(
            is_active=True, function__isnull=False,
        ).first()
        if not dv:
            self.skipTest("No DirectionValve with function in DB")

        parent = self._make_dv_parent(dv)
        select_product(parent, dv.id)
        first = cascade_after_select(parent)
        second = cascade_after_select(parent)
        self.assertEqual(first['accessories_created'], second['accessories_created'])
        self.assertEqual(
            self._instances_under(parent).count(),
            first['accessories_created'],
        )

    def test_accessory_structure_cable_glands(self):
        from solenoid_valves.models import DirectionValve
        dv = DirectionValve.objects.filter(
            is_active=True, function__isnull=False, cable_glands_holes__isnull=False,
        ).first()
        if not dv:
            self.skipTest("No DirectionValve with cable gland holes in DB")

        parent = self._make_dv_parent(dv)
        select_product(parent, dv.id)
        result = cascade_after_select(parent)
        instances = self._instances_under(parent)
        kinds = {c.accessory_meta.get('kind') for c in instances}
        self.assertIn('cable_gland', kinds, f"kinds={kinds}, result={result}")

    def test_accessory_structure_replaces_static_slots(self):
        from solenoid_valves.models import DirectionValve
        from ai_assistant.models import CompositionGroup
        dv = DirectionValve.objects.filter(
            is_active=True, function__isnull=False,
        ).first()
        if not dv:
            self.skipTest("No DirectionValve with function in DB")
        cg = CompositionGroup.objects.filter(
            code='directional-valve-cable-glands', is_active=True,
        ).first()
        if not cg:
            self.skipTest("No directional-valve-cable-glands CompositionGroup in DB")

        a = AssemblyRequirements.objects.create(composition_group=cg, status='draft')
        try:
            expand_composition_group(a)
            dv_cr = a.components.filter(equipment_type__code='directional-valve').first()
            self.assertIsNotNone(dv_cr)

            # статичные слоты есть до выбора
            self.assertTrue(dv_cr.children.filter(
                composition_group_node__isnull=False, equipment_type__code='fitting-thread-pipe',
            ).exists())
            self.assertTrue(dv_cr.children.filter(
                composition_group_node__isnull=False, equipment_type__code='cable-gland',
            ).exists())
            self.assertTrue(dv_cr.children.filter(
                composition_group_node__isnull=False, equipment_type__code='mk-directional-valve-pa',
            ).exists())

            select_product(dv_cr, dv.id)
            result = cascade_after_select(dv_cr)

            # производные статичные слоты заменены динамическими слотами
            self.assertFalse(dv_cr.children.filter(
                composition_group_node__isnull=False, equipment_type__code='fitting-thread-pipe',
            ).exists())
            self.assertFalse(dv_cr.children.filter(
                composition_group_node__isnull=False, equipment_type__code='cable-gland',
            ).exists())
            # фиксированный mk остаётся статичным
            self.assertTrue(dv_cr.children.filter(
                composition_group_node__isnull=False, equipment_type__code='mk-directional-valve-pa',
            ).exists())

            # конкретные аксессуары вложены в слоты, а не напрямую в распределитель
            self.assertFalse(dv_cr.children.filter(
                accessory_meta__kind__in=['port', 'cable_gland'],
            ).exists())
            self.assertGreater(result['accessories_created'], 0)
            self.assertGreater(dv_cr.children.filter(accessory_meta__kind='slot').count(), 0)
            self.assertEqual(
                self._instances_under(dv_cr).count(),
                result['accessories_created'],
            )
        finally:
            a.delete()


# ═══════════════════════════════════════════════════════════════════
# 6. DerivationRule: грамматика when + source_scope + assignments
# ═══════════════════════════════════════════════════════════════════

class DerivationRuleExtendedTest(unittest.TestCase):
    """Расширение DerivationRule: when-условия, scope, мульти-назначения."""

    def setUp(self):
        self.lsb_et = EquipmentType.objects.get(code='lsb')
        self.cg_et = EquipmentType.objects.get(code='cable-gland')
        self._cleanup_rules = []

    def tearDown(self):
        for rule in self._cleanup_rules:
            try:
                rule.delete()
            except Exception:
                pass

    def _rule(self, **kwargs):
        kwargs.setdefault('code', f"ext-{len(self._cleanup_rules)}-{__import__('time').time()}")
        kwargs.setdefault('is_active', True)
        rule = DerivationRule.objects.create(**kwargs)
        self._cleanup_rules.append(rule)
        return rule

    def _resolve(self, rule, product=None, global_=None, own=None):
        return resolve_derivation_params(
            source_type=self.lsb_et,
            target_type=self.cg_et,
            source_specs=product or {},
            product_id=None,
            global_specs=global_ or {},
            own_specs=own or {},
        )

    def test_when_operator_gte(self):
        rule = self._rule(
            source_type=self.lsb_et, target_type=self.cg_et,
            source_scope='own', source_product_field='flow',
            target_param='tube_d',
            condition={'field': 'own.flow', 'operator': 'gte', 'value': 50},
        )
        self.assertEqual(
            self._resolve(rule, own={'flow': 100}), {'tube_d': 100},
        )
        self.assertEqual(
            self._resolve(rule, own={'flow': 10}), {},
        )

    def test_when_operator_in_and_is_set(self):
        rule = self._rule(
            source_type=self.lsb_et, target_type=self.cg_et,
            source_scope='global', source_product_field='ex_proof',
            target_param='body_material',
            condition={'field': 'global.ex_proof', 'operator': 'is_set'},
        )
        self.assertEqual(
            self._resolve(rule, global_={'ex_proof': 'Exd'}),
            {'body_material': 'Exd'},
        )
        self.assertEqual(self._resolve(rule, global_={}), {})

    def test_is_set_exd_list_and_sentinels(self):
        """is_set учитывает списковое exd и sentinel'ы «общепром»."""
        rule = self._rule(
            source_type=self.lsb_et, target_type=self.cg_et,
            source_scope='global', source_product_field='exd',
            target_param='body_material',
            transform_mode='constant', transform_config='stainless-steel',
            condition={'field': 'global.exd', 'operator': 'is_set'},
        )
        self.assertEqual(
            self._resolve(rule, global_={'exd': [2, 4]}),
            {'body_material': 'stainless-steel'},
        )
        for empty in (None, [], ['_none_'], ['_empty_'], '_none_', '_empty_', ''):
            self.assertEqual(
                self._resolve(rule, global_={'exd': empty}), {}, repr(empty),
            )

    def test_is_not_set(self):
        """is_not_set — обратный к is_set: срабатывает только на пустом/незаданном."""
        rule = self._rule(
            source_type=self.lsb_et, target_type=self.cg_et,
            source_scope='global', source_product_field='exd',
            target_param='body_material',
            transform_mode='constant', transform_config='carbon-steel',
            condition={'field': 'global.exd', 'operator': 'is_not_set'},
        )
        self.assertEqual(
            self._resolve(rule, global_={'exd': [2, 4]}), {},
        )
        for empty in (None, [], ['_none_'], ['_empty_'], '_none_', '_empty_', ''):
            self.assertEqual(
                self._resolve(rule, global_={'exd': empty}),
                {'body_material': 'carbon-steel'}, repr(empty),
            )

    def test_duplicate_rule_code_gets_suffix(self):
        """Копия правила (code='') получает уникальный код с суффиксом -2."""
        first = self._rule(
            code='', source_type=self.lsb_et, target_type=self.cg_et,
            source_scope='own', source_product_field='flow',
            target_param='tube_d',
        )
        second = self._rule(
            code='', source_type=self.lsb_et, target_type=self.cg_et,
            source_scope='own', source_product_field='flow',
            target_param='tube_d',
        )
        self.assertTrue(first.code.endswith('lsb->cable-gland:tube_d'))
        self.assertEqual(second.code, first.code + '-2')

    def test_list_aware_not_exact(self):
        """not_exact на списке сравнивает поэлементно (не строковое repr)."""
        rule = self._rule(
            source_type=self.lsb_et, target_type=self.cg_et,
            source_scope='global', source_product_field='exd',
            target_param='body_material',
            transform_mode='constant', transform_config='x',
            condition={'field': 'global.exd', 'operator': 'not_exact', 'value': '1'},
        )
        self.assertEqual(
            self._resolve(rule, global_={'exd': [2]}), {'body_material': 'x'},
        )
        self.assertEqual(self._resolve(rule, global_={'exd': [1]}), {})

    def test_null_source_global_rule(self):
        """null-source правило (source_type=None, scope=global) матчится без родителя."""
        self._rule(
            source_type=None, target_type=self.cg_et,
            source_scope='global', source_product_field='ip',
            target_param='ip_id', transform_mode='copy',
            code='ext-null-global',
        )
        # Глобальный путь: source_type=None → правило находит null-source.
        params = resolve_derivation_params(
            source_type=None, target_type=self.cg_et,
            source_specs={}, product_id=None,
            global_specs={'ip': 5}, own_specs={},
        )
        self.assertEqual(params.get('ip_id'), 5)
        # Родительский каскад: null-source правило НЕ матчится (это глобальный путь).
        params2 = resolve_derivation_params(
            source_type=self.lsb_et, target_type=self.cg_et,
            source_specs={}, product_id=None,
            global_specs={'ip': 5}, own_specs={},
        )
        self.assertNotIn('ip_id', params2)

    def test_when_composite_all_any(self):
        rule = self._rule(
            source_type=self.lsb_et, target_type=self.cg_et,
            source_scope='own', source_product_field='x',
            target_param='y',
            condition={
                'all': [
                    {'field': 'own.a', 'operator': 'exact', 'value': 1},
                ],
                'any': [
                    {'field': 'global.b', 'operator': 'exact', 'value': 'Y'},
                    {'field': 'global.c', 'operator': 'exact', 'value': 'Z'},
                ],
            },
        )
        self.assertEqual(
            self._resolve(rule, own={'a': 1, 'x': 'V'}, global_={'b': 'Y'}),
            {'y': 'V'},
        )
        self.assertEqual(
            self._resolve(rule, own={'a': 2, 'x': 'V'}, global_={'b': 'Y'}),
            {},
        )

    def test_source_scope_own(self):
        rule = self._rule(
            source_type=self.lsb_et, target_type=self.cg_et,
            source_scope='own', source_product_field='kv',
            target_param='kv_min',
        )
        self.assertEqual(self._resolve(rule, own={'kv': 12.5}), {'kv_min': 12.5})
        # scope=own игнорирует product-поля
        self.assertEqual(self._resolve(rule, product={'kv': 99}), {})

    def test_assignments_multi_target(self):
        # Плоская форма: два правила вместо одного assignments-блоба.
        self._rule(
            source_type=self.lsb_et, target_type=self.cg_et,
            source_scope='own', source_product_field='x',
            target_param='a',
        )
        self._rule(
            source_type=self.lsb_et, target_type=self.cg_et,
            source_scope='own', source_product_field='y',
            target_param='b',
            transform_mode='map', transform_config={'1': 'one'},
        )
        self.assertEqual(
            self._resolve(None, own={'x': 'X', 'y': '1'}),
            {'a': 'X', 'b': 'one'},
        )

    def test_assignment_function(self):
        rule = self._rule(
            source_type=self.lsb_et, target_type=self.cg_et,
            source_scope='own', source_product_field='code',
            target_param='code_upper',
            transform_mode='function', transform_config='upper',
        )
        self.assertEqual(
            self._resolve(rule, own={'code': 'abc'}),
            {'code_upper': 'ABC'},
        )

    def test_map_transform(self):
        rule = self._rule(
            source_type=self.lsb_et, target_type=self.cg_et,
            source_scope='product', source_product_field='name',
            target_param='thread_size',
            transform_mode='map', transform_config={'G1/4': '1/4'},
        )
        self.assertEqual(
            self._resolve(rule, product={'name': 'G1/4'}),
            {'thread_size': '1/4'},
        )


# ═══════════════════════════════════════════════════════════════════
# 7. recompute_all_derivations (отладочная перечитывалка правил)
# ═══════════════════════════════════════════════════════════════════

class RecomputeDerivationsTest(unittest.TestCase):
    """Тесты recompute_all_derivations."""

    def setUp(self):
        import time
        self._ts = time.time()
        self.lsb_et = EquipmentType.objects.get(code='lsb')
        self.cg_et = EquipmentType.objects.get(code='cable-gland')
        self.cg = CompositionGroup.objects.get(code='pa-kit', is_active=True)
        self.assembly = AssemblyRequirements.objects.create(
            composition_group=self.cg, status='draft',
        )
        self.sku, _ = SKU.objects.get_or_create(
            code='test-recompute-sku', defaults={'name': 'Test Recompute SKU'},
        )
        self._cleanup_rules = []

    def tearDown(self):
        for rule in self._cleanup_rules:
            try:
                rule.delete()
            except Exception:
                pass
        try:
            self.assembly.delete()
        except Exception:
            pass

    def _rule(self, **kwargs):
        kwargs.setdefault('is_active', True)
        kwargs.setdefault('code', f"recompute-{len(self._cleanup_rules)}-{self._ts}")
        rule = DerivationRule.objects.create(**kwargs)
        self._cleanup_rules.append(rule)
        return rule

    def _make_parent_child(self):
        parent = ComponentRequirement.objects.create(
            assembly=self.assembly, equipment_type=self.lsb_et,
            path='1', level=1, order=1,
            selected_sku=self.sku,
            selected_product_specs={'name': 'OLD'},
        )
        child = ComponentRequirement.objects.create(
            assembly=self.assembly, equipment_type=self.cg_et,
            parent=parent, path='1/1', level=2, order=2,
            status='selected',
            selected_sku=self.sku,
            selected_product_specs={'name': 'child-old'},
            cascade_params={'thread_size': 'OLD'},
        )
        return parent, child

    def test_recompute_updates_cascade_and_resets_selection(self):
        self._rule(
            source_type=self.lsb_et, target_type=self.cg_et,
            source_product_field='name', target_param='thread_size',
        )
        parent, child = self._make_parent_child()
        parent.selected_product_specs = {'name': 'NEW'}
        parent.save()

        result = recompute_all_derivations(self.assembly)

        self.assertGreaterEqual(result['changed'], 1)
        child.refresh_from_db()
        self.assertEqual(child.cascade_params.get('thread_size'), 'NEW')
        self.assertIsNone(child.selected_sku)
        self.assertIsNone(child.selected_product_specs)
        self.assertEqual(child.status, 'pending')

    def test_recompute_clears_removed_rule_cascade(self):
        rule = self._rule(
            source_type=self.lsb_et, target_type=self.cg_et,
            source_product_field='name', target_param='thread_size',
        )
        _parent, child = self._make_parent_child()
        rule.is_active = False
        rule.save(update_fields=['is_active'])

        result = recompute_all_derivations(self.assembly)

        self.assertGreaterEqual(result['changed'], 1)
        child.refresh_from_db()
        self.assertEqual(child.cascade_params, {})
        self.assertIsNone(child.selected_sku)

    def test_recompute_preserves_own_requirements_status(self):
        self._rule(
            source_type=self.lsb_et, target_type=self.cg_et,
            source_product_field='name', target_param='thread_size',
        )
        parent, child = self._make_parent_child()
        parent.selected_product_specs = {'name': 'NEW'}
        parent.save()
        child.own_requirements = {'body_material': 'нерж'}
        child.save(update_fields=['own_requirements'])

        recompute_all_derivations(self.assembly)

        child.refresh_from_db()
        self.assertEqual(child.cascade_params.get('thread_size'), 'NEW')
        self.assertEqual(child.status, 'requirements_filled')
        self.assertEqual(child.own_requirements, {'body_material': 'нерж'})


# ═══════════════════════════════════════════════════════════════════
# 8. Provenance (происхождение требований — вычисляется на лету)
# ═══════════════════════════════════════════════════════════════════

class ProvenanceTest(unittest.TestCase):
    """Тесты build_requirement_sources и requirement_sources в сериализаторе."""

    def setUp(self):
        import time
        self._ts = time.time()
        self.lsb_et = EquipmentType.objects.get(code='lsb')
        self.cg_et = EquipmentType.objects.get(code='cable-gland')
        self.cg = CompositionGroup.objects.get(code='pa-kit', is_active=True)
        self.assembly = AssemblyRequirements.objects.create(
            composition_group=self.cg, status='draft',
            global_requirements={'temp_min': -40, 'ip': 5},
        )
        self.sku, _ = SKU.objects.get_or_create(
            code='test-provenance-sku', defaults={'name': 'Test Provenance SKU'},
        )
        self._cleanup_rules = []

    def tearDown(self):
        for rule in self._cleanup_rules:
            try:
                rule.delete()
            except Exception:
                pass
        try:
            self.assembly.delete()
        except Exception:
            pass

    def _rule(self, **kwargs):
        kwargs.setdefault('is_active', True)
        kwargs.setdefault('code', f"provenance-{len(self._cleanup_rules)}-{self._ts}")
        rule = DerivationRule.objects.create(**kwargs)
        self._cleanup_rules.append(rule)
        return rule

    def _parent_child(self):
        parent = ComponentRequirement.objects.create(
            assembly=self.assembly, equipment_type=self.lsb_et,
            path='1', level=1, order=1,
            selected_sku=self.sku,
            selected_product_specs={'name': 'LSB-Test'},
        )
        child = ComponentRequirement.objects.create(
            assembly=self.assembly, equipment_type=self.cg_et,
            parent=parent, path='1/1', level=2, order=2,
            cascade_params={'thread_size': 'LSB-Test'},
        )
        return parent, child

    def test_own_requirement_source(self):
        from configurator.services.provenance import build_requirement_sources
        _p, child = self._parent_child()
        child.own_requirements = {'body_material': 'нерж'}
        child.save(update_fields=['own_requirements'])
        src = build_requirement_sources(child)
        self.assertEqual(src['body_material']['source'], 'own')
        self.assertEqual(src['body_material']['value'], 'нерж')

    def test_global_rule_source(self):
        from configurator.services.provenance import build_requirement_sources
        self._rule(
            source_type=None, target_type=self.cg_et,
            source_scope='global', source_product_field='ip',
            target_param='ip_id', transform_mode='copy',
        )
        _p, child = self._parent_child()
        src = build_requirement_sources(child)
        self.assertEqual(src['ip_id']['source'], 'global')
        self.assertEqual(src['ip_id']['value'], 5)
        self.assertEqual(src['ip_id']['detail']['source_field'], 'ip')
        self.assertTrue(src['ip_id']['detail']['rule_code'])

    def test_derivation_source_points_to_rule(self):
        from configurator.services.provenance import build_requirement_sources
        rule = self._rule(
            source_type=self.lsb_et, target_type=self.cg_et,
            source_product_field='name', target_param='thread_size',
        )
        _p, child = self._parent_child()
        src = build_requirement_sources(child)
        self.assertEqual(src['thread_size']['source'], 'derivation')
        detail = src['thread_size']['detail']
        self.assertEqual(detail['rule_code'], rule.code)
        self.assertEqual(detail['source_scope'], 'product')
        self.assertEqual(detail['source_field'], 'name')
        self.assertEqual(detail['source_type'], 'lsb')

    def test_own_overrides_global_and_derivation(self):
        from configurator.services.provenance import build_requirement_sources
        self._rule(
            source_type=None, target_type=self.cg_et,
            source_scope='global', source_product_field='ip',
            target_param='ip_id', transform_mode='copy',
        )
        self._rule(
            source_type=self.lsb_et, target_type=self.cg_et,
            source_product_field='name', target_param='thread_size',
        )
        _p, child = self._parent_child()
        child.own_requirements = {'ip_id': 9, 'thread_size': 'OWN'}
        child.save(update_fields=['own_requirements'])
        src = build_requirement_sources(child)
        self.assertEqual(src['ip_id']['source'], 'own')
        self.assertEqual(src['ip_id']['value'], 9)
        self.assertEqual(src['thread_size']['source'], 'own')
        self.assertEqual(src['thread_size']['value'], 'OWN')

    def test_live_recalc_reflects_rule_change(self):
        """Происхождение вычисляется на лету: новая версия правила видна сразу."""
        from configurator.services.provenance import build_requirement_sources
        rule = self._rule(
            source_type=self.lsb_et, target_type=self.cg_et,
            source_product_field='name', target_param='thread_size',
        )
        _p, child = self._parent_child()
        self.assertEqual(
            build_requirement_sources(child)['thread_size']['detail']['rule_code'],
            rule.code,
        )
        rule.is_active = False
        rule.save(update_fields=['is_active'])
        src = build_requirement_sources(child)
        self.assertEqual(src['thread_size']['source'], 'derivation')
        self.assertIsNone(src['thread_size']['detail'].get('rule_code'))
        self.assertEqual(src['thread_size']['detail'].get('note'), 'активное правило не найдено')

    def test_local_derivation_engine_matches_filter_params(self):
        """param_sources фильтра содержит те же значения, что filters_applied."""
        from configurator.services.filter_engine import filter_by_requirements
        self._rule(
            source_type=None, target_type=self.cg_et,
            source_scope='global', source_product_field='temp_min',
            target_param='work_temp_min', transform_mode='copy',
        )
        _p, child = self._parent_child()
        child.own_requirements = {'work_temp_max': 60}
        child.save(update_fields=['own_requirements'])
        res = filter_by_requirements(child)
        ps = res.get('param_sources') or {}
        self.assertEqual(ps.get('work_temp_min', {}).get('source'), 'global')
        self.assertEqual(ps.get('work_temp_max', {}).get('source'), 'own')

    def test_serializer_exposes_requirement_sources(self):
        from configurator.api.serializers import ComponentRequirementSerializer
        self._rule(
            source_type=self.lsb_et, target_type=self.cg_et,
            source_product_field='name', target_param='thread_size',
        )
        _p, child = self._parent_child()
        data = ComponentRequirementSerializer(child).data
        self.assertIn('requirement_sources', data)
        self.assertEqual(data['requirement_sources']['thread_size']['source'], 'derivation')

