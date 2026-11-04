"""Independent counterexamples for the round-two CCS re-audit.

This is audit evidence only. It does not modify production behavior.
"""

from __future__ import annotations

import contextlib
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from models import Plant, SystemParameters
from optimizer import generate_results, prepare_model_data, solve_optimization


def plant(plant_id: int, flow: float, cost: float, life: int, name: str | None = None) -> Plant:
    return Plant(
        id=plant_id,
        name=name or f"P{plant_id}",
        co2_flow_mtpy=flow,
        capture_cost_euro_per_t=cost,
        remaining_life_y=life,
        max_co2_mt=flow * life,
    )


def annual_capacity_counterexample() -> None:
    parameters = SystemParameters(
        planning_horizon_y=1,
        start_year=2025,
        annual_hub_capacity_mtpy=1_000_000.0,
        cumulative_storage_capacity_mt=2_000_000.0,
        minimum_connection_time_y=1,
        capture_efficiency=1.0,
    )
    plants = [plant(i, 100_000.0, 1.0, 1) for i in range(1, 11)]
    plants.append(plant(11, 0.000005, 1.0, 1, "Five-tonne excess"))

    model = prepare_model_data(plants, parameters)
    outcome = solve_optimization(model)
    assert outcome.solution is not None
    plant_results, yearly_results, summary = generate_results(model, outcome.solution)
    selected = [item.plant_id for item in plant_results if item.selected]
    physical_load = sum(
        model.captured_co2_mtpy[item.plant_id]
        for item in plant_results
        if item.selected
    )
    print(
        "R2-INDEP-CAPACITY",
        {
            "status": outcome.status.value,
            "selected": selected,
            "strict_limit_mtpy": parameters.annual_hub_capacity_mtpy,
            "physical_load_mtpy": physical_load,
            "excess_tonnes": (physical_load - parameters.annual_hub_capacity_mtpy) * 1_000_000,
            "reported_hub_load_mtpy": yearly_results[0].hub_load_mtpy,
            "reported_total_capture_mt": summary.total_captured_co2_mt,
        },
    )


def storage_counterexample() -> None:
    parameters = SystemParameters(
        planning_horizon_y=100,
        start_year=2025,
        annual_hub_capacity_mtpy=1_000_000.0,
        cumulative_storage_capacity_mt=90_000_000.0,
        minimum_connection_time_y=100,
        capture_efficiency=1.0,
    )
    plants = [plant(i, 100_000.0, 1.0, 100) for i in range(1, 10)]
    plants.append(plant(10, 0.000005, 1.0, 100, "Five-hundred-tonne excess"))

    model = prepare_model_data(plants, parameters)
    outcome = solve_optimization(model)
    assert outcome.solution is not None
    _, _, summary = generate_results(model, outcome.solution)
    print(
        "R2-INDEP-STORAGE",
        {
            "status": outcome.status.value,
            "strict_limit_mt": parameters.cumulative_storage_capacity_mt,
            "reported_storage_used_mt": summary.storage_used_mt,
            "excess_tonnes": (
                summary.storage_used_mt - parameters.cumulative_storage_capacity_mt
            )
            * 1_000_000,
            "reported_storage_remaining_mt": summary.storage_remaining_mt,
        },
    )


def stage3_cost_counterexample() -> None:
    parameters = SystemParameters(
        planning_horizon_y=2,
        start_year=2025,
        annual_hub_capacity_mtpy=1.0,
        cumulative_storage_capacity_mt=10.0,
        minimum_connection_time_y=1,
        capture_efficiency=1.0,
    )
    plants = [
        plant(1, 1.0, 1.0e-9, 1, "Short cheap"),
        plant(2, 1.0, 2.0e-9, 1, "Short expensive"),
        plant(3, 1.0, 1.0005e-9, 2, "Long slightly dearer"),
    ]

    model = prepare_model_data(plants, parameters)
    outcome = solve_optimization(model)
    assert outcome.solution is not None
    plant_results, _, summary = generate_results(model, outcome.solution)
    selected = [
        (item.plant_id, item.start_year_index)
        for item in plant_results
        if item.selected
    ]
    print(
        "R2-INDEP-STAGE3-COST",
        {
            "status": outcome.status.value,
            "selected": selected,
            "stage2_minimum_cost_euro": outcome.diagnostics.get(
                "stage2_minimum_cost_euro"
            ),
            "final_cost_euro": summary.total_capture_cost_euro,
            "cost_increase_euro": (
                summary.total_capture_cost_euro
                - float(outcome.diagnostics.get("stage2_minimum_cost_euro", 0.0))
            ),
            "allowed_cost_tolerance_euro": outcome.diagnostics.get(
                "cost_tolerance_euro"
            ),
        },
    )


def stage3_material_cost_counterexample() -> None:
    parameters = SystemParameters(
        planning_horizon_y=2,
        start_year=2025,
        annual_hub_capacity_mtpy=100.0,
        cumulative_storage_capacity_mt=1_000.0,
        minimum_connection_time_y=1,
        capture_efficiency=1.0,
    )
    plants = [
        plant(1, 100.0, 999_999.0, 1, "Short cheap"),
        plant(2, 100.0, 1_000_000.0, 1, "Short expensive"),
        plant(3, 100.0, 999_999.000001, 2, "Long slightly dearer"),
    ]

    model = prepare_model_data(plants, parameters)
    outcome = solve_optimization(model)
    if outcome.solution is None:
        print(
            "R2-INDEP-STAGE3-MATERIAL-COST",
            {
                "status": outcome.status.value,
                "diagnostics": outcome.diagnostics,
                "expected": "feasible two-year schedule",
            },
        )
        return
    plant_results, _, summary = generate_results(model, outcome.solution)
    selected = [
        (item.plant_id, item.start_year_index)
        for item in plant_results
        if item.selected
    ]
    print(
        "R2-INDEP-STAGE3-MATERIAL-COST",
        {
            "status": outcome.status.value,
            "selected": selected,
            "stage2_minimum_cost_euro": outcome.diagnostics.get(
                "stage2_minimum_cost_euro"
            ),
            "final_cost_euro": summary.total_capture_cost_euro,
            "cost_increase_euro": (
                summary.total_capture_cost_euro
                - float(outcome.diagnostics.get("stage2_minimum_cost_euro", 0.0))
            ),
            "allowed_cost_tolerance_euro": outcome.diagnostics.get(
                "cost_tolerance_euro"
            ),
        },
    )


def stage2_numeric_range_matrix() -> None:
    rows = []
    for flow in (1.0, 100.0, 10_000.0, 100_000.0):
        for cost in (1.0, 1_000.0, 1_000_000.0):
            parameters = SystemParameters(
                planning_horizon_y=2,
                start_year=2025,
                annual_hub_capacity_mtpy=flow,
                cumulative_storage_capacity_mt=flow * 10.0,
                minimum_connection_time_y=1,
                capture_efficiency=1.0,
            )
            plants = [
                plant(1, flow, cost, 1),
                plant(2, flow, cost, 1),
                plant(3, flow, cost, 2),
            ]
            with contextlib.redirect_stdout(io.StringIO()):
                outcome = solve_optimization(prepare_model_data(plants, parameters))
            rows.append(
                {
                    "flow_mtpy": flow,
                    "cost_euro_per_t": cost,
                    "single_start_cost_euro": flow * 1_000_000.0 * cost,
                    "status": outcome.status.value,
                    "stage": outcome.diagnostics.get("stage"),
                    "pulp_status": outcome.diagnostics.get("pulp_status"),
                    "pulp_solution_status": outcome.diagnostics.get(
                        "pulp_solution_status"
                    ),
                }
            )
    print("R2-INDEP-STAGE2-RANGE", rows)


def large_cost_false_infeasible_counterexample() -> None:
    flow = 10_000.0
    cost = 1_000_000.0
    parameters = SystemParameters(2, 2025, flow, flow * 10.0, 1, 1.0)
    plants = [
        plant(1, flow, cost, 1),
        plant(2, flow, cost, 1),
        plant(3, flow, cost, 2),
    ]
    model = prepare_model_data(plants, parameters)
    outcome = solve_optimization(model)
    print(
        "R2-INDEP-LARGE-COST",
        {
            "inputs_within_documented_bounds": True,
            "known_feasible_schedule": [(1, 1), (3, 2)],
            "known_capture_mt": 2.0 * flow,
            "single_start_cost_euro": flow * 1_000_000.0 * cost,
            "actual_status": outcome.status.value,
            "actual_diagnostics": outcome.diagnostics,
        },
    )


if __name__ == "__main__":
    annual_capacity_counterexample()
    storage_counterexample()
    stage3_cost_counterexample()
    stage3_material_cost_counterexample()
    stage2_numeric_range_matrix()
    large_cost_false_infeasible_counterexample()
