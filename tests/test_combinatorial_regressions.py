import unittest
from decimal import Decimal
from unittest.mock import patch

import optimizer
from models import Plant, SystemParameters
from optimizer import (
    OptimizationStatus,
    generate_results,
    prepare_model_data,
    solve_optimization,
)


def plant(plant_id: int, flow_mtpy: float, cost_euro_per_t: float) -> Plant:
    return Plant(
        id=plant_id,
        name=f"P{plant_id}",
        co2_flow_mtpy=flow_mtpy,
        capture_cost_euro_per_t=cost_euro_per_t,
        remaining_life_y=1,
        max_co2_mt=flow_mtpy,
    )


class StrictCombinatorialBoundaryTests(unittest.TestCase):
    def solve_boundary(
        self,
        *,
        scale: float,
        limit_mt: float,
        constrained_by: str,
    ) -> tuple[set[int], float, float]:
        flows = [scale, 2 * scale, 3 * scale]
        unconstrained_limit = max(100.0, sum(flows) * 2)
        system = SystemParameters(
            planning_horizon_y=1,
            start_year=2025,
            annual_hub_capacity_mtpy=(
                limit_mt if constrained_by == "capacity" else unconstrained_limit
            ),
            cumulative_storage_capacity_mt=(
                limit_mt if constrained_by == "storage" else unconstrained_limit
            ),
            minimum_connection_time_y=1,
            capture_efficiency=1.0,
        )
        plants = [
            plant(1, flows[0], 10.0),
            plant(2, flows[1], 20.0),
            plant(3, flows[2], 30.0),
        ]

        model = prepare_model_data(plants, system)
        outcome = solve_optimization(model)

        self.assertEqual(outcome.status, OptimizationStatus.OPTIMAL, outcome.diagnostics)
        self.assertIsNotNone(outcome.solution)
        selected = {
            plant_id
            for (plant_id, _), value in outcome.solution.items()
            if value > 0.5
        }
        plant_results, yearly, summary = generate_results(model, outcome.solution)
        selected_from_results = {row.plant_id for row in plant_results if row.selected}
        self.assertEqual(selected_from_results, selected)

        annual_load = Decimal(str(yearly[0].hub_load_mtpy))
        storage_used = Decimal(str(summary.storage_used_mt))
        self.assertLessEqual(annual_load, Decimal(str(system.annual_hub_capacity_mtpy)))
        self.assertLessEqual(storage_used, Decimal(str(system.cumulative_storage_capacity_mt)))
        return selected, summary.total_captured_co2_mt, summary.total_capture_cost_euro

    def test_capacity_boundaries_preserve_stage1_optimum(self):
        cases = [
            (6.0, {1, 2, 3}, 6.0, 140_000_000.0),
            (5.9999999, {2, 3}, 5.0, 130_000_000.0),
            (5.999999, {2, 3}, 5.0, 130_000_000.0),
            (5.99999, {2, 3}, 5.0, 130_000_000.0),
            (5.9999, {2, 3}, 5.0, 130_000_000.0),
            (5.999, {2, 3}, 5.0, 130_000_000.0),
        ]
        for limit, expected_plants, expected_capture, expected_cost in cases:
            with self.subTest(limit=limit):
                selected, capture, cost = self.solve_boundary(
                    scale=1.0,
                    limit_mt=limit,
                    constrained_by="capacity",
                )
                self.assertEqual(selected, expected_plants)
                self.assertEqual(capture, expected_capture)
                self.assertEqual(cost, expected_cost)

    def test_storage_boundaries_preserve_stage1_optimum(self):
        cases = [
            (6.0, {1, 2, 3}, 6.0, 140_000_000.0),
            (5.9999999, {2, 3}, 5.0, 130_000_000.0),
            (5.999999, {2, 3}, 5.0, 130_000_000.0),
            (5.99999, {2, 3}, 5.0, 130_000_000.0),
            (5.9999, {2, 3}, 5.0, 130_000_000.0),
            (5.999, {2, 3}, 5.0, 130_000_000.0),
        ]
        for limit, expected_plants, expected_capture, expected_cost in cases:
            with self.subTest(limit=limit):
                selected, capture, cost = self.solve_boundary(
                    scale=1.0,
                    limit_mt=limit,
                    constrained_by="storage",
                )
                self.assertEqual(selected, expected_plants)
                self.assertEqual(capture, expected_capture)
                self.assertEqual(cost, expected_cost)

    def test_boundary_policy_is_stable_at_other_magnitudes(self):
        cases = [
            (0.001, 0.005999999, 0.005, 130_000.0),
            (1_000.0, 5_999.999999, 5_000.0, 130_000_000_000.0),
            (30_000.0, 179_999.999999, 150_000.0, 3_900_000_000_000.0),
        ]
        for constrained_by in ("capacity", "storage"):
            for scale, limit, expected_capture, expected_cost in cases:
                with self.subTest(constrained_by=constrained_by, scale=scale):
                    selected, capture, cost = self.solve_boundary(
                        scale=scale,
                        limit_mt=limit,
                        constrained_by=constrained_by,
                    )
                    self.assertEqual(selected, {2, 3})
                    self.assertEqual(capture, expected_capture)
                    self.assertEqual(cost, expected_cost)

    def test_magnitude_times_precision_matrix_recovers_strict_physical_optimum(self):
        magnitudes = (Decimal("1"), Decimal("1000"), Decimal("50000"))
        gaps = (
            Decimal("0"),
            Decimal("1e-9"),
            Decimal("1e-8"),
            Decimal("1e-7"),
            Decimal("1e-6"),
        )
        for constrained_by in ("capacity", "storage"):
            for magnitude in magnitudes:
                flows = (magnitude, magnitude + Decimal(1))
                for gap in gaps:
                    with self.subTest(
                        constrained_by=constrained_by,
                        magnitude=str(magnitude),
                        gap=str(gap),
                    ):
                        limit = sum(flows, Decimal(0)) - gap
                        parameters = SystemParameters(
                            planning_horizon_y=1,
                            start_year=2025,
                            annual_hub_capacity_mtpy=(
                                float(limit)
                                if constrained_by == "capacity"
                                else 1_000_000.0
                            ),
                            cumulative_storage_capacity_mt=(
                                float(limit)
                                if constrained_by == "storage"
                                else 100_000_000.0
                            ),
                            minimum_connection_time_y=1,
                            capture_efficiency=1.0,
                        )
                        plants = [
                            plant(1, float(flows[0]), 10.0),
                            plant(2, float(flows[1]), 20.0),
                        ]
                        model = prepare_model_data(plants, parameters)
                        outcome = solve_optimization(model)

                        self.assertEqual(
                            outcome.status,
                            OptimizationStatus.OPTIMAL,
                            outcome.diagnostics,
                        )
                        selected_starts = {
                            key
                            for key, value in (outcome.solution or {}).items()
                            if value > 0.5
                        }
                        expected_starts = (
                            {(1, 1), (2, 1)} if gap == 0 else {(2, 1)}
                        )
                        self.assertEqual(selected_starts, expected_starts)

                        selected_capture = sum(
                            (
                                model.captured_co2_if_started_decimal[key]
                                for key in selected_starts
                            ),
                            Decimal(0),
                        )
                        expected_capture = sum(flows, Decimal(0)) if gap == 0 else flows[1]
                        self.assertEqual(selected_capture, expected_capture)

                        _, yearly, summary = generate_results(model, outcome.solution)
                        self.assertEqual(
                            Decimal(str(summary.total_captured_co2_mt)),
                            expected_capture,
                        )
                        expected_cost = sum(
                            (
                                flows[plant_id - 1]
                                * (Decimal(10) if plant_id == 1 else Decimal(20))
                                * Decimal(1_000_000)
                                for plant_id, _ in expected_starts
                            ),
                            Decimal(0),
                        )
                        self.assertEqual(
                            Decimal(str(summary.total_capture_cost_euro)),
                            expected_cost,
                        )
                        self.assertLessEqual(
                            Decimal(str(yearly[0].hub_load_mtpy)),
                            Decimal(str(parameters.annual_hub_capacity_mtpy)),
                        )
                        self.assertLessEqual(
                            Decimal(str(summary.storage_used_mt)),
                            Decimal(str(parameters.cumulative_storage_capacity_mt)),
                        )

    def test_stage1_target_survives_cost_conflict_across_scales(self):
        magnitudes = (Decimal("1"), Decimal("1000"), Decimal("50000"))
        capture_advantages = (
            Decimal("1e-9"),
            Decimal("2e-9"),
            Decimal("4e-9"),
            Decimal("2e-8"),
            Decimal("4e-8"),
            Decimal("2e-7"),
        )
        for constrained_by in ("capacity", "storage"):
            for magnitude in magnitudes:
                for advantage in capture_advantages:
                    for higher_first in (False, True):
                        with self.subTest(
                            constrained_by=constrained_by,
                            magnitude=str(magnitude),
                            advantage=str(advantage),
                            higher_first=higher_first,
                        ):
                            higher_flow = magnitude + advantage
                            plant_specs = (
                                ((higher_flow, Decimal(20)), (magnitude, Decimal(10)))
                                if higher_first
                                else ((magnitude, Decimal(10)), (higher_flow, Decimal(20)))
                            )
                            expected_id = 1 if higher_first else 2
                            flows = tuple(flow for flow, _ in plant_specs)
                            limit = sum(flows, Decimal(0)) - advantage / Decimal(2)
                            parameters = SystemParameters(
                                planning_horizon_y=1,
                                start_year=2025,
                                annual_hub_capacity_mtpy=(
                                    float(limit)
                                    if constrained_by == "capacity"
                                    else 1_000_000.0
                                ),
                                cumulative_storage_capacity_mt=(
                                    float(limit)
                                    if constrained_by == "storage"
                                    else 100_000_000.0
                                ),
                                minimum_connection_time_y=1,
                                capture_efficiency=1.0,
                            )
                            plants = [
                                plant(index, float(flow), float(unit_cost))
                                for index, (flow, unit_cost) in enumerate(
                                    plant_specs,
                                    start=1,
                                )
                            ]
                            model = prepare_model_data(plants, parameters)
                            outcome = solve_optimization(model)

                            self.assertEqual(
                                outcome.status,
                                OptimizationStatus.OPTIMAL,
                                outcome.diagnostics,
                            )
                            selected_starts = {
                                key
                                for key, value in (outcome.solution or {}).items()
                                if value > 0.5
                            }
                            self.assertEqual(selected_starts, {(expected_id, 1)})
                            self.assertEqual(
                                model.captured_co2_if_started_decimal[(expected_id, 1)],
                                higher_flow,
                            )
                            self.assertEqual(
                                Decimal(str(outcome.diagnostics["final_capture_mt"])),
                                higher_flow,
                            )
                            self.assertEqual(
                                Decimal(str(outcome.diagnostics["final_cost_euro"])),
                                higher_flow
                                * Decimal(20)
                                * Decimal(1_000_000),
                            )
                            self.assertIn(
                                "lexicographic_target_cuts",
                                outcome.diagnostics,
                            )
                            self.assertEqual(
                                outcome.diagnostics["co2_tolerance_mt"],
                                0.0,
                            )

    def test_exact_stage1_remains_feasible_with_mixed_lifetimes(self):
        parameters = SystemParameters(
            planning_horizon_y=3,
            start_year=2025,
            annual_hub_capacity_mtpy=3000.0000002,
            cumulative_storage_capacity_mt=4000.0000002,
            minimum_connection_time_y=1,
            capture_efficiency=1.0,
        )
        long_plant = Plant(
            1,
            "Long",
            1000.000000064,
            4.0,
            3,
            3000.000000192,
        )
        short_plant = Plant(
            2,
            "Short",
            1000.000000053,
            29.0,
            1,
            1000.000000053,
        )

        for plants in (
            [long_plant, short_plant],
            [short_plant, long_plant],
        ):
            with self.subTest(order=[item.name for item in plants]):
                model = prepare_model_data(plants, parameters)
                outcome = solve_optimization(model)

                self.assertEqual(
                    outcome.status,
                    OptimizationStatus.OPTIMAL,
                    outcome.diagnostics,
                )
                selected = {
                    key
                    for key, value in (outcome.solution or {}).items()
                    if value > 0.5
                }
                self.assertEqual(selected, {(1, 1)})
                self.assertEqual(
                    model.captured_co2_if_started_decimal[(1, 1)],
                    Decimal("3000.0000001920"),
                )
                self.assertEqual(
                    Decimal(str(outcome.diagnostics["final_capture_mt"])),
                    Decimal("3000.000000192"),
                )
                self.assertEqual(
                    Decimal(str(outcome.diagnostics["final_cost_euro"])),
                    Decimal("12000000000.768"),
                )

    def test_target_recovery_obeys_the_overall_deadline(self):
        limit = 100_000.00000001
        parameters = SystemParameters(
            planning_horizon_y=1,
            start_year=2025,
            annual_hub_capacity_mtpy=limit,
            cumulative_storage_capacity_mt=100_000_000.0,
            minimum_connection_time_y=1,
            capture_efficiency=1.0,
        )
        model = prepare_model_data(
            [
                plant(1, 50_000.0, 10.0),
                plant(2, 50_000.00000002, 20.0),
            ],
            parameters,
        )
        real_solve = optimizer._solve
        clock = [100.0]
        calls = 0

        def expire_after_first_stage2_candidate(problem, time_limit_seconds):
            nonlocal calls
            calls += 1
            result = real_solve(problem, time_limit_seconds)
            if calls == 2:
                clock[0] = 101.1
            return result

        with (
            patch("optimizer.monotonic", side_effect=lambda: clock[0]),
            patch("optimizer._solve", side_effect=expire_after_first_stage2_candidate),
        ):
            outcome = solve_optimization(model, solver_time_limit_seconds=1.0)

        self.assertEqual(
            outcome.status,
            OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL,
            outcome.diagnostics,
        )
        selected = {
            key
            for key, value in (outcome.solution or {}).items()
            if value > 0.5
        }
        self.assertEqual(selected, {(2, 1)})
        self.assertEqual(outcome.diagnostics["solver_calls"], 2)
        self.assertEqual(outcome.diagnostics["lexicographic_target_cuts"], 1)
        self.assertTrue(outcome.diagnostics["solver_deadline_exhausted"])

    def test_exact_enumeration_stops_inside_loop_at_overall_deadline(self):
        horizon = 99
        parameters = SystemParameters(
            planning_horizon_y=horizon,
            start_year=2025,
            annual_hub_capacity_mtpy=10.0,
            cumulative_storage_capacity_mt=1000.0,
            minimum_connection_time_y=1,
            capture_efficiency=1.0,
        )
        model = prepare_model_data(
            [
                Plant(1, "P1", 1.000000001, 10.0, horizon, 99.000000099),
                Plant(2, "P2", 1.000000003, 20.0, horizon, 99.000000297),
            ],
            parameters,
        )
        # Preserve the 10,000-choice space while forcing selected assignments
        # through the storage fast-path; deadline checks must not be skipped by
        # its early ``continue``.
        model.sys.cumulative_storage_capacity_mt = 0.5

        class CountingCaptures(dict):
            reads = 0

            def __getitem__(self, key):
                self.reads += 1
                return super().__getitem__(key)

        counted_captures = CountingCaptures(
            model.captured_co2_if_started_decimal
        )
        model.captured_co2_if_started_decimal = counted_captures
        with patch("optimizer.monotonic", return_value=1.0):
            solution, completed = optimizer._enumerate_exact_stage1(
                model,
                0.5,
            )

        self.assertFalse(completed)
        self.assertLessEqual(
            counted_captures.reads,
            2 * optimizer.EXACT_STAGE1_DEADLINE_CHECK_INTERVAL,
        )
        self.assertIsNone(optimizer._solution_invariant_error(model, solution))


if __name__ == "__main__":
    unittest.main()
