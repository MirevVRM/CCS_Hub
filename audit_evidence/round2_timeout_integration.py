"""Real CBC timeout integration for round-two solver-status verification."""

from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from models import Plant, SystemParameters
from optimizer import OptimizationStatus, prepare_model_data, solve_optimization


def main() -> int:
    horizon = 50
    plants = [
        Plant(index, f"P{index}", 1.0, 1.0, horizon, float(horizon))
        for index in range(1, 201)
    ]
    system = SystemParameters(
        planning_horizon_y=horizon,
        start_year=2025,
        annual_hub_capacity_mtpy=10.0,
        cumulative_storage_capacity_mt=500.0,
        minimum_connection_time_y=5,
        capture_efficiency=1.0,
    )
    model = prepare_model_data(plants, system)
    outcome = solve_optimization(model, solver_time_limit_seconds=0.8)
    actual = {
        "plants": len(plants),
        "years": horizon,
        "binary_decisions": len(model.allowed_starts),
        "status": outcome.status.value,
        "pulp_status": outcome.diagnostics.get("pulp_status"),
        "pulp_solution_status": outcome.diagnostics.get("pulp_solution_status"),
        "stage3_pulp_solution_status": outcome.diagnostics.get(
            "stage3_pulp_solution_status"
        ),
        "has_incumbent": outcome.solution is not None,
    }
    valid_proven_state = (
        outcome.status == OptimizationStatus.OPTIMAL
        and outcome.solution is not None
        and outcome.diagnostics.get("stage3_pulp_solution_status")
        == "Optimal Solution Found"
    )
    valid_unproven_incumbent = (
        outcome.status == OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL
        and outcome.solution is not None
    )
    valid_no_incumbent = (
        outcome.status == OptimizationStatus.NO_SOLUTION
        and outcome.solution is None
    )
    passed = len(model.allowed_starts) == 9_200 and (
        valid_proven_state or valid_unproven_incumbent or valid_no_incumbent
    )
    print(
        "ROUND2-TIMEOUT-200x50 | "
        f"{'PASS' if passed else 'FAIL'} | "
        "expected=internally_consistent_status_for_time_budget | "
        f"actual={actual!r}"
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
