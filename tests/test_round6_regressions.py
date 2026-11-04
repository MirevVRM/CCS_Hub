from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import pulp

import optimizer
from analytics import build_result_analytics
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


if __name__ == "__main__":
    unittest.main()
