from __future__ import annotations

import unittest

from models import Plant, SystemParameters
from optimizer import OptimizationStatus, generate_results, prepare_model_data, solve_optimization


def plant(plant_id: int, cost: float, life: int, flow: float = 1.0) -> Plant:
    return Plant(plant_id, f"P{plant_id}", flow, cost, life, flow * life)


class ExactMonetaryObjectiveRegressionTests(unittest.TestCase):
    def solve_case(
        self,
        plants: list[Plant],
        *,
        capacity: float,
        expected_cost: float,
    ) -> None:
        system = SystemParameters(2, 2025, capacity, capacity * 3.0, 1, 1.0)
        model = prepare_model_data(plants, system)
        outcome = solve_optimization(model)

        self.assertEqual(outcome.status, OptimizationStatus.OPTIMAL, outcome.diagnostics)
        self.assertIsNotNone(outcome.solution)
        plant_results, _, summary = generate_results(model, outcome.solution)
        selected = {
            (row.plant_id, row.start_year_index)
            for row in plant_results
            if row.selected
        }
        self.assertEqual(selected, {(1, 1), (3, 2)})
        self.assertEqual(summary.total_capture_cost_euro, expected_cost)
        self.assertEqual(outcome.diagnostics["stage2_minimum_cost_euro"], expected_cost)

    def test_unused_expensive_decision_does_not_hide_microscopic_cost_gap(self):
        self.solve_case(
            [
                plant(1, 1e-9, 1),
                plant(2, 2e-9, 1),
                plant(3, 1.0005e-9, 2),
                plant(4, 1_000_000.0, 1),
            ],
            capacity=1.0,
            expected_cost=0.0020005,
        )

    def test_unused_expensive_decision_does_not_hide_material_cost_gap(self):
        self.solve_case(
            [
                plant(1, 1.0, 1, 100_000.0),
                plant(2, 2.0, 1, 100_000.0),
                plant(3, 1.0000001, 2, 100_000.0),
                plant(4, 1_000_000.0, 2, 100_000.0),
            ],
            capacity=100_000.0,
            expected_cost=200_000_010_000.0,
        )

    def test_exact_cost_order_survives_computed_float_decimal_tails(self):
        plants = [
            plant(
                plant_id=i + 1,
                cost=10.0 + i,
                life=3,
                flow=0.1 + i * 0.01,
            )
            for i in range(3)
        ]
        system = SystemParameters(3, 2025, 100.0, 1_000.0, 1, 1.0)
        model = prepare_model_data(plants, system)
        outcome = solve_optimization(model)

        self.assertEqual(outcome.status, OptimizationStatus.OPTIMAL, outcome.diagnostics)
        self.assertIsNotNone(outcome.solution)
        selected = {
            key for key, value in (outcome.solution or {}).items() if value > 0.5
        }
        self.assertEqual(selected, {(1, 1), (2, 1), (3, 1)})
        self.assertEqual(outcome.diagnostics["stage2_minimum_cost_euro"], 10_950_000.0)


if __name__ == "__main__":
    unittest.main()
