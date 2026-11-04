"""Measure CBC invocation multiplication in the Round 4 digitwise path."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer  # noqa: E402
from models import Plant, SystemParameters  # noqa: E402


def run(plants: list[Plant], system: SystemParameters, time_limit: float) -> dict:
    model = optimizer.prepare_model_data(plants, system)
    real_solve = optimizer._solve
    calls: list[dict[str, object]] = []

    def counted(problem, time_limit_seconds=60):
        started = time.perf_counter()
        result = real_solve(problem, time_limit_seconds)
        calls.append(
            {
                "problem": problem.name,
                "configured_limit_s": time_limit_seconds,
                "elapsed_s": round(time.perf_counter() - started, 6),
            }
        )
        return result

    optimizer._solve = counted
    started = time.perf_counter()
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            outcome = optimizer.solve_optimization(
                model,
                solver_time_limit_seconds=time_limit,
            )
    finally:
        optimizer._solve = real_solve
    return {
        "plants": len(plants),
        "decisions": len(model.allowed_starts),
        "status": outcome.status.value,
        "conditioning": outcome.diagnostics.get("cost_conditioning"),
        "solver_calls": len(calls),
        "configured_limit_per_call_s": time_limit,
        "aggregate_configured_budget_s": len(calls) * time_limit,
        "elapsed_s": round(time.perf_counter() - started, 6),
        "calls": calls,
    }


def main() -> None:
    small = run(
        [
            Plant(1, "A", 99_999.99999999999, 999_999.9999999999, 100, 9_999_999.999999998),
            Plant(2, "B", 99_999.99999999997, 999_999.9999999998, 100, 9_999_999.999999996),
        ],
        SystemParameters(100, 2025, 1_000_000.0, 100_000_000.0, 1, 0.9999999999999999),
        60.0,
    )

    horizon = 50
    large = run(
        [
            Plant(
                index,
                f"P{index}",
                1.0,
                1.0 + (index % 16) * 2.220446049250313e-16,
                horizon,
                float(horizon),
            )
            for index in range(1, 201)
        ],
        SystemParameters(horizon, 2025, 10.0, 500.0, 5, 1.0),
        2.0,
    )
    print(json.dumps({"small": small, "large_200x50": large}, indent=2))


if __name__ == "__main__":
    main()
