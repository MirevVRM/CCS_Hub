"""Independent exact-cost and digitwise checks for Round 4.

This is audit evidence only. It does not modify production behavior.
"""

from __future__ import annotations

import itertools
import json
import random
import sys
from decimal import Decimal
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer  # noqa: E402
from models import Plant, SystemParameters  # noqa: E402
from optimizer import OptimizationStatus, prepare_model_data, solve_optimization  # noqa: E402


def plant(plant_id: int, cost: float, life: int) -> Plant:
    return Plant(plant_id, f"P{plant_id}", 1.0, cost, life, float(life))


def exact_oracle(model) -> tuple[float, Decimal, int]:
    starts = {
        item.id: [key for key in model.allowed_starts if key[0] == item.id]
        for item in model.plants
    }
    best: tuple[float, Decimal, int] | None = None
    domains = [[None] + starts[item.id] for item in model.plants]
    for choices in itertools.product(*domains):
        selected = [choice for choice in choices if choice is not None]
        capture = sum(model.captured_co2_if_started_mt[key] for key in selected)
        if capture > model.sys.cumulative_storage_capacity_mt:
            continue
        if any(
            sum(
                model.captured_co2_mtpy[key[0]]
                for key in selected
                if key[1]
                <= year
                < key[1] + model.active_years_if_started[key]
            )
            > model.sys.annual_hub_capacity_mtpy
            for year in range(1, model.sys.planning_horizon_y + 1)
        ):
            continue
        cost = sum(
            (model.capture_cost_if_started_decimal[key] for key in selected),
            Decimal(0),
        )
        start_sum = sum(key[1] for key in selected)
        candidate = (capture, cost, start_sum)
        if best is None:
            best = candidate
        elif candidate[0] > best[0]:
            best = candidate
        elif candidate[0] == best[0] and candidate[1] < best[1]:
            best = candidate
        elif (
            candidate[0] == best[0]
            and candidate[1] == best[1]
            and candidate[2] < best[2]
        ):
            best = candidate
    assert best is not None
    return best


def actual_objectives(model, outcome) -> tuple[float, Decimal, int]:
    solution = outcome.solution or {}
    capture = sum(
        model.captured_co2_if_started_mt[key]
        for key, value in solution.items()
        if value > 0.5
    )
    cost = optimizer._evaluate_solution_decimal(model, solution)
    start_sum = sum(key[1] for key, value in solution.items() if value > 0.5)
    return capture, cost, start_sum


def forced_digitwise_case() -> dict[str, object]:
    system = SystemParameters(2, 2025, 1.0, 3.0, 1, 1.0)
    plants = [
        plant(1, 1.0, 1),
        plant(2, 2.0, 1),
        plant(3, 1.0000000000000002, 2),
        plant(4, 1_000_000.0, 2),
    ]
    model = prepare_model_data(plants, system)
    expected = exact_oracle(model)
    outcome = solve_optimization(model)
    actual = actual_objectives(model, outcome)
    selected = sorted(
        key for key, value in (outcome.solution or {}).items() if value > 0.5
    )
    passed = (
        outcome.status is OptimizationStatus.OPTIMAL
        and actual == expected
        and selected == [(1, 1), (3, 2)]
        and outcome.diagnostics.get("cost_conditioning")
        == "coarse_upper_bound_then_digitwise_integer"
    )
    return {
        "pass": passed,
        "status": outcome.status.value,
        "conditioning": outcome.diagnostics.get("cost_conditioning"),
        "selected": selected,
        "expected": [expected[0], str(expected[1]), expected[2]],
        "actual": [actual[0], str(actual[1]), actual[2]],
        "integer_unit_euro": outcome.diagnostics.get("cost_integer_unit_euro"),
        "integer_max": outcome.diagnostics.get("cost_integer_max_possible"),
    }


def randomized_exact_oracle() -> dict[str, object]:
    rng = random.Random(20260918)
    pool = [
        1.0,
        1.0000000000000002,
        1.0000000000000004,
        1.0000001,
        1.000001,
        2.0,
        999_999.9999999999,
        1_000_000.0,
    ]
    failures: list[dict[str, object]] = []
    conditioning: dict[str, int] = {}
    for case in range(40):
        horizon = rng.choice([2, 3])
        system = SystemParameters(horizon, 2025, 1.0, float(horizon), 1, 1.0)
        plants = [
            plant(item + 1, rng.choice(pool), rng.randint(1, horizon))
            for item in range(4)
        ]
        model = prepare_model_data(plants, system)
        expected = exact_oracle(model)
        outcome = solve_optimization(model)
        actual = actual_objectives(model, outcome)
        mode = str(outcome.diagnostics.get("cost_conditioning"))
        conditioning[mode] = conditioning.get(mode, 0) + 1
        if outcome.status is not OptimizationStatus.OPTIMAL or actual != expected:
            failures.append(
                {
                    "case": case,
                    "costs": [item.capture_cost_euro_per_t for item in plants],
                    "lifetimes": [item.remaining_life_y for item in plants],
                    "status": outcome.status.value,
                    "mode": mode,
                    "expected": [expected[0], str(expected[1]), expected[2]],
                    "actual": [actual[0], str(actual[1]), actual[2]],
                    "diagnostics": outcome.diagnostics,
                }
            )
    return {
        "pass": not failures,
        "models": 40,
        "conditioning": conditioning,
        "failures": failures[:3],
    }


def digitwise_stage3_tie() -> dict[str, object]:
    system = SystemParameters(2, 2025, 1.0, 3.0, 1, 1.0)
    plants = [
        plant(1, 1.0, 1),
        plant(2, 1.0, 1),
        plant(3, 1.0, 2),
        plant(4, 1.0000000000000002, 1),
    ]
    model = prepare_model_data(plants, system)
    expected = exact_oracle(model)
    outcome = solve_optimization(model)
    actual = actual_objectives(model, outcome)
    selected = sorted(
        key for key, value in (outcome.solution or {}).items() if value > 0.5
    )
    passed = (
        outcome.status is OptimizationStatus.OPTIMAL
        and actual == expected
        and selected == [(3, 1)]
        and outcome.diagnostics.get("cost_conditioning")
        == "coarse_upper_bound_then_digitwise_integer"
    )
    return {
        "pass": passed,
        "conditioning": outcome.diagnostics.get("cost_conditioning"),
        "selected": selected,
        "expected": [expected[0], str(expected[1]), expected[2]],
        "actual": [actual[0], str(actual[1]), actual[2]],
    }


def main() -> int:
    forced = forced_digitwise_case()
    stage3 = digitwise_stage3_tie()
    randomized = randomized_exact_oracle()
    result = {
        "forced_digitwise": forced,
        "digitwise_stage3_tie": stage3,
        "randomized_exact_oracle": randomized,
    }
    print(json.dumps(result, indent=2, default=str))
    return 0 if forced["pass"] and stage3["pass"] and randomized["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
