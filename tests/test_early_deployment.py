"""Small independent start-space oracle and boundary cases for common stop."""
from __future__ import annotations

from fractions import Fraction
import itertools
import unittest
from unittest.mock import patch

from early_deployment import evaluate_early_schedule
from models import Plant, SystemParameters
from optimizer import OptimizationStatus, generate_results, prepare_model_data, solve_optimization
from validation import parse_system_parameters


def plant(pid, rate, cost=1, life=5):
    return Plant(pid, f'P{pid}', rate, cost, life, rate * life)


def system(**overrides):
    args = dict(planning_horizon_y=5, start_year=2025, annual_hub_capacity_mtpy=10,
                cumulative_storage_capacity_mt=100, minimum_connection_time_y=1,
                capture_efficiency=1, operating_policy='early_common_stop')
    args.update(overrides)
    return SystemParameters(**args)


def oracle(plants, sys):
    """Enumerate ALL original integer start choices, not DFS insertion orders.

    A separate annual remaining-storage simulation clips the same fraction of
    each live stream. This deliberately does not use production evaluators.
    """
    f = lambda value: Fraction(str(value))
    horizon, minimum = sys.planning_horizon_y, sys.minimum_connection_time_y
    rates = [f(p.co2_flow_mtpy) * f(sys.capture_efficiency) for p in plants]
    ends = [min(p.remaining_life_y, horizon) for p in plants]
    options = [[None, *range(0, end - minimum + 1)] for end in ends]
    best = (Fraction(0), Fraction(0), 0)
    for starts in itertools.product(*options):
        active = [[s is not None and s <= year < end for s, end in zip(starts, ends)] for year in range(horizon)]
        loads = [sum((rate for rate, on in zip(rates, row) if on), Fraction(0)) for row in active]
        if any(load > f(sys.annual_hub_capacity_mtpy) for load in loads):
            continue
        if any(s is not None and s > 0 and loads[s - 1] + rates[index] <= f(sys.annual_hub_capacity_mtpy)
               for index, s in enumerate(starts)):
            continue
        remaining = f(sys.cumulative_storage_capacity_mt)
        quantities = [Fraction(0) for _ in plants]
        for row, load in zip(active, loads):
            fraction = min(Fraction(1), remaining / load) if load else Fraction(0)
            for i, (on, rate) in enumerate(zip(row, rates)):
                if on:
                    quantities[i] += rate * fraction
            remaining -= load * fraction
        if any(s is not None and quantities[i] / rates[i] < minimum for i, s in enumerate(starts)):
            continue
        capture = sum(quantities, Fraction(0))
        cost = sum((q * f(p.capture_cost_euro_per_t) * 1_000_000 for q, p in zip(quantities, plants)), Fraction(0))
        score = sum(horizon - s for s in starts if s is not None)
        best = max(best, (capture, -cost, score))
    return best


class EarlyDeploymentTests(unittest.TestCase):
    def solve(self, plants, sys):
        model = prepare_model_data(plants, sys)
        with patch('optimizer._solve', side_effect=AssertionError('Early engine must not call CBC')):
            outcome = solve_optimization(model)
        self.assertEqual(outcome.status, OptimizationStatus.OPTIMAL, outcome.diagnostics)
        result = generate_results(model, outcome.solution)
        return model, outcome, result

    def test_fractional_year_and_canonical_yearly_storage(self):
        _, outcome, (plants, years, summary) = self.solve(
            [plant(1, .5)], system(cumulative_storage_capacity_mt=1.25))
        self.assertEqual(outcome.solution.stop_time, Fraction(5, 2))
        self.assertEqual(plants[0].capture_duration_y, 2.5)
        self.assertEqual(plants[0].active_years, 3)
        self.assertEqual(plants[0].capture_end_calendar_year, 2027)
        self.assertEqual(plants[0].yearly_captured_co2_mt, {2025: .5, 2026: .5, 2027: .25, 2028: 0, 2029: 0})
        self.assertEqual([row.hub_load_mtpy for row in years], [.5, .5, .25, 0, 0])
        self.assertEqual([row.peak_hub_throughput_mtpy for row in years], [.5, .5, .5, 0, 0])
        self.assertEqual([row.cumulative_storage_used_mt for row in years], [.5, 1, 1.25, 1.25, 1.25])
        self.assertEqual([row.storage_remaining_mt for row in years], [.75, .25, 0, 0, 0])
        self.assertEqual(plants[0].cumulative_residual_co2_mt, 1.25)
        self.assertTrue(summary.storage_filled)

    def test_retirement_frees_capacity_and_is_the_only_reason_for_delay(self):
        _, _, (plants, years, summary) = self.solve(
            [plant(1, 4, 10, 2), plant(2, 3, 1, 5)], system(annual_hub_capacity_mtpy=4))
        self.assertEqual([row.start_calendar_year for row in plants], [2025, 2027])
        self.assertEqual([row.hub_load_mtpy for row in years], [4, 4, 3, 3, 3])
        self.assertEqual(summary.total_captured_co2_mt, 17)

    def test_late_start_with_free_capacity_is_rejected_even_if_storage_would_fit(self):
        model = prepare_model_data([plant(1, 1)], system(cumulative_storage_capacity_mt=2))
        self.assertIn((1, 1), model.allowed_starts)  # Full-life Q > G must not discard this start.
        with self.assertRaisesRegex(ValueError, 'could connect earlier'):
            generate_results(model, {(1, 3): 1})
        _, _, (plants, _, _) = self.solve([plant(1, 1), plant(2, 1)],
                                         system(annual_hub_capacity_mtpy=2, cumulative_storage_capacity_mt=7))
        self.assertEqual([p.start_calendar_year for p in plants], [2025, 2025])
        self.assertEqual([p.capture_duration_y for p in plants], [3.5, 3.5])

    def test_actual_minimum_duration_rejects_nine_and_a_half_years(self):
        sys = system(planning_horizon_y=25, minimum_connection_time_y=10,
                     cumulative_storage_capacity_mt=19)
        model = prepare_model_data([plant(1, 1, 1, 25), plant(2, 1, 2, 25)], sys)
        with self.assertRaisesRegex(ValueError, 'minimum actual capture duration'):
            evaluate_early_schedule(model, {(1, 1): 1, (2, 1): 1})
        outcome = solve_optimization(model)
        self.assertEqual(outcome.status, OptimizationStatus.OPTIMAL)
        self.assertGreater(outcome.diagnostics['minimum_duration_pruned_states'], 0)
        result = generate_results(model, outcome.solution)
        self.assertEqual([p.plant_id for p in result[0] if p.selected], [1])
        alone = prepare_model_data([plant(1, 1, 1, 25)], system(planning_horizon_y=25,
            minimum_connection_time_y=10, cumulative_storage_capacity_mt=9.5))
        self.assertFalse(alone.allowed_starts)
        self.assertEqual(solve_optimization(alone).status, OptimizationStatus.NO_ALLOWED_STARTS)

    def test_different_lifetimes_and_common_fractional_stop(self):
        _, _, (plants, years, summary) = self.solve([plant(1, 1, 1, 2), plant(2, 1, 1, 5)],
            system(annual_hub_capacity_mtpy=2, cumulative_storage_capacity_mt=5.5))
        self.assertEqual([p.capture_duration_y for p in plants], [2, 3.5])
        self.assertEqual(plants[0].yearly_captured_co2_mt, {2025: 1, 2026: 1, 2027: 0, 2028: 0, 2029: 0})
        self.assertEqual(plants[1].yearly_captured_co2_mt, {2025: 1, 2026: 1, 2027: 1, 2028: .5, 2029: 0})
        self.assertEqual(summary.common_stop_time_y, 3.5)
        self.assertEqual(years[-1].storage_remaining_mt, 0)

    def test_storage_equality_uses_first_fill_but_unfilled_case_uses_horizon(self):
        for storage, expected_stop, filled in ((2, 2, True), (3, 5, False)):
            with self.subTest(storage=storage):
                _, _, (_, _, summary) = self.solve([plant(1, 1, 1, 2)], system(cumulative_storage_capacity_mt=storage))
                self.assertEqual(summary.common_stop_time_y, expected_stop)
                self.assertEqual(summary.storage_filled, filled)

    def test_cost_remains_second_priority_and_original_score_breaks_ties(self):
        _, _, (plants, _, summary) = self.solve([plant(1, 1, 1), plant(2, 1, 4)],
            system(annual_hub_capacity_mtpy=1, cumulative_storage_capacity_mt=2.5))
        self.assertEqual([p.plant_id for p in plants if p.selected], [1])
        self.assertEqual(summary.total_capture_cost_euro, 2_500_000)
        _, outcome, (plants, _, _) = self.solve([plant(1, 1, 1, 4), plant(2, 1, 1, 4)],
            system(planning_horizon_y=4, annual_hub_capacity_mtpy=2, cumulative_storage_capacity_mt=2.5))
        self.assertEqual([p.plant_id for p in plants if p.selected], [1, 2])
        self.assertEqual(outcome.diagnostics['earlier_start_score'], 8)

    def test_exact_dfs_matches_independent_full_start_oracle(self):
        scenarios = [
            ([plant(1, 2, 3, 2), plant(2, 1, 2, 4), plant(3, 1.5, 1, 4)],
             system(planning_horizon_y=4, annual_hub_capacity_mtpy=3, cumulative_storage_capacity_mt=8)),
            ([plant(1, 2, 1, 3), plant(2, 1, 3, 5), plant(3, 1.5, 2, 4)],
             system(annual_hub_capacity_mtpy=2.5, cumulative_storage_capacity_mt=6.25)),
            ([plant(1, .8, 2, 4), plant(2, .6, 1, 5), plant(3, .4, 4, 3), plant(4, .5, 3, 5)],
             system(annual_hub_capacity_mtpy=1.3, cumulative_storage_capacity_mt=4.2)),
            ([plant(1, .9, 5, 5), plant(2, 1.1, 2, 3), plant(3, .3, 1, 4)],
             system(annual_hub_capacity_mtpy=1.5, cumulative_storage_capacity_mt=4.6, minimum_connection_time_y=2)),
        ]
        for plants, sys in scenarios:
            with self.subTest(rates=[p.co2_flow_mtpy for p in plants]):
                model, outcome, _ = self.solve(plants, sys)
                actual = evaluate_early_schedule(model, outcome.solution)
                self.assertEqual((actual.captured_mt, -actual.cost_euro, actual.earlier_start_score), oracle(plants, sys))

    def test_deadline_and_state_limit_return_verified_unproven_incumbent(self):
        model = prepare_model_data([plant(1, 1), plant(2, 1)], system())
        with patch('early_deployment.monotonic', side_effect=[0, 1, 1]):
            outcome = solve_optimization(model, solver_time_limit_seconds=.1)
        self.assertEqual(outcome.status, OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL)
        self.assertTrue(outcome.diagnostics['solver_deadline_exhausted'])
        self.assertFalse(outcome.diagnostics['all_three_objectives_proven'])
        evaluate_early_schedule(model, outcome.solution)
        with patch('early_deployment.MAX_EARLY_ENUMERATION_STATES', 2):
            outcome = solve_optimization(model)
        self.assertEqual(outcome.status, OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL)
        self.assertTrue(outcome.diagnostics['search_state_limit_reached'])
        evaluate_early_schedule(model, outcome.solution)

    def test_legacy_defaults_and_validation_are_preserved(self):
        sys = system(operating_policy='scheduled_starts', cumulative_storage_capacity_mt=2)
        model = prepare_model_data([plant(1, 1)], sys)
        self.assertNotIn((1, 1), model.allowed_starts)
        plants, _, summary = generate_results(model, {(1, 4): 1})
        self.assertIsNone(plants[0].capture_duration_y)
        self.assertEqual(summary.operating_policy, 'scheduled_starts')
        values = vars(system()).copy()
        values.pop('operating_policy')
        self.assertEqual(parse_system_parameters(values).operating_policy, 'scheduled_starts')
        for invalid in ('unknown', None, True, 1):
            with self.subTest(invalid=invalid):
                with self.assertRaisesRegex(ValueError, 'operating_policy'):
                    parse_system_parameters({**values, 'operating_policy': invalid})


if __name__ == '__main__':
    unittest.main()
