from __future__ import annotations

import unittest
import io
import json
import os
import tempfile
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pulp

from analytics import build_result_analytics
from data_io import load_plants_from_csv, parse_scenario_json_bytes
from models import Plant, SystemParameters
from optimizer import (
    OptimizationStatus,
    format_presolve_reasons,
    generate_results,
    prepare_model_data,
    solve_optimization,
)


def system(**overrides):
    values = dict(
        planning_horizon_y=1,
        start_year=2025,
        annual_hub_capacity_mtpy=10.0,
        cumulative_storage_capacity_mt=100.0,
        minimum_connection_time_y=1,
        capture_efficiency=1.0,
    )
    values.update(overrides)
    return SystemParameters(**values)


def plant(plant_id, flow, cost, life=1, name=None):
    return Plant(plant_id, name or f"P{plant_id}", flow, cost, life, flow * life)


class OptimizerRegressionTests(unittest.TestCase):
    def solve(self, plants, parameters):
        model = prepare_model_data(plants, parameters)
        outcome = solve_optimization(model)
        self.assertEqual(outcome.status, OptimizationStatus.OPTIMAL, outcome.diagnostics)
        self.assertIsNotNone(outcome.solution)
        return model, outcome, generate_results(model, outcome.solution)

    def test_stage2_preserves_stage1_optimum_at_multiple_scales(self):
        for larger, smaller in [
            (1.0000099, 1.0),
            (0.0010000099, 0.001),
            (0.00000101, 0.000001),
            (1000.0099, 1000.0),
        ]:
            with self.subTest(larger=larger, smaller=smaller):
                _, outcome, generated = self.solve(
                    [plant(1, larger, 100.0), plant(2, smaller, 1.0)],
                    system(
                        annual_hub_capacity_mtpy=larger,
                        cumulative_storage_capacity_mt=larger,
                    ),
                )
                selected = [result.plant_id for result in generated[0] if result.selected]
                self.assertEqual(selected, [1])
                self.assertAlmostEqual(generated[2].total_captured_co2_mt, larger, places=12)
                self.assertAlmostEqual(
                    outcome.diagnostics["stage1_optimum_mt"],
                    outcome.diagnostics["final_capture_mt"],
                    places=12,
                )

    def test_exact_capacity_boundary_during_stage1_enumeration(self):
        for field in ("annual_hub_capacity_mtpy", "cumulative_storage_capacity_mt"):
            with self.subTest(field=field):
                _, _, generated = self.solve(
                    [plant(1, 0.5, 10), plant(2, 0.4999999999999999, 10)],
                    system(capture_efficiency=0.9999999999999999, **{field: 0.9999999999999998}),
                )
                self.assertEqual([r.plant_id for r in generated[0] if r.selected], [1])

    def test_cost_difference_survives_mps_in_both_id_orders(self):
        for cheap_id in (1, 2):
            with self.subTest(cheap_id=cheap_id):
                model, _, generated = self.solve(
                    [plant(i, 100000, 900000 if i == cheap_id else 900000.00000001) for i in (1, 2)],
                    system(annual_hub_capacity_mtpy=100000, cumulative_storage_capacity_mt=100000),
                )
                self.assertEqual([r.plant_id for r in generated[0] if r.selected], [cheap_id])
                costs = model.capture_cost_if_started_decimal
                self.assertEqual(costs[(3-cheap_id, 1)] - costs[(cheap_id, 1)], Decimal(1000))

    def test_cbc_temp_path_with_spaces(self):
        with tempfile.TemporaryDirectory(prefix="ccs hub ") as directory:
            with patch.dict(os.environ, {"TMP": directory, "TEMP": directory}):
                self.solve([plant(1, 1, 1)], system())
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_csv_and_json_agree_at_a_capacity_boundary(self):
        plant_data = vars(plant(1, 0.10000000000000002, 10))
        payload = {"system_parameters": vars(system(annual_hub_capacity_mtpy=0.1)), "plants": [plant_data]}
        json_plants, parameters = parse_scenario_json_bytes(json.dumps(payload).encode())
        csv_plants = load_plants_from_csv(io.StringIO(
            "id,name,co2_flow_mtpy,capture_cost_euro_per_t,remaining_life_y\n"
            "1,P1,0.10000000000000002,10,1\n"
        ))
        self.assertEqual(json_plants, csv_plants)
        for portfolio in (json_plants, csv_plants):
            outcome = solve_optimization(prepare_model_data(portfolio, parameters))
            self.assertEqual(outcome.status, OptimizationStatus.NO_ALLOWED_STARTS)

    def test_explanation_uses_the_selected_schedule_on_exact_boundary(self):
        model, _, generated = self.solve(
            [plant(1, 0.1, 10)], system(annual_hub_capacity_mtpy=0.02, capture_efficiency=0.2)
        )
        exp = build_result_analytics(model, *generated)[-1][0]
        self.assertEqual(exp.status, "Selected")
        self.assertTrue(exp.passes_hub_capacity_alone)
        self.assertEqual(exp.feasible_start_count, 1)

    def test_tie_breaker_never_overrides_lower_monetary_cost(self):
        _, outcome, generated = self.solve(
            [
                plant(1, 1.0, 0.0000001, 1, "ShortCheap"),
                plant(2, 1.0, 0.0000002, 1, "ShortMid"),
                plant(3, 1.0, 0.0000003, 2, "LongExpensive"),
            ],
            system(
                planning_horizon_y=2,
                annual_hub_capacity_mtpy=1.0,
                cumulative_storage_capacity_mt=10.0,
            ),
        )
        selected = [
            (result.plant_id, result.start_year_index)
            for result in generated[0]
            if result.selected
        ]
        self.assertEqual(selected, [(1, 1), (3, 2)])
        self.assertAlmostEqual(generated[2].total_capture_cost_euro, 0.4)
        self.assertAlmostEqual(outcome.diagnostics["stage2_minimum_cost_euro"], 0.4)

    def test_solver_error_is_a_typed_outcome(self):
        model = prepare_model_data([plant(1, 1.0, 10.0)], system())
        with patch(
            "optimizer.pulp.PULP_CBC_CMD",
            side_effect=pulp.PulpSolverError("synthetic failure"),
        ):
            outcome = solve_optimization(model)
        # Stage 1 is proven by exact enumeration without CBC; the Stage 2
        # solver error therefore returns that verified schedule, unproven.
        self.assertEqual(outcome.status, OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL)
        self.assertEqual(outcome.diagnostics["solver_reported_status"], "solver_error")
        self.assertIn("synthetic failure", outcome.diagnostics["message"])
        self.assertEqual(outcome.solution, {(1, 1): 1.0})

    def test_presolve_reports_storage_reason(self):
        model = prepare_model_data(
            [plant(1, 10.0, 1.0, 2, "StorageFiltered")],
            system(
                planning_horizon_y=2,
                annual_hub_capacity_mtpy=100.0,
                cumulative_storage_capacity_mt=1.0,
                minimum_connection_time_y=2,
            ),
        )
        self.assertFalse(model.allowed_starts)
        self.assertIn("cumulative storage capacity", format_presolve_reasons(model))

    def test_float_noise_does_not_relax_physical_capacity(self):
        _, _, generated = self.solve(
            [plant(1, 8.4, 1.0), plant(2, 8.4000000001, 1.0)],
            system(annual_hub_capacity_mtpy=16.8, cumulative_storage_capacity_mt=20.0),
        )
        self.assertEqual(generated[1][0].hub_load_mtpy, 8.4000000001)
        self.assertEqual(generated[1][0].free_capacity_mtpy, 8.3999999999)
        self.assertLessEqual(generated[1][0].hub_load_mtpy, 16.8)


if __name__ == "__main__":
    unittest.main()
