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
from assemblies.services.price import (
    apply_prices_to_db,
    build_assembly_price,
    compute_price_no_discount,
    convert_amount,
    save_price_calculation,
)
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

    def test_container_nodes_skipped_in_compliance(self):
        """Тип-слот и узел с детьми без собственного выбора не дают карточку
        «Компонент не выбран» — анализ ведётся по вложенным компонентам."""
        et = EquipmentType.objects.filter(code='directional-valve').first()
        child_et = EquipmentType.objects.filter(code='fitting-thread-pipe').first()
        if not et or not child_et:
            self.skipTest('нет equipment_type directional-valve/fitting-thread-pipe')
        a = self._assembly()
        parent = ComponentRequirement.objects.create(
            assembly=a, equipment_type=et, path='1', level=1, order=1,
            status='selected', included=True,
        )
        slot = ComponentRequirement.objects.create(
            assembly=a, equipment_type=child_et, parent=parent,
            path='1/S1', level=2, order=2,
            status='pending', included=True,
            accessory_meta={'kind': 'slot', 'slot_code': 'test', 'role': 'fitting'},
        )
        child = ComponentRequirement.objects.create(
            assembly=a, equipment_type=child_et, parent=slot,
            path='1/S1/I3', level=3, order=3,
            status='pending', included=True,
            accessory_meta={'kind': 'port', 'role': 'fitting', 'position': 1},
        )
        data = build_assembly_compliance(a)
        ids = [c['component_id'] for c in data['components']]
        self.assertIn(child.id, ids)
        self.assertNotIn(slot.id, ids)
        self.assertNotIn(parent.id, ids)

    def test_parent_with_selection_and_children_kept(self):
        """Узел с детьми, но с собственным выбором (распределитель) остаётся
        в анализе соответствия — фильтр контейнеров его не затрагивает."""
        et = EquipmentType.objects.filter(code='directional-valve').first()
        child_et = EquipmentType.objects.filter(code='fitting-silencer').first()
        from sku.models import SKU
        sku = SKU.objects.select_related('equipment_type').filter(
            equipment_type=et, is_active=True,
        ).first() if et else None
        if not et or not child_et or not sku:
            self.skipTest('нет данных directional-valve/fitting-silencer')
        a = self._assembly()
        parent = ComponentRequirement.objects.create(
            assembly=a, equipment_type=et, path='1', level=1, order=1,
            status='selected', included=True,
            selected_sku=sku, selected_product_specs={'code': sku.code},
        )
        child = ComponentRequirement.objects.create(
            assembly=a, equipment_type=child_et, parent=parent,
            path='1/I2', level=2, order=2,
            status='pending', included=True,
            accessory_meta={'kind': 'port', 'role': 'silencer', 'position': 1},
        )
        data = build_assembly_compliance(a)
        ids = [c['component_id'] for c in data['components']]
        self.assertIn(parent.id, ids)
        self.assertIn(child.id, ids)
        by_id = {c['component_id']: c for c in data['components']}
        self.assertTrue(by_id[parent.id]['has_selection'])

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

    # ── Новый расчёт цены (все позиции, скидка, валюта, калькулятор) ──

    def _sku(self, code, name='__price_test', et=None):
        from sku.models import SKU
        sku, _ = SKU.objects.get_or_create(code=code, defaults={'name': name})
        return sku

    def _assembly_with_skus(self, *skus):
        a = self._assembly()
        et = EquipmentType.objects.first()
        for idx, sku in enumerate(skus, start=1):
            ComponentRequirement.objects.create(
                assembly=a,
                equipment_type=et,
                path=str(idx), level=1, order=idx,
                status='selected', included=True,
                quantity=1, selected_sku=sku,
            )
        return a

    def test_all_selected_positions_included_without_price(self):
        sku1 = self._sku('__price-no-price-sku', 'Без цены')
        a = self._assembly_with_skus(sku1)
        data = build_assembly_price(a)
        self.assertEqual(len(data['items']), 1)
        item = data['items'][0]
        self.assertEqual(item['sku_id'], sku1.id)
        self.assertIsNone(item['price_no_discount'])
        self.assertIsNone(item['price'])
        self.assertEqual(data['missing_prices'], 1)
        self.assertEqual(data['total'], 0.0)

    def test_discount_and_markup_formula(self):
        sku = self._sku('__price-disc-sku', 'Скидка')
        a = self._assembly_with_skus(sku)
        data = build_assembly_price(a)
        calc = save_price_calculation(a, {
            'name': 'Тест скидки',
            'currency_id': data['currency_id'],
            'price_variety_id': data['price_variety_id'],
            'items': [{
                'sku_id': sku.id,
                'price_no_discount': 1000,
                'discount_pct': 12.5,
                'quantity': 2,
            }],
        })
        saved = build_assembly_price(a, calculation=calc)
        it = saved['items'][0]
        self.assertEqual(it['discount_pct'], 12.5)
        self.assertEqual(it['price'], 875.0)   # 1000 * (1 - 0.125)
        self.assertEqual(it['sum'], 1750.0)    # 875 * 2
        self.assertEqual(saved['total'], 1750.0)

    def test_negative_discount_is_markup(self):
        sku = self._sku('__price-markup-sku', 'Наценка')
        a = self._assembly_with_skus(sku)
        data = build_assembly_price(a)
        calc = save_price_calculation(a, {
            'currency_id': data['currency_id'],
            'price_variety_id': data['price_variety_id'],
            'items': [{
                'sku_id': sku.id,
                'price_no_discount': 1000,
                'discount_pct': -20,
                'quantity': 1,
            }],
        })
        saved = build_assembly_price(a, calculation=calc)
        it = saved['items'][0]
        self.assertEqual(it['price'], 1200.0)   # 1000 * (1 + 0.20)

    def test_discount_pct_rounded_to_three_digits(self):
        sku = self._sku('__price-round-sku', 'Округление')
        a = self._assembly_with_skus(sku)
        data = build_assembly_price(a)
        calc = save_price_calculation(a, {
            'currency_id': data['currency_id'],
            'price_variety_id': data['price_variety_id'],
            'items': [{
                'sku_id': sku.id,
                'price_no_discount': 1000,
                'discount_pct': 12.3456,
                'quantity': 1,
            }],
        })
        saved = build_assembly_price(a, calculation=calc)
        it = saved['items'][0]
        self.assertEqual(it['discount_pct'], 12.346)
        self.assertEqual(it['price'], 876.54)   # 1000 * (1 - 0.12346)

    def test_currency_conversion_by_rate(self):
        from price.models import Currency, ExchangeRate
        from datetime import date
        usd = Currency.objects.filter(code='USD').first()
        if usd is None:
            self.skipTest('нет валюты USD')
        ExchangeRate.objects.update_or_create(
            currency='USD', date=date(2026, 1, 1),
            defaults={'rate': 90, 'nominal': 1},
        )
        # 9000 RUB -> 100 USD при курсе 90
        self.assertEqual(convert_amount(9000, 'RUB', 'USD', {'RUB': 1, 'USD': 90}), 100)
        self.assertEqual(convert_amount(100, 'USD', 'RUB', {'RUB': 1, 'USD': 90}), 9000)

    def test_supplier_calculator_chain(self):
        # 100 USD у поставщика × 90 = 9000 RUB; наценка 25% = 11250 RUB;
        # валюта КП USD (90) = 125 USD.
        rates = {'RUB': 1, 'USD': 90}
        result = compute_price_no_discount(100, 'USD', 'USD', 25, rates=rates)
        self.assertEqual(result, 125)
        result_rub = compute_price_no_discount(100, 'USD', 'RUB', 25, rates=rates)
        self.assertEqual(result_rub, 11250)

    def test_saved_calculation_roundtrip(self):
        sku = self._sku('__price-save-sku', 'Сохранение')
        a = self._assembly_with_skus(sku)
        data = build_assembly_price(a)
        calc = save_price_calculation(a, {
            'name': 'КП для клиента',
            'currency_id': data['currency_id'],
            'price_variety_id': data['price_variety_id'],
            'items': [
                {
                    'sku_id': sku.id,
                    'price_no_discount': 500,
                    'discount_pct': 10,
                    'quantity': 3,
                    'supplier_price': 300,
                    'supplier_currency_id': data['currency_id'],
                    'markup_pct': 20,
                },
            ],
        })
        saved = build_assembly_price(a, calculation=calc)
        self.assertEqual(saved['calculation_id'], calc.id)
        self.assertEqual(saved['name'], 'КП для клиента')
        self.assertEqual(len(saved['items']), 1)
        it = saved['items'][0]
        self.assertEqual(it['price_no_discount'], 500.0)
        self.assertEqual(it['discount_pct'], 10.0)
        self.assertEqual(it['price'], 450.0)
        self.assertEqual(it['sum'], 1350.0)
        self.assertEqual(it['supplier_price'], 300.0)
        self.assertEqual(it['supplier_currency_id'], data['currency_id'])
        self.assertEqual(it['markup_pct'], 20.0)
        self.assertEqual(saved['total'], 1350.0)

        # Обновление существующего расчёта (не плодим дубли).
        calc2 = save_price_calculation(a, {
            'calculation_id': calc.id,
            'name': 'КП для клиента (v2)',
            'currency_id': data['currency_id'],
            'price_variety_id': data['price_variety_id'],
            'items': [{
                'sku_id': sku.id, 'price_no_discount': 700, 'discount_pct': 0, 'quantity': 1,
            }],
        })
        self.assertEqual(calc2.id, calc.id)
        self.assertEqual(calc2.items.count(), 1)

    def test_apply_prices_to_db_writes_retail_and_cost(self):
        from price.models import Currency, PriceHistory, PriceVariety
        sku = self._sku('__price-apply-sku', 'Запись в БД')
        a = self._assembly_with_skus(sku)
        rub = Currency.objects.filter(code='RUB').first()
        usd = Currency.objects.filter(code='USD').first()
        retail = PriceVariety.objects.filter(code='rrp-with-vat').first()
        cost = PriceVariety.objects.filter(code='sc-with-vat').first()
        if not (rub and usd and retail and cost):
            self.skipTest('нет справочников валют/видов цен')
        data = build_assembly_price(a)
        result = apply_prices_to_db(a, {
            'currency_id': data['currency_id'],
            'retail_variety_id': retail.id,
            'cost_variety_id': cost.id,
            'items': [{
                'sku_id': sku.id,
                'price_no_discount': 1200,
                'supplier_price': 50,
                'supplier_currency_id': usd.id,
                'markup_pct': 20,
            }],
        })
        self.assertEqual(result['count'], 1)
        # Розничная цена записана в RUB (валюта КП по умолчанию).
        rec_retail = PriceHistory.objects.filter(
            sku=sku, price_variety=retail, currency=rub,
            is_current=True, is_active=True,
        ).first()
        self.assertIsNotNone(rec_retail)
        self.assertEqual(rec_retail.price, 1200)
        # Себестоимость — в валюте поставщика (USD).
        rec_cost = PriceHistory.objects.filter(
            sku=sku, price_variety=cost, currency=usd,
            is_current=True, is_active=True,
        ).first()
        self.assertIsNotNone(rec_cost)
        self.assertEqual(rec_cost.price, 50)

    def test_calculations_list_and_delete(self):
        from assemblies.models import PriceCalculation
        sku = self._sku('__price-list-sku', 'Список')
        a = self._assembly_with_skus(sku)
        data = build_assembly_price(a)
        calc = save_price_calculation(a, {
            'name': 'Список расчётов',
            'currency_id': data['currency_id'],
            'price_variety_id': data['price_variety_id'],
            'items': [{'sku_id': sku.id, 'price_no_discount': 100, 'quantity': 1}],
        })
        fresh = build_assembly_price(a)
        ids = [c['id'] for c in fresh['calculations']]
        self.assertIn(calc.id, ids)
        calc.delete()
        self.assertFalse(PriceCalculation.objects.filter(pk=calc.id).exists())

    def test_multicurrency_retail_keeps_rub_priority(self):
        from price.models import Currency, PriceHistory, PriceVariety
        from cart.serializers import _resolve_sku_price

        sku = self._sku('__price-multi-sku', 'Мультивалютная')
        a = self._assembly_with_skus(sku)
        rub = Currency.objects.filter(code='RUB').first()
        usd = Currency.objects.filter(code='USD').first()
        retail = PriceVariety.objects.filter(code='rrp-with-vat').first()
        cost = PriceVariety.objects.filter(code='sc-with-vat').first()
        if not (rub and usd and retail and cost):
            self.skipTest('нет справочников валют/видов цен')

        # КП в USD: розничная цена пишется в USD и RUB.
        result = apply_prices_to_db(a, {
            'currency_id': usd.id,
            'retail_variety_id': retail.id,
            'cost_variety_id': cost.id,
            'items': [{
                'sku_id': sku.id,
                'price_no_discount': 100,
                'supplier_price': 50,
                'supplier_currency_id': usd.id,
                'markup_pct': 20,
            }],
        })
        self.assertEqual(result['count'], 1)
        rows = PriceHistory.objects.filter(
            sku=sku, price_variety=retail, is_current=True, is_active=True,
        )
        self.assertEqual(
            set(rows.values_list('currency__code', flat=True)), {'USD', 'RUB'},
        )
        # Актуальная цена без валюты — рублёвая (приоритет RUB), а не случайная.
        ph = PriceHistory.get_current_price_by_sku(sku.id, retail)
        self.assertEqual(ph.currency.code, 'RUB')
        resolved = _resolve_sku_price(sku.id)
        self.assertAlmostEqual(
            resolved['price'], float(rows.get(currency=rub).price), places=2,
        )

    def test_apply_prices_validates_currency_and_assembly_skus(self):
        from price.models import Currency, PriceHistory, PriceVariety

        sku_in = self._sku('__price-in-sku', 'В сборке')
        sku_out = self._sku('__price-out-sku', 'Чужая позиция')
        a = self._assembly_with_skus(sku_in)
        rub = Currency.objects.filter(code='RUB').first()
        retail = PriceVariety.objects.filter(code='rrp-with-vat').first()
        if not (rub and retail):
            self.skipTest('нет справочников валют/видов цен')

        # Нечисловая/несуществующая валюта — ошибка, а не молчаливый RUB.
        with self.assertRaises(ValueError):
            apply_prices_to_db(a, {'currency_id': 'abc', 'items': []})
        with self.assertRaises(ValueError):
            apply_prices_to_db(a, {'currency_id': 99999999, 'items': []})
        # Несуществующий вид цены — ошибка.
        with self.assertRaises(ValueError):
            apply_prices_to_db(a, {
                'currency_id': rub.id, 'retail_variety_id': 99999999, 'items': [],
            })
        # SKU не из сборки — пропускается.
        res = apply_prices_to_db(a, {
            'currency_id': rub.id,
            'retail_variety_id': retail.id,
            'items': [{'sku_id': sku_out.id, 'price_no_discount': 100, 'quantity': 1}],
        })
        self.assertEqual(res['count'], 0)
        self.assertFalse(PriceHistory.objects.filter(
            sku=sku_out, price_variety=retail, is_current=True, is_active=True,
        ).exists())

    def test_save_calculation_rejects_non_numeric_ids(self):
        sku = self._sku('__price-badid-sku', 'Плохой id')
        a = self._assembly_with_skus(sku)
        data = build_assembly_price(a)
        with self.assertRaises(ValueError):
            save_price_calculation(a, {
                'calculation_id': 'abc',
                'currency_id': data['currency_id'],
                'items': [],
            })
        with self.assertRaises(ValueError):
            save_price_calculation(a, {'currency_id': 'abc', 'items': []})

    def test_latest_rates_take_latest_per_currency(self):
        from datetime import date
        from price.models import ExchangeRate
        from assemblies.services.price import get_latest_rates

        ExchangeRate.objects.update_or_create(
            currency='USD', date=date(2020, 1, 10), defaults={'rate': 91, 'nominal': 1},
        )
        ExchangeRate.objects.update_or_create(
            currency='EUR', date=date(2020, 1, 9), defaults={'rate': 99, 'nominal': 1},
        )
        # На 2020-01-10: USD — свежий, EUR — последний ≤ даты (2020-01-09).
        rates_date, rates = get_latest_rates(date=date(2020, 1, 10))
        self.assertEqual(rates_date, date(2020, 1, 10))
        self.assertEqual(rates['USD'], 91)
        self.assertEqual(rates['EUR'], 99)

    def test_assembly_quotation_uses_calculation(self):
        import io
        from docx import Document
        from commercial.services.assembly_quotation import build_assembly_quotation

        sku = self._sku('__price-quote-sku', 'Для КП')
        a = self._assembly_with_skus(sku)
        data = build_assembly_price(a)
        calc = save_price_calculation(a, {
            'name': 'КП-тест',
            'currency_id': data['currency_id'],
            'price_variety_id': data['price_variety_id'],
            'items': [{
                'sku_id': sku.id,
                'price_no_discount': 1000,
                'discount_pct': 10,
                'quantity': 2,
            }],
        })
        docx_bytes = build_assembly_quotation(a, calculation=calc)
        self.assertTrue(docx_bytes)

        doc = Document(io.BytesIO(docx_bytes))
        self.assertTrue(doc.tables)
        headers = [c.text for c in doc.tables[0].rows[0].cells]
        self.assertIn('Скидка/наценка, %', headers)
        self.assertTrue(any(h.startswith('Цена без скидки') for h in headers))
        row = [c.text for c in doc.tables[0].rows[1].cells]
        self.assertIn('900,00', row)       # 1000 * (1 - 0.10)
        self.assertIn('1 800,00', row)     # 900 * 2

    def test_price_api_rejects_non_numeric_ids(self):
        from rest_framework.test import APIClient

        a = self._assembly()
        client = APIClient()
        for param in ('calculation_id', 'currency_id', 'price_variety_id'):
            resp = client.get(f'/api/configurator/assemblies/{a.id}/price/?{param}=abc')
            self.assertEqual(resp.status_code, 400, param)
        resp = client.get(f'/api/configurator/assemblies/{a.id}/quotation/?calculation_id=abc')
        self.assertEqual(resp.status_code, 400)

    # ── Калькуляция: ручные строки, комментарий, цена для КП, курсы ──

    def test_calculation_manual_rows_and_assembly_row_protection(self):
        sku = self._sku('__calc-assembly-sku', 'Из сборки')
        extra = self._sku('__calc-extra-sku', 'Добавленный SKU')
        a = self._assembly_with_skus(sku)
        data = build_assembly_price(a)
        calc = save_price_calculation(a, {
            'name': 'С ручными строками',
            'comment': 'Доставка и монтаж отдельно',
            'quote_price': 9999.5,
            'currency_id': data['currency_id'],
            'price_variety_id': data['price_variety_id'],
            'items': [
                {'sku_id': sku.id, 'price_no_discount': 100, 'quantity': 1},
                {'kind': 'sku', 'sku_id': extra.id, 'price_no_discount': 200, 'quantity': 2},
                {'kind': 'text', 'name': 'Доставка', 'quantity': 1,
                 'price_no_discount': 500, 'discount_pct': 10},
            ],
        })
        saved = build_assembly_price(a, calculation=calc)
        self.assertEqual(saved['comment'], 'Доставка и монтаж отдельно')
        self.assertEqual(saved['quote_price'], 9999.5)
        self.assertEqual(saved['quote_price_effective'], 9999.5)
        self.assertEqual(saved['document_date'], calc.document_date.isoformat())
        kinds = [(it['kind'], it['is_manual'], it['sku_id'], it['name']) for it in saved['items']]
        self.assertEqual(kinds[0][0], 'sku')
        self.assertFalse(kinds[0][1])              # строка сборки не ручная
        self.assertTrue(kinds[1][1])               # добавленный SKU — ручной
        self.assertEqual(kinds[1][2], extra.id)
        self.assertEqual(kinds[2], ('text', True, None, 'Доставка'))
        text_row = saved['items'][2]
        self.assertEqual(text_row['price'], 450.0)   # 500 * (1 - 0.10)
        self.assertEqual(saved['total'], 950.0)      # 100 + 400 + 450

        # Нельзя удалить строку из сборки.
        with self.assertRaises(ValueError) as ctx:
            save_price_calculation(a, {
                'calculation_id': calc.id,
                'currency_id': data['currency_id'],
                'items': [
                    {'kind': 'sku', 'sku_id': extra.id, 'price_no_discount': 200},
                    {'kind': 'text', 'name': 'Доставка', 'price_no_discount': 500},
                ],
            })
        self.assertIn('Нельзя удалить строки из сборки', str(ctx.exception))

        # Ручные строки удалить можно.
        save_price_calculation(a, {
            'calculation_id': calc.id,
            'currency_id': data['currency_id'],
            'items': [{'sku_id': sku.id, 'price_no_discount': 100, 'quantity': 1}],
        })
        saved = build_assembly_price(a, calculation=calc)
        self.assertEqual(len(saved['items']), 1)

        # Текстовая строка без наименования — ошибка.
        with self.assertRaises(ValueError):
            save_price_calculation(a, {
                'currency_id': data['currency_id'],
                'items': [
                    {'kind': 'sku', 'sku_id': sku.id, 'price_no_discount': 100},
                    {'kind': 'text', 'name': '   ', 'price_no_discount': 10},
                ],
            })

    def test_first_save_cannot_drop_assembly_row(self):
        from assemblies.models import PriceCalculation

        sku = self._sku('__calc-first-drop-sku', 'Из сборки')
        extra = self._sku('__calc-first-drop-extra', 'Добавленный')
        a = self._assembly_with_skus(sku)
        data = build_assembly_price(a)
        with self.assertRaises(ValueError) as ctx:
            save_price_calculation(a, {
                'currency_id': data['currency_id'],
                'items': [{'kind': 'sku', 'sku_id': extra.id, 'price_no_discount': 10}],
            })
        self.assertIn('Нельзя удалить строки из сборки', str(ctx.exception))
        self.assertFalse(PriceCalculation.objects.filter(assembly=a).exists())

    def test_assembly_row_cannot_be_marked_manual_by_client(self):
        sku = self._sku('__calc-spoof-sku', 'Из сборки')
        a = self._assembly_with_skus(sku)
        data = build_assembly_price(a)
        calc = save_price_calculation(a, {
            'currency_id': data['currency_id'],
            'items': [{
                'kind': 'sku', 'sku_id': sku.id, 'is_manual': True,
                'price_no_discount': 100, 'quantity': 1,
            }],
        })
        saved = build_assembly_price(a, calculation=calc)
        self.assertFalse(saved['items'][0]['is_manual'])
        # Клиентский is_manual не должен позволять удалить строку сборки.
        with self.assertRaises(ValueError):
            save_price_calculation(a, {
                'calculation_id': calc.id,
                'currency_id': data['currency_id'],
                'items': [],
            })

    def test_quote_price_too_large_raises_value_error(self):
        sku = self._sku('__calc-quote-max-sku', 'Цена для КП')
        a = self._assembly_with_skus(sku)
        data = build_assembly_price(a)
        with self.assertRaises(ValueError) as ctx:
            save_price_calculation(a, {
                'currency_id': data['currency_id'],
                'quote_price': '99999999999999999',
                'items': [{'sku_id': sku.id, 'price_no_discount': 100}],
            })
        self.assertIn('слишком', str(ctx.exception))

    def test_saved_calculation_ignores_later_db_price_changes(self):
        from price.models import Currency, PriceHistory, PriceVariety
        sku = self._sku('__calc-db-ref-sku', 'Справочная цена')
        a = self._assembly_with_skus(sku)
        rub = Currency.objects.filter(code='RUB').first()
        retail = PriceVariety.objects.filter(code='rrp-with-vat').first()
        if not (rub and retail):
            self.skipTest('нет справочников валют/видов цен')
        PriceHistory.objects.create(
            sku=sku, price_variety=retail, currency=rub, price=1000,
            is_current=True, is_active=True,
        )
        data = build_assembly_price(a, price_variety=retail)
        item = data['items'][0]
        self.assertEqual(item['price_no_discount'], 1000.0)
        self.assertEqual(item['price_source'], 'db')
        self.assertEqual(item['base_price'], 1000.0)
        self.assertEqual(item['base_currency_code'], 'RUB')

        calc = save_price_calculation(a, {
            'name': 'Фиксация',
            'currency_id': data['currency_id'],
            'price_variety_id': data['price_variety_id'],
            'items': [{
                'kind': 'sku', 'sku_id': sku.id,
                'base_price': 1000, 'base_currency_id': rub.id,
                'price_source': 'db', 'price_no_discount': 1000,
                'discount_pct': 10, 'quantity': 2,
                'supplier_price': 50, 'supplier_currency_id': rub.id,
                'markup_pct': 20,
            }],
        })
        # Цена в БД изменилась после фиксации калькуляции.
        PriceHistory.objects.filter(sku=sku, price_variety=retail).update(is_current=False)
        PriceHistory.objects.create(
            sku=sku, price_variety=retail, currency=rub, price=1500,
            is_current=True, is_active=True,
        )
        saved = build_assembly_price(a, calculation=calc)
        it = saved['items'][0]
        self.assertEqual(it['price_no_discount'], 1000.0)
        self.assertEqual(it['base_price'], 1000.0)
        self.assertEqual(it['discount_pct'], 10.0)
        self.assertEqual(it['price'], 900.0)
        self.assertEqual(it['supplier_price'], 50.0)
        self.assertEqual(it['markup_pct'], 20.0)
        self.assertEqual(it['price_source'], 'db')
        self.assertEqual(saved['total'], 1800.0)

    def test_manual_rates_cross_conversion_and_recompute(self):
        from datetime import date
        from price.models import Currency, ExchangeRate, PriceVariety
        sku_db = self._sku('__calc-rate-db-sku', 'Валютная из БД')
        sku_calc = self._sku('__calc-rate-calc-sku', 'Через калькулятор')
        sku_man = self._sku('__calc-rate-man-sku', 'Вручную')
        a = self._assembly_with_skus(sku_db, sku_calc, sku_man)
        rub = Currency.objects.filter(code='RUB').first()
        usd = Currency.objects.filter(code='USD').first()
        eur = Currency.objects.filter(code='EUR').first()
        if not (rub and usd and eur):
            self.skipTest('нет валют RUB/USD/EUR')
        ExchangeRate.objects.update_or_create(
            currency='USD', date=date(2030, 1, 1), defaults={'rate': 80, 'nominal': 1},
        )
        ExchangeRate.objects.update_or_create(
            currency='EUR', date=date(2030, 1, 1), defaults={'rate': 90, 'nominal': 1},
        )
        calc = save_price_calculation(a, {
            'name': 'С ручным курсом',
            'document_date': '2030-01-01',
            'currency_id': rub.id,
            'price_variety_id': PriceVariety.objects.filter(code='rrp-with-vat').first().id,
            'rates': {'USD': 100},
            'items': [
                {'kind': 'sku', 'sku_id': sku_db.id,
                 'base_price': 100, 'base_currency_id': usd.id,
                 'base_price_rub': 8000,
                 'price_source': 'db', 'price_no_discount': 8000, 'quantity': 1},
                {'kind': 'sku', 'sku_id': sku_calc.id,
                 'supplier_price': 10, 'supplier_currency_id': usd.id,
                 'markup_pct': 20, 'price_source': 'calculator',
                 'price_no_discount': 960, 'quantity': 1},
                {'kind': 'sku', 'sku_id': sku_man.id,
                 'price_source': 'manual', 'price_no_discount': 500, 'quantity': 2},
            ],
        })
        saved = build_assembly_price(a, calculation=calc)
        # Снимок ЦБ отдельно, действующие курсы — с ручным USD.
        self.assertAlmostEqual(saved['cb_rates']['USD'], 80.0, places=4)
        self.assertAlmostEqual(saved['cb_rates']['EUR'], 90.0, places=4)
        self.assertAlmostEqual(saved['rates']['USD'], 100.0, places=4)
        self.assertAlmostEqual(saved['rates']['EUR'], 112.5, places=4)  # 90 * 100/80
        self.assertTrue(saved['rates_manual'])

        it_db, it_calc, it_man = saved['items']
        self.assertEqual(it_db['price_no_discount'], 10000.0)   # 100 USD * 100
        self.assertEqual(it_calc['price_no_discount'], 1200.0)  # 10 USD * 100 * 1.2
        self.assertEqual(it_man['price_no_discount'], 500.0)    # ручная не пересчиталась
        self.assertEqual(saved['total'], 12200.0)                # 10000 + 1200 + 1000

        # Без ручных курсов (как они есть в ЦБ на дату) — флаг снимается.
        calc2 = save_price_calculation(a, {
            'calculation_id': calc.id,
            'currency_id': rub.id,
            'price_variety_id': calc.price_variety_id,
            'rates': {'USD': 80, 'EUR': 90},
            'items': [
                {'kind': 'sku', 'sku_id': sku_db.id,
                 'base_price': 100, 'base_currency_id': usd.id,
                 'price_source': 'db', 'quantity': 1},
                {'kind': 'sku', 'sku_id': sku_calc.id,
                 'supplier_price': 10, 'supplier_currency_id': usd.id,
                 'markup_pct': 20, 'price_source': 'calculator', 'quantity': 1},
                {'kind': 'sku', 'sku_id': sku_man.id,
                 'price_source': 'manual', 'price_no_discount': 500, 'quantity': 2},
            ],
        })
        saved2 = build_assembly_price(a, calculation=calc2)
        self.assertAlmostEqual(saved2['rates']['USD'], 80.0, places=4)
        self.assertFalse(saved2['rates_manual'])
        self.assertEqual(saved2['items'][0]['price_no_discount'], 8000.0)
        self.assertEqual(saved2['items'][1]['price_no_discount'], 960.0)

    def test_document_built_from_calculation_skips_text_rows(self):
        from price.models import Currency, PriceVariety
        from price.services.complex_document import build_document_from_assembly
        sku = self._sku('__calc-doc-sku', 'В документ')
        a = self._assembly_with_skus(sku)
        rub = Currency.objects.filter(code='RUB').first()
        retail = PriceVariety.objects.filter(code='rrp-with-vat').first()
        if not (rub and retail):
            self.skipTest('нет справочников валют/видов цен')
        calc = save_price_calculation(a, {
            'name': 'Калькуляция для документа',
            'currency_id': rub.id,
            'price_variety_id': retail.id,
            'items': [
                {'kind': 'sku', 'sku_id': sku.id, 'price_no_discount': 700, 'quantity': 1},
                {'kind': 'text', 'name': 'Услуга', 'price_no_discount': 300, 'quantity': 1},
            ],
        })
        doc = build_document_from_assembly(a, {'calculation_id': calc.id})
        self.assertEqual(doc.calculation_id, calc.id)
        rows = list(doc.items.all())
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].sku_id, sku.id)
        self.assertEqual(rows[0].price, 700)
        self.assertEqual(doc.name, 'Калькуляция для документа')

    def test_document_from_text_only_calculation_rejected(self):
        from price.models import ComplexPriceDocument, Currency, PriceVariety
        from price.services.complex_document import build_document_from_assembly

        rub = Currency.objects.filter(code='RUB').first()
        retail = PriceVariety.objects.filter(code='rrp-with-vat').first()
        if not (rub and retail):
            self.skipTest('нет справочников валют/видов цен')
        a = self._assembly()
        calc = save_price_calculation(a, {
            'currency_id': rub.id,
            'price_variety_id': retail.id,
            'items': [{'kind': 'text', 'name': 'Доставка',
                       'price_no_discount': 500, 'quantity': 1}],
        })
        with self.assertRaises(ValueError) as ctx:
            build_document_from_assembly(a, {'calculation_id': calc.id})
        self.assertIn('Нечего формировать', str(ctx.exception))
        self.assertFalse(ComplexPriceDocument.objects.filter(calculation=calc).exists())

    def test_price_sku_search_api(self):
        from rest_framework.test import APIClient
        from price.models import Currency, PriceHistory, PriceVariety
        from project_customers.models.user import ProjectCustomerUser

        sku = self._sku('__calc-search-unique', 'Поиск в калькуляции')
        a = self._assembly_with_skus(sku)
        rub = Currency.objects.filter(code='RUB').first()
        retail = PriceVariety.objects.filter(code='rrp-with-vat').first()
        if not (rub and retail):
            self.skipTest('нет справочников')
        profile = (ProjectCustomerUser.objects
                   .filter(system_groups__code='administrators', user__isnull=False)
                   .select_related('user').first())
        if profile is None:
            self.skipTest('нет профиля administrators с Django User')
        PriceHistory.objects.create(
            sku=sku, price_variety=retail, currency=rub, price=1234,
            is_current=True, is_active=True,
        )
        client = APIClient()
        client.force_login(profile.user)
        session = client.session
        session['customer_user_id'] = profile.id
        session.save()
        resp = client.get(
            f'/api/configurator/assemblies/{a.id}/price/sku-search/',
            {'q': '__calc-search-unique', 'currency_id': rub.id, 'price_variety_id': retail.id},
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        results = resp.data['results']
        self.assertTrue(any(r['id'] == sku.id for r in results))
        found = next(r for r in results if r['id'] == sku.id)
        self.assertEqual(found['base_price'], 1234.0)
        self.assertEqual(found['base_currency_code'], 'RUB')
        self.assertEqual(found['price_no_discount'], 1234.0)

    def test_price_sku_search_uses_calculation_rates(self):
        """sku-search с calculation_id считает справочную цену по курсам калькуляции."""
        from datetime import date
        from rest_framework.test import APIClient
        from price.models import Currency, ExchangeRate, PriceHistory, PriceVariety
        from project_customers.models.user import ProjectCustomerUser

        sku = self._sku('__calc-search-rates-sku', 'Курсы калькуляции')
        a = self._assembly_with_skus(sku)
        rub = Currency.objects.filter(code='RUB').first()
        usd = Currency.objects.filter(code='USD').first()
        retail = PriceVariety.objects.filter(code='rrp-with-vat').first()
        if not (rub and usd and retail):
            self.skipTest('нет справочников валют/видов цен')
        ExchangeRate.objects.update_or_create(
            currency='USD', date=date(2030, 1, 1), defaults={'rate': 80, 'nominal': 1},
        )
        PriceHistory.objects.create(
            sku=sku, price_variety=retail, currency=usd, price=100,
            is_current=True, is_active=True,
        )
        calc = save_price_calculation(a, {
            'currency_id': rub.id,
            'price_variety_id': retail.id,
            'document_date': '2030-01-01',
            'rates': {'USD': 100},
            'items': [{'kind': 'sku', 'sku_id': sku.id,
                       'base_price': 100, 'base_currency_id': usd.id,
                       'price_source': 'db', 'quantity': 1}],
        })
        profile = (ProjectCustomerUser.objects
                   .filter(system_groups__code='administrators', user__isnull=False)
                   .select_related('user').first())
        if profile is None:
            self.skipTest('нет профиля administrators с Django User')
        client = APIClient()
        client.force_login(profile.user)
        session = client.session
        session['customer_user_id'] = profile.id
        session.save()
        url = f'/api/configurator/assemblies/{a.id}/price/sku-search/'
        base_params = {'q': '__calc-search-rates-sku', 'currency_id': rub.id,
                       'price_variety_id': retail.id}
        # По курсу ЦБ БД (80 ₽/USD): 100 USD = 8000 ₽.
        resp_db = client.get(url, base_params)
        self.assertEqual(resp_db.status_code, 200, resp_db.content)
        found_db = next(r for r in resp_db.data['results'] if r['id'] == sku.id)
        self.assertEqual(found_db['price_no_discount'], 8000.0)
        # С calculation_id — по ручному курсу калькуляции (100 ₽/USD): 10000 ₽.
        resp_calc = client.get(url, {**base_params, 'calculation_id': calc.id})
        self.assertEqual(resp_calc.status_code, 200, resp_calc.content)
        found_calc = next(r for r in resp_calc.data['results'] if r['id'] == sku.id)
        self.assertEqual(found_calc['price_no_discount'], 10000.0)

    def test_price_chain_allows_admin_prices_without_configurator_rules(self):
        """Цепочка калькуляция → документ доступна и с правом admin.prices."""
        from rest_framework.test import APIClient
        from django.contrib.auth.models import User
        from price.models import Currency, PriceVariety
        from project_customers.models import (
            ProjectCustomer, ProjectCustomerUser, SystemGroup,
        )

        sku = self._sku('__calc-chain-perm-sku', 'Права цепочки')
        a = self._assembly_with_skus(sku)
        rub = Currency.objects.filter(code='RUB').first()
        retail = PriceVariety.objects.filter(code='rrp-with-vat').first()
        if not (rub and retail):
            self.skipTest('нет справочников валют/видов цен')
        group = SystemGroup.objects.create(
            code='__calc_prices_only', name='Цены без правил',
            object_permissions={'admin.prices': ['edit']},
        )
        customer = ProjectCustomer.objects.create(name='__calc_chain_customer')
        django_user = User.objects.create_user('__calc_chain_user', password='pass')
        profile = ProjectCustomerUser.objects.create(
            customer=customer, login='__calc_chain_profile',
            first_name='Ц', last_name='Права', user=django_user,
        )
        profile.system_groups.add(group)
        client = APIClient()
        client.force_login(django_user)
        session = client.session
        session['customer_user_id'] = profile.id
        session.save()

        # Сохранить калькуляцию (право admin.prices, без configurator.rules).
        resp = client.post(
            f'/api/configurator/assemblies/{a.id}/price-calculations/',
            {'currency_id': rub.id, 'price_variety_id': retail.id,
             'items': [{'sku_id': sku.id, 'price_no_discount': 100}]},
            format='json',
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        calc_id = resp.data['calculation_id']
        # И сформировать документ установки цен.
        doc_resp = client.post(
            f'/api/configurator/assemblies/{a.id}/price-document/',
            {'calculation_id': calc_id}, format='json',
        )
        self.assertEqual(doc_resp.status_code, 201, doc_resp.content)

        # Профиль без прав вовсе — 403 на сохранение калькуляции.
        group.object_permissions = {}
        group.save()
        denied = client.post(
            f'/api/configurator/assemblies/{a.id}/price-calculations/',
            {'currency_id': rub.id, 'price_variety_id': retail.id,
             'items': [{'sku_id': sku.id, 'price_no_discount': 100}]},
            format='json',
        )
        self.assertEqual(denied.status_code, 403)

    def test_apply_rate_change_scales_cross_rates(self):
        from assemblies.services.price import apply_rate_change, rates_are_manual
        rates = {'RUB': 1, 'USD': 80, 'EUR': 90}
        changed = apply_rate_change(rates, 'USD', 100)
        self.assertEqual(changed['USD'], 100)
        self.assertEqual(changed['RUB'], 1)
        self.assertAlmostEqual(float(changed['EUR']), 112.5, places=4)
        self.assertFalse(rates_are_manual(rates, {'RUB': 1, 'USD': 80, 'EUR': 90}))
        self.assertTrue(rates_are_manual(changed, rates))
        with self.assertRaises(ValueError):
            apply_rate_change(rates, 'USD', 0)
        self.assertEqual(apply_rate_change(rates, 'RUB', 5)['RUB'], 1)

    # ── Старый PriceDocument: учёт валюты ──

    def test_price_document_keeps_other_currency_current(self):
        from price.models import (
            Currency, PriceDocument, PriceDocumentItem, PriceHistory, PriceVariety,
        )
        sku = self._sku('__price-doc-currency-sku', 'Старый документ')
        rub = Currency.objects.filter(code='RUB').first()
        usd = Currency.objects.filter(code='USD').first()
        retail = PriceVariety.objects.filter(code='rrp-with-vat').first()
        if not (rub and usd and retail):
            self.skipTest('нет справочников валют/видов цен')

        # Актуальные цены в двух валютах (как после калькулятора).
        PriceHistory.objects.create(
            sku=sku, price_variety=retail, currency=rub, price=1000, is_current=True,
        )
        PriceHistory.objects.create(
            sku=sku, price_variety=retail, currency=usd, price=12, is_current=True,
        )

        doc = PriceDocument.objects.create(
            name='__price-doc-currency', default_price_variety=retail,
            default_currency=usd,
        )
        PriceDocumentItem.objects.create(
            document=doc, sku=sku, price_variety=retail, currency=usd, price=15,
        )
        doc.register_changes()

        # USD-цена документа актуальна, RUB-цена не погашена.
        cur_usd = PriceHistory.objects.filter(
            sku=sku, price_variety=retail, currency=usd, is_current=True, is_active=True,
        ).order_by('-id').first()
        self.assertIsNotNone(cur_usd)
        self.assertEqual(cur_usd.price, 15)
        self.assertTrue(PriceHistory.objects.filter(
            sku=sku, price_variety=retail, currency=rub, is_current=True, is_active=True,
        ).exists())

        doc.unregister_changes()
        # После отмены USD-запись документа удалена, старая USD-цена восстановлена,
        # RUB-цена осталась актуальной.
        self.assertFalse(PriceHistory.objects.filter(source_document=doc).exists())
        restored = PriceHistory.objects.filter(
            sku=sku, price_variety=retail, currency=usd, is_active=True,
        ).order_by('-id').first()
        self.assertTrue(restored.is_current)
        self.assertEqual(restored.price, 12)
        self.assertTrue(PriceHistory.objects.filter(
            sku=sku, price_variety=retail, currency=rub, is_current=True, is_active=True,
        ).exists())

    # ── Комплексный документ установки цен ──

    def _complex_doc_payload(self, sku, usd, rub, retail, cost):
        return {
            'name': 'Тест комплексного документа',
            'currency_id': usd.id,
            'price_variety_id': retail.id,
            'items': [{
                'sku_id': sku.id,
                'price_no_discount': 100,
                'supplier_price': 50,
                'supplier_currency_id': usd.id,
            }],
        }

    def test_complex_document_build_rows_and_sort(self):
        from price.models import ComplexPriceDocument, Currency, PriceVariety
        from price.services.complex_document import build_document_from_assembly
        from datetime import date
        from price.models import ExchangeRate

        sku_b = self._sku('__cdoc-b-sku', 'Б')
        sku_a = self._sku('__cdoc-a-sku', 'А')
        a = self._assembly_with_skus(sku_b, sku_a)
        rub = Currency.objects.filter(code='RUB').first()
        usd = Currency.objects.filter(code='USD').first()
        retail = PriceVariety.objects.filter(code='rrp-with-vat').first()
        cost = PriceVariety.objects.filter(code='sc-with-vat').first()
        if not (rub and usd and retail and cost):
            self.skipTest('нет справочников валют/видов цен')
        ExchangeRate.objects.update_or_create(
            currency='USD', date=date(2030, 1, 1), defaults={'rate': 90, 'nominal': 1},
        )

        doc = build_document_from_assembly(a, {
            'name': 'Комплекс',
            'currency_id': usd.id,
            'price_variety_id': retail.id,
            'items': [
                {'sku_id': sku_b.id, 'price_no_discount': 100,
                 'supplier_price': 50, 'supplier_currency_id': usd.id},
                {'sku_id': sku_a.id, 'price_no_discount': 200},
            ],
        })
        self.assertEqual(doc.status, ComplexPriceDocument.Status.DRAFT)
        self.assertEqual(doc.assembly_id, a.id)
        rows = list(doc.items.order_by('sorting_order'))
        # sku_a: розница USD 200 + RUB 18000; sku_b: розница USD 100 + RUB 9000
        # + себестоимость USD 50.
        self.assertEqual(len(rows), 5)
        keys = [(r.sku_id, r.price_variety_id, r.currency_id) for r in rows]
        # Сортировка SKU → тип цены → валюта: RUB (sorting_order 2) раньше USD (4).
        self.assertEqual(keys[0], (sku_a.id, retail.id, rub.id))
        self.assertEqual(keys[1], (sku_a.id, retail.id, usd.id))
        self.assertEqual(rows[0].price, 18000)   # 200 USD × 90
        self.assertEqual(rows[1].price, 200)
        self.assertIn((sku_b.id, cost.id, usd.id), keys)
        self.assertEqual(len(keys), len(set(keys)))

    def test_complex_document_save_post_unpost(self):
        from decimal import Decimal
        from price.models import (
            ComplexPriceDocument, Currency, PriceHistory, PriceVariety,
        )
        from price.services.complex_document import (
            build_document_from_assembly, post_document, save_document,
            unpost_document,
        )

        sku = self._sku('__cdoc-post-sku', 'Проведение')
        a = self._assembly_with_skus(sku)
        rub = Currency.objects.filter(code='RUB').first()
        usd = Currency.objects.filter(code='USD').first()
        retail = PriceVariety.objects.filter(code='rrp-with-vat').first()
        if not (rub and usd and retail):
            self.skipTest('нет справочников валют/видов цен')

        # Предыдущая актуальная цена в RUB.
        PriceHistory.objects.create(
            sku=sku, price_variety=retail, currency=rub, price=500,
            is_current=True, is_active=True,
        )
        doc = build_document_from_assembly(a, {
            'currency_id': rub.id, 'price_variety_id': retail.id,
            'items': [{'sku_id': sku.id, 'price_no_discount': 700}],
        })
        # «Записать» — цены в PriceHistory не меняются.
        save_document(doc, {
            'items': [{
                'sku_id': sku.id, 'price_variety_id': retail.id,
                'currency_id': rub.id, 'price': 750,
            }],
        })
        doc.refresh_from_db()
        self.assertEqual(doc.status, ComplexPriceDocument.Status.DRAFT)
        self.assertEqual(doc.items.get().price, Decimal('750.00'))
        self.assertFalse(PriceHistory.objects.filter(source_complex_document=doc).exists())
        self.assertTrue(PriceHistory.objects.get(
            sku=sku, price_variety=retail, currency=rub, is_current=True,
        ).price == Decimal('500.00'))

        # «Провести» — новая актуальная цена, старая деактивирована.
        post_document(doc)
        doc.refresh_from_db()
        self.assertEqual(doc.status, ComplexPriceDocument.Status.POSTED)
        current = PriceHistory.objects.filter(
            sku=sku, price_variety=retail, currency=rub, is_current=True, is_active=True,
        )
        self.assertEqual(current.count(), 1)
        self.assertEqual(current.get().price, Decimal('750.00'))
        self.assertEqual(current.get().source_complex_document_id, doc.id)

        # Отмена проведения — запись документа удалена, старая цена снова актуальна.
        unpost_document(doc)
        doc.refresh_from_db()
        self.assertEqual(doc.status, ComplexPriceDocument.Status.DRAFT)
        self.assertFalse(PriceHistory.objects.filter(source_complex_document=doc).exists())
        self.assertTrue(PriceHistory.objects.get(
            sku=sku, price_variety=retail, currency=rub, is_current=True,
        ).price == Decimal('500.00'))

    def test_complex_document_survives_assembly_delete(self):
        from price.models import ComplexPriceDocument, Currency, PriceVariety
        from price.services.complex_document import build_document_from_assembly

        sku = self._sku('__cdoc-del-sku', 'Удаление сборки')
        a = self._assembly_with_skus(sku)
        rub = Currency.objects.filter(code='RUB').first()
        retail = PriceVariety.objects.filter(code='rrp-with-vat').first()
        if not (rub and retail):
            self.skipTest('нет справочников валют/видов цен')
        doc = build_document_from_assembly(a, {
            'currency_id': rub.id, 'price_variety_id': retail.id,
            'items': [{'sku_id': sku.id, 'price_no_discount': 100}],
        })
        doc_id = doc.id
        a.delete()
        doc = ComplexPriceDocument.objects.get(pk=doc_id)
        self.assertIsNone(doc.assembly_id)
        self.assertEqual(doc.items.count(), 1)

    def test_complex_document_api_flow(self):
        from rest_framework.test import APIClient
        from price.models import ComplexPriceDocument, Currency, PriceVariety
        from project_customers.models.user import ProjectCustomerUser

        sku = self._sku('__cdoc-api-sku', 'API')
        a = self._assembly_with_skus(sku)
        rub = Currency.objects.filter(code='RUB').first()
        retail = PriceVariety.objects.filter(code='rrp-with-vat').first()
        if not (rub and retail):
            self.skipTest('нет справочников валют/видов цен')

        # Профиль с правом admin.prices (группа administrators) и его Django User.
        profile = (ProjectCustomerUser.objects
                   .filter(system_groups__code='administrators', user__isnull=False)
                   .select_related('user').first())
        if profile is None:
            self.skipTest('нет профиля administrators с Django User')

        client = APIClient()
        client.force_login(profile.user)
        session = client.session
        session['customer_user_id'] = profile.id
        session.save()

        resp = client.post(
            f'/api/configurator/assemblies/{a.id}/price-document/',
            {'currency_id': rub.id, 'price_variety_id': retail.id,
             'items': [{'sku_id': sku.id, 'price_no_discount': 100}]},
            format='json',
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        doc_id = resp.data['id']
        self.assertEqual(ComplexPriceDocument.objects.get(pk=doc_id).assembly_id, a.id)

        detail = client.get(f'/api/admin/prices/complex-documents/{doc_id}/')
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(len(detail.data['items']), 1)

        posted = client.post(
            f'/api/admin/prices/complex-documents/{doc_id}/post/', {}, format='json',
        )
        self.assertEqual(posted.status_code, 200, posted.content)
        self.assertEqual(posted.data['status'], 'posted')

        unposted = client.post(
            f'/api/admin/prices/complex-documents/{doc_id}/unpost/', {}, format='json',
        )
        self.assertEqual(unposted.status_code, 200, unposted.content)
        self.assertEqual(unposted.data['status'], 'draft')

        listing = client.get(
            f'/api/admin/prices/complex-documents/?assembly_id={a.id}'
        )
        self.assertEqual(listing.status_code, 200)
        self.assertTrue(any(r['id'] == doc_id for r in listing.data['data']))

    def test_price_snapshot_prefers_rub(self):
        from price.models import Currency, PriceHistory, PriceVariety
        from price.views.price_snapshot import PriceSnapshotView

        sku = self._sku('__snapshot-rub-sku', 'Срез')
        rub = Currency.objects.filter(code='RUB').first()
        usd = Currency.objects.filter(code='USD').first()
        retail = PriceVariety.objects.filter(code='rrp-with-vat').first()
        if not (rub and usd and retail):
            self.skipTest('нет справочников валют/видов цен')
        PriceHistory.objects.create(
            sku=sku, price_variety=retail, currency=usd, price=100,
            is_current=True, is_active=True,
        )
        PriceHistory.objects.create(
            sku=sku, price_variety=retail, currency=rub, price=9000,
            is_current=True, is_active=True,
        )
        qs = PriceHistory.objects.filter(sku=sku, is_active=True)
        entry = PriceSnapshotView()._latest(qs)
        self.assertIsNotNone(entry)
        self.assertEqual(entry.currency.code, 'RUB')
        self.assertEqual(entry.price, 9000)

    def test_price_snapshot_freshness_beats_currency(self):
        """Более свежая цена в другой валюте важнее старой RUB."""
        from datetime import date
        from price.models import Currency, PriceHistory, PriceVariety
        from price.views.price_snapshot import PriceSnapshotView

        sku = self._sku('__snapshot-fresh-sku', 'Свежесть')
        rub = Currency.objects.filter(code='RUB').first()
        usd = Currency.objects.filter(code='USD').first()
        retail = PriceVariety.objects.filter(code='rrp-with-vat').first()
        if not (rub and usd and retail):
            self.skipTest('нет справочников валют/видов цен')
        PriceHistory.objects.create(
            sku=sku, price_variety=retail, currency=rub, price=9000,
            price_date=date(2026, 1, 1), is_current=True, is_active=True,
        )
        PriceHistory.objects.create(
            sku=sku, price_variety=retail, currency=usd, price=100,
            price_date=date(2026, 6, 1), is_current=True, is_active=True,
        )
        qs = PriceHistory.objects.filter(sku=sku, is_active=True)
        entry = PriceSnapshotView()._latest(qs)
        self.assertIsNotNone(entry)
        self.assertEqual(entry.currency.code, 'USD')
        self.assertEqual(entry.price, 100)

    def test_complex_document_stale_date_keeps_fresh_price_current(self):
        """Проведение документа задним числом не перекрывает более свежую цену."""
        from datetime import date
        from price.models import (
            ComplexPriceDocument, Currency, PriceHistory, PriceVariety,
        )
        from price.services.complex_document import (
            build_document_from_assembly, post_document,
        )

        sku = self._sku('__cdoc-stale-sku', 'Задним числом')
        a = self._assembly_with_skus(sku)
        rub = Currency.objects.filter(code='RUB').first()
        retail = PriceVariety.objects.filter(code='rrp-with-vat').first()
        if not (rub and retail):
            self.skipTest('нет справочников валют/видов цен')
        PriceHistory.objects.create(
            sku=sku, price_variety=retail, currency=rub, price=1000,
            price_date=date(2026, 6, 1), is_current=True, is_active=True,
        )
        doc = build_document_from_assembly(a, {
            'currency_id': rub.id, 'price_variety_id': retail.id,
            'document_date': '2026-01-01',
            'items': [{'sku_id': sku.id, 'price_no_discount': 500}],
        })
        post_document(doc)
        doc.refresh_from_db()
        self.assertEqual(doc.status, ComplexPriceDocument.Status.POSTED)

        # Свежая цена осталась актуальной, строка документа — в истории.
        current = PriceHistory.objects.filter(
            sku=sku, price_variety=retail, currency=rub,
            is_current=True, is_active=True,
        )
        self.assertEqual(current.count(), 1)
        self.assertEqual(current.get().price, 1000)
        stale = PriceHistory.objects.get(source_complex_document=doc)
        self.assertFalse(stale.is_current)
        self.assertEqual(stale.price, 500)

        # Отмена проведения не меняет состояние среза.
        doc.unregister_changes()
        self.assertEqual(
            PriceHistory.objects.get(
                sku=sku, price_variety=retail, currency=rub, is_current=True,
            ).price,
            1000,
        )

    def test_complex_document_validation_errors(self):
        from price.models import Currency, PriceVariety
        from price.services.complex_document import (
            build_document_from_assembly, save_document,
        )

        sku = self._sku('__cdoc-val-sku', 'Валидация')
        a = self._assembly_with_skus(sku)
        rub = Currency.objects.filter(code='RUB').first()
        retail = PriceVariety.objects.filter(code='rrp-with-vat').first()
        if not (rub and retail):
            self.skipTest('нет справочников валют/видов цен')
        doc = build_document_from_assembly(a, {
            'currency_id': rub.id, 'price_variety_id': retail.id,
            'items': [{'sku_id': sku.id, 'price_no_discount': 100}],
        })
        base = {'sku_id': sku.id, 'price_variety_id': retail.id,
                'currency_id': rub.id, 'price': 100}

        def assert_error(part, fn):
            with self.assertRaises(ValueError) as ctx:
                fn()
            self.assertIn(part, str(ctx.exception))

        # Дубликат комбинации SKU × тип цены × валюта.
        assert_error('повторяющаяся комбинация',
                     lambda: save_document(doc, {'items': [base, dict(base)]}))
        # Пустое название.
        assert_error('Название документа обязательно',
                     lambda: save_document(doc, {'name': '   '}))
        # Некорректная дата.
        assert_error('Некорректная дата',
                     lambda: save_document(doc, {'document_date': '2026-13-99'}))
        # Несуществующий SKU.
        assert_error('несуществующий SKU', lambda: save_document(
            doc, {'items': [{**base, 'sku_id': 99999999}]}))
        # Некорректный id типа цены.
        assert_error('некорректный идентификатор', lambda: save_document(
            doc, {'items': [{**base, 'price_variety_id': 'abc'}]}))
        # После ошибок документ не изменился.
        doc.refresh_from_db()
        self.assertEqual(doc.items.get().price, 100)

    def test_complex_document_put_and_delete_api(self):
        from rest_framework.test import APIClient
        from price.models import ComplexPriceDocument, Currency, PriceVariety
        from project_customers.models.user import ProjectCustomerUser

        sku = self._sku('__cdoc-put-sku', 'PUT API')
        a = self._assembly_with_skus(sku)
        rub = Currency.objects.filter(code='RUB').first()
        retail = PriceVariety.objects.filter(code='rrp-with-vat').first()
        if not (rub and retail):
            self.skipTest('нет справочников валют/видов цен')
        profile = (ProjectCustomerUser.objects
                   .filter(system_groups__code='administrators', user__isnull=False)
                   .select_related('user').first())
        if profile is None:
            self.skipTest('нет профиля administrators с Django User')
        client = APIClient()
        client.force_login(profile.user)
        session = client.session
        session['customer_user_id'] = profile.id
        session.save()

        resp = client.post(
            f'/api/configurator/assemblies/{a.id}/price-document/',
            {'currency_id': rub.id, 'price_variety_id': retail.id,
             'items': [{'sku_id': sku.id, 'price_no_discount': 100}]},
            format='json',
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        doc_id = resp.data['id']

        # PUT — «Записать»: редактирование шапки и строки.
        put = client.put(
            f'/api/admin/prices/complex-documents/{doc_id}/',
            {'name': 'Переименован',
             'items': [{'sku_id': sku.id, 'price_variety_id': retail.id,
                        'currency_id': rub.id, 'price': 123.45}]},
            format='json',
        )
        self.assertEqual(put.status_code, 200, put.content)
        self.assertEqual(put.data['name'], 'Переименован')
        self.assertEqual(put.data['items'][0]['price'], 123.45)

        # PUT с дубликатом — 400.
        bad = client.put(
            f'/api/admin/prices/complex-documents/{doc_id}/',
            {'items': [
                {'sku_id': sku.id, 'price_variety_id': retail.id,
                 'currency_id': rub.id, 'price': 1},
                {'sku_id': sku.id, 'price_variety_id': retail.id,
                 'currency_id': rub.id, 'price': 2},
            ]},
            format='json',
        )
        self.assertEqual(bad.status_code, 400)
        self.assertIn('error', bad.data)

        # DELETE — мягкое удаление.
        dele = client.delete(f'/api/admin/prices/complex-documents/{doc_id}/')
        self.assertEqual(dele.status_code, 200, dele.content)
        doc = ComplexPriceDocument.objects.get(pk=doc_id)
        self.assertEqual(doc.status, ComplexPriceDocument.Status.DELETED)
        listing = client.get('/api/admin/prices/complex-documents/?status=draft')
        self.assertEqual(listing.status_code, 200)
        self.assertFalse(any(r['id'] == doc_id for r in listing.data['data']))

    def test_complex_document_search_by_code_and_sort_after_save(self):
        from price.models import Currency, PriceVariety
        from price.services.complex_document import (
            build_document_from_assembly, document_list, save_document,
        )

        sku_b = self._sku('__cdoc-sort-b', 'Б')
        sku_a = self._sku('__cdoc-sort-a', 'А')
        a = self._assembly_with_skus(sku_b, sku_a)
        rub = Currency.objects.filter(code='RUB').first()
        usd = Currency.objects.filter(code='USD').first()
        retail = PriceVariety.objects.filter(code='rrp-with-vat').first()
        if not (rub and usd and retail):
            self.skipTest('нет справочников валют/видов цен')
        doc = build_document_from_assembly(a, {
            'name': 'Сортировка после save',
            'currency_id': rub.id, 'price_variety_id': retail.id,
            'items': [{'sku_id': sku_a.id, 'price_no_discount': 10}],
        })
        # Сохраняем строки в обратном порядке — сервер всё равно отсортирует
        # по SKU → тип цены → валюта.
        save_document(doc, {'items': [
            {'sku_id': sku_b.id, 'price_variety_id': retail.id,
             'currency_id': rub.id, 'price': 20},
            {'sku_id': sku_a.id, 'price_variety_id': retail.id,
             'currency_id': usd.id, 'price': 30},
            {'sku_id': sku_a.id, 'price_variety_id': retail.id,
             'currency_id': rub.id, 'price': 10},
        ]})
        codes = [it.sku.code for it in doc.items.order_by('sorting_order')]
        self.assertEqual(codes, [sku_a.code, sku_a.code, sku_b.code])

        found = document_list(search='Сортировка после save')
        self.assertTrue(any(r['id'] == doc.id for r in found['data']))
        # Поиск по коду документа.
        by_code = document_list(search=doc.code) if doc.code else {'data': []}
        self.assertTrue(any(r['id'] == doc.id for r in by_code['data']))


    # ── Срок изготовления, скрытие артикула/бренда, предпросмотр КП ──

    def test_lead_time_saved_and_total_in_calendar_days(self):
        sku1 = self._sku('__lead-sku-1', 'Срок 1')
        sku2 = self._sku('__lead-sku-2', 'Срок 2')
        a = self._assembly_with_skus(sku1, sku2)
        data = build_assembly_price(a)
        calc = save_price_calculation(a, {
            'name': 'Сроки',
            'document_date': '2026-12-28',
            'currency_id': data['currency_id'],
            'price_variety_id': data['price_variety_id'],
            'items': [
                {'sku_id': sku1.id, 'price_no_discount': 100, 'quantity': 1,
                 'lead_time_value': 0, 'lead_time_unit': 'calendar'},
                {'sku_id': sku2.id, 'price_no_discount': 200, 'quantity': 1,
                 'lead_time_value': 5, 'lead_time_unit': 'working'},
            ],
        })
        saved = build_assembly_price(a, calculation=calc)
        by_sku = {it['sku_id']: it for it in saved['items']}
        self.assertEqual(by_sku[sku1.id]['lead_time_label'], 'в наличии')
        self.assertEqual(by_sku[sku2.id]['lead_time_label'], '5 рабочих дней')
        # 2026-12-28 — понедельник: 5 рабочих дней = 7 календарных.
        self.assertEqual(by_sku[sku2.id]['lead_time_calendar_days'], 7)
        self.assertEqual(saved['lead_time_total_days'], 7)
        self.assertEqual(saved['lead_time_total_label'], '7 календарных дней')

    def test_lead_time_validation(self):
        sku = self._sku('__lead-bad', 'Плохой срок')
        a = self._assembly_with_skus(sku)
        data = build_assembly_price(a)
        with self.assertRaises(ValueError):
            save_price_calculation(a, {
                'currency_id': data['currency_id'],
                'price_variety_id': data['price_variety_id'],
                'items': [{
                    'sku_id': sku.id, 'price_no_discount': 1, 'quantity': 1,
                    'lead_time_value': -1,
                }],
            })

    def test_quotation_preview_sections_and_hide_article(self):
        from commercial.services.assembly_quotation_preview import (
            build_assembly_quotation_preview,
        )
        sku = self._sku('__preview-sku', 'Предпросмотр')
        a = self._assembly_with_skus(sku)
        data = build_assembly_price(a)
        calc = save_price_calculation(a, {
            'name': 'Превью',
            'currency_id': data['currency_id'],
            'price_variety_id': data['price_variety_id'],
            'items': [{
                'sku_id': sku.id, 'price_no_discount': 100, 'quantity': 2,
                'hide_article_in_quotation': True,
                'hide_brand_in_quotation': True,
                'lead_time_value': 3, 'lead_time_unit': 'calendar',
            }],
        })
        preview = build_assembly_quotation_preview(a, calculation=calc, options={
            'table_composition': True, 'lead_time': True, 'compliance': False,
            'descriptions': False, 'hide_article': True, 'specification': True,
            'certificates': False,
        })
        self.assertIn('table_composition', preview['sections'])
        self.assertNotIn('compliance', preview['sections'])
        row = preview['table']['rows'][0]
        self.assertEqual(row['article'], '')
        self.assertTrue(row['hide_article'])
        self.assertEqual(row['lead_time'], '3 календарных дня')
        self.assertEqual(preview['lead_time_total_days'], 3)
        spec = preview['specifications'][0]
        self.assertEqual(spec['article'], '')
        self.assertFalse(any(
            (r['label'] or '').strip().lower() in ('бренд', 'brand')
            for r in spec['rows']
        ))

        # Без опции «Не выводить артикул» (глобальной) артикул остаётся —
        # если на строке нет флага «Не показывать в КП артикул».
        preview3 = build_assembly_quotation_preview(a, options={
            'hide_article': False, 'specification': False, 'table_composition': True,
        })
        self.assertEqual(preview3['table']['rows'][0]['article'], sku.code)

    def _auth_client(self):
        """APIClient с профилем administrators (права configurator.rules/admin.prices)."""
        from rest_framework.test import APIClient
        from project_customers.models.user import ProjectCustomerUser

        profile = (ProjectCustomerUser.objects
                   .filter(system_groups__code='administrators', user__isnull=False)
                   .select_related('user').first())
        if profile is None:
            self.skipTest('нет профиля administrators с Django User')
        client = APIClient()
        client.force_login(profile.user)
        session = client.session
        session['customer_user_id'] = profile.id
        session.save()
        return client

    def test_quotation_preview_api(self):
        from rest_framework.test import APIClient

        sku = self._sku('__preview-api-sku', 'API превью')
        a = self._assembly_with_skus(sku)
        # Аноним без прав — 403 (эндпоинты не AllowAny).
        anon = APIClient()
        anon_resp = anon.get(f'/api/configurator/assemblies/{a.id}/quotation/preview/')
        self.assertEqual(anon_resp.status_code, 403)

        client = self._auth_client()
        resp = client.get(f'/api/configurator/assemblies/{a.id}/quotation/preview/')
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertIn('options', body)
        self.assertIn('table', body)

        resp = client.get(
            f'/api/configurator/assemblies/{a.id}/quotation/preview/'
            '?table_composition=0&specification=0&lead_time=0'
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertIsNone(body['table'])
        self.assertEqual(body['sections'], [])

        resp = client.get(
            f'/api/configurator/assemblies/{a.id}/quotation/preview/?calculation_id=abc'
        )
        self.assertEqual(resp.status_code, 400)

        # Пакет сертификатов тоже недоступен анониму.
        cert_anon = anon.get(f'/api/configurator/assemblies/{a.id}/quotation/certificates/')
        self.assertEqual(cert_anon.status_code, 403)

    def test_hide_article_strips_brand_literal_in_template(self):
        """Бренд, вписанный в шаблон литералом (Hy-Lock), тоже скрывается."""
        from commercial.services.assembly_quotation_preview import (
            sku_description, sku_name,
        )
        from sku.models import SKU

        sku = SKU.objects.select_related('brand').filter(pk=408).first()
        if sku is None:
            self.skipTest('нет SKU 408')
        brand = sku.brand.name if sku.brand else ''
        full = sku_description(sku, hide_article=False)
        if brand and brand.lower() not in full.lower():
            self.skipTest('у SKU 408 нет литерального бренда в шаблоне')
        hidden = sku_description(sku, hide_article=True, hide_brand=True)
        hidden_name = sku_name(sku, hide_article=True, hide_brand=True)
        self.assertNotIn(brand.lower(), hidden.lower())
        self.assertNotIn(brand.lower(), hidden_name.lower())
        self.assertNotIn((sku.code or '').lower(), hidden.lower())

    def test_hide_article_filters_spec_brand_in_series_and_article(self):
        """Спецификация: бренд в значении «Серия» и строка «Артикул» скрываются."""
        from commercial.services.assembly_quotation_preview import (
            _build_specifications, _sku_quotation_flags, sku_brand_name,
        )
        from sku.models import SKU

        sku = SKU.objects.select_related('brand').filter(pk=408).first()
        if sku is None:
            self.skipTest('нет SKU 408')
        brand = sku_brand_name(sku)
        items = [{'sku_id': sku.id, 'kind': 'sku', 'code': sku.code,
                  'name': sku.name, 'quantity': 1,
                  'hide_article_in_quotation': True,
                  'hide_brand_in_quotation': True}]
        spec = _build_specifications(items, set(), _sku_quotation_flags(items))[0]
        self.assertFalse(any(
            (r.get('label') or '').strip().lower() in ('бренд', 'brand')
            for r in spec['rows']
        ))
        self.assertFalse(any(
            brand and brand.lower() in (r.get('value') or '').lower()
            for r in spec['rows']
        ))
        self.assertEqual(spec['article'], '')

    def test_hide_article_is_per_row_not_per_sku(self):
        """Один SKU в двух строках: скрывается только отмеченная строка."""
        from commercial.services.assembly_quotation_preview import (
            _build_table, _hidden_row_indexes,
        )

        items = [
            {'sku_id': 408, 'kind': 'sku', 'code': 'CMC-10M-8R', 'name': 'x',
             'quantity': 1, 'hide_article_in_quotation': True},
            {'sku_id': 408, 'kind': 'sku', 'code': 'CMC-10M-8R', 'name': 'x',
             'quantity': 2, 'hide_article_in_quotation': False},
        ]
        hidden = _hidden_row_indexes(items)
        table = _build_table(items, {'lead_time': False}, hidden)
        self.assertEqual(table['rows'][0]['article'], '')
        self.assertTrue(table['rows'][0]['hide_article'])
        self.assertEqual(table['rows'][1]['article'], 'CMC-10M-8R')
        self.assertFalse(table['rows'][1]['hide_article'])

    def test_hide_article_applies_to_compliance_and_certificates(self):
        from commercial.services.assembly_quotation_preview import (
            _build_certificates, _hidden_sku_ids, _sku_quotation_flags,
        )
        from sku.models import SKU

        sku = SKU.objects.filter(pk=9124).first()
        if sku is None:
            self.skipTest('нет SKU 9124')
        items = [{'sku_id': sku.id, 'kind': 'sku', 'code': sku.code,
                  'name': sku.name, 'quantity': 1,
                  'hide_article_in_quotation': True}]
        hidden_ids = _hidden_sku_ids(items)
        flags = _sku_quotation_flags(items)
        certs = _build_certificates(items, hidden_ids, flags)
        self.assertEqual(certs[0]['article'], '')
        self.assertTrue(certs[0]['hide_article'])

    def test_quotation_flags_three_checkboxes(self):
        """Три флага строки калькуляции: не выводить / скрыть артикул / скрыть бренд."""
        from commercial.services.assembly_quotation_preview import (
            _build_certificates, _build_specifications, _build_table,
            sku_brand_name,
        )
        from sku.models import SKU

        sku = SKU.objects.select_related('brand').filter(pk=408).first()
        if sku is None:
            self.skipTest('нет SKU 408')
        brand = sku_brand_name(sku)
        base_item = {
            'sku_id': sku.id, 'kind': 'sku', 'code': sku.code,
            'name': sku.name, 'quantity': 1,
        }
        # «Не выводить в КП» — строка исключается из таблицы и секций.
        hidden_item = {**base_item, 'hide_in_quotation': True}
        table = _build_table([hidden_item], {'lead_time': False})
        self.assertEqual(table['rows'], [])
        self.assertEqual(_build_specifications([hidden_item], {sku.id}), [])
        self.assertEqual(_build_certificates([hidden_item], {sku.id}), [])
        # Только артикул скрыт: бренд остаётся.
        art_item = {**base_item, 'hide_article_in_quotation': True}
        row = _build_table([art_item], {'lead_time': False})['rows'][0]
        self.assertEqual(row['article'], '')
        self.assertTrue(row['hide_article'])
        self.assertFalse(row['hide_brand'])
        self.assertNotIn(sku.code, row['description'] or '')
        # Только бренд скрыт: артикул остаётся, бренд исчезает из описания.
        brand_item = {**base_item, 'hide_brand_in_quotation': True}
        row = _build_table([brand_item], {'lead_time': False})['rows'][0]
        self.assertEqual(row['article'], sku.code)
        self.assertFalse(row['hide_article'])
        self.assertTrue(row['hide_brand'])
        if brand:
            self.assertNotIn(brand.lower(), (row['description'] or '').lower())

    def test_quotation_flags_saved_in_calculation(self):
        sku = self._sku('__flags-sku', 'Флаги КП')
        a = self._assembly_with_skus(sku)
        data = build_assembly_price(a)
        calc = save_price_calculation(a, {
            'currency_id': data['currency_id'],
            'price_variety_id': data['price_variety_id'],
            'items': [{
                'sku_id': sku.id, 'price_no_discount': 10, 'quantity': 1,
                'hide_in_quotation': True,
                'hide_article_in_quotation': True,
                'hide_brand_in_quotation': True,
            }],
        })
        item = calc.items.first()
        self.assertTrue(item.hide_in_quotation)
        self.assertTrue(item.hide_article_in_quotation)
        self.assertTrue(item.hide_brand_in_quotation)
        rebuilt = build_assembly_price(a, calculation=calc)
        ri = rebuilt['items'][0]
        self.assertTrue(ri['hide_in_quotation'])
        self.assertTrue(ri['hide_article_in_quotation'])
        self.assertTrue(ri['hide_brand_in_quotation'])
        # В таблице калькуляции строка присутствует, флаги видны.
        self.assertTrue(any(it['hide_in_quotation'] for it in rebuilt['items']))

    def test_legacy_hide_article_brand_maps_to_both_flags(self):
        sku = self._sku('__legacy-flags-sku', 'Легаси флаги')
        a = self._assembly_with_skus(sku)
        data = build_assembly_price(a)
        calc = save_price_calculation(a, {
            'currency_id': data['currency_id'],
            'price_variety_id': data['price_variety_id'],
            'items': [{
                'sku_id': sku.id, 'price_no_discount': 10, 'quantity': 1,
                'hide_article_brand': True,
            }],
        })
        item = calc.items.first()
        self.assertTrue(item.hide_article_in_quotation)
        self.assertTrue(item.hide_brand_in_quotation)
        self.assertFalse(item.hide_in_quotation)
        # Явные новые флаги (в т.ч. False) перекрывают legacy-ключ.
        calc2 = save_price_calculation(a, {
            'currency_id': data['currency_id'],
            'price_variety_id': data['price_variety_id'],
            'items': [{
                'sku_id': sku.id, 'price_no_discount': 10, 'quantity': 1,
                'hide_article_brand': True,
                'hide_article_in_quotation': False,
                'hide_brand_in_quotation': False,
            }],
        })
        item2 = calc2.items.first()
        self.assertFalse(item2.hide_article_in_quotation)
        self.assertFalse(item2.hide_brand_in_quotation)

    def test_hide_article_brand_parses_string_false(self):
        """Строка «false»/«0» в hide_article_brand не превращается в True."""
        from assemblies.services.price import _to_bool

        self.assertFalse(_to_bool('false'))
        self.assertFalse(_to_bool('0'))
        self.assertFalse(_to_bool(None))
        self.assertTrue(_to_bool('1'))
        self.assertTrue(_to_bool('true'))
        self.assertTrue(_to_bool(True))

    def test_certificates_zip_for_sku_with_cert(self):
        import io
        import zipfile
        from sku.models import SKU
        from commercial.services.assembly_quotation_preview import (
            build_quotation_certificates_zip,
        )

        sku = SKU.objects.filter(pk=9124).first()
        if sku is None:
            self.skipTest('нет SKU 9124')
        a = self._assembly_with_skus(sku)
        result = build_quotation_certificates_zip(a)
        if not result['files']:
            self.skipTest('нет доступных файлов сертификатов (хранилище)')
        zf = zipfile.ZipFile(io.BytesIO(result['bytes']))
        self.assertEqual(len(zf.namelist()), len(result['files']))
        self.assertTrue(all(name.lower().endswith('.pdf') for name in zf.namelist()))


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
