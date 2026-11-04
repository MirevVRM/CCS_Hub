"""Independent boundary and digitwise checks for CCS-COMB-004.

Expected lexicographic objectives are obtained by exhaustive Decimal
enumeration. Production optimizer code is used only for actual results.
"""

from __future__ import annotations

import contextlib
import io
import itertools
import json
import random
import sys
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer
from models import Plant, SystemParameters
from optimizer import OptimizationStatus, prepare_model_data, solve_optimization


def exact_oracle(model) -> tuple[Decimal, Decimal, int]:
    starts_by_plant: dict[int, list[tuple[int, int]]] = {}
    for key in model.allowed_starts:
        starts_by_plant.setdefault(key[0], []).append(key)
    choices = [
        [None, *starts_by_plant[plant_id]]
        for plant_id in sorted(starts_by_plant)
    ]
    capacity = Decimal(str(model.sys.annual_hub_capacity_mtpy))
    storage = Decimal(str(model.sys.cumulative_storage_capacity_mt))
    feasible: list[tuple[Decimal, Decimal, int]] = []
    for assignment in itertools.product(*choices):
        selected = tuple(key for key in assignment if key is not None)
        capture = sum(
            (model.captured_co2_if_started_decimal[key] for key in selected),
            Decimal(0),
        )
        if capture > storage:
            continue
        annual_ok = True
        for year in range(1, model.sys.planning_horizon_y + 1):
            load = sum(
                (
                    model.captured_co2_mtpy_decimal[plant_id]
                    for plant_id, start in selected
                    if start
                    <= year
                    <= start + model.active_years_if_started[(plant_id, start)] - 1
                ),
                Decimal(0),
            )
            if load > capacity:
                annual_ok = False
                break
        if not annual_ok:
            continue
        cost = sum(
            (model.capture_cost_if_started_decimal[key] for key in selected),
            Decimal(0),
        )
        start_sum = sum(key[1] for key in selected)
        feasible.append((capture, cost, start_sum))
    best_capture = max(row[0] for row in feasible)
    best_cost = min(row[1] for row in feasible if row[0] == best_capture)
    best_start_sum = min(
        row[2]
        for row in feasible
        if row[0] == best_capture and row[1] == best_cost
    )
    return best_capture, best_cost, best_start_sum


def actual_objectives(model, outcome) -> tuple[Decimal, Decimal, int]:
    selected = [
        key for key, value in (outcome.solution or {}).items() if value > 0.5
    ]
    return (
        sum(
            (model.captured_co2_if_started_decimal[key] for key in selected),
            Decimal(0),
        ),
        sum(
            (model.capture_cost_if_started_decimal[key] for key in selected),
            Decimal(0),
        ),
        sum(key[1] for key in selected),
    )


def transition_matrix() -> dict[str, object]:
    magnitude = Decimal("50000")
    advantages = (
        Decimal("1e-9"),
        Decimal("3e-9"),
        Decimal("5e-9"),
        Decimal("8e-9"),
        Decimal("1e-8"),
        Decimal("1.6e-8"),
        Decimal("2e-8"),
        Decimal("4e-8"),
    )
    failures: list[dict[str, object]] = []
    conditioning: dict[str, int] = {}
    executed = 0
    for constrained_by, advantage, higher_first in itertools.product(
        ("capacity", "storage"), advantages, (False, True)
    ):
        higher = magnitude + advantage
        specs = (
            ((higher, Decimal(20)), (magnitude, Decimal(10)))
            if higher_first
            else ((magnitude, Decimal(10)), (higher, Decimal(20)))
        )
        limit = sum((row[0] for row in specs), Decimal(0)) - advantage / 2
        system = SystemParameters(
            1,
            2025,
            float(limit) if constrained_by == "capacity" else 1_000_000.0,
            float(limit) if constrained_by == "storage" else 100_000_000.0,
            1,
            1.0,
        )
        plants = [
            Plant(index, f"P{index}", float(flow), float(cost), 1, float(flow))
            for index, (flow, cost) in enumerate(specs, 1)
        ]
        model = prepare_model_data(plants, system)
        expected = exact_oracle(model)
        with contextlib.redirect_stdout(io.StringIO()):
            outcome = solve_optimization(model)
        actual = actual_objectives(model, outcome)
        mode = str(outcome.diagnostics.get("capture_conditioning"))
        conditioning[mode] = conditioning.get(mode, 0) + 1
        executed += 1
        if outcome.status is not OptimizationStatus.OPTIMAL or actual != expected:
            failures.append(
                {
                    "constraint": constrained_by,
                    "advantage": str(advantage),
                    "higher_first": higher_first,
                    "expected": [str(expected[0]), str(expected[1]), expected[2]],
                    "actual": [str(actual[0]), str(actual[1]), actual[2]],
                    "status": outcome.status.value,
                    "conditioning": mode,
                }
            )
    return {
        "pass": not failures,
        "executed": executed,
        "conditioning": conditioning,
        "failure_count": len(failures),
        "failures": failures[:5],
    }


def randomized_digitwise_oracle() -> dict[str, object]:
    rng = random.Random(4004)
    failures: list[dict[str, object]] = []
    conditioning: dict[str, int] = {}
    executed = 0
    for case in range(24):
        horizon = rng.choice((2, 3))
        plant_count = rng.randint(2, 4)
        magnitude = rng.choice((Decimal("1"), Decimal("1000"), Decimal("50000")))
        plants = []
        for plant_id in range(1, plant_count + 1):
            flow = magnitude + Decimal(rng.randint(1, 97)) * Decimal("1e-9")
            life = rng.randint(1, horizon)
            cost = Decimal(rng.randint(1, 50))
            plants.append(
                Plant(
                    plant_id,
                    f"R{case}-{plant_id}",
                    float(flow),
                    float(cost),
                    life,
                    float(flow * life),
                )
            )
        capacity = (
            magnitude * Decimal(max(1, plant_count - 1))
            + Decimal("0.0000002")
        )
        storage = (
            magnitude * Decimal(rng.randint(1, plant_count * horizon))
            + Decimal("0.0000002")
        )
        system = SystemParameters(
            horizon,
            2025,
            float(capacity),
            float(storage),
            1,
            1.0,
        )
        model = prepare_model_data(plants, system)
        expected = exact_oracle(model)
        with contextlib.redirect_stdout(io.StringIO()):
            outcome = solve_optimization(model)
        actual = actual_objectives(model, outcome)
        mode = str(outcome.diagnostics.get("capture_conditioning"))
        conditioning[mode] = conditioning.get(mode, 0) + 1
        executed += 1
        if outcome.status is not OptimizationStatus.OPTIMAL or actual != expected:
            failures.append(
                {
                    "case": case,
                    "plants": plant_count,
                    "horizon": horizon,
                    "expected": [str(expected[0]), str(expected[1]), expected[2]],
                    "actual": [str(actual[0]), str(actual[1]), actual[2]],
                    "status": outcome.status.value,
                    "conditioning": mode,
                }
            )
    return {
        "pass": not failures,
        "executed": executed,
        "conditioning": conditioning,
        "failure_count": len(failures),
        "failures": failures[:5],
    }


def digitwise_deadline_probe() -> dict[str, object]:
    plants = [
        Plant(1, "A", 50000.000000004, 20.0, 1, 50000.000000004),
        Plant(2, "B", 50000.0, 10.0, 1, 50000.0),
    ]
    model = prepare_model_data(
        plants,
        SystemParameters(1, 2025, 1_000_000.0, 100_000_000.0, 1, 1.0),
    )
    real_solve = optimizer._solve
    clock = [100.0]
    calls = 0

    def expire_after_first_digit(problem, time_limit_seconds):
        nonlocal calls
        calls += 1
        result = real_solve(problem, time_limit_seconds)
        clock[0] = 101.1
        return result

    with (
        patch("optimizer.monotonic", side_effect=lambda: clock[0]),
        patch("optimizer._solve", side_effect=expire_after_first_digit),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        outcome = solve_optimization(model, solver_time_limit_seconds=1.0)
    actual = actual_objectives(model, outcome)
    passed = (
        outcome.status is OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL
        and outcome.diagnostics.get("solver_calls") == 1
        and outcome.diagnostics.get("solver_deadline_exhausted") is True
        and actual[0] > 0
    )
    return {
        "pass": passed,
        "status": outcome.status.value,
        "solver_calls": outcome.diagnostics.get("solver_calls"),
        "deadline_exhausted": outcome.diagnostics.get("solver_deadline_exhausted"),
        "capture_mt": str(actual[0]),
    }


def scaled_threshold_counterexample() -> dict[str, object]:
    """A Stage 1 difference above the production digitwise trigger is lost."""
    rows = []
    for constrained_by in ("capacity", "storage"):
        runs = []
        for _ in range(3):
            higher = Decimal("50000.00000004")
            lower = Decimal("50000")
            limit = Decimal("100000.00000002")
            model = prepare_model_data(
                [
                    Plant(1, "Higher", float(higher), 20.0, 1, float(higher)),
                    Plant(2, "Lower", float(lower), 10.0, 1, float(lower)),
                ],
                SystemParameters(
                    1,
                    2025,
                    float(limit) if constrained_by == "capacity" else 1_000_000.0,
                    float(limit) if constrained_by == "storage" else 100_000_000.0,
                    1,
                    1.0,
                ),
            )
            expected = exact_oracle(model)
            with contextlib.redirect_stdout(io.StringIO()):
                outcome = solve_optimization(model)
            actual = actual_objectives(model, outcome)
            runs.append(
                {
                    "expected": [str(expected[0]), str(expected[1]), expected[2]],
                    "actual": [str(actual[0]), str(actual[1]), actual[2]],
                    "status": outcome.status.value,
                    "capture_conditioning": outcome.diagnostics.get("capture_conditioning"),
                    "solver_calls": outcome.diagnostics.get("solver_calls"),
                }
            )
        rows.append({"constraint": constrained_by, "runs": runs})
    passed = all(
        run["status"] == OptimizationStatus.OPTIMAL.value
        and run["actual"] == run["expected"]
        for row in rows
        for run in row["runs"]
    )
    return {"pass": passed, "cases": rows}


def digitwise_infeasible_counterexample() -> dict[str, object]:
    """Exact feasible capture is rejected by the new digitwise formulation."""
    runs = []
    for _ in range(3):
        plants = [
            Plant(1, "Long", 1000.000000064, 4.0, 3, 3000.000000192),
            Plant(2, "Short", 1000.000000053, 29.0, 1, 1000.000000053),
        ]
        model = prepare_model_data(
            plants,
            SystemParameters(3, 2025, 3000.0000002, 4000.0000002, 1, 1.0),
        )
        expected = exact_oracle(model)
        integer_capture = optimizer._build_integer_capture_objective(model)
        with contextlib.redirect_stdout(io.StringIO()):
            outcome = solve_optimization(model)
        actual = actual_objectives(model, outcome)
        runs.append(
            {
                "expected": [str(expected[0]), str(expected[1]), expected[2]],
                "actual": [str(actual[0]), str(actual[1]), actual[2]],
                "status": outcome.status.value,
                "capture_conditioning": outcome.diagnostics.get("capture_conditioning"),
                "digitwise_selected": optimizer._capture_requires_digitwise_formulation(
                    integer_capture
                ),
                "capture_integer_unit_mt": str(integer_capture.unit_mt),
                "solver_calls": outcome.diagnostics.get("solver_calls"),
                "physical_cuts": outcome.diagnostics.get("physical_cuts_added"),
            }
        )
    passed = all(
        run["status"] == OptimizationStatus.OPTIMAL.value
        and run["actual"] == run["expected"]
        for run in runs
    )
    return {"pass": passed, "runs": runs}


def main() -> int:
    results = {
        "transition_matrix": transition_matrix(),
        "randomized_digitwise_oracle": randomized_digitwise_oracle(),
        "digitwise_deadline": digitwise_deadline_probe(),
        "scaled_threshold_counterexample": scaled_threshold_counterexample(),
        "digitwise_infeasible_counterexample": digitwise_infeasible_counterexample(),
    }
    print(json.dumps(results, indent=2))
    return 0 if all(result["pass"] for result in results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
