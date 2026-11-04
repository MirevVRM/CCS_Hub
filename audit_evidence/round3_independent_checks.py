"""Independent Round 3 checks; this file is audit evidence, not production code."""

from __future__ import annotations

import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from models import Plant, SystemParameters  # noqa: E402
from optimizer import (  # noqa: E402
    OptimizationStatus,
    generate_results,
    prepare_model_data,
    solve_optimization,
)


def _plant(
    plant_id: int,
    name: str,
    *,
    cost: float,
    lifetime: int,
    flow: float = 1.0,
    earliest: int = 2025,
    latest: int = 2025,
) -> Plant:
    return Plant(
        id=plant_id,
        name=name,
        co2_flow_mtpy=flow,
        capture_cost_euro_per_t=cost,
        remaining_life_y=lifetime,
        max_co2_mt=flow * lifetime,
    )


def _run_case(
    case_name: str,
    plants: list[Plant],
    expected_cost: float,
    *,
    capacity: float = 1.0,
) -> bool:
    params = SystemParameters(
        planning_horizon_y=2,
        start_year=2025,
        annual_hub_capacity_mtpy=capacity,
        cumulative_storage_capacity_mt=capacity * 3.0,
        minimum_connection_time_y=1,
        capture_efficiency=1.0,
    )

    # The fourth plant is deliberately dominated. Its only role is to widen
    # the raw cost range and therefore exercise the global normalization rule.
    expected = {(1, 1), (3, 2)}
    runs = []
    ok = True

    for index in range(10):
        model = prepare_model_data(plants, params)
        result = solve_optimization(model)
        if result.solution is None:
            selected = set()
            actual_cost = float("nan")
        else:
            plant_results, _, summary = generate_results(model, result.solution)
            selected = {
                (row.plant_id, int(row.start_year_index))
                for row in plant_results
                if row.selected
            }
            actual_cost = float(summary.total_capture_cost_euro)
        run = {
            "run": index + 1,
            "status": result.status.value,
            "selected": sorted(selected),
            "total_capture_cost_eur": actual_cost,
            "expected_cost_eur": expected_cost,
            "stage2_minimum_cost_eur": result.diagnostics.get(
                "stage2_minimum_cost_euro"
            ),
            "cost_scale_euro": model.cost_scale_euro,
        }
        runs.append(run)
        if (
            result.status is not OptimizationStatus.OPTIMAL
            or selected != expected
            or abs(actual_cost - expected_cost) > 1e-12
        ):
            ok = False

    print(json.dumps({"test": case_name, "pass": ok, "runs": runs}, indent=2))
    return ok


def main() -> int:
    microscopic = [
        _plant(1, "P1", cost=1e-9, lifetime=1),
        _plant(2, "P2", cost=2e-9, lifetime=1),
        _plant(3, "P3", cost=1.0005e-9, lifetime=2),
        _plant(4, "OUTLIER", cost=1_000_000.0, lifetime=1),
    ]
    material = [
        _plant(1, "P1", cost=1.0, lifetime=1, flow=100_000.0),
        _plant(2, "P2", cost=2.0, lifetime=1, flow=100_000.0),
        _plant(3, "P3", cost=1.0000001, lifetime=2, flow=100_000.0),
        _plant(4, "OUTLIER", cost=1_000_000.0, lifetime=2, flow=100_000.0),
    ]
    microscopic_ok = _run_case("mixed_cost_dynamic_range_microscopic", microscopic, 0.0020005)
    material_ok = _run_case(
        "mixed_cost_dynamic_range_material",
        material,
        200_000_010_000.0,
        capacity=100_000.0,
    )
    return 0 if microscopic_ok and material_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
