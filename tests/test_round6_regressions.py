from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pulp

import optimizer
from analytics import build_result_analytics
from data_io import _write_json_atomic, load_scenario_from_excel
from validation import SYSTEM_PARAMETER_FIELDS, validate_input_data
from models import Plant, SystemParameters
from optimizer import (
    OptimizationStatus,
    generate_results,
    prepare_model_data,
    solve_optimization,
)


def _plant(plant_id: int, name: str, flow: float, cost: float, life: int) -> Plant:
    return Plant(plant_id, name, flow, cost, life, flow * life)


def _legacy_console() -> io.TextIOWrapper:
    """A redirected Windows stdout using a code page without CO₂ subscripts."""
    return io.TextIOWrapper(io.BytesIO(), encoding="cp1251", errors="strict")


class ConsoleEncodingTests(unittest.TestCase):
    def test_unicode_progress_messages_do_not_crash_on_legacy_console(self):
        model = prepare_model_data(
            [_plant(1, "Завод 北京 CO₂", 5.0, 10.0, 20)],
            SystemParameters(10, 2025, 1.0, 100.0, 1, 1.0),
        )
        received: list[str] = []
        console = _legacy_console()
        with redirect_stdout(console):
            outcome = solve_optimization(model, log_callback=received.append)

        self.assertEqual(outcome.status, OptimizationStatus.NO_ALLOWED_STARTS)
        # The callback keeps the original Unicode text.
        self.assertTrue(any("CO₂" in message and "北京" in message for message in received))
        console.flush()
        written = console.buffer.getvalue().decode("cp1251")
        self.assertIn("Завод", written)
        self.assertIn("\\u2082", written)

    def test_feasible_solve_on_legacy_console(self):
        model = prepare_model_data(
            [_plant(1, "A", 1.0, 10.0, 5)],
            SystemParameters(5, 2025, 10.0, 100.0, 1, 1.0),
        )
        with redirect_stdout(_legacy_console()):
            outcome = solve_optimization(model)
        self.assertEqual(outcome.status, OptimizationStatus.OPTIMAL, outcome.diagnostics)


def _digitwise_model():
    """More than 10,000 start combinations, so Stage 1 runs digit by digit."""
    plants = [
        _plant(index, f"P{index}", 1.0 + index * 0.37, 10.0 + index, 12)
        for index in range(1, 7)
    ]
    return prepare_model_data(plants, SystemParameters(10, 2025, 4.0, 30.0, 1, 1.0))


class _InfeasibleAfter:
    """Delegate to real CBC, then fake an 'infeasible' answer for chosen solves."""

    def __init__(self, should_fail):
        self.should_fail = should_fail
        self.calls = 0
        self.real_solve = optimizer._solve

    def __call__(self, problem, time_limit_seconds):
        self.calls += 1
        if self.should_fail(problem, self.calls):
            problem.status = pulp.LpStatusInfeasible
            problem.sol_status = pulp.LpSolutionInfeasible
            return pulp.LpStatusInfeasible, None
        return self.real_solve(problem, time_limit_seconds)


class FalseInfeasibilityTests(unittest.TestCase):
    def test_stage1_false_infeasible_without_incumbent_is_a_numerical_error(self):
        model = _digitwise_model()
        fake = _InfeasibleAfter(lambda problem, call: True)
        with patch("optimizer._solve", side_effect=fake), redirect_stdout(io.StringIO()):
            outcome = solve_optimization(model)
        self.assertEqual(outcome.status, OptimizationStatus.NUMERICAL_ERROR)
        self.assertIsNone(outcome.solution)
        self.assertEqual(outcome.diagnostics["solver_reported_status"], "infeasible")
        self.assertIn("always feasible", outcome.diagnostics["message"])

    def test_stage1_false_infeasible_keeps_verified_partial_incumbent(self):
        model = _digitwise_model()
        fake = _InfeasibleAfter(lambda problem, call: call >= 2)
        with patch("optimizer._solve", side_effect=fake), redirect_stdout(io.StringIO()):
            outcome = solve_optimization(model)
        self.assertEqual(
            outcome.status,
            OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL,
            outcome.diagnostics,
        )
        self.assertIsNotNone(outcome.solution)
        self.assertTrue(any(value > 0.5 for value in outcome.solution.values()))
        self.assertEqual(outcome.diagnostics["solver_reported_status"], "infeasible")

    def test_stage2_false_infeasible_returns_proven_stage1_schedule(self):
        model = _digitwise_model()
        with redirect_stdout(io.StringIO()):
            reference = solve_optimization(model)
        self.assertEqual(reference.status, OptimizationStatus.OPTIMAL)

        fake = _InfeasibleAfter(lambda problem, call: problem.name.startswith("Min_Cost"))
        with patch("optimizer._solve", side_effect=fake), redirect_stdout(io.StringIO()):
            outcome = solve_optimization(model)
        self.assertEqual(
            outcome.status,
            OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL,
            outcome.diagnostics,
        )
        self.assertEqual(outcome.diagnostics["stage"], 2)
        self.assertEqual(outcome.diagnostics["solver_reported_status"], "infeasible")
        self.assertAlmostEqual(
            outcome.diagnostics["final_capture_mt"],
            reference.diagnostics["final_capture_mt"],
        )


class EarlierStartTieBreakTests(unittest.TestCase):
    def test_tie_break_does_not_prefer_fewer_plants(self):
        # Equal capture (72 Mt) and equal unit cost: {A@1, B@3} vs {C@3}.
        # The old "minimize sum of start indices" chose C@3 (sum 3 < 4),
        # i.e. a later first connection. Plant-years prefer A from 2025.
        model = prepare_model_data(
            [
                _plant(1, "A", 4.0, 10.0, 50),
                _plant(2, "B", 4.0, 10.0, 50),
                _plant(3, "C", 9.0, 10.0, 50),
            ],
            SystemParameters(10, 2025, 100.0, 72.0, 1, 1.0),
        )
        with redirect_stdout(io.StringIO()):
            outcome = solve_optimization(model)
        self.assertEqual(outcome.status, OptimizationStatus.OPTIMAL, outcome.diagnostics)
        selected = {key for key, value in outcome.solution.items() if value > 0.5}
        self.assertEqual({plant_id for plant_id, _ in selected}, {1, 2})
        self.assertEqual(min(start for _, start in selected), 1)
        self.assertAlmostEqual(outcome.diagnostics["final_capture_mt"], 72.0)
        self.assertEqual(outcome.diagnostics["earlier_start_score"], 18)


def _explanations(model, solution):
    plant_results, yearly_results, summary = generate_results(model, solution)
    *_, explanations = build_result_analytics(model, plant_results, yearly_results, summary)
    return {explanation.plant_id: explanation for explanation in explanations}


class DecisionExplanationTests(unittest.TestCase):
    def test_storage_driven_delay_and_rejection_are_explained_exactly(self):
        # C (6 Mt/y) fills 60 Mt from 2025; A can only add 10 Mt at the end,
        # so it is delayed to 2033 by storage, and B cannot fit at all.
        model = prepare_model_data(
            [
                _plant(1, "A", 5.0, 10.0, 50),
                _plant(2, "B", 4.0, 20.0, 50),
                _plant(3, "C", 6.0, 5.0, 50),
            ],
            SystemParameters(10, 2025, 100.0, 70.0, 1, 1.0),
        )
        with redirect_stdout(io.StringIO()):
            outcome = solve_optimization(model)
        self.assertEqual(outcome.status, OptimizationStatus.OPTIMAL, outcome.diagnostics)
        explanations = _explanations(model, outcome.solution)

        delayed = explanations[1]
        self.assertEqual(delayed.status, "Selected")
        self.assertEqual(delayed.actual_selected_start, 2033)
        self.assertEqual(delayed.reason_type, "exact_in_current_schedule")
        self.assertIn("cumulative storage capacity", delayed.explanation_text)
        self.assertEqual(delayed.blocked_earlier_years, list(range(2025, 2033)))

        rejected = explanations[2]
        self.assertEqual(rejected.status, "Not Selected")
        self.assertEqual(rejected.reason_type, "exact_in_current_schedule")
        self.assertIn("cumulative storage capacity", rejected.explanation_text)
        self.assertNotIn("cost-effective", rejected.explanation_text)

    def test_unselected_plant_that_still_fits_is_reported_as_such(self):
        model = prepare_model_data(
            [_plant(1, "A", 1.0, 10.0, 5)],
            SystemParameters(5, 2025, 10.0, 100.0, 1, 1.0),
        )
        empty = {key: 0.0 for key in model.allowed_starts}
        explanation = _explanations(model, empty)[1]
        self.assertEqual(explanation.status, "Not Selected")
        self.assertEqual(explanation.reason_type, "inferred")
        self.assertIn("could still be added", explanation.explanation_text)


class MinorInputOutputTests(unittest.TestCase):
    def test_stale_derived_max_co2_on_in_memory_plant_is_recomputed(self):
        plant = Plant(1, "A", 2.0, 10.0, 5, 0.0)
        validate_input_data([plant], None)
        self.assertEqual(plant.max_co2_mt, 10.0)

    def test_excel_numeric_plant_name_is_read_as_text(self):
        workbook = io.BytesIO()
        with pd.ExcelWriter(workbook, engine="xlsxwriter") as writer:
            pd.DataFrame(
                {
                    "Parameter": list(SYSTEM_PARAMETER_FIELDS),
                    "Value": [5, 2025, 10.0, 100.0, 1, 0.9],
                }
            ).to_excel(writer, sheet_name="SystemParameters", index=False)
            pd.DataFrame(
                {
                    "id": [1],
                    "name": [2024],
                    "co2_flow_mtpy": [1.0],
                    "capture_cost_euro_per_t": [10.0],
                    "remaining_life_y": [5],
                }
            ).to_excel(writer, sheet_name="Plants", index=False)
        workbook.seek(0)
        plants, _ = load_scenario_from_excel(workbook)
        self.assertEqual(plants[0].name, "2024")

    def test_exclusive_json_write_without_hard_link_support(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "out.json"
            with patch("data_io.os.link", side_effect=OSError("no hard links")):
                _write_json_atomic({"a": 1}, target, overwrite=False)
                self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"a": 1})
                with self.assertRaises(FileExistsError):
                    _write_json_atomic({"a": 2}, target, overwrite=False)
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"a": 1})
            self.assertEqual(sorted(path.name for path in Path(directory).iterdir()), ["out.json"])


class StreamlitReasonDisplayTests(unittest.TestCase):
    def test_not_proven_result_shows_the_actual_reason(self):
        from streamlit.testing.v1 import AppTest

        fake = _InfeasibleAfter(lambda problem, call: problem.name.startswith("Min_Cost"))
        with patch("optimizer._solve", side_effect=fake), redirect_stdout(io.StringIO()):
            app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=60).run()
            app.session_state["sys_params"] = {
                "planning_horizon_y": 5,
                "start_year": 2025,
                "annual_hub_capacity_mtpy": 10.0,
                "cumulative_storage_capacity_mt": 100.0,
                "minimum_connection_time_y": 1,
                "capture_efficiency": 0.925,
            }
            app.session_state["plants_df"] = pd.DataFrame(
                [{"id": 1, "name": "A", "co2_flow_mtpy": 1.0,
                  "capture_cost_euro_per_t": 10.0, "remaining_life_y": 5}]
            )
            app = app.run()
            button = next(b for b in app.button if b.label == "🚀 Run Lexicographic Optimization")
            app = button.click().run(timeout=60)

        self.assertFalse(app.exception)
        warnings = " ".join(warning.value for warning in app.warning)
        self.assertIn("Reason: CBC reported 'infeasible' in Stage 2", warnings)
        efficiency = next(n for n in app.number_input if n.label.startswith("Capture Efficiency"))
        self.assertEqual(efficiency.value, 0.925)


class ExactResultTotalsTests(unittest.TestCase):
    def test_exactly_full_large_storage_reports_zero_remaining(self):
        # Three ~55,000 Mt/y plants whose exact cumulative capture equals the
        # storage limit; binary64 summation used to report used > limit.
        flows = (58320.0107, 54837.2202, 53571.0022)
        model = prepare_model_data(
            [_plant(index, f"P{index}", flow, 10.0, 30) for index, flow in enumerate(flows, 1)],
            SystemParameters(30, 2025, 1_000_000.0, 5001846.993, 1, 1.0),
        )
        with redirect_stdout(io.StringIO()):
            outcome = solve_optimization(model)
        self.assertEqual(outcome.status, OptimizationStatus.OPTIMAL, outcome.diagnostics)
        plant_results, yearly_results, summary = generate_results(model, outcome.solution)
        self.assertEqual(summary.storage_remaining_mt, 0.0)
        self.assertEqual(summary.storage_used_mt, 5001846.993)
        *_, yearly_df, _ = build_result_analytics(model, plant_results, yearly_results, summary)
        self.assertEqual(yearly_df["storage_remaining_mt"].iloc[-1], 0.0)
        self.assertEqual(yearly_df["cumulative_storage_used_mt"].iloc[-1], 5001846.993)


class PresolveOrderTests(unittest.TestCase):
    def test_cost_floor_ignores_starts_already_excluded_by_storage(self):
        model = prepare_model_data(
            [_plant(1, "Tiny", 1e-4, 1e-9, 5)],
            SystemParameters(5, 2025, 10.0, 1e-5, 1, 1.0),
        )
        self.assertEqual(model.allowed_starts, [])
        self.assertEqual(model.presolve_reasons[1], ["cumulative storage capacity"])

    def test_cost_floor_still_rejects_retained_tiny_cost_start(self):
        with self.assertRaisesRegex(ValueError, "derived total capture cost"):
            prepare_model_data(
                [_plant(1, "Tiny", 1e-4, 1e-9, 5)],
                SystemParameters(5, 2025, 10.0, 100.0, 1, 1.0),
            )


class BestVerifiedFallbackTests(unittest.TestCase):
    """A time-limited CBC incumbent must not replace a better verified schedule."""

    @staticmethod
    def _model():
        # Only one plant fits per year; both capture 5 Mt, A costs 5x more.
        return prepare_model_data(
            [_plant(1, "A", 1.0, 50.0, 5), _plant(2, "B", 1.0, 10.0, 5)],
            SystemParameters(5, 2025, 1.0, 100.0, 1, 1.0),
        )

    def test_unproven_stage2_incumbent_does_not_beat_cheaper_stage1_schedule(self):
        model = self._model()
        real_solve = optimizer._solve

        def expensive_incumbent(problem, time_limit_seconds):
            if not problem.name.startswith("Min_Cost"):
                return real_solve(problem, time_limit_seconds)
            for variable in problem.variables():
                variable.varValue = 1.0 if variable.name == "start_stage2_(1,_1)" else 0.0
            problem.status = pulp.LpStatusOptimal
            problem.sol_status = pulp.LpSolutionIntegerFeasible
            return pulp.LpStatusOptimal, None

        with patch("optimizer._solve", side_effect=expensive_incumbent), redirect_stdout(io.StringIO()):
            outcome = solve_optimization(model)
        self.assertEqual(outcome.status, OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL)
        self.assertEqual(
            {key for key, value in outcome.solution.items() if value > 0.5},
            {(2, 1)},
        )
        self.assertEqual(outcome.diagnostics["final_cost_euro"], 50_000_000.0)

    def test_stage2_cost_verification_failure_keeps_a_verified_schedule(self):
        model = self._model()
        original = optimizer._evaluate_integer_cost
        with (
            patch("optimizer._evaluate_integer_cost", side_effect=lambda co, sol: original(co, sol) + 1),
            redirect_stdout(io.StringIO()),
        ):
            outcome = solve_optimization(model)
        self.assertEqual(outcome.status, OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL)
        self.assertIsNotNone(outcome.solution)
        self.assertIn("failed exact post-solve verification", outcome.diagnostics["message"])
        self.assertEqual(outcome.diagnostics["final_capture_mt"], 5.0)


class EnumerationAndCliTests(unittest.TestCase):
    def test_fully_evaluated_enumeration_counts_as_proven(self):
        model = prepare_model_data(
            [_plant(1, "A", 1.0, 10.0, 3), _plant(2, "B", 1.0, 20.0, 3)],
            SystemParameters(3, 2025, 10.0, 100.0, 1, 1.0),
        )
        with patch("optimizer.monotonic", return_value=10.0):
            solution, completed = optimizer._enumerate_exact_stage1(model, deadline=1.0)
        self.assertTrue(completed)
        self.assertEqual(sum(solution.values()), 2.0)

    def test_cli_refuses_existing_output_before_solving(self):
        import main

        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "out.json"
            target.write_text("keep", encoding="utf-8")
            with (
                patch("main.solve_optimization") as solve,
                redirect_stdout(io.StringIO()),
                patch("sys.stderr", io.StringIO()),
            ):
                code = main.main(["--output", str(target)])
            self.assertEqual(code, main.EXIT_OUTPUT_ERROR)
            solve.assert_not_called()
            self.assertEqual(target.read_text(encoding="utf-8"), "keep")


class ChartPngExportTests(unittest.TestCase):
    def test_png_is_300_dpi_with_the_svg_physical_size(self):
        import re
        import struct

        import altair as alt

        from chart_export import chart_to_png, chart_to_svg, png_dpi

        chart = (
            alt.Chart(pd.DataFrame({"plant": ["[1] Павлодарская ТЭЦ-1", "[2] KSP Steel"], "v": [99.9, 2.3]}))
            .mark_bar()
            .encode(x=alt.X("v:Q", title="Captured CO₂ (Mt)"), y=alt.Y("plant:N", title=None))
            .properties(title="Total Captured CO₂ Share", width=700, height=200)
        )
        png = chart_to_png(chart)
        self.assertEqual(png[:4], bytes([0x89, 0x50, 0x4E, 0x47]))
        self.assertEqual(png_dpi(png), 300)
        width_px, height_px = struct.unpack(">II", png[16:24])
        svg_width, svg_height = map(
            int, re.search(r'width="(\d+)" height="(\d+)"', chart_to_svg(chart)).groups()
        )
        # Same physical size as the SVG placed at 96 px/inch (within 1 px rounding).
        self.assertAlmostEqual(width_px / 300, svg_width / 96, delta=2 / 300)
        self.assertAlmostEqual(height_px / 300, svg_height / 96, delta=2 / 300)


if __name__ == "__main__":
    unittest.main()
