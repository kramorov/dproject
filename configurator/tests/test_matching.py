"""Тесты единого модуля сравнения и рейтинга (configurator/services/matching.py).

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

from configurator.services.matching import (
    numeric_match,
    ip_match,
    material_match,
    evaluate_filter,
    rank_items,
    score_candidate,
    torque_score_da,
    torque_score_sr,
)


class NumericMatchTest(unittest.TestCase):
    def test_temp_min_margin_positive(self):
        res = numeric_match(-60, -196, le=True, kind='°C')
        self.assertEqual(res.assessment, 'compatible')
        self.assertEqual(res.margin, 136.0)
        self.assertGreater(res.penalty, 0)

    def test_exact_zero_penalty(self):
        res = numeric_match(-60, -60, le=True)
        self.assertEqual(res.assessment, 'exact')
        self.assertEqual(res.penalty, 0.0)
        self.assertEqual(res.fit, 1.0)

    def test_mismatch_large_penalty(self):
        res = numeric_match(-60, -20, le=True)
        self.assertEqual(res.assessment, 'mismatch')
        self.assertLess(res.margin, 0)

    def test_temp_max_ge(self):
        res = numeric_match(80, 100, le=False)
        self.assertEqual(res.assessment, 'compatible')
        self.assertEqual(res.margin, 20.0)
        res = numeric_match(80, 60, le=False)
        self.assertEqual(res.assessment, 'mismatch')


class IpMatchTest(unittest.TestCase):
    def test_higher_rank_compatible(self):
        # IP66 (id 5) vs IP65 (id 2)
        from params.models import IpOption
        ip65 = IpOption.objects.filter(ip_rank=65).first()
        ip66 = IpOption.objects.filter(ip_rank=66).first()
        if not ip65 or not ip66:
            self.skipTest('нет IpOption 65/66')
        res = ip_match(ip65.pk, ip66)
        self.assertEqual(res.assessment, 'compatible')
        self.assertEqual(res.margin, 1.0)
        self.assertGreater(res.penalty, 0)

    def test_lower_rank_mismatch(self):
        from params.models import IpOption
        ip65 = IpOption.objects.filter(ip_rank=65).first()
        ip66 = IpOption.objects.filter(ip_rank=66).first()
        if not ip65 or not ip66:
            self.skipTest('нет IpOption 65/66')
        res = ip_match(ip66.pk, ip65)
        self.assertEqual(res.assessment, 'mismatch')


class MaterialMatchUiTest(unittest.TestCase):
    def _fd(self):
        from core.models.filter_definition import FilterType

        class FD:
            filter_type = FilterType.EXACT
            source_model = None
            model_field = 'body_material_id'
            param_name = 'body_material_id'
        return FD()

    def test_stainless_better_has_margin(self):
        from materials.models import MaterialGeneral
        ss = MaterialGeneral.objects.filter(code='stainless-steel').first()
        st = MaterialGeneral.objects.filter(code='steel').first()
        if not ss or not st:
            self.skipTest('нет MaterialGeneral steel/stainless-steel')
        res = material_match(self._fd(), st.pk, ss, {str(st.pk): 'Сталь'})
        self.assertIsNotNone(res)
        self.assertEqual(res.assessment, 'compatible')
        self.assertGreater(res.margin, 0)


class TorqueScoreParityTest(unittest.TestCase):
    def test_da_valid(self):
        res = torque_score_da({'value': 100}, 60)
        self.assertTrue(res['is_valid'])
        self.assertEqual(res['total_score'], 40)

    def test_da_invalid(self):
        res = torque_score_da({'value': 50}, 60)
        self.assertFalse(res['is_valid'])
        self.assertEqual(res['total_score'], 999)

    def test_sr_valid_and_invalid(self):
        spring = {'bto': 100, 'eto': 80}
        pressure = {'bto': 90, 'eto': 70}
        res = torque_score_sr(spring, pressure, 60)
        self.assertTrue(res['is_valid'])
        # центры: spring (100+80)/2=90, pressure (90+70)/2=80 → |60-90|+|60-80| = 50
        self.assertAlmostEqual(res['total_score'], 50.0)
        bad = torque_score_sr(spring, pressure, 85)
        self.assertFalse(bad['is_valid'])

    def test_service_delegates_to_matching(self):
        from pneumatic_actuators.services.torque_selector import TorqueSelectorService
        self.assertEqual(
            TorqueSelectorService.calculate_score_da({'value': 100}, 60),
            torque_score_da({'value': 100}, 60),
        )
        self.assertEqual(
            TorqueSelectorService.calculate_score_sr({'bto': 100, 'eto': 80}, {'bto': 90, 'eto': 70}, 60),
            torque_score_sr({'bto': 100, 'eto': 80}, {'bto': 90, 'eto': 70}, 60),
        )


class RankingTest(unittest.TestCase):
    def test_rank_items_sorts_by_penalty(self):
        class FD:
            param_name = 'temp_min'
            filter_type = 'temp_min'
            model_field = 'temp_min'
            parameter_rule_code = None

            @staticmethod
            def get_nested_attr(obj):
                return obj['temp_min']

        far = {'id': 1, 'code': 'far', 'temp_min': -200}
        near = {'id': 2, 'code': 'near', 'temp_min': -55}
        items = [{'id': 1, 'code': 'far'}, {'id': 2, 'code': 'near'}]
        objs = {1: far, 2: near}
        ranked = rank_items(items, objs, [FD()], {'temp_min': -50})
        self.assertEqual([r['id'] for r in ranked], [2, 1])
        self.assertLess(ranked[0]['match_penalty'], ranked[1]['match_penalty'])
        self.assertGreater(ranked[0]['match_fit'], ranked[1]['match_fit'])

    def test_score_candidate_uses_weights(self):
        class FD:
            param_name = 'temp_min'
            filter_type = 'temp_min'
            model_field = 'temp_min'
            parameter_rule_code = None

            @staticmethod
            def get_nested_attr(obj):
                return obj['temp_min']

        obj = {'temp_min': -60}
        base, _ = score_candidate(obj, [FD()], {'temp_min': -50})
        weighted, _ = score_candidate(obj, [FD()], {'temp_min': -50}, weights={'temp_min': 3.0})
        self.assertAlmostEqual(weighted, base * 3.0)

    def test_missing_object_sorted_last(self):
        class FD:
            param_name = 'temp_min'
            filter_type = 'temp_min'
            model_field = 'temp_min'
            parameter_rule_code = None

            @staticmethod
            def get_nested_attr(obj):
                return obj['temp_min']

        # id=2 отсутствует в objects — не должен всплывать как «точное»
        items = [{'id': 1, 'code': 'ok'}, {'id': 2, 'code': 'lost'}]
        objs = {1: {'temp_min': -60}}
        ranked = rank_items(items, objs, [FD()], {'temp_min': -50})
        self.assertEqual([r['id'] for r in ranked], [1, 2])

    def test_exd_compatible_positive_penalty(self):
        from params.exd_models import ExdOption
        opts = list(ExdOption.objects.all()[:4])
        if len(opts) < 2:
            self.skipTest('нет ExdOption')
        class FD:
            param_name = 'exd_id'
            filter_type = 'exd_compatible'
            model_field = 'exd'
            parameter_rule_code = None

            @staticmethod
            def get_m2m_ids(obj):
                return set(obj)

            @staticmethod
            def classify_match(obj, req, exact_value=None):
                return 'compatible'

        class Obj:
            pass
        # требование — opts[0], фактически — opts[1] (другой вид, но compatible)
        obj = Obj()
        res = evaluate_filter(
            FD(), opts[0].pk, {opts[1].pk}, obj,
            exact_value=None, exd_cache={},
        )
        self.assertEqual(res.assessment, 'compatible')
        self.assertGreater(res.penalty, 0)
        self.assertLess(res.fit, 1.0)

    def test_fit_score_zero_penalty(self):
        from configurator.services.matching import fit_score
        self.assertEqual(fit_score(0), 1.0)
        self.assertLess(fit_score(0.25), 1.0)


def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite()
    for tc in (
        NumericMatchTest, IpMatchTest, MaterialMatchUiTest,
        TorqueScoreParityTest, RankingTest,
    ):
        suite.addTests(loader.loadTestsFromTestCase(tc))
    return suite
