"""Тесты сервисов assemblies (fork/fixate/validator/resolution).

Запуск: python assemblies/tests/runtests.py [-v]
"""
import os
import sys
import unittest

if not os.environ.get("DJANGO_SETTINGS_MODULE"):
    _PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    sys.path.insert(0, _PROJECT_ROOT)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "djangoProject1.settings")
    import django
    django.setup()

from ai_assistant.models import CompositionGroup
from assemblies.models import AssemblyRequirements, ComponentRequirement
from assemblies.services import (
    fork_assembly,
    fixate,
    validate_requirements,
    get_current_assembly,
    get_assembly_chain,
    assembly_lines,
    assembly_to_request_goods,
    build_assembly_snapshot,
    materialize_mbom,
)
from configurator.services.expander import expand_composition_group
from core.models import EquipmentType
from sku.models import SKU


class ForkTest(unittest.TestCase):
    def setUp(self):
        self.cg = CompositionGroup.objects.get(code="pa-kit", is_active=True)
        self.assemblies = []

    def tearDown(self):
        for a in self.assemblies:
            try:
                a.delete()
            except Exception:
                pass

    def _make(self):
        a = AssemblyRequirements.objects.create(composition_group=self.cg, status="draft")
        expand_composition_group(a)
        self.assemblies.append(a)
        return a

    def test_fork_requirements_change(self):
        src = self._make()
        clone = fork_assembly(src, for_requirements_change=True, new_requirement_version=None)
        self.assemblies.append(clone)
        self.assertIsNone(clone.parent_assembly)
        self.assertIsNone(clone.requirement_version)
        self.assertEqual(clone.status, "draft")
        self.assertEqual(clone.components.count(), src.components.count())

    def test_fork_composition_change(self):
        src = self._make()
        clone = fork_assembly(src, for_requirements_change=False)
        self.assemblies.append(clone)
        self.assertEqual(clone.parent_assembly_id, src.id)
        self.assertEqual(clone.requirement_version, src.requirement_version)

    def test_fork_is_deep_copy(self):
        src = self._make()
        clone = fork_assembly(src, for_requirements_change=False)
        self.assemblies.append(clone)
        # Мутируем копию — оригинал не меняется
        clone.global_requirements = {"temperature_min": -100}
        clone.save(update_fields=["global_requirements"])
        first = clone.components.first()
        first.own_requirements = {"ip_id": 999}
        first.save(update_fields=["own_requirements"])

        src.refresh_from_db()
        self.assertEqual(src.global_requirements, {})
        src_first = src.components.order_by("order").first()
        self.assertEqual(src_first.own_requirements, {})

    def test_fork_repaires_parent_links(self):
        src = self._make()
        clone = fork_assembly(src, for_requirements_change=False)
        self.assemblies.append(clone)
        # Родительские ссылки должны указывать на клоны, а не на исходные компоненты
        for cr in clone.components.filter(parent__isnull=False):
            self.assertEqual(cr.parent.assembly_id, clone.id)


class FixateTest(unittest.TestCase):
    def setUp(self):
        self.cg = CompositionGroup.objects.get(code="pa-kit", is_active=True)
        self.assemblies = []

    def tearDown(self):
        for a in self.assemblies:
            try:
                a.delete()
            except Exception:
                pass

    def _make(self):
        a = AssemblyRequirements.objects.create(composition_group=self.cg, status="draft")
        expand_composition_group(a)
        self.assemblies.append(a)
        return a

    def test_fixate_ok(self):
        a = self._make()
        a.components.update(status="selected")
        fixate(a)
        a.refresh_from_db()
        self.assertEqual(a.status, "fixed")
        self.assertEqual(a.revision, 1)
        self.assertIsNotNone(a.fixed_at)

    def test_fixate_blocked_by_unresolved(self):
        a = self._make()  # компоненты pending
        with self.assertRaises(ValueError):
            fixate(a)

    def test_fixate_skipped_allowed(self):
        a = self._make()
        a.components.update(status="skipped")
        fixate(a)
        a.refresh_from_db()
        self.assertEqual(a.status, "fixed")

    def test_fixate_idempotent(self):
        a = self._make()
        a.components.update(status="selected")
        fixate(a)
        fixate(a)  # повторный вызов — no-op
        a.refresh_from_db()
        self.assertEqual(a.revision, 1)

    def test_fixate_blocked_by_unfixed_module(self):
        # Вложенный модуль в draft запрещает закрепить родителя.
        module = AssemblyRequirements.objects.create(
            composition_group=self.cg, status="draft",
        )
        self.assemblies.append(module)
        parent = self._make()
        parent.components.update(status="selected")
        ComponentRequirement.objects.create(
            assembly=parent, equipment_type=None,
            path="M1", level=1, order=9999, status="selected", included=True,
            quantity=1, assembly_ref=module,
        )
        with self.assertRaises(ValueError):
            fixate(parent)

    def test_fixate_ok_with_fixed_module(self):
        # Закреплённый модуль не блокирует закрепление родителя.
        module = AssemblyRequirements.objects.create(
            composition_group=self.cg, status="draft",
        )
        self.assemblies.append(module)
        module.components.update(status="selected")
        fixate(module)

        parent = self._make()
        parent.components.update(status="selected")
        ComponentRequirement.objects.create(
            assembly=parent, equipment_type=None,
            path="M1", level=1, order=9999, status="selected", included=True,
            quantity=1, assembly_ref=module,
        )
        fixate(parent)
        parent.refresh_from_db()
        self.assertEqual(parent.status, "fixed")


class ValidatorTest(unittest.TestCase):
    def test_unknown_key(self):
        from core.models import EquipmentType
        et = EquipmentType.objects.get(code="lsb")
        result = validate_requirements(et, {"totally_unknown_param": 1})
        self.assertFalse(result["is_valid"])
        self.assertTrue(result["errors"])

    def test_empty_for_none_type(self):
        result = validate_requirements(None, {})
        self.assertFalse(result["is_valid"])


class ResolutionTest(unittest.TestCase):
    def test_get_assembly_chain_no_cycle(self):
        self.cg = CompositionGroup.objects.get(code="pa-kit", is_active=True)
        a1 = AssemblyRequirements.objects.create(composition_group=self.cg, status="draft")
        a2 = AssemblyRequirements.objects.create(
            composition_group=self.cg, status="draft", parent_assembly=a1,
        )
        chain = get_assembly_chain(a2)
        ids = [x.id for x in chain]
        self.assertEqual(ids[0], a2.id)
        self.assertEqual(ids[1], a1.id)
        a1.delete()
        a2.delete()


class GoodsSnapshotTest(unittest.TestCase):
    """Тесты goods (assembly_lines/to_request_goods) и snapshot с вложенными модулями."""

    def setUp(self):
        self.cg = CompositionGroup.objects.get(code="pa-kit", is_active=True)
        self.lsb_et = EquipmentType.objects.get(code="lsb")
        self.sku, _ = SKU.objects.get_or_create(
            code="test-goods-sku", defaults={"name": "Test Goods SKU"},
        )
        self.assemblies = []
        self.requests = []
        self.mboms = []

    def tearDown(self):
        for a in self.assemblies:
            try:
                a.delete()
            except Exception:
                pass
        for r in self.requests:
            try:
                r.delete()
            except Exception:
                pass
        for m in self.mboms:
            try:
                m.delete()
            except Exception:
                pass
        try:
            self.sku.delete()
        except Exception:
            pass

    def _assembly(self, name=""):
        a = AssemblyRequirements.objects.create(composition_group=self.cg, status="draft", name=name)
        self.assemblies.append(a)
        return a

    def _request(self):
        from datetime import date
        from client_requests.models import ClientRequest
        r = ClientRequest.objects.create(name="test-req", request_date=date.today())
        self.requests.append(r)
        return r

    def _module(self, quantity=2):
        module = self._assembly(name="module")
        ComponentRequirement.objects.create(
            assembly=module, equipment_type=self.lsb_et,
            path="1", level=1, order=1, status="selected", included=True,
            quantity=quantity, selected_sku=self.sku,
        )
        return module

    def test_assembly_lines_flat(self):
        a = self._assembly()
        ComponentRequirement.objects.create(
            assembly=a, equipment_type=self.lsb_et,
            path="1", level=1, order=1, status="selected", included=True,
            quantity=4, selected_sku=self.sku,
        )
        lines = assembly_lines(a)
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["quantity"], 4)
        self.assertEqual(lines[0]["sku_id"], self.sku.id)

    def test_assembly_lines_module_multiplies_quantity(self):
        module = self._module(quantity=2)
        parent = self._assembly(name="parent")
        ComponentRequirement.objects.create(
            assembly=parent, equipment_type=None,
            path="M1", level=1, order=1, status="selected", included=True,
            quantity=3, assembly_ref=module,
        )
        lines = assembly_lines(parent)
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["quantity"], 6)  # 3 × 2

    def test_assembly_to_request_goods(self):
        from client_requests.models import RequestGoodsItem
        a = self._assembly()
        ComponentRequirement.objects.create(
            assembly=a, equipment_type=self.lsb_et,
            path="1", level=1, order=1, status="selected", included=True,
            quantity=2, selected_sku=self.sku,
        )
        created, lines = assembly_to_request_goods(a, self._request())
        self.assertEqual(created, 1)
        self.assertEqual(RequestGoodsItem.objects.filter(request=self.requests[0]).count(), 1)

    def test_snapshot_inlines_module(self):
        module = self._module(quantity=2)
        parent = self._assembly(name="parent")
        module_node = ComponentRequirement.objects.create(
            assembly=parent, equipment_type=None,
            path="M1", level=1, order=1, status="selected", included=True,
            quantity=3, assembly_ref=module,
        )
        snap = build_assembly_snapshot(parent)
        # узел-модуль + инлайн-компонент модуля
        self.assertEqual(snap["total_components"], 2)
        inlined = [c for c in snap["components"] if c.get("module_ref_id") == module.id]
        self.assertEqual(len(inlined), 1)
        self.assertEqual(inlined[0]["selected_sku_code"], self.sku.code)
        # корень модуля привязан к узлу-модулю в снимке
        self.assertEqual(inlined[0]["parent"], module_node.id)
        self.assertEqual(inlined[0]["path"], f"{module_node.path}/{inlined[0]['path'].split('/')[-1]}")

    def test_snapshot_module_cycle_guard(self):
        # Модуль не может ссылаться сам на себя — snapshot не зацикливается.
        a = self._assembly(name="self-ref")
        ComponentRequirement.objects.create(
            assembly=a, equipment_type=None,
            path="M1", level=1, order=1, status="selected", included=True,
            quantity=1, assembly_ref_id=a.id,  # сам на себя
        )
        snap = build_assembly_snapshot(a)
        self.assertEqual(snap["total_components"], 1)  # без разворачивания себя

    def test_fixate_writes_snapshot(self):
        a = self._assembly(name="to-fix")
        a.components.update(status="selected")
        fixate(a)
        a.refresh_from_db()
        self.assertIsNotNone(a.snapshot)
        self.assertEqual(a.snapshot["total_components"], a.components.count())

    def test_mbom_duplicate_module_expands_each(self):
        # Один и тот же модуль дважды → каждый инстанс разворачивается в MBOM.
        module = self._module(quantity=1)
        fixate(module)

        parent = self._assembly(name="parent-dup")
        for i in (1, 2):
            ComponentRequirement.objects.create(
                assembly=parent, equipment_type=None,
                path=f"M{i}", level=1, order=i, status="selected", included=True,
                quantity=1, assembly_ref=module,
            )
        fixate(parent)

        mbom = materialize_mbom(parent)
        self.mboms.append(mbom)
        self.assertEqual(mbom.items.filter(sku__isnull=False).count(), 2)
