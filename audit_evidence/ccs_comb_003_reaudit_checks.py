"""Independent re-audit checks for the CCS-COMB-003 remediation.

The exact expected result is enumerated with Decimal arithmetic. Production
optimizer code is used only for the actual result.
"""

from __future__ import annotations

import contextlib
import io
import itertools
import json
import sys
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer
from models import Plant, SystemParameters
from optimizer import OptimizationStatus, prepare_model_data, solve_optimization


FLOWS = (Decimal("50000.000000004"), Decimal("50000"))
COSTS = (Decimal("20"), Decimal("10"))
LIMIT = Decimal("100000.000000002")


def exact_oracle(capacity: Decimal, storage: Decimal) -> dict[str, object]:
    candidates: list[tuple[Decimal, Decimal, tuple[int, ...]]] = []
    for mask in itertools.product((0, 1), repeat=2):
        selected = tuple(index + 1 for index, enabled in enumerate(mask) if enabled)
        capture = sum(
            (flow for flow, enabled in zip(FLOWS, mask) if enabled),
            Decimal(0),
        )
        cost = sum(
            (
                flow * unit_cost * Decimal(1_000_000)
                for flow, unit_cost, enabled in zip(FLOWS, COSTS, mask)
                if enabled
            ),
            Decimal(0),
        )
        if capture <= capacity and capture <= storage:
            candidates.append((capture, cost, selected))

    best_capture = max(row[0] for row in candidates)
    best_cost = min(row[1] for row in candidates if row[0] == best_capture)
    best = next(
        row for row in candidates if row[0] == best_capture and row[1] == best_cost
    )
    return {
        "selected": list(best[2]),
        "capture_mt": str(best_capture),
        "cost_euro": str(best_cost),
        "feasible": [
            {
                "selected": list(row[2]),
                "capture_mt": str(row[0]),
                "cost_euro": str(row[1]),
            }
            for row in candidates
        ],
    }


def run_case(case_id: str, constrained_by: str) -> dict[str, object]:
    capacity = LIMIT if constrained_by == "capacity" else Decimal("1000000")
    storage = LIMIT if constrained_by == "storage" else Decimal("100000000")
    expected = exact_oracle(capacity, storage)
    plants = [
        Plant(
            id=1,
            name="SlightlyHigher",
            co2_flow_mtpy=float(FLOWS[0]),
            capture_cost_euro_per_t=float(COSTS[0]),
            remaining_life_y=1,
            max_co2_mt=float(FLOWS[0]),
        ),
        Plant(
            id=2,
            name="Cheap",
            co2_flow_mtpy=float(FLOWS[1]),
            capture_cost_euro_per_t=float(COSTS[1]),
            remaining_life_y=1,
            max_co2_mt=float(FLOWS[1]),
        ),
    ]
    system = SystemParameters(
        planning_horizon_y=1,
        start_year=2025,
        annual_hub_capacity_mtpy=float(capacity),
        cumulative_storage_capacity_mt=float(storage),
        minimum_connection_time_y=1,
        capture_efficiency=1.0,
    )
    model = prepare_model_data(plants, system)
    with contextlib.redirect_stdout(io.StringIO()):
        outcome = solve_optimization(model)

    selected_starts = sorted(
        key for key, value in (outcome.solution or {}).items() if value > 0.5
    )
    selected = [plant_id for plant_id, _ in selected_starts]
    actual_capture = sum(
        (model.captured_co2_if_started_decimal[key] for key in selected_starts),
        Decimal(0),
    )
    actual_cost = sum(
        (model.capture_cost_if_started_decimal[key] for key in selected_starts),
        Decimal(0),
    )
    passed = (
        outcome.status is OptimizationStatus.OPTIMAL
        and selected == expected["selected"]
        and actual_capture == Decimal(expected["capture_mt"])
        and actual_cost == Decimal(expected["cost_euro"])
    )
    return {
        "id": case_id,
        "constraint": constrained_by,
        "input": {
            "flows_mtpy": [str(value) for value in FLOWS],
            "costs_euro_per_t": [str(value) for value in COSTS],
            "capacity_mtpy": str(capacity),
            "storage_mt": str(storage),
        },
        "expected": expected,
        "actual": {
            "status": outcome.status.value,
            "selected": selected,
            "capture_mt": str(actual_capture),
            "cost_euro": str(actual_cost),
            "stage1_optimum_mt": outcome.diagnostics.get("stage1_optimum_mt"),
            "final_capture_mt": outcome.diagnostics.get("final_capture_mt"),
            "co2_tolerance_mt": outcome.diagnostics.get("co2_tolerance_mt"),
            "physical_cover_cuts": outcome.diagnostics.get("physical_cover_cuts"),
            "lexicographic_target_cuts": outcome.diagnostics.get(
                "lexicographic_target_cuts"
            ),
            "solver_calls": outcome.diagnostics.get("solver_calls"),
            "message": outcome.diagnostics.get("message"),
        },
        "status": "PASS" if passed else "FAIL",
    }


def deadline_probe() -> dict[str, object]:
    """Expire the shared deadline after the first deficient Stage 2 candidate."""

    parameters = SystemParameters(
        planning_horizon_y=1,
        start_year=2025,
        annual_hub_capacity_mtpy=100000.00000001,
        cumulative_storage_capacity_mt=100000000.0,
        minimum_connection_time_y=1,
        capture_efficiency=1.0,
    )
    model = prepare_model_data(
        [
            Plant(1, "Cheap", 50000.0, 10.0, 1, 50000.0),
            Plant(2, "SlightlyHigher", 50000.00000002, 20.0, 1, 50000.00000002),
        ],
        parameters,
    )
    real_solve = optimizer._solve
    clock = [100.0]
    calls = 0

    def expire_after_deficient_candidate(problem, time_limit_seconds):
        nonlocal calls
        calls += 1
        result = real_solve(problem, time_limit_seconds)
        if calls == 2:
            clock[0] = 101.1
        return result

    with (
        patch("optimizer.monotonic", side_effect=lambda: clock[0]),
        patch("optimizer._solve", side_effect=expire_after_deficient_candidate),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        outcome = solve_optimization(model, solver_time_limit_seconds=1.0)

    selected = sorted(
        key for key, value in (outcome.solution or {}).items() if value > 0.5
    )
    passed = (
        outcome.status is OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL
        and selected == [(2, 1)]
        and outcome.diagnostics.get("solver_calls") == 2
        and outcome.diagnostics.get("lexicographic_target_cuts") == 1
        and outcome.diagnostics.get("solver_deadline_exhausted") is True
    )
    return {
        "id": "CCS-COMB-003-DEADLINE",
        "expected": {
            "status": "feasible_not_proven_optimal",
            "selected": [[2, 1]],
            "solver_calls": 2,
            "lexicographic_target_cuts": 1,
            "deadline_exhausted": True,
        },
        "actual": {
            "status": outcome.status.value,
            "selected": [list(key) for key in selected],
            "solver_calls": outcome.diagnostics.get("solver_calls"),
            "lexicographic_target_cuts": outcome.diagnostics.get(
                "lexicographic_target_cuts"
            ),
            "deadline_exhausted": outcome.diagnostics.get(
                "solver_deadline_exhausted"
            ),
        },
        "status": "PASS" if passed else "FAIL",
    }


def main() -> int:
    results = [
        run_case("CCS-COMB-004-CAPACITY", "capacity"),
        run_case("CCS-COMB-004-STORAGE", "storage"),
        deadline_probe(),
    ]
    summary = {
        "pass": sum(row["status"] == "PASS" for row in results),
        "fail": sum(row["status"] == "FAIL" for row in results),
    }
    print(json.dumps({"summary": summary, "results": results}, indent=2))
    return 1 if summary["fail"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
