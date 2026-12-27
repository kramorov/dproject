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
