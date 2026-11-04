"""Independent boundary checks for the CCS-COMB-005/006 remediation.

Expected lexicographic objectives are computed by exhaustive Decimal
enumeration.  The production optimizer is used only for actual outcomes.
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
from time import monotonic
from unittest.mock import patch

import pulp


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
    best: tuple[Decimal, Decimal, int] | None = None
    for assignment in itertools.product(*choices):
        selected = tuple(key for key in assignment if key is not None)
        capture = sum(
            (model.captured_co2_if_started_decimal[key] for key in selected),
            Decimal(0),
        )
        if capture > storage:
            continue
        feasible = True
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
                feasible = False
                break
        if not feasible:
            continue
        cost = sum(
            (model.capture_cost_if_started_decimal[key] for key in selected),
            Decimal(0),
        )
        candidate = (capture, cost, sum(key[1] for key in selected))
        if best is None or (-candidate[0], candidate[1], candidate[2]) < (
            -best[0],
            best[1],
            best[2],
        ):
            best = candidate
    assert best is not None
    return best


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


def plant(plant_id: int, flow: str, cost: str, life: int) -> Plant:
    flow_decimal = Decimal(flow)
    return Plant(
        plant_id,
        f"P{plant_id}",
        float(flow_decimal),
        float(Decimal(cost)),
        life,
        float(flow_decimal * life),
    )


def cutoff_case(horizon: int) -> dict[str, object]:
    plants = [
        plant(1, "1.000000001", "40", horizon),
        plant(2, "1.000000003", "30", horizon),
        plant(3, "1.000000007", "20", horizon),
        plant(4, "1.000000009", "10", horizon),
    ]
    model = prepare_model_data(
        plants,
        SystemParameters(horizon, 2025, 100.0, 1000.0, 1, 1.0),
    )
    expected = exact_oracle(model)
    with contextlib.redirect_stdout(io.StringIO()):
        outcome = solve_optimization(model)
    actual = actual_objectives(model, outcome)
    expected_choices = (horizon + 1) ** 4
    passed = (
        outcome.status is OptimizationStatus.OPTIMAL
        and actual == expected
        and outcome.diagnostics.get("capture_enumeration_choices")
        == expected_choices
        and outcome.diagnostics.get("capture_conditioning")
        == (
            "exact_decimal_enumeration"
            if expected_choices <= optimizer.MAX_EXACT_STAGE1_ENUMERATION_CHOICES
            else "digitwise_exact"
        )
    )
    return {
        "pass": passed,
        "horizon": horizon,
        "choices": expected_choices,
        "expected": [str(expected[0]), str(expected[1]), expected[2]],
        "actual": [str(actual[0]), str(actual[1]), actual[2]],
        "status": outcome.status.value,
        "conditioning": outcome.diagnostics.get("capture_conditioning"),
        "solver_calls": outcome.diagnostics.get("solver_calls"),
    }


def digitwise_conflict_case(reverse: bool) -> dict[str, object]:
    specs = [
        (1, "1000.000000001", "41"),
        (2, "1000.000000019", "7"),
        (3, "1000.000000037", "23"),
        (4, "1000.000000061", "11"),
        (5, "1000.000000097", "31"),
    ]
    if reverse:
        specs.reverse()
    plants = [plant(plant_id, flow, cost, 6) for plant_id, flow, cost in specs]
    model = prepare_model_data(
        plants,
        SystemParameters(
            6,
            2025,
            3000.00000015,
            10000.0000004,
            1,
            1.0,
        ),
    )
    expected = exact_oracle(model)
    with contextlib.redirect_stdout(io.StringIO()):
        outcome = solve_optimization(model)
    actual = actual_objectives(model, outcome)
    passed = (
        outcome.status is OptimizationStatus.OPTIMAL
        and actual == expected
        and outcome.diagnostics.get("capture_conditioning") == "digitwise_exact"
    )
    return {
        "pass": passed,
        "reverse": reverse,
        "choices": optimizer._exact_stage1_choice_count(model),
        "expected": [str(expected[0]), str(expected[1]), expected[2]],
        "actual": [str(actual[0]), str(actual[1]), actual[2]],
        "status": outcome.status.value,
        "conditioning": outcome.diagnostics.get("capture_conditioning"),
        "solver_calls": outcome.diagnostics.get("solver_calls"),
    }


def randomized_digitwise_oracle() -> dict[str, object]:
    rng = random.Random(5006)
    failures = []
    executed = 0
    for case in range(12):
        magnitude = rng.choice(
            (Decimal("1"), Decimal("1000"), Decimal("50000"))
        )
        plants = []
        for plant_id in range(1, 6):
            flow = magnitude + Decimal(rng.randint(1, 97)) * Decimal("1e-9")
            plants.append(
                plant(
                    plant_id,
                    str(flow),
                    str(rng.randint(1, 50)),
                    6,
                )
            )
        model = prepare_model_data(
            plants,
            SystemParameters(
                6,
                2025,
                float(magnitude * 2 + Decimal("0.00000015")),
                float(magnitude * 10 + Decimal("0.0000004")),
                1,
                1.0,
            ),
        )
        expected = exact_oracle(model)
        with contextlib.redirect_stdout(io.StringIO()):
            outcome = solve_optimization(model)
        actual = actual_objectives(model, outcome)
        executed += 1
        if (
            outcome.status is not OptimizationStatus.OPTIMAL
            or actual != expected
            or outcome.diagnostics.get("capture_conditioning")
            != "digitwise_exact"
        ):
            failures.append(
                {
                    "case": case,
                    "magnitude": str(magnitude),
                    "expected": [str(expected[0]), str(expected[1]), expected[2]],
                    "actual": [str(actual[0]), str(actual[1]), actual[2]],
                    "status": outcome.status.value,
                    "conditioning": outcome.diagnostics.get(
                        "capture_conditioning"
                    ),
                }
            )
    return {
        "pass": not failures,
        "executed": executed,
        "choices_per_case": 16807,
        "failure_count": len(failures),
        "failures": failures,
    }


def presolve_decimal_boundaries() -> dict[str, object]:
    flow = Decimal("50000.00000004")
    cases = []
    for constrained_by, delta, expected_allowed in itertools.product(
        ("capacity", "storage"),
        (Decimal(0), Decimal("-1e-9")),
        (True,),
    ):
        limit = flow + delta
        system = SystemParameters(
            1,
            2025,
            float(limit) if constrained_by == "capacity" else 1_000_000.0,
            float(limit) if constrained_by == "storage" else 100_000_000.0,
            1,
            1.0,
        )
        model = prepare_model_data(
            [plant(1, str(flow), "20", 1)],
            system,
        )
        actual_allowed = bool(model.allowed_starts)
        should_be_allowed = delta == 0
        cases.append(
            {
                "constraint": constrained_by,
                "delta": str(delta),
                "expected_allowed": should_be_allowed,
                "actual_allowed": actual_allowed,
                "pass": actual_allowed == should_be_allowed,
            }
        )
    return {"pass": all(case["pass"] for case in cases), "cases": cases}


def enumeration_deadline_probe() -> dict[str, object]:
    """Measure whether the exact enumerator stops when its deadline expires."""
    horizon = 99
    model = prepare_model_data(
        [
            plant(1, "1.000000001", "10", horizon),
            plant(2, "1.000000003", "20", horizon),
        ],
        SystemParameters(horizon, 2025, 10.0, 1000.0, 1, 1.0),
    )
    choices = optimizer._exact_stage1_choice_count(model)
    budget_seconds = 0.001
    started = monotonic()
    _, completed = optimizer._enumerate_exact_stage1(
        model,
        started + budget_seconds,
    )
    elapsed = monotonic() - started
    # A bounded deadline implementation should stop near the deadline rather
    # than completing all 10,000 choices after expiry. Allow generous process
    # scheduling overhead while still detecting the full exhaustive overrun.
    passed = not completed and elapsed <= 0.1
    return {
        "pass": passed,
        "choices": choices,
        "budget_seconds": budget_seconds,
        "elapsed_seconds": elapsed,
        "completed_before_deadline": completed,
    }


def workflow_enumeration_deadline_probe() -> dict[str, object]:
    """Exercise the public workflow with an instant controlled CBC result."""
    horizon = 99
    model = prepare_model_data(
        [
            plant(1, "1.000000001", "10", horizon),
            plant(2, "1.000000003", "20", horizon),
        ],
        SystemParameters(horizon, 2025, 10.0, 1000.0, 1, 1.0),
    )

    def instant_feasible(problem, time_limit_seconds):
        del time_limit_seconds
        for variable in problem.variables():
            variable.varValue = 0.0
        problem.status = pulp.LpStatusOptimal
        problem.sol_status = pulp.LpSolutionOptimal
        return pulp.LpStatusOptimal, None

    budget_seconds = 0.1
    started = monotonic()
    with (
        patch("optimizer._solve", side_effect=instant_feasible),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        outcome = solve_optimization(
            model,
            solver_time_limit_seconds=budget_seconds,
        )
    elapsed = monotonic() - started
    passed = elapsed <= 0.2
    return {
        "pass": passed,
        "choices": optimizer._exact_stage1_choice_count(model),
        "budget_seconds": budget_seconds,
        "elapsed_seconds": elapsed,
        "status": outcome.status.value,
        "deadline_exhausted": outcome.diagnostics.get(
            "solver_deadline_exhausted"
        ),
        "reported_elapsed_seconds": outcome.diagnostics.get(
            "solver_elapsed_seconds"
        ),
        "solver_calls": outcome.diagnostics.get("solver_calls"),
    }


def real_cbc_enumeration_deadline_probe() -> dict[str, object]:
    """Reproduce the enumeration overrun through the unmocked public API."""
    horizon = 99
    model = prepare_model_data(
        [
            plant(1, "1.000000001", "10", horizon),
            plant(2, "1.000000003", "20", horizon),
        ],
        SystemParameters(horizon, 2025, 10.0, 1000.0, 1, 1.0),
    )
    budget_seconds = 0.4
    started = monotonic()
    with contextlib.redirect_stdout(io.StringIO()):
        outcome = solve_optimization(
            model,
            solver_time_limit_seconds=budget_seconds,
        )
    elapsed = monotonic() - started
    passed = elapsed <= budget_seconds + 0.1
    return {
        "pass": passed,
        "choices": optimizer._exact_stage1_choice_count(model),
        "budget_seconds": budget_seconds,
        "elapsed_seconds": elapsed,
        "status": outcome.status.value,
        "conditioning": outcome.diagnostics.get("capture_conditioning"),
        "deadline_exhausted": outcome.diagnostics.get(
            "solver_deadline_exhausted"
        ),
        "solver_calls": outcome.diagnostics.get("solver_calls"),
    }


def main() -> int:
    results = {
        "cutoff_exact_10000": cutoff_case(9),
        "cutoff_digitwise_14641": cutoff_case(10),
        "digitwise_conflict_forward": digitwise_conflict_case(False),
        "digitwise_conflict_reverse": digitwise_conflict_case(True),
        "randomized_digitwise_oracle": randomized_digitwise_oracle(),
        "presolve_decimal_boundaries": presolve_decimal_boundaries(),
        "enumeration_deadline": enumeration_deadline_probe(),
        "workflow_enumeration_deadline": workflow_enumeration_deadline_probe(),
        "real_cbc_enumeration_deadline": real_cbc_enumeration_deadline_probe(),
    }
    print(json.dumps(results, indent=2))
    return 0 if all(result["pass"] for result in results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
