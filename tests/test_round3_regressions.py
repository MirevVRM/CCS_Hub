from __future__ import annotations

import contextlib
import io
import unittest

from models import Plant, SystemParameters
from optimizer import (
    OptimizationStatus,
    generate_results,
    prepare_model_data,
    solve_optimization,
)


def plant(plant_id: int, flow: float, cost: float, life: int, name: str | None = None) -> Plant:
    return Plant(
        plant_id,
        name or f"P{plant_id}",
        flow,
        cost,
        life,
        flow * life,
    )


class StrictPhysicalLimitRegressionTests(unittest.TestCase):
    def test_large_annual_limit_is_not_relaxed_by_relative_tolerance(self):
        system = SystemParameters(1, 2025, 1_000_000.0, 2_000_000.0, 1, 1.0)
        plants = [plant(index, 100_000.0, 1.0, 1) for index in range(1, 11)]
        plants.append(plant(11, 0.000005, 1.0, 1, "Five-tonne excess"))

        model = prepare_model_data(plants, system)
        outcome = solve_optimization(model)
        self.assertEqual(outcome.status, OptimizationStatus.OPTIMAL, outcome.diagnostics)
        self.assertIsNotNone(outcome.solution)
        plant_results, yearly, summary = generate_results(model, outcome.solution)
        selected = [item.plant_id for item in plant_results if item.selected]
        physical_load = sum(model.captured_co2_mtpy[item] for item in selected)

        self.assertNotIn(11, selected)
        self.assertLessEqual(physical_load, system.annual_hub_capacity_mtpy)
        self.assertEqual(yearly[0].hub_load_mtpy, physical_load)
        self.assertEqual(summary.total_captured_co2_mt, physical_load)

    def test_large_storage_limit_is_not_relaxed_by_relative_tolerance(self):
        system = SystemParameters(100, 2025, 1_000_000.0, 90_000_000.0, 100, 1.0)
        plants = [plant(index, 100_000.0, 1.0, 100) for index in range(1, 10)]
        plants.append(plant(10, 0.000005, 1.0, 100, "Five-hundred-tonne excess"))

        model = prepare_model_data(plants, system)
        outcome = solve_optimization(model)
        self.assertEqual(outcome.status, OptimizationStatus.OPTIMAL, outcome.diagnostics)
        self.assertIsNotNone(outcome.solution)
        plant_results, _, summary = generate_results(model, outcome.solution)
        selected = [item.plant_id for item in plant_results if item.selected]

        self.assertNotIn(10, selected)
        self.assertLessEqual(summary.storage_used_mt, system.cumulative_storage_capacity_mt)
        self.assertEqual(
            summary.storage_remaining_mt,
            system.cumulative_storage_capacity_mt - summary.storage_used_mt,
        )

    def test_materially_infeasible_external_solution_is_rejected(self):
        system = SystemParameters(1, 2025, 1_000_000.0, 2_000_000.0, 1, 1.0)
        plants = [plant(index, 100_000.0, 1.0, 1) for index in range(1, 11)]
        plants.append(plant(11, 0.000005, 1.0, 1))
        model = prepare_model_data(plants, system)
        invalid = {key: 1.0 for key in model.allowed_starts}

        with self.assertRaisesRegex(ValueError, "annual hub capacity"):
            generate_results(model, invalid)


class MonetaryScalingRegressionTests(unittest.TestCase):
    def test_documented_large_cost_is_feasible_and_optimal(self):
        flow = 10_000.0
        system = SystemParameters(2, 2025, flow, flow * 10.0, 1, 1.0)
        plants = [
            plant(1, flow, 1_000_000.0, 1),
            plant(2, flow, 1_000_000.0, 1),
            plant(3, flow, 1_000_000.0, 2),
        ]

        model = prepare_model_data(plants, system)
        outcome = solve_optimization(model)
        self.assertEqual(outcome.status, OptimizationStatus.OPTIMAL, outcome.diagnostics)
        self.assertIsNotNone(outcome.solution)
        _, _, summary = generate_results(model, outcome.solution)
        self.assertEqual(summary.total_captured_co2_mt, 20_000.0)
        self.assertEqual(summary.total_capture_cost_euro, 2.0e16)

    def test_large_cost_boundary_matrix_does_not_become_false_infeasible(self):
        for flow in (10_000.0, 100_000.0):
            with self.subTest(flow=flow):
                system = SystemParameters(2, 2025, flow, flow * 10.0, 1, 1.0)
                plants = [
                    plant(1, flow, 1_000_000.0, 1),
                    plant(2, flow, 1_000_000.0, 1),
                    plant(3, flow, 1_000_000.0, 2),
                ]
                with contextlib.redirect_stdout(io.StringIO()):
                    outcome = solve_optimization(prepare_model_data(plants, system))
                self.assertEqual(outcome.status, OptimizationStatus.OPTIMAL, outcome.diagnostics)

    def test_stage3_cannot_increase_proven_stage2_minimum_cost(self):
        system = SystemParameters(2, 2025, 1.0, 10.0, 1, 1.0)
        plants = [
            plant(1, 1.0, 1.0e-9, 1, "Short cheap"),
            plant(2, 1.0, 2.0e-9, 1, "Short expensive"),
            plant(3, 1.0, 1.0005e-9, 2, "Long slightly dearer"),
        ]

        model = prepare_model_data(plants, system)
        outcome = solve_optimization(model)
        self.assertEqual(outcome.status, OptimizationStatus.OPTIMAL, outcome.diagnostics)
        self.assertIsNotNone(outcome.solution)
        plant_results, _, summary = generate_results(model, outcome.solution)
        selected = [
            (item.plant_id, item.start_year_index)
            for item in plant_results
            if item.selected
        ]

        self.assertEqual(selected, [(1, 1), (3, 2)])
        self.assertEqual(summary.total_capture_cost_euro, 0.0020005)
        self.assertLessEqual(
            summary.total_capture_cost_euro,
            outcome.diagnostics["stage2_minimum_cost_euro"],
        )


if __name__ == "__main__":
    unittest.main()
