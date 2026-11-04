"""Independent re-audit checks for the CCS-COMB-001 numerical remediation.

Expected results are enumerated with Decimal arithmetic.  Production optimizer
code is used only for the actual result.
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


FLOWS = (Decimal("50000"), Decimal("50001"))
COSTS = (Decimal("10"), Decimal("20"))
HORIZON = 1
GAP_MT = Decimal("0.00000001")


def oracle(capacity: Decimal, storage: Decimal) -> dict[str, object]:
    candidates: list[tuple[Decimal, Decimal, int, tuple[int, ...]]] = []
    for mask in itertools.product((0, 1), repeat=len(FLOWS)):
        selected = tuple(index + 1 for index, enabled in enumerate(mask) if enabled)
        annual = sum((flow for flow, enabled in zip(FLOWS, mask) if enabled), Decimal(0))
        captured = annual * HORIZON
        cost = sum(
            (
                flow * HORIZON * unit_cost * Decimal(1_000_000)
                for flow, unit_cost, enabled in zip(FLOWS, COSTS, mask)
                if enabled
            ),
            Decimal(0),
        )
        if annual <= capacity and captured <= storage:
            candidates.append((captured, cost, len(selected), selected))
    best_capture = max(candidate[0] for candidate in candidates)
    best_cost = min(candidate[1] for candidate in candidates if candidate[0] == best_capture)
    best_tie = min(
        candidate[2]
        for candidate in candidates
        if candidate[0] == best_capture and candidate[1] == best_cost
    )
    best = next(
        candidate
        for candidate in candidates
        if candidate[:3] == (best_capture, best_cost, best_tie)
    )
    return {
        "selected": list(best[3]),
        "capture_mt": str(best_capture),
        "cost_euro": str(best_cost),
        "feasible_subsets": len(candidates),
    }


def run_case(case_id: str, *, constrained_by: str) -> dict[str, object]:
    total_annual = sum(FLOWS)
    total_capture = total_annual * HORIZON
    capacity = total_annual - GAP_MT if constrained_by == "capacity" else Decimal("1000000")
    storage = total_capture - GAP_MT if constrained_by == "storage" else Decimal("100000000")
    expected = oracle(capacity, storage)
    plants = [
        Plant(
            id=index + 1,
            name=f"P{index + 1}",
            co2_flow_mtpy=float(flow),
            capture_cost_euro_per_t=float(cost),
            remaining_life_y=HORIZON,
            max_co2_mt=float(flow * HORIZON),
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
        model.captured_co2_if_started_decimal[key] for key in selected_starts
    )
    passed = (
        outcome.status is OptimizationStatus.OPTIMAL
        and selected == expected["selected"]
        and actual_capture == Decimal(expected["capture_mt"])
    )
    return {
        "id": case_id,
        "constraint": constrained_by,
        "input": {
            "horizon": HORIZON,
            "minimum_connection_time": HORIZON,
            "flows_mtpy": [str(value) for value in FLOWS],
            "capacity_mtpy": str(capacity),
            "storage_mt": str(storage),
            "gap_mt": str(GAP_MT),
        },
        "expected": expected,
        "actual": {
            "status": outcome.status.value,
            "selected": selected,
            "capture_mt": str(actual_capture),
            "constraint_scale": model.co2_constraint_scale,
            "objective_scale": model.co2_objective_scale,
            "message": outcome.diagnostics.get("message"),
        },
        "status": "PASS" if passed else "FAIL",
    }


def main() -> int:
    results = [
        run_case("CCS-COMB-002-CAPACITY", constrained_by="capacity"),
        run_case("CCS-COMB-002-STORAGE", constrained_by="storage"),
    ]
    output = {
        "summary": {
            "pass": sum(result["status"] == "PASS" for result in results),
            "fail": sum(result["status"] == "FAIL" for result in results),
        },
        "results": results,
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 1 if output["summary"]["fail"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
