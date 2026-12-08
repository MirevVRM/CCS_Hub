"""Boundary, adversarial and differential checks for early CCS deployment."""

from contextlib import redirect_stdout
from dataclasses import replace
from fractions import Fraction
from io import StringIO
import math
import random
import unittest
from unittest.mock import patch

from analytics import build_result_analytics
from explainer import generate_explanations
from optimizer import OptimizationStatus, generate_results, prepare_model_data, solve_optimization
from tests.test_early_deployment import oracle, plant, system
from validation import MAX_PLANTS, parse_scenario_payload


def solve(plants, settings, **options):
    model = prepare_model_data(plants, settings)
    with redirect_stdout(StringIO()):
        outcome = solve_optimization(model, **options)
    return model, outcome


class EarlyBoundaryTests(unittest.TestCase):
    def test_independent_optimum_on_320_reproducible_small_portfolios(self):
        rng = random.Random(20261123)
        for case in range(320):
            horizon = rng.randint(1, 5)
            plants = [plant(i + 1, rng.randint(1, 16) / 8,
                            rng.choice([1, 1, 1.01, 8]), rng.randint(1, horizon + 1))
                      for i in range(rng.randint(1, 4))]
            settings = system(planning_horizon_y=horizon,
                              minimum_connection_time_y=rng.randint(1, min(3, horizon)),
                              annual_hub_capacity_mtpy=rng.randint(1, 28) / 8,
                              cumulative_storage_capacity_mt=rng.randint(1, 48) / 8,
                              capture_efficiency=rng.choice([0.25, 0.9, 1]))
            with self.subTest(case=case, plants=plants, settings=settings):
                model, outcome = solve(plants, settings)
                self.assertTrue(outcome.succeeded)
                actual = outcome.solution.evaluation
                expected = oracle(plants, settings)
                self.assertEqual((actual.captured_mt, -actual.cost_euro, actual.earlier_start_score), expected)
                rows, years, summary = generate_results(model, outcome.solution)
                self.assertEqual(summary.total_captured_co2_mt, float(expected[0]))
                self.assertEqual(summary.total_capture_cost_euro, float(-expected[1]))
                remaining = Fraction(str(settings.cumulative_storage_capacity_mt))
                rates = {p.id: Fraction(str(p.co2_flow_mtpy)) * Fraction(str(settings.capture_efficiency))
                         for p in plants}
                minimum = settings.minimum_connection_time_y
                for row, source in zip(rows, plants):
                    if row.selected:
                        self.assertGreaterEqual(actual.plant_duration[source.id], minimum)
                        self.assertLessEqual(actual.plant_end[source.id], source.remaining_life_y)
                for year in years:
                    live = {row.plant_id for row, source in zip(rows, plants) if row.selected and
                            row.start_year_index <= year.year_index <= source.remaining_life_y}
                    load = sum((rates[pid] for pid in live), Fraction(0))
                    captured = min(load, remaining)
                    for row in rows:
                        share = captured * rates[row.plant_id] / load if row.plant_id in live else 0
                        self.assertEqual(row.yearly_captured_co2_mt[year.calendar_year], float(share))
                    remaining -= captured
                    self.assertEqual(year.hub_load_mtpy, float(captured))
                    self.assertLessEqual(year.peak_hub_throughput_mtpy, settings.annual_hub_capacity_mtpy)
                    self.assertEqual(year.storage_remaining_mt, float(remaining))

    def test_adjacent_throughput_limits_do_not_round_into_each_other(self):
        for cap, expected in [(math.nextafter(0.3, 0), {2}), (0.3, {1, 2}),
                              (math.nextafter(0.3, 1), {1, 2})]:
            with self.subTest(cap=cap):
                _, out = solve([plant(1, 0.1), plant(2, 0.2)], system(annual_hub_capacity_mtpy=cap))
                self.assertEqual(set(out.solution.evaluation.starts), expected)

    def test_adjacent_storage_limits_and_minimum_actual_duration(self):
        for storage, expected, active_years in [
            (math.nextafter(2, 0), 0, 0), (2, 2, 2), (math.nextafter(2, 3), math.nextafter(2, 3), 3)
        ]:
            with self.subTest(storage=storage):
                model, out = solve([plant(1, 1)], system(minimum_connection_time_y=2,
                                   cumulative_storage_capacity_mt=storage))
                rows, years, summary = generate_results(model, out.solution)
                self.assertEqual(summary.total_captured_co2_mt, expected)
                self.assertEqual(rows[0].active_years, active_years)
                self.assertEqual(summary.storage_filled, bool(active_years))
                if active_years == 3:
                    self.assertEqual(years[2].hub_load_mtpy, 4e-16)
                    self.assertEqual(years[2].peak_hub_throughput_mtpy, 1)

    def test_presolve_and_no_sources_even_when_search_deadline_expires(self):
        for plants, settings in [
            ([], system()), ([plant(1, 1)], system(planning_horizon_y=1, minimum_connection_time_y=2)),
            ([plant(1, 10)], system(annual_hub_capacity_mtpy=1)),
        ]:
            with self.subTest(plants=plants), patch('early_deployment.monotonic', side_effect=[0, 2, 3, 4]):
                model, out = solve(plants, settings, solver_time_limit_seconds=1)
                self.assertEqual(out.status, OptimizationStatus.NO_ALLOWED_STARTS)
                self.assertTrue(out.diagnostics['all_three_objectives_proven'])
                self.assertFalse(out.diagnostics['solver_deadline_exhausted'])
                rows, years, summary = generate_results(model, out.solution, optimization_status=out.status)
                self.assertIsNone(summary.average_capture_cost_euro_per_t)
                self.assertEqual(summary.total_capture_cost_euro, 0)
                self.assertTrue(all(y.storage_remaining_mt == settings.cumulative_storage_capacity_mt for y in years))
                self.assertTrue(all(not row.selected for row in rows))

    def test_extreme_supported_ranges_and_derived_floors(self):
        settings = system(planning_horizon_y=100, minimum_connection_time_y=100, start_year=2500,
                          annual_hub_capacity_mtpy=1e6, cumulative_storage_capacity_mt=1e8)
        model, out = solve([plant(2147483647, 100000, 1e6, 200)], settings)
        rows, years, summary = generate_results(model, out.solution)
        self.assertEqual((rows[0].active_years, years[-1].calendar_year), (100, 2599))
        self.assertEqual((summary.total_captured_co2_mt, summary.total_capture_cost_euro), (1e7, 1e19))
        low = system(planning_horizon_y=1, start_year=1900, annual_hub_capacity_mtpy=1e-9,
                     cumulative_storage_capacity_mt=1e-9, capture_efficiency=1e-9)
        _, out = solve([plant(1, 1, 0.001, 1)], low)
        self.assertEqual(out.solution.evaluation.cost_euro, Fraction(1, 1000000))
        for too_small in (plant(1, 0.99, 0.001, 1), plant(1, 1, 0.00099, 1)):
            with self.subTest(too_small=too_small), self.assertRaises(ValueError):
                prepare_model_data([too_small], low)

    def test_annual_residuals_at_full_and_near_full_capture(self):
        for efficiency, storage, expected in [
            (1.0, 3, [0, 0, 0]),
            (0.9999999999999999, 3, [1e-16, 1e-16, 1e-16]),
            (0.9999999999999999, 1.9999999999999996, [1e-16, 3e-16, 1]),
        ]:
            with self.subTest(efficiency=efficiency, storage=storage):
                model, out = solve([plant(1, 1, life=3)], system(planning_horizon_y=3,
                                   capture_efficiency=efficiency, cumulative_storage_capacity_mt=storage))
                results = generate_results(model, out.solution)
                _, _, _, frame, _, _ = build_result_analytics(model, *results)
                self.assertEqual(frame.residual_co2_mtpy.tolist(), expected)
                self.assertEqual(math.fsum(expected), results[0][0].cumulative_residual_co2_mt)

    def test_calendar_shift_and_input_order_preserve_physical_solution(self):
        plants = [plant(19, 4, 1, 2), plant(4, 3, 10, 5)]
        settings = system(annual_hub_capacity_mtpy=4, cumulative_storage_capacity_mt=12.5)
        a, left = solve(plants, settings)
        b, right = solve(plants[::-1], replace(settings, start_year=2100))
        self.assertEqual(left.solution.evaluation, right.solution.evaluation)
        self.assertEqual(left.solution.stop_time, Fraction(7, 2))
        for x, y in zip(generate_results(a, left.solution)[1], generate_results(b, right.solution)[1]):
            self.assertEqual(y.calendar_year - x.calendar_year, 75)
            self.assertEqual(x.hub_load_mtpy, y.hub_load_mtpy)

    def test_arbitrarily_close_objectives_keep_their_priorities(self):
        settings = system(planning_horizon_y=1, annual_hub_capacity_mtpy=1)
        for competitors, expected_id in [
            ([plant(1, math.nextafter(1, 0), 1), plant(2, 1, 1000000)], 2),
            ([plant(1, 1, math.nextafter(1, 2)), plant(2, 1, 1)], 2),
        ]:
            with self.subTest(plants=competitors):
                _, out = solve(competitors, settings)
                self.assertEqual(out.solution.evaluation.starts, {expected_id: 1})

    def test_stop_just_before_exactly_at_and_after_retirement(self):
        for rate, efficiency, storage, life, horizon, reason in [
            (0.3333333333333333, 0.9000000000000001, 0.6, 2, 3, 'common storage stop'),
            (1, 1, 2, 2, 3, 'Storage fills exactly at source retirement'),
            (1, 1, 3, 2, 3, 'end of its remaining operating life'),
            (1, 1, 2, 3, 2, 'Storage fills exactly at the planning-horizon boundary'),
        ]:
            with self.subTest(reason=reason):
                settings = system(planning_horizon_y=horizon, capture_efficiency=efficiency,
                                  cumulative_storage_capacity_mt=storage)
                model, out = solve([plant(1, rate, life=life)], settings)
                rows, years, summary = generate_results(model, out.solution)
                _, _, _, _, yearly_table, explanations = build_result_analytics(model, rows, years, summary)
                self.assertIn(reason, explanations[0].explanation_text)
                direct = generate_explanations(model.plants, rows, settings, yearly_table, summary.storage_remaining_mt)
                self.assertEqual(direct, explanations)

    def test_corrupted_schedule_or_noncanonical_yearly_profile_is_rejected(self):
        model, out = solve([plant(1, 1)], system())
        for decision in [{(1, 1): 0.5}, {(1, 1): float('nan')}, {(2, 1): 1},
                         {(1, 0): 1}, {(1, 1): 1, (1, 2): 1}, {(1, 2): 1}]:
            with self.subTest(decision=decision), self.assertRaises(ValueError):
                generate_results(model, decision)
        rows, years, summary = generate_results(model, out.solution)
        profile = dict(rows[0].yearly_captured_co2_mt)
        profile[2025] = 0
        with self.assertRaisesRegex(ValueError, 'capture profile|Capture profile'):
            build_result_analytics(model, [replace(rows[0], yearly_captured_co2_mt=profile)], years, summary)

    def test_maximum_source_count_with_no_eligible_sources(self):
        plants = [plant(pid, 2, life=1) for pid in range(1, MAX_PLANTS + 1)]
        model, out = solve(plants, system(planning_horizon_y=1, annual_hub_capacity_mtpy=1))
        self.assertEqual(out.status, OptimizationStatus.NO_ALLOWED_STARTS)
        self.assertEqual(len(model.presolve_reasons), MAX_PLANTS)

    def test_invalid_scenario_fields_and_duplicate_sources(self):
        base = vars(system())
        record = vars(plant(1, 1))
        bad_values = {
            'planning_horizon_y': [0, 101, 1.5, True],
            'start_year': [1899, 2501],
            'minimum_connection_time_y': [0, 101],
            'annual_hub_capacity_mtpy': [0, -1, 1000001, float('inf'), '1'],
            'cumulative_storage_capacity_mt': [0, 100000001, float('nan')],
            'capture_efficiency': [0, 1.0000000001, False, None],
            'operating_policy': ['early', '', 1],
        }
        for field, values in bad_values.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, field):
                    parse_scenario_payload({'system_parameters': {**base, field: value}, 'plants': [record]})
        for records in ([record, record], [record] * (MAX_PLANTS + 1), 'one source', [None],
                        [{**record, 'id': False}], [{**record, 'name': '  '}],
                        [{**record, 'remaining_life_y': 0}], [{**record, 'co2_flow_mtpy': -1}],
                        [{**record, 'capture_cost_euro_per_t': float('nan')}]):
            with self.subTest(input_type=type(records)), self.assertRaises(ValueError):
                parse_scenario_payload({'system_parameters': base, 'plants': records})
