"""Independent boundary checks for the CCS-COMB-007 deadline correction.

This harness is audit evidence, not production code.  It exercises the exact
Decimal Stage 1 enumerator at its 64-schedule boundary and verifies the public
status contract when that enumeration is interrupted.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path
from unittest.mock import patch

import pulp


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer
from models import Plant, SystemParameters
from optimizer import OptimizationStatus, prepare_model_data, solve_optimization


class CountingDict(dict):
    """Count exact Decimal coefficient reads made by the enumerator."""

    def __init__(self, source):
        super().__init__(source)
        self.reads = 0

    def __getitem__(self, key):
        self.reads += 1
        return super().__getitem__(key)


def one_plant_model(choice_count: int, fast_path: str):
    """Build exactly ``choice_count`` schedules: no start plus N starts."""

    horizon = choice_count - 1
    flow = 1.0
    model = prepare_model_data(
        [Plant(1, "Boundary", flow, 10.0, horizon, flow * horizon)],
        SystemParameters(horizon, 2025, 100.0, 10000.0, 1, 1.0),
    )
    assert optimizer._exact_stage1_choice_count(model) == choice_count

    exact_capture = CountingDict(model.captured_co2_if_started_decimal)
    annual_capture = CountingDict(model.captured_co2_mtpy_decimal)
    model.captured_co2_if_started_decimal = exact_capture
    model.captured_co2_mtpy_decimal = annual_capture
    if fast_path == "storage":
        # Every non-null schedule exits at the storage ``continue``.
        model.sys.cumulative_storage_capacity_mt = 0.5
    elif fast_path == "capacity":
        # Storage passes, then every non-null schedule exits at the annual
        # capacity ``break``.  Mutation is deliberate audit-only setup after
        # presolve so the enumerator itself receives the boundary case.
        model.sys.annual_hub_capacity_mtpy = 0.5
    else:
        raise ValueError(fast_path)
    return model, exact_capture, annual_capture


def expired_boundary_case(choice_count: int, fast_path: str) -> dict[str, object]:
    model, exact_capture, annual_capture = one_plant_model(
        choice_count,
        fast_path,
    )
    clock_calls = 0

    def expired_clock():
        nonlocal clock_calls
        clock_calls += 1
        return 1.0

    with patch("optimizer.monotonic", side_effect=expired_clock):
        solution, completed = optimizer._enumerate_exact_stage1(model, 1.0)

    # With <=64 choices the final deadline check follows the complete product.
    # With 65 choices the in-loop check runs before choice 65, so exactly 64
    # schedules (null + 63 starts) may have been evaluated.
    expected_exact_reads = min(choice_count - 1, 63)
    expected_annual_reads = (
        expected_exact_reads if fast_path == "capacity" else 0
    )
    passed = (
        not completed
        and exact_capture.reads == expected_exact_reads
        and annual_capture.reads == expected_annual_reads
        and clock_calls == 1
        and optimizer._solution_invariant_error(model, solution) is None
    )
    return {
        "pass": passed,
        "choices": choice_count,
        "fast_path": fast_path,
        "completed": completed,
        "exact_capture_reads": exact_capture.reads,
        "expected_exact_capture_reads": expected_exact_reads,
        "annual_capture_reads": annual_capture.reads,
        "expected_annual_capture_reads": expected_annual_reads,
        "clock_calls": clock_calls,
    }


def live_boundary_case(choice_count: int) -> dict[str, object]:
    model, exact_capture, annual_capture = one_plant_model(
        choice_count,
        "capacity",
    )
    clock_calls = 0

    def live_clock():
        nonlocal clock_calls
        clock_calls += 1
        return 0.0

    with patch("optimizer.monotonic", side_effect=live_clock):
        solution, completed = optimizer._enumerate_exact_stage1(model, 1.0)

    passed = (
        completed
        and exact_capture.reads == choice_count - 1
        and annual_capture.reads == choice_count - 1
        and clock_calls == (2 if choice_count == 65 else 1)
        and optimizer._solution_invariant_error(model, solution) is None
    )
    return {
        "pass": passed,
        "choices": choice_count,
        "completed": completed,
        "exact_capture_reads": exact_capture.reads,
        "annual_capture_reads": annual_capture.reads,
        "clock_calls": clock_calls,
    }


def public_status_case() -> dict[str, object]:
    """Force expiry inside enumeration after an instant optimal CBC result."""

    horizon = 99
    model = prepare_model_data(
        [
            Plant(1, "P1", 1.000000001, 10.0, horizon, 99.000000099),
            Plant(2, "P2", 1.000000003, 20.0, horizon, 99.000000297),
        ],
        SystemParameters(horizon, 2025, 10.0, 1000.0, 1, 1.0),
    )
    clock_calls = 0

    def controlled_clock():
        nonlocal clock_calls
        clock_calls += 1
        return 100.0 if clock_calls <= 3 else 102.0

    def instant_optimal(problem, time_limit_seconds):
        del time_limit_seconds
        for variable in problem.variables():
            variable.varValue = 0.0
        problem.status = pulp.LpStatusOptimal
        problem.sol_status = pulp.LpSolutionOptimal
        return pulp.LpStatusOptimal, None

    with (
        patch("optimizer.monotonic", side_effect=controlled_clock),
        patch("optimizer._solve", side_effect=instant_optimal),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        outcome = solve_optimization(model, solver_time_limit_seconds=1.0)

    passed = (
        outcome.status is OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL
        and outcome.status is not OptimizationStatus.OPTIMAL
        and outcome.has_feasible_solution
        and outcome.diagnostics.get("solver_deadline_exhausted") is True
        and outcome.diagnostics.get("capture_conditioning")
        == "exact_decimal_enumeration"
        and outcome.diagnostics.get("solver_calls") == 1
        and optimizer._solution_invariant_error(model, outcome.solution or {})
        is None
    )
    return {
        "pass": passed,
        "status": outcome.status.value,
        "has_feasible_solution": outcome.has_feasible_solution,
        "deadline_exhausted": outcome.diagnostics.get(
            "solver_deadline_exhausted"
        ),
        "conditioning": outcome.diagnostics.get("capture_conditioning"),
        "solver_calls": outcome.diagnostics.get("solver_calls"),
        "clock_calls": clock_calls,
    }


def main() -> int:
    results: dict[str, object] = {}
    for fast_path in ("storage", "capacity"):
        for choices in (63, 64, 65):
            results[f"expired_{fast_path}_{choices}"] = expired_boundary_case(
                choices,
                fast_path,
            )
    for choices in (63, 64, 65):
        results[f"live_capacity_{choices}"] = live_boundary_case(choices)
    results["public_no_false_optimal"] = public_status_case()

    passed = all(result["pass"] for result in results.values())
    summary = {
        "pass": passed,
        "passed": sum(bool(result["pass"]) for result in results.values()),
        "failed": sum(not bool(result["pass"]) for result in results.values()),
        "checks": results,
    }
    print(json.dumps(summary, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
