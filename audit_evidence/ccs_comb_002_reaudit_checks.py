"""Independent re-audit of CCS-COMB-002 and its lexicographic boundary.

Expected results are enumerated with exact Decimal arithmetic.  The production
optimizer is used only to obtain the actual result.
"""

from __future__ import annotations

import contextlib
import io
import itertools
import json
import sys
from decimal import Decimal
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from models import Plant, SystemParameters
from optimizer import OptimizationStatus, prepare_model_data, solve_optimization


FLOWS = (Decimal("50000"), Decimal("50000.00000002"))
COSTS = (Decimal("10"), Decimal("20"))
LIMIT = Decimal("100000.00000001")
HORIZON = 1


def exact_oracle(capacity: Decimal, storage: Decimal) -> dict[str, object]:
    candidates: list[tuple[Decimal, Decimal, int, tuple[int, ...]]] = []
    for mask in itertools.product((0, 1), repeat=len(FLOWS)):
        selected = tuple(index + 1 for index, enabled in enumerate(mask) if enabled)
        captured = sum(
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
        if captured <= capacity and captured <= storage:
            candidates.append((captured, cost, len(selected), selected))

    best_capture = max(row[0] for row in candidates)
    best_cost = min(row[1] for row in candidates if row[0] == best_capture)
    best_tie = min(
        row[2]
        for row in candidates
        if row[0] == best_capture and row[1] == best_cost
    )
    best = next(
        row
        for row in candidates
        if row[:3] == (best_capture, best_cost, best_tie)
    )
    return {
        "selected": list(best[3]),
        "capture_mt": str(best_capture),
        "cost_euro": str(best_cost),
        "feasible": [
            {
                "selected": list(row[3]),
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
            id=index + 1,
            name="Cheap" if index == 0 else "SlightlyHigher",
            co2_flow_mtpy=float(flow),
            capture_cost_euro_per_t=float(cost),
            remaining_life_y=HORIZON,
            max_co2_mt=float(flow),
        )
        for index, (flow, cost) in enumerate(zip(FLOWS, COSTS))
    ]
    system = SystemParameters(
        planning_horizon_y=HORIZON,
        start_year=2025,
        annual_hub_capacity_mtpy=float(capacity),
        cumulative_storage_capacity_mt=float(storage),
        minimum_connection_time_y=HORIZON,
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
    passed = (
        outcome.status is OptimizationStatus.OPTIMAL
        and selected == expected["selected"]
        and actual_capture == Decimal(expected["capture_mt"])
    )
    diagnostic_keys = (
        "stage",
        "message",
        "stage1_optimum_mt",
        "stage2_capture_mt",
        "physical_cover_cuts",
        "solver_calls",
    )
    return {
        "id": case_id,
        "constraint": constrained_by,
        "input": {
            "horizon": HORIZON,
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
            "co2_constraint_scale": model.co2_constraint_scale,
            "diagnostics": {
                key: outcome.diagnostics.get(key) for key in diagnostic_keys
            },
        },
        "status": "PASS" if passed else "FAIL",
    }


def main() -> int:
    results = [
        run_case("CCS-COMB-003-CAPACITY", "capacity"),
        run_case("CCS-COMB-003-STORAGE", "storage"),
    ]
    output = {
        "summary": {
            "pass": sum(row["status"] == "PASS" for row in results),
            "fail": sum(row["status"] == "FAIL" for row in results),
        },
        "results": results,
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 1 if output["summary"]["fail"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
