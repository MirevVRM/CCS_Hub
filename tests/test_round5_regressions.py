from __future__ import annotations

import unittest
from unittest.mock import patch

import optimizer
from models import Plant, SystemParameters
from optimizer import OptimizationStatus, prepare_model_data, solve_optimization


class WorkflowDeadlineRegressionTests(unittest.TestCase):
    def test_digitwise_cbc_calls_share_one_monotonic_budget(self):
        plants = [
            Plant(
                id=index + 1,
                name=f"P{index + 1}",
                co2_flow_mtpy=0.1 + index * 0.01,
                capture_cost_euro_per_t=10.0 + index,
                remaining_life_y=3,
                max_co2_mt=(0.1 + index * 0.01) * 3,
            )
            for index in range(3)
        ]
        model = prepare_model_data(
            plants,
            SystemParameters(3, 2025, 100.0, 1_000.0, 1, 1.0),
        )
        real_solve = optimizer._solve
        clock = [100.0]
        received_limits: list[float] = []

        def advancing_real_solve(problem, time_limit_seconds):
            received_limits.append(time_limit_seconds)
            result = real_solve(problem, time_limit_seconds)
            clock[0] += 1.1
            return result

        with (
            patch("optimizer.monotonic", side_effect=lambda: clock[0]),
            patch("optimizer._solve", side_effect=advancing_real_solve),
        ):
            outcome = solve_optimization(model, solver_time_limit_seconds=3.0)

        self.assertEqual(
            outcome.status,
            OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL,
            outcome.diagnostics,
        )
        self.assertIsNotNone(outcome.solution)
        self.assertEqual(len(received_limits), 3)
        self.assertGreater(received_limits[0], received_limits[1])
        self.assertGreater(received_limits[1], received_limits[2])
        self.assertAlmostEqual(received_limits[0], 3.0)
        self.assertAlmostEqual(received_limits[1], 1.9)
        self.assertAlmostEqual(received_limits[2], 0.8)
        self.assertEqual(outcome.diagnostics["solver_calls"], 3)
        self.assertEqual(
            outcome.diagnostics["solver_time_limit_scope"],
            "overall_workflow",
        )
        self.assertEqual(outcome.diagnostics["solver_time_budget_seconds"], 3.0)
        self.assertTrue(outcome.diagnostics["solver_deadline_exhausted"])
        self.assertIn("Overall solver time budget", outcome.diagnostics["message"])


if __name__ == "__main__":
    unittest.main()
