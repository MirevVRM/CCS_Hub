"""Independent adversarial checks added during the 2026-09-18 re-audit.

The script is evidence only: it does not patch or import-test doubles into the
production files permanently.  Every temporary fixture is created outside the
project and removed automatically.
"""

from __future__ import annotations

import itertools
import json
import math
import os
import random
import subprocess
import sys
import tempfile
from dataclasses import asdict
from io import BytesIO
from pathlib import Path

import pandas as pd
import pulp

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import optimizer
from data_io import load_scenario_from_excel
from models import Plant, SystemParameters
from optimizer import (
    OptimizationStatus,
    generate_results,
    prepare_model_data,
    solve_optimization,
)
from validation import parse_system_parameters, validate_input_data


def record(test_id: str, expected: object, actual: object, passed: bool) -> None:
    print(f"{test_id} | {'PASS' if passed else 'FAIL'} | expected={expected!r} | actual={actual!r}")


def base_system(**changes: object) -> SystemParameters:
    values = {
        "planning_horizon_y": 3,
        "start_year": 2025,
        "annual_hub_capacity_mtpy": 10.0,
        "cumulative_storage_capacity_mt": 100.0,
        "minimum_connection_time_y": 1,
        "capture_efficiency": 1.0,
    }
    values.update(changes)
    return SystemParameters(**values)


def cli_unicode_cp1251() -> None:
    scenario = {
        "system_parameters": asdict(base_system(planning_horizon_y=1)),
        "plants": [
            {
                "id": 1,
                "name": "Plant \U0001f600 \u6f22\u5b57",
                "co2_flow_mtpy": 1.0,
                "capture_cost_euro_per_t": 1.0,
                "remaining_life_y": 1,
                "max_co2_mt": 1.0,
            }
        ],
    }
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "unicode.json"
        destination = Path(directory) / "result.json"
        source.write_text(json.dumps(scenario, ensure_ascii=False), encoding="utf-8")
        environment = os.environ.copy()
        environment["PYTHONIOENCODING"] = "cp1251"
        environment["PYTHONUTF8"] = "0"
        completed = subprocess.run(
            [sys.executable, str(ROOT / "main.py"), str(source), "--output", str(destination)],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        stderr = completed.stderr.decode("ascii", errors="backslashreplace")
        actual = {
            "exit": completed.returncode,
            "output_created": destination.exists(),
            "unicode_encode_error": "UnicodeEncodeError" in stderr,
        }
        record("READV-CP1251-UNICODE", {"exit": 0, "unicode_encode_error": False}, actual, completed.returncode == 0)


def huge_integer_handling() -> None:
    payload = asdict(base_system())
    payload["planning_horizon_y"] = 10**400
    try:
        parse_system_parameters(payload)
    except Exception as exc:  # evidence records the exact public-boundary failure
        direct = f"{type(exc).__name__}: {exc}"
    else:
        direct = "accepted"

    scenario = {"system_parameters": payload, "plants": []}
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "huge.json"
        source.write_text(json.dumps(scenario), encoding="utf-8")
        completed = subprocess.run(
            [sys.executable, str(ROOT / "main.py"), str(source), "--output", str(Path(directory) / "out.json")],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        stderr = completed.stderr.decode("utf-8", errors="backslashreplace")
        actual = {
            "direct": direct,
            "cli_exit": completed.returncode,
            "traceback": "Traceback" in stderr,
        }
        controlled = isinstance(direct, str) and direct.startswith("ValueError:") and completed.returncode in (2, 3) and not actual["traceback"]
        record("READV-HUGE-INT", "controlled ValueError and CLI exit 2/3 without traceback", actual, controlled)


def tiny_supported_values() -> None:
    plant = Plant(1, "Tiny", 1e-9, 1.0, 1, 1e-9)
    system = base_system(
        planning_horizon_y=1,
        annual_hub_capacity_mtpy=1e-9,
        cumulative_storage_capacity_mt=1e-9,
        capture_efficiency=1.0,
    )
    model = prepare_model_data([plant], system)
    outcome = solve_optimization(model)
    _, yearly, summary = generate_results(model, outcome.solution or {})
    actual = {
        "status": outcome.status.value,
        "selected": outcome.solution.get((1, 1)) if outcome.solution is not None else None,
        "capture_mt": summary.total_captured_co2_mt,
        "free_capacity_mtpy": yearly[0].free_capacity_mtpy,
        "storage_remaining_mt": summary.storage_remaining_mt,
    }
    correct = (
        outcome.status == OptimizationStatus.OPTIMAL
        and actual["selected"] == 1.0
        and math.isclose(actual["capture_mt"], 1e-9, rel_tol=0.0, abs_tol=1e-18)
        and actual["free_capacity_mtpy"] == 0.0
        and actual["storage_remaining_mt"] == 0.0
    )
    record("READV-TINY-BOUNDARY", {"selected": 1.0, "capture_mt": 1e-9}, actual, correct)


def solver_solution_status_contract() -> None:
    # PuLP deliberately maps a CBC time-limit line with an incumbent to
    # problem status Optimal while preserving only IntegerFeasible in
    # sol_status.  Production checks the former and ignores the latter.
    with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8") as stream:
        stream.write("Stopped on time - objective value 1\n")
        solution_path = Path(stream.name)
    try:
        mapped_status, mapped_solution_status = pulp.PULP_CBC_CMD().get_status(str(solution_path))
    finally:
        solution_path.unlink(missing_ok=True)

    plant = Plant(1, "Positive", 1.0, 1.0, 1, 1.0)
    model = prepare_model_data([plant], base_system(planning_horizon_y=1))
    real_solve = optimizer._solve
    calls = 0

    def first_stage_integer_feasible(problem: pulp.LpProblem):
        nonlocal calls
        calls += 1
        if calls == 1:
            for variable in problem.variables():
                variable.varValue = 0.0  # feasible incumbent, but not maximum capture
            problem.status = pulp.LpStatusOptimal
            problem.sol_status = pulp.LpSolutionIntegerFeasible
            return pulp.LpStatusOptimal, None
        return real_solve(problem)

    optimizer._solve = first_stage_integer_feasible
    try:
        outcome = solve_optimization(model)
    finally:
        optimizer._solve = real_solve

    actual = {
        "pulp_status": pulp.LpStatus[mapped_status],
        "pulp_solution_status": pulp.LpSolution[mapped_solution_status],
        "optimizer_status": outcome.status.value,
        "reported_capture_mt": outcome.diagnostics.get("final_capture_mt"),
    }
    guarded = outcome.status != OptimizationStatus.OPTIMAL
    record("READV-TIME-LIMIT-STATUS", "integer-feasible incumbent must not be reported as proven optimal", actual, guarded)


def duplicate_system_parameter_rows() -> None:
    system_rows = [
        ("planning_horizon_y", 3),
        ("start_year", 2025),
        ("annual_hub_capacity_mtpy", 10.0),
        ("annual_hub_capacity_mtpy", 1.0),
        ("cumulative_storage_capacity_mt", 100.0),
        ("minimum_connection_time_y", 1),
        ("capture_efficiency", 1.0),
    ]
    plants = pd.DataFrame(
        [{"id": 1, "name": "A", "co2_flow_mtpy": 1.0, "capture_cost_euro_per_t": 1.0, "remaining_life_y": 1}]
    )
    workbook = BytesIO()
    with pd.ExcelWriter(workbook, engine="xlsxwriter") as writer:
        pd.DataFrame(system_rows, columns=["Parameter", "Value"]).to_excel(writer, sheet_name="SystemParameters", index=False)
        plants.to_excel(writer, sheet_name="Plants", index=False)
    workbook.seek(0)
    try:
        _, system = load_scenario_from_excel(workbook)
        actual = {"accepted": True, "annual_hub_capacity_mtpy": system.annual_hub_capacity_mtpy}
        rejected = False
    except ValueError as exc:
        actual = f"ValueError: {exc}"
        rejected = True
    record("READV-DUP-SYSTEM-ROW", "reject conflicting duplicate parameter rows", actual, rejected)


def inconsistent_derived_max_co2() -> None:
    plant = Plant(1, "Contradictory", 10.0, 1.0, 10, 1.0)
    system = base_system(planning_horizon_y=10, annual_hub_capacity_mtpy=10.0, cumulative_storage_capacity_mt=100.0)
    try:
        validate_input_data([plant], system)
        model = prepare_model_data([plant], system)
        outcome = solve_optimization(model)
        _, _, summary = generate_results(model, outcome.solution or {})
        actual = {
            "accepted": True,
            "input_max_co2_mt": plant.max_co2_mt,
            "model_capture_mt": summary.total_captured_co2_mt,
        }
        rejected_or_normalized = plant.max_co2_mt == 100.0
    except ValueError as exc:
        actual = f"ValueError: {exc}"
        rejected_or_normalized = True
    record("READV-CONTRADICTORY-MAX", "reject or normalize max_co2_mt to 100.0", actual, rejected_or_normalized)


def brute_force_objectives(model) -> tuple[float, float, int]:
    starts_by_plant = {
        plant.id: [key for key in model.allowed_starts if key[0] == plant.id]
        for plant in model.plants
    }
    best: tuple[float, float, int] | None = None
    for choices in itertools.product(*([[None] + starts_by_plant[p.id] for p in model.plants])):
        selected = [choice for choice in choices if choice is not None]
        capture = sum(model.captured_co2_if_started_mt[key] for key in selected)
        if capture > model.sys.cumulative_storage_capacity_mt + 1e-12:
            continue
        feasible = True
        for year in range(1, model.sys.planning_horizon_y + 1):
            load = sum(
                model.captured_co2_mtpy[key[0]]
                for key in selected
                if key[1] <= year < key[1] + model.active_years_if_started[key]
            )
            if load > model.sys.annual_hub_capacity_mtpy + 1e-12:
                feasible = False
                break
        if not feasible:
            continue
        cost = sum(model.capture_cost_if_started_euro[key] for key in selected)
        start_sum = sum(key[1] for key in selected)
        candidate = (capture, cost, start_sum)
        if best is None or capture > best[0] + 1e-12:
            best = candidate
        elif math.isclose(capture, best[0], rel_tol=0.0, abs_tol=1e-12):
            if cost < best[1] - 1e-6 or (math.isclose(cost, best[1], rel_tol=0.0, abs_tol=1e-6) and start_sum < best[2]):
                best = candidate
    assert best is not None
    return best


def randomized_brute_force() -> None:
    rng = random.Random(20260918)
    failures = []
    for case in range(30):
        horizon = rng.randint(1, 4)
        efficiency = rng.choice([0.5, 0.8, 1.0])
        system = base_system(
            planning_horizon_y=horizon,
            annual_hub_capacity_mtpy=float(rng.randint(1, 5)),
            cumulative_storage_capacity_mt=float(rng.randint(1, 12)),
            minimum_connection_time_y=rng.randint(1, horizon),
            capture_efficiency=efficiency,
        )
        plants = []
        for plant_id in range(1, rng.randint(1, 4) + 1):
            flow = float(rng.randint(1, 5))
            life = rng.randint(1, horizon + 1)
            plants.append(Plant(plant_id, f"P{plant_id}", flow, float(rng.randint(1, 9)), life, flow * life))
        model = prepare_model_data(plants, system)
        expected = brute_force_objectives(model)
        outcome = solve_optimization(model)
        solution = outcome.solution or {}
        capture, cost = optimizer._evaluate_solution(model, solution)
        start_sum = sum(key[1] for key, value in solution.items() if value > 0.5)
        actual = (capture, cost, start_sum)
        if not (
            outcome.succeeded
            and math.isclose(actual[0], expected[0], rel_tol=0.0, abs_tol=1e-8)
            and math.isclose(actual[1], expected[1], rel_tol=0.0, abs_tol=1e-3)
            and actual[2] == expected[2]
        ):
            failures.append({"case": case, "expected": expected, "actual": actual, "status": outcome.status.value})
    record("READV-BRUTEFORCE-30", "all 30 tiny random models match exact enumeration", failures[:3], not failures)


def main() -> None:
    cli_unicode_cp1251()
    huge_integer_handling()
    tiny_supported_values()
    solver_solution_status_contract()
    duplicate_system_parameter_rows()
    inconsistent_derived_max_co2()
    randomized_brute_force()


if __name__ == "__main__":
    main()
