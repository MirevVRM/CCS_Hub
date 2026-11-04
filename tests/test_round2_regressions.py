from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pulp
from streamlit.testing.v1 import AppTest

import optimizer
from analytics import build_hub_load_chart_data
from data_io import load_scenario_from_excel, parse_scenario_json_bytes
from main import EXIT_FEASIBLE_NOT_PROVEN, main
from models import Plant, SystemParameters, YearlyOptResult
from optimizer import (
    OptimizationOutcome,
    OptimizationStatus,
    generate_results,
    interpret_solver_termination,
    prepare_model_data,
    solve_optimization,
)
from validation import MIN_MODEL_VALUE, parse_plant, parse_system_parameters


ROOT = Path(__file__).resolve().parents[1]


def system(**overrides: object) -> SystemParameters:
    values = {
        "planning_horizon_y": 1,
        "start_year": 2025,
        "annual_hub_capacity_mtpy": 1.0,
        "cumulative_storage_capacity_mt": 1.0,
        "minimum_connection_time_y": 1,
        "capture_efficiency": 1.0,
    }
    values.update(overrides)
    return SystemParameters(**values)


def plant(flow: float = 1.0, name: str = "Plant") -> Plant:
    return Plant(1, name, flow, 1.0, 1, flow)


def workbook_bytes(system_rows: list[tuple[object, object]]) -> io.BytesIO:
    output = io.BytesIO()
    plants = pd.DataFrame(
        [
            {
                "id": 1,
                "name": "Plant",
                "co2_flow_mtpy": 1.0,
                "capture_cost_euro_per_t": 1.0,
                "remaining_life_y": 1,
            }
        ]
    )
    with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
        pd.DataFrame(system_rows, columns=["Parameter", "Value"]).to_excel(
            writer,
            sheet_name="SystemParameters",
            index=False,
        )
        plants.to_excel(writer, sheet_name="Plants", index=False)
    output.seek(0)
    return output


class UnicodeCliRegressionTests(unittest.TestCase):
    def test_cli_handles_unicode_names_under_cp1251_and_utf8(self):
        names = [
            "Кириллица",
            "漢字",
            "日本語",
            "العربية",
            "Emoji 😀",
            "Mixed Plant 😀 漢字 Кириллица",
            "Cafe\u0301",
        ]
        scenario = {
            "system_parameters": asdict(
                system(
                    annual_hub_capacity_mtpy=10.0,
                    cumulative_storage_capacity_mt=10.0,
                )
            ),
            "plants": [
                {
                    "id": index,
                    "name": name,
                    "co2_flow_mtpy": 1.0,
                    "capture_cost_euro_per_t": 1.0,
                    "remaining_life_y": 1,
                }
                for index, name in enumerate(names, start=1)
            ],
        }
        for encoding in ("cp1251", "utf-8"):
            with self.subTest(encoding=encoding), tempfile.TemporaryDirectory() as directory:
                source = Path(directory) / "scenario.json"
                destination = Path(directory) / "results.json"
                source.write_text(json.dumps(scenario, ensure_ascii=False), encoding="utf-8")
                environment = os.environ.copy()
                environment["PYTHONIOENCODING"] = encoding
                environment["PYTHONUTF8"] = "0" if encoding == "cp1251" else "1"
                completed = subprocess.run(
                    [
                        sys.executable,
                        str(ROOT / "main.py"),
                        str(source),
                        "--output",
                        str(destination),
                    ],
                    cwd=ROOT,
                    env=environment,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    check=False,
                    timeout=30,
                )
                self.assertEqual(
                    completed.returncode,
                    0,
                    completed.stderr.decode(encoding, errors="backslashreplace"),
                )
                self.assertNotIn(b"UnicodeEncodeError", completed.stderr)
                exported = json.loads(destination.read_text(encoding="utf-8"))
                self.assertEqual(
                    [row["plant_name"] for row in exported["plant_results"]],
                    names,
                )


class NumericBoundaryRegressionTests(unittest.TestCase):
    def test_supported_tiny_quantities_are_solved_not_rounded_to_zero(self):
        for quantity in [MIN_MODEL_VALUE, 1.000001e-9, 1e-8, 1e-6, 1.0]:
            with self.subTest(quantity=quantity):
                model = prepare_model_data(
                    [plant(quantity)],
                    system(
                        annual_hub_capacity_mtpy=quantity,
                        cumulative_storage_capacity_mt=quantity,
                    ),
                )
                outcome = solve_optimization(model)
                self.assertEqual(outcome.status, OptimizationStatus.OPTIMAL, outcome.diagnostics)
                self.assertEqual(outcome.solution[(1, 1)], 1.0)
                _, yearly, summary = generate_results(model, outcome.solution)
                self.assertEqual(summary.total_captured_co2_mt, quantity)
                self.assertEqual(yearly[0].hub_load_mtpy, quantity)
                self.assertEqual(yearly[0].free_capacity_mtpy, 0.0)
                self.assertEqual(summary.storage_remaining_mt, 0.0)

        competing = prepare_model_data(
            [
                Plant(1, "Cheap", 1e-9, 1.0, 1, 1e-9),
                Plant(2, "Expensive", 1e-9, 2.0, 1, 1e-9),
            ],
            system(
                annual_hub_capacity_mtpy=1e-9,
                cumulative_storage_capacity_mt=1e-9,
            ),
        )
        outcome = solve_optimization(competing)
        self.assertEqual(outcome.status, OptimizationStatus.OPTIMAL, outcome.diagnostics)
        self.assertEqual(sum(value > 0.5 for value in outcome.solution.values()), 1)
        self.assertEqual(optimizer._evaluate_solution(competing, outcome.solution)[0], 1e-9)

    def test_below_minimum_is_rejected_and_unused_tiny_capacity_stays_positive(self):
        with self.assertRaisesRegex(ValueError, ">="):
            parse_plant(
                {
                    "id": 1,
                    "name": "Below",
                    "co2_flow_mtpy": MIN_MODEL_VALUE / 2,
                    "capture_cost_euro_per_t": 1.0,
                    "remaining_life_y": 1,
                }
            )

        model = prepare_model_data(
            [plant(2e-9)],
            system(
                annual_hub_capacity_mtpy=1e-9,
                cumulative_storage_capacity_mt=1e-9,
            ),
        )
        self.assertFalse(model.allowed_starts)
        _, yearly, summary = generate_results(model, {})
        self.assertEqual(yearly[0].free_capacity_mtpy, 1e-9)
        self.assertEqual(summary.storage_remaining_mt, 1e-9)

    def test_derived_values_below_solver_range_are_rejected_before_pulp(self):
        with self.assertRaisesRegex(ValueError, "derived captured CO2 flow"):
            prepare_model_data(
                [plant(1e-9)],
                system(
                    annual_hub_capacity_mtpy=1e-9,
                    cumulative_storage_capacity_mt=1e-9,
                    capture_efficiency=1e-9,
                ),
            )

        tiny_cost = Plant(1, "Tiny Cost", 1e-9, 1e-9, 1, 1e-9)
        with self.assertRaisesRegex(ValueError, "derived total capture cost"):
            prepare_model_data(
                [tiny_cost],
                system(
                    annual_hub_capacity_mtpy=1e-9,
                    cumulative_storage_capacity_mt=1e-9,
                ),
            )

    def test_huge_json_numbers_are_controlled_validation_errors(self):
        cases = [10**100, -(10**100), 10**1000, -(10**1000)]
        for value in cases:
            with self.subTest(digits=len(str(abs(value)))):
                payload = {
                    "system_parameters": {
                        **asdict(system()),
                        "planning_horizon_y": value,
                    },
                    "plants": [],
                }
                with self.assertRaises(ValueError):
                    parse_scenario_json_bytes(json.dumps(payload).encode("utf-8"))

        for token in ("1e309", "-1e309"):
            with self.subTest(token=token):
                payload = (
                    '{"system_parameters":{"planning_horizon_y":1,"start_year":2025,'
                    f'"annual_hub_capacity_mtpy":{token},'
                    '"cumulative_storage_capacity_mt":1,"minimum_connection_time_y":1,'
                    '"capture_efficiency":1},"plants":[]}'
                ).encode("utf-8")
                with self.assertRaises(ValueError):
                    parse_scenario_json_bytes(payload)


class SolverStatusRegressionTests(unittest.TestCase):
    def test_cbc_solution_file_integer_incumbent_is_not_optimal(self):
        with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8") as stream:
            stream.write("Stopped on time - objective value 1\n")
            path = Path(stream.name)
        try:
            status_code, solution_code = pulp.PULP_CBC_CMD().get_status(str(path))
        finally:
            path.unlink(missing_ok=True)

        problem = pulp.LpProblem("status-contract", pulp.LpMaximize)
        problem.status = status_code
        problem.sol_status = solution_code
        termination = interpret_solver_termination(problem, status_code, None)
        self.assertEqual(
            termination.status,
            OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL,
        )

    def test_real_cbc_short_time_budget_has_consistent_status_and_solution(self):
        sources = [Plant(i, f"P{i}", 1.0, 1.0, 30, 30.0) for i in range(1, 81)]
        model = prepare_model_data(
            sources,
            SystemParameters(30, 2025, 5.0, 150.0, 2, 1.0),
        )
        outcome = solve_optimization(model, solver_time_limit_seconds=0.1)
        self.assertIn(
            outcome.status,
            {
                OptimizationStatus.OPTIMAL,
                OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL,
                OptimizationStatus.NO_SOLUTION,
            },
            outcome.diagnostics,
        )
        if outcome.status == OptimizationStatus.OPTIMAL:
            self.assertIsNotNone(outcome.solution)
            self.assertEqual(
                outcome.diagnostics["stage3_pulp_solution_status"],
                "Optimal Solution Found",
            )
        elif outcome.status == OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL:
            self.assertIsNotNone(outcome.solution)
            solution_status = outcome.diagnostics.get(
                "pulp_solution_status",
                outcome.diagnostics.get("stage3_pulp_solution_status"),
            )
            self.assertNotEqual(solution_status, "Optimal Solution Found")
        else:
            self.assertIsNone(outcome.solution)

    def test_stage3_timeout_falls_back_to_proven_stage2(self):
        model = prepare_model_data([plant()], system())
        real_solve = optimizer._solve
        calls = 0

        def stage3_incumbent(problem, *args):
            nonlocal calls
            calls += 1
            # Stage 1 of this one-plant model is proven by exact enumeration
            # without CBC, so call 1 is Stage 2 and call 2 is Stage 3.
            if calls < 2:
                return real_solve(problem, *args)
            for variable in problem.variables():
                variable.varValue = 0.0
            problem.status = pulp.LpStatusOptimal
            problem.sol_status = pulp.LpSolutionIntegerFeasible
            return pulp.LpStatusOptimal, None

        with patch("optimizer._solve", side_effect=stage3_incumbent):
            outcome = solve_optimization(model)
        self.assertEqual(outcome.status, OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL)
        self.assertEqual(outcome.solution[(1, 1)], 1.0)
        self.assertEqual(outcome.diagnostics["stage3_status"], "feasible_not_proven_optimal")
        self.assertEqual(outcome.diagnostics["final_capture_mt"], 1.0)

    def test_cli_exports_feasible_status_and_returns_distinct_exit(self):
        scenario = {
            "system_parameters": asdict(system()),
            "plants": [
                {
                    "id": 1,
                    "name": "Plant",
                    "co2_flow_mtpy": 1.0,
                    "capture_cost_euro_per_t": 1.0,
                    "remaining_life_y": 1,
                }
            ],
        }
        outcome = OptimizationOutcome(
            OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL,
            solution={(1, 1): 1.0},
            diagnostics={"message": "time limit with feasible incumbent"},
        )
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "scenario.json"
            destination = Path(directory) / "results.json"
            source.write_text(json.dumps(scenario), encoding="utf-8")
            with patch("main.solve_optimization", return_value=outcome):
                exit_code = main([str(source), "--output", str(destination)])
            self.assertEqual(exit_code, EXIT_FEASIBLE_NOT_PROVEN)
            summary = json.loads(destination.read_text(encoding="utf-8"))["system_summary"]
            self.assertEqual(summary["optimization_status"], "feasible_not_proven_optimal")
            self.assertIn("time limit", summary["optimization_message"])

    def test_streamlit_displays_feasible_result_as_unproven(self):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
        app.session_state["sys_params"] = asdict(system())
        app.session_state["plants_df"] = pd.DataFrame(
            [
                {
                    "id": 1,
                    "name": "Plant",
                    "co2_flow_mtpy": 1.0,
                    "capture_cost_euro_per_t": 1.0,
                    "remaining_life_y": 1,
                }
            ]
        )
        app = app.run()
        self.assertNotIn("max_co2_mt", app.session_state["plants_df"].columns)
        outcome = OptimizationOutcome(
            OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL,
            solution={(1, 1): 1.0},
            diagnostics={"message": "time limit with feasible incumbent"},
        )
        button = next(
            item for item in app.button if item.label == "🚀 Run Lexicographic Optimization"
        )
        with patch("optimizer.solve_optimization", return_value=outcome):
            app = button.click().run(timeout=60)
        self.assertFalse(app.exception)
        self.assertEqual(
            app.session_state["run_results"]["optimization_status"],
            "feasible_not_proven_optimal",
        )
        self.assertTrue(any("not proven" in item.value for item in app.warning))


class SpreadsheetAndDerivedFieldRegressionTests(unittest.TestCase):
    @staticmethod
    def valid_system_rows() -> list[tuple[object, object]]:
        values = asdict(system())
        return list(values.items())

    def test_unique_system_rows_are_accepted(self):
        _, parsed = load_scenario_from_excel(workbook_bytes(self.valid_system_rows()))
        self.assertEqual(parsed.annual_hub_capacity_mtpy, 1.0)

    def test_same_and_conflicting_duplicate_system_rows_are_rejected(self):
        base = self.valid_system_rows()
        for duplicate_value in (1.0, 2.0):
            with self.subTest(duplicate_value=duplicate_value):
                rows = base[:3] + [("annual_hub_capacity_mtpy", duplicate_value)] + base[3:]
                with self.assertRaisesRegex(
                    ValueError,
                    r"duplicate SystemParameters.*annual_hub_capacity_mtpy.*row",
                ):
                    load_scenario_from_excel(workbook_bytes(rows))

    def test_multiple_duplicate_parameters_are_reported_together(self):
        rows = self.valid_system_rows() + [
            ("annual_hub_capacity_mtpy", 2.0),
            ("capture_efficiency", 0.5),
        ]
        with self.assertRaises(ValueError) as raised:
            load_scenario_from_excel(workbook_bytes(rows))
        message = str(raised.exception)
        self.assertIn("annual_hub_capacity_mtpy", message)
        self.assertIn("capture_efficiency", message)

    def test_max_co2_is_derived_and_legacy_conflicts_are_normalized(self):
        normalized = parse_plant(
            {
                "id": 1,
                "name": "Plant",
                "co2_flow_mtpy": 2.0,
                "capture_cost_euro_per_t": 1.0,
                "remaining_life_y": 3,
                "max_co2_mt": 6.0,
            }
        )
        self.assertEqual(normalized.max_co2_mt, 6.0)
        conflicting = parse_plant(
            {
                "id": 1,
                "name": "Plant",
                "co2_flow_mtpy": 2.0,
                "capture_cost_euro_per_t": 1.0,
                "remaining_life_y": 3,
                "max_co2_mt": 5.0,
            }
        )
        self.assertEqual(conflicting.max_co2_mt, 6.0)


class HubLoadChartRegressionTests(unittest.TestCase):
    def test_chart_source_preserves_zero_and_limit_for_full_horizon(self):
        yearly = pd.DataFrame(
            [
                asdict(YearlyOptResult(1, 2025, 0.0, 10.0)),
                asdict(YearlyOptResult(2, 2026, 3.0, 7.0)),
                asdict(YearlyOptResult(3, 2027, 0.0, 10.0)),
                asdict(YearlyOptResult(4, 2028, 0.0, 10.0)),
            ]
        )
        chart = build_hub_load_chart_data(yearly, 10.0)
        self.assertEqual(chart["calendar_year"].nunique(), 4)
        self.assertEqual(chart["hub_load_mtpy"].tolist(), [0.0, 3.0, 0.0, 0.0])
        self.assertEqual(chart["limit_mtpy"].tolist(), [10.0] * 4)

        all_zero = yearly.copy()
        all_zero["hub_load_mtpy"] = 0.0
        chart_zero = build_hub_load_chart_data(all_zero, 10.0)
        self.assertEqual(len(chart_zero), 4)
        self.assertTrue((chart_zero["hub_load_mtpy"] == 0.0).all())


if __name__ == "__main__":
    unittest.main()
