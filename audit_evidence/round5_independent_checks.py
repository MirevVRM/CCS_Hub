"""Independent shared-deadline boundary checks for Round 5.

Audit evidence only; production code is not modified.
"""

from __future__ import annotations

import contextlib
import io
import json
import math
import sys
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer  # noqa: E402
from models import Plant, SystemParameters  # noqa: E402
from optimizer import OptimizationStatus, prepare_model_data, solve_optimization  # noqa: E402


def _direct_model():
    return prepare_model_data(
        [Plant(1, "Direct", 1.0, 1.0, 2, 2.0)],
        SystemParameters(2, 2025, 1.0, 2.0, 1, 1.0),
    )


def _digitwise_model():
    return prepare_model_data(
        [
            Plant(1, "P1", 1.0, 1.0, 1, 1.0),
            Plant(2, "P2", 1.0, 2.0, 1, 1.0),
            Plant(3, "P3", 1.0, 1.0000000000000002, 2, 2.0),
            Plant(4, "Outlier", 1.0, 1_000_000.0, 2, 2.0),
        ],
        SystemParameters(2, 2025, 1.0, 3.0, 1, 1.0),
    )


def _run_quiet(model, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return solve_optimization(model, **kwargs)


def before_stage1() -> dict[str, object]:
    ticks = iter((0.0, 2.0, 2.0))
    solve_calls = 0

    def must_not_solve(*_args, **_kwargs):
        nonlocal solve_calls
        solve_calls += 1
        raise AssertionError("CBC must not start after deadline")

    with (
        patch("optimizer.monotonic", side_effect=lambda: next(ticks)),
        patch("optimizer._solve", side_effect=must_not_solve),
    ):
        outcome = _run_quiet(_direct_model(), solver_time_limit_seconds=1.0)
    passed = (
        outcome.status is OptimizationStatus.NO_SOLUTION
        and outcome.solution is None
        and solve_calls == 0
        and outcome.diagnostics.get("solver_calls") == 0
        and outcome.diagnostics.get("solver_deadline_exhausted") is True
    )
    return {
        "pass": passed,
        "status": outcome.status.value,
        "solve_calls": solve_calls,
        "diagnostics": outcome.diagnostics,
    }


def before_conditioning() -> dict[str, object]:
    tick_count = 0
    real_solve = optimizer._solve
    solve_calls = 0

    def clock():
        nonlocal tick_count
        tick_count += 1
        return 0.0 if tick_count <= 3 else 2.0

    def counted_solve(problem, seconds):
        nonlocal solve_calls
        solve_calls += 1
        return real_solve(problem, seconds)

    with (
        patch("optimizer.monotonic", side_effect=clock),
        patch("optimizer._solve", side_effect=counted_solve),
    ):
        outcome = _run_quiet(_digitwise_model(), solver_time_limit_seconds=1.0)
    capture, _ = optimizer._evaluate_solution(
        _digitwise_model(), outcome.solution or {}
    )
    passed = (
        outcome.status is OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL
        and outcome.solution is not None
        and math.isclose(capture, 2.0, abs_tol=1e-12)
        and solve_calls == 1
        and outcome.diagnostics.get("solver_calls") == 1
        and outcome.diagnostics.get("solver_deadline_exhausted") is True
    )
    return {
        "pass": passed,
        "status": outcome.status.value,
        "capture_mt": capture,
        "solve_calls": solve_calls,
        "diagnostics": outcome.diagnostics,
    }


def during_digitwise() -> dict[str, object]:
    model = _digitwise_model()
    real_solve = optimizer._solve
    clock_value = 0.0
    received_limits: list[float] = []

    def clock():
        return clock_value

    def advancing_solve(problem, seconds):
        nonlocal clock_value
        received_limits.append(seconds)
        result = real_solve(problem, seconds)
        clock_value += 0.3
        return result

    with (
        patch("optimizer.monotonic", side_effect=clock),
        patch("optimizer._solve", side_effect=advancing_solve),
    ):
        outcome = _run_quiet(model, solver_time_limit_seconds=1.0)
    capture, _ = optimizer._evaluate_solution(model, outcome.solution or {})
    passed = (
        outcome.status is OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL
        and outcome.solution is not None
        and math.isclose(capture, 2.0, abs_tol=1e-12)
        and len(received_limits) == 4
        and all(a > b for a, b in zip(received_limits, received_limits[1:]))
        and outcome.diagnostics.get("solver_calls") == 4
        and outcome.diagnostics.get("solver_deadline_exhausted") is True
    )
    return {
        "pass": passed,
        "status": outcome.status.value,
        "capture_mt": capture,
        "received_limits": received_limits,
        "diagnostics": outcome.diagnostics,
    }


def before_stage3() -> dict[str, object]:
    tick_count = 0
    real_solve = optimizer._solve
    solve_calls = 0

    def clock():
        nonlocal tick_count
        tick_count += 1
        return 0.0 if tick_count <= 5 else 11.0

    def counted_solve(problem, seconds):
        nonlocal solve_calls
        solve_calls += 1
        return real_solve(problem, seconds)

    model = _direct_model()
    with (
        patch("optimizer.monotonic", side_effect=clock),
        patch("optimizer._solve", side_effect=counted_solve),
    ):
        outcome = _run_quiet(model, solver_time_limit_seconds=10.0)
    capture, cost = optimizer._evaluate_solution(model, outcome.solution or {})
    passed = (
        outcome.status is OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL
        and outcome.solution is not None
        and math.isclose(capture, 2.0, abs_tol=1e-12)
        and math.isclose(cost, 2_000_000.0, abs_tol=1e-6)
        and solve_calls == 2
        and outcome.diagnostics.get("solver_calls") == 2
        and outcome.diagnostics.get("solver_deadline_exhausted") is True
    )
    return {
        "pass": passed,
        "status": outcome.status.value,
        "capture_mt": capture,
        "cost_euro": cost,
        "solve_calls": solve_calls,
        "diagnostics": outcome.diagnostics,
    }


def invalid_budgets() -> dict[str, object]:
    results: dict[str, str] = {}
    for label, value in {
        "zero": 0.0,
        "negative": -1.0,
        "nan": float("nan"),
        "positive_inf": float("inf"),
        "negative_inf": float("-inf"),
    }.items():
        try:
            _run_quiet(_direct_model(), solver_time_limit_seconds=value)
        except ValueError as exc:
            results[label] = f"ValueError: {exc}"
        except Exception as exc:  # pragma: no cover - reported as failure evidence
            results[label] = f"{type(exc).__name__}: {exc}"
        else:
            results[label] = "accepted"
    passed = all(value.startswith("ValueError:") for value in results.values())
    return {"pass": passed, "results": results}


def main() -> int:
    results = {
        "deadline_before_stage1": before_stage1(),
        "deadline_before_conditioning": before_conditioning(),
        "deadline_during_digitwise": during_digitwise(),
        "deadline_before_stage3": before_stage3(),
        "invalid_budgets": invalid_budgets(),
    }
    print(json.dumps(results, indent=2, default=str))
    return 0 if all(result["pass"] for result in results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
