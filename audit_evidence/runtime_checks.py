"""Independent, read-only runtime checks for the CCS Hub audit.

This file is an audit artifact, not production code.  It intentionally exercises
the public dataclasses/functions without changing the implementation.
"""

from __future__ import annotations

import io
import math
import sys
import tempfile
import time
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="backslashreplace")

import pandas as pd
import pulp
from openpyxl import load_workbook

from data_io import (
    load_plants_from_csv,
    load_scenario_from_excel,
    save_results_to_csv_zip,
    save_results_to_excel,
    save_results_to_json,
)
from analytics import build_result_analytics
from models import Plant, SystemParameters
from optimizer import (
    build_and_solve_optimizations,
    generate_results,
    prepare_model_data,
)
from validation import validate_input_data


RESULTS: list[dict[str, object]] = []


def record(test_id: str, check: str, expected: object, actual: object, status: str) -> None:
    RESULTS.append(
        {
            "test_id": test_id,
            "check": check,
            "expected": expected,
            "actual": actual,
            "status": status,
        }
    )
    print(f"{test_id} | {status} | {check} | expected={expected!r} | actual={actual!r}")


def sys_params(**overrides: object) -> SystemParameters:
    values: dict[str, object] = {
        "planning_horizon_y": 3,
        "start_year": 2025,
        "annual_hub_capacity_mtpy": 100.0,
        "cumulative_storage_capacity_mt": 1_000.0,
        "minimum_connection_time_y": 1,
        "capture_efficiency": 1.0,
    }
    values.update(overrides)
    return SystemParameters(**values)  # type: ignore[arg-type]


def plant(
    plant_id: object = 1,
    *,
    name: object = "Plant",
    flow: object = 1.0,
    cost: object = 10.0,
    life: object = 3,
    max_co2: object | None = None,
) -> Plant:
    if max_co2 is None:
        try:
            max_co2 = flow * life  # type: ignore[operator]
        except Exception:
            max_co2 = 1.0
    return Plant(
        id=plant_id,  # type: ignore[arg-type]
        name=name,  # type: ignore[arg-type]
        co2_flow_mtpy=flow,  # type: ignore[arg-type]
        capture_cost_euro_per_t=cost,  # type: ignore[arg-type]
        remaining_life_y=life,  # type: ignore[arg-type]
        max_co2_mt=max_co2,  # type: ignore[arg-type]
    )


def solve(plants: list[Plant], system: SystemParameters):
    validate_input_data(plants, system)
    model_data = prepare_model_data(plants, system)
    solution = build_and_solve_optimizations(model_data)
    if solution is None:
        return model_data, None, None
    return model_data, solution, generate_results(model_data, solution)


def analytics(model_data, generated):
    return build_result_analytics(model_data, *generated)


def run_manual_scenarios() -> None:
    md, _, generated = solve(
        [plant(flow=2.0, cost=50.0, life=3)],
        sys_params(capture_efficiency=0.9),
    )
    assert generated is not None
    pr, yr, summary = generated
    actual = (pr[0].selected, pr[0].start_year_index, pr[0].active_years, summary.total_captured_co2_mt, summary.total_capture_cost_euro)
    expected = (True, 1, 3, 5.4, 270_000_000.0)
    record("MAN-A", "one unrestricted plant", expected, actual, "PASS" if actual == expected else "FAIL")

    _, _, generated = solve(
        [plant(1, name="Small", flow=4.0, life=2), plant(2, name="Large", flow=5.0, life=2)],
        sys_params(planning_horizon_y=2, annual_hub_capacity_mtpy=5.0, minimum_connection_time_y=2),
    )
    assert generated is not None
    selected = [p.plant_id for p in generated[0] if p.selected]
    record("MAN-B", "capacity admits only higher total capture plant", [2], selected, "PASS" if selected == [2] else "FAIL")

    _, _, generated = solve(
        [plant(1, name="Expensive", flow=5.0, cost=50.0, life=2), plant(2, name="Cheap", flow=5.0, cost=20.0, life=2)],
        sys_params(planning_horizon_y=2, annual_hub_capacity_mtpy=5.0, minimum_connection_time_y=2),
    )
    assert generated is not None
    selected = [p.plant_id for p in generated[0] if p.selected]
    record("MAN-C", "equal capture Stage 2 chooses lower cost", [2], selected, "PASS" if selected == [2] else "FAIL")

    _, _, generated = solve(
        [plant(flow=4.0, cost=10.0, life=2)],
        sys_params(planning_horizon_y=2, cumulative_storage_capacity_mt=6.0),
    )
    assert generated is not None
    pr, yr, summary = generated
    actual = (pr[0].start_year_index, pr[0].active_years, summary.storage_used_mt, [y.hub_load_mtpy for y in yr])
    expected = (2, 1, 4.0, [0.0, 4.0])
    record("MAN-D", "small storage forces late one-year connection", expected, actual, "PASS" if actual == expected else "FAIL")

    md = prepare_model_data(
        [plant(flow=1.0, life=1)],
        sys_params(planning_horizon_y=3, minimum_connection_time_y=2),
    )
    record("MAN-E", "life shorter than minimum duration", [], md.allowed_starts, "PASS" if md.allowed_starts == [] else "FAIL")


def run_time_and_capacity_checks() -> None:
    cases = [
        ("TIME-001", 1, 1, 1, [(1, 1)], {(1, 1): 1}),
        ("TIME-002", 5, 3, 2, [(1, 1), (1, 2)], {(1, 1): 3, (1, 2): 2}),
        ("TIME-003", 5, 2, 2, [(1, 1)], {(1, 1): 2}),
    ]
    for test_id, horizon, life, minimum, expected_starts, expected_durations in cases:
        md = prepare_model_data([plant(life=life)], sys_params(planning_horizon_y=horizon, minimum_connection_time_y=minimum))
        actual = (md.allowed_starts, md.active_years_if_started)
        expected = (expected_starts, expected_durations)
        record(test_id, "inclusive year/off-by-one matrix", expected, actual, "PASS" if actual == expected else "FAIL")

    capacity_cases = [
        ("CAP-001", [4.0], 5.0, 4.0),
        ("CAP-002", [5.0], 5.0, 5.0),
        ("CAP-003", [5.0000001], 5.0, 0.0),
        ("CAP-004", [2.0, 3.0], 5.0, 5.0),
        ("CAP-005", [3.0, 3.0], 5.0, 3.0),
    ]
    for test_id, flows, capacity, expected_load in capacity_cases:
        ps = [plant(i + 1, flow=f, life=1) for i, f in enumerate(flows)]
        _, _, generated = solve(ps, sys_params(planning_horizon_y=1, annual_hub_capacity_mtpy=capacity))
        assert generated is not None
        actual_load = generated[1][0].hub_load_mtpy
        record(test_id, "annual capacity boundary", expected_load, actual_load, "PASS" if math.isclose(actual_load, expected_load, rel_tol=0, abs_tol=1e-9) else "FAIL")

    storage_cases = [
        ("STOR-001", 10.0, 10.0),
        ("STOR-002", 9.9999999, 5.0),
        ("STOR-003", 5.0, 5.0),
    ]
    for test_id, storage, expected_used in storage_cases:
        _, _, generated = solve([plant(flow=5.0, life=2)], sys_params(planning_horizon_y=2, cumulative_storage_capacity_mt=storage))
        assert generated is not None
        actual_used = generated[2].storage_used_mt
        record(test_id, "cumulative storage boundary", expected_used, actual_used, "PASS" if math.isclose(actual_used, expected_used, rel_tol=0, abs_tol=1e-9) else "FAIL")


def run_stage2_adversarial_checks() -> None:
    # Stage 1 chooses plant 1 (1.000009 Mt).  Stage 2 is allowed to choose plant 2
    # (1.0 Mt), because EPSILON=1e-5 Mt and plant 2 is much cheaper.
    _, _, generated = solve(
        [plant(1, flow=1.0000099, cost=100.0, life=1), plant(2, flow=1.0, cost=1.0, life=1)],
        sys_params(planning_horizon_y=1, annual_hub_capacity_mtpy=1.0000099),
    )
    assert generated is not None
    selected = [p.plant_id for p in generated[0] if p.selected]
    actual_capture = generated[2].total_captured_co2_mt
    stage1_optimum = 1.0000099
    record(
        "STAGE2-001",
        "Stage 2 preserves exact Stage 1 optimum",
        {"selected": [1], "capture": stage1_optimum},
        {"selected": selected, "capture": actual_capture, "loss_tonnes": (stage1_optimum - actual_capture) * 1e6},
        "FAIL" if actual_capture < stage1_optimum else "PASS",
    )

    # The true minimum-cost maximum-capture schedule is plant 1 in year 1 plus
    # plant 3 in year 2 (EUR 0.40).  The mixed monetary/time objective instead
    # prefers plant 3 in year 1 for two years (EUR 0.60), because its start-year
    # penalty is two units lower.
    _, _, generated = solve(
        [
            plant(1, name="ShortCheap", flow=1.0, cost=0.0000001, life=1),
            plant(2, name="ShortMid", flow=1.0, cost=0.0000002, life=1),
            plant(3, name="LongExpensive", flow=1.0, cost=0.0000003, life=2),
        ],
        sys_params(planning_horizon_y=2, annual_hub_capacity_mtpy=1.0, cumulative_storage_capacity_mt=10.0),
    )
    assert generated is not None
    selected = [(p.plant_id, p.start_year_index, p.total_capture_cost_euro) for p in generated[0] if p.selected]
    record(
        "STAGE2-002",
        "Stage 2 minimizes monetary cost before any start-year preference",
        [(1, 1, 0.1), (3, 2, 0.3)],
        selected,
        "FAIL" if selected == [(3, 1, 0.6)] else "PASS",
    )


def run_repeatability_checks() -> None:
    system = sys_params(planning_horizon_y=2, annual_hub_capacity_mtpy=1.0, minimum_connection_time_y=2)
    ps = [plant(1, name="Same A", flow=1.0, cost=10.0, life=2), plant(2, name="Same B", flow=1.0, cost=10.0, life=2)]
    picks = []
    for _ in range(10):
        _, _, generated = solve(ps, system)
        assert generated is not None
        picks.append(tuple(p.plant_id for p in generated[0] if p.selected))
    record("TIE-001", "same input repeated 10 times", 1, len(set(picks)), "PASS" if len(set(picks)) == 1 else "WARNING")
    record("TIE-002", "identity of arbitrary equal optimum", "no documented priority", picks[0], "WARNING")


def validation_outcome(plants: list[Plant], system: SystemParameters) -> str:
    try:
        validate_input_data(plants, system)
        return "accepted"
    except Exception as exc:  # evidence needs exact observed exception type/message
        return f"{type(exc).__name__}: {exc}"


def run_validation_matrix() -> None:
    weird_values = {
        "string": "1",
        "empty_string": "",
        "none": None,
        "nan": float("nan"),
        "inf": float("inf"),
        "neg_inf": float("-inf"),
        "bool": True,
        "list": [1],
        "dict": {"v": 1},
        "scientific_string": "1e2",
        "huge": 1e308,
        "tiny": 1e-320,
        "negative": -1,
        "fraction": 1.5,
    }

    system_fields = [
        "planning_horizon_y",
        "start_year",
        "annual_hub_capacity_mtpy",
        "cumulative_storage_capacity_mt",
        "minimum_connection_time_y",
        "capture_efficiency",
    ]
    expected_system_acceptance = {
        "planning_horizon_y": set(),
        "start_year": set(),
        "annual_hub_capacity_mtpy": {"fraction"},
        "cumulative_storage_capacity_mt": {"fraction"},
        "minimum_connection_time_y": set(),
        "capture_efficiency": set(),
    }
    for field in system_fields:
        accepted = []
        errors = []
        for label, value in weird_values.items():
            kwargs = {field: value}
            outcome = validation_outcome([plant()], sys_params(**kwargs))
            (accepted if outcome == "accepted" else errors).append(label)
        record(
            f"TYPE-SYS-{field}",
            f"validation behavior for system field {field}",
            "only explicitly intended finite numeric type/range",
            {"accepted": accepted, "rejected": errors},
            "PASS" if set(accepted) == expected_system_acceptance[field] else "FAIL",
        )

    plant_fields = ["id", "co2_flow_mtpy", "capture_cost_euro_per_t", "remaining_life_y", "max_co2_mt"]
    expected_plant_acceptance = {
        "id": set(),
        "co2_flow_mtpy": {"fraction"},
        "capture_cost_euro_per_t": {"fraction"},
        "remaining_life_y": set(),
        # The helper treats max_co2=None as "derive the default".
        "max_co2_mt": {"none", "fraction"},
    }
    for field in plant_fields:
        accepted = []
        errors = []
        for label, value in weird_values.items():
            kwargs = {
                "plant_id": 1,
                "flow": 1.0,
                "cost": 10.0,
                "life": 3,
                "max_co2": 3.0,
            }
            key = {"id": "plant_id", "co2_flow_mtpy": "flow", "capture_cost_euro_per_t": "cost", "remaining_life_y": "life", "max_co2_mt": "max_co2"}[field]
            kwargs[key] = value
            outcome = validation_outcome([plant(**kwargs)], sys_params())
            (accepted if outcome == "accepted" else errors).append(label)
        record(
            f"TYPE-PLANT-{field}",
            f"validation behavior for plant field {field}",
            "only explicitly intended finite numeric type/range",
            {"accepted": accepted, "rejected": errors},
            "PASS" if set(accepted) == expected_plant_acceptance[field] else "FAIL",
        )

    invalid_names = ["", "   ", None, True, [], {}]
    invalid_outcomes = {
        repr(value): validation_outcome([plant(name=value)], sys_params())
        for value in invalid_names
    }
    normalized = plant(name=" Юникод ")
    normalized_outcome = validation_outcome([normalized], sys_params())
    safe_specials = ["<script>alert(1)</script>", "a\nb"]
    special_outcomes = [validation_outcome([plant(name=value)], sys_params()) for value in safe_specials]
    names_ok = (
        all(outcome != "accepted" for outcome in invalid_outcomes.values())
        and normalized_outcome == "accepted"
        and normalized.name == "Юникод"
        and special_outcomes == ["accepted", "accepted"]
    )
    record(
        "TYPE-NAME",
        "plant name validation",
        "non-empty normalized string",
        {"invalid": invalid_outcomes, "normalized": normalized.name, "special": special_outcomes},
        "PASS" if names_ok else "FAIL",
    )

    duplicate_names = validation_outcome([plant(1, name="same"), plant(2, name="same")], sys_params())
    duplicate_ids = validation_outcome([plant(1), plant(1)], sys_params())
    record("DUP-001", "duplicate IDs", "rejected", duplicate_ids, "PASS" if duplicate_ids != "accepted" else "FAIL")
    record(
        "DUP-002",
        "duplicate names retain independent ID identity",
        "accepted; UI disambiguation covered by UI-008",
        duplicate_names,
        "PASS" if duplicate_names == "accepted" else "FAIL",
    )

    zero_cases = {
        "zero plants": ([], sys_params()),
        "zero flow": ([plant(flow=0.0)], sys_params()),
        "zero cost": ([plant(cost=0.0)], sys_params()),
        "zero hub": ([plant()], sys_params(annual_hub_capacity_mtpy=0.0)),
        "zero storage": ([plant()], sys_params(cumulative_storage_capacity_mt=0.0)),
        "zero efficiency": ([plant()], sys_params(capture_efficiency=0.0)),
    }
    for index, (label, args) in enumerate(zero_cases.items(), start=1):
        outcome = validation_outcome(*args)
        record(f"ZERO-{index:03d}", label, "controlled result or clear validation error", outcome, "PASS")


def run_nonfinite_and_extreme_checks() -> None:
    for field, value in [
        ("co2_flow_mtpy", float("nan")),
        ("co2_flow_mtpy", float("inf")),
        ("capture_cost_euro_per_t", float("nan")),
        ("capture_cost_euro_per_t", float("inf")),
        ("remaining_life_y", float("nan")),
        ("max_co2_mt", float("nan")),
    ]:
        kwargs = {"flow": 1.0, "cost": 1.0, "life": 2, "max_co2": 2.0}
        kwargs[{"co2_flow_mtpy": "flow", "capture_cost_euro_per_t": "cost", "remaining_life_y": "life", "max_co2_mt": "max_co2"}[field]] = value
        p = plant(**kwargs)
        validation = validation_outcome([p], sys_params(planning_horizon_y=2))
        downstream = None
        if validation == "accepted":
            try:
                md = prepare_model_data([p], sys_params(planning_horizon_y=2))
                downstream = build_and_solve_optimizations(md)
            except Exception as exc:
                downstream = f"{type(exc).__name__}: {exc}"
        record(
            f"FINITE-{field}-{repr(value)}",
            f"non-finite {field} rejected before optimizer",
            "validation error",
            {"validation": validation, "downstream": downstream},
            "FAIL" if validation == "accepted" else "PASS",
        )

    p = plant(flow=1e200, cost=1e200, life=2)
    validation = validation_outcome([p], sys_params(planning_horizon_y=2, annual_hub_capacity_mtpy=1e201, cumulative_storage_capacity_mt=1e202))
    try:
        md = prepare_model_data([p], sys_params(planning_horizon_y=2, annual_hub_capacity_mtpy=1e201, cumulative_storage_capacity_mt=1e202))
        prepared_cost = md.capture_cost_if_started_euro.get((1, 1))
    except Exception as exc:
        prepared_cost = f"{type(exc).__name__}: {exc}"
    extreme_ok = validation != "accepted" and isinstance(prepared_cost, str)
    record(
        "EXTREME-001",
        "overflow caught before PuLP",
        "clear validation error",
        {"validation": validation, "prepared_cost": prepared_cost},
        "PASS" if extreme_ok else "FAIL",
    )


def run_efficiency_and_float_checks() -> None:
    efficiency_values = [0, 1, 0.9, 90, 100, -0.1, 1.0000001]
    actual = {value: validation_outcome([plant()], sys_params(capture_efficiency=value)) for value in efficiency_values}
    expected_accept = {1, 0.9}
    accepted = {value for value, outcome in actual.items() if outcome == "accepted"}
    record("EFF-001", "capture efficiency uses an unambiguous 0..1 fraction", expected_accept, accepted, "PASS" if accepted == expected_accept else "FAIL")

    boundary_cases = [
        ("FLOAT-001", 16.8000000001, 16.8, False),
        ("FLOAT-002", 16.7999999999, 16.8, True),
        ("FLOAT-003", 0.3, 0.1 + 0.2, True),
        ("FLOAT-004", 0.333333333, 0.333333333, True),
    ]
    for test_id, flow, capacity, expected_allowed in boundary_cases:
        md = prepare_model_data([plant(flow=flow, life=1)], sys_params(planning_horizon_y=1, annual_hub_capacity_mtpy=capacity))
        allowed = bool(md.allowed_starts)
        record(test_id, "single-plant floating capacity boundary", expected_allowed, allowed, "PASS" if allowed == expected_allowed else "FAIL")

    _, _, generated = solve(
        [plant(1, flow=8.4, life=1), plant(2, flow=8.4000000001, life=1)],
        sys_params(planning_horizon_y=1, annual_hub_capacity_mtpy=16.8),
    )
    assert generated is not None
    load = generated[1][0].hub_load_mtpy
    record(
        "FLOAT-005",
        "combined annual load never exceeds displayed capacity",
        "<= 16.8",
        {"load": load, "excess": load - 16.8},
        "WARNING" if load > 16.8 else "PASS",
    )


def run_loader_checks() -> None:
    excel = io.BytesIO()
    with pd.ExcelWriter(excel, engine="xlsxwriter") as writer:
        pd.DataFrame(
            {
                "Parameter": [
                    "planning_horizon_y",
                    "start_year",
                    "annual_hub_capacity_mtpy",
                    "cumulative_storage_capacity_mt",
                    "minimum_connection_time_y",
                    "capture_efficiency",
                ],
                "Value": [1.9, 2025.9, 10, 100, 1.9, 0.9],
            }
        ).to_excel(writer, sheet_name="SystemParameters", index=False)
        pd.DataFrame(
            {
                "id": [1.9],
                "name": [float("nan")],
                "co2_flow_mtpy": [1],
                "capture_cost_euro_per_t": [2],
                "remaining_life_y": [1.9],
            }
        ).to_excel(writer, sheet_name="Plants", index=False)
    excel.seek(0)
    try:
        ps, system = load_scenario_from_excel(excel)
        actual = (system.planning_horizon_y, system.start_year, system.minimum_connection_time_y, ps[0].id, ps[0].remaining_life_y, ps[0].name)
        status = "FAIL"
    except ValueError as exc:
        actual = f"ValueError: {exc}"
        status = "PASS"
    record("LOAD-001", "Excel fractional integers and blank name", "reject", actual, status)

    csv = io.BytesIO(b'id,name,co2_flow_mtpy,capture_cost_euro_per_t,remaining_life_y\n1.9,,1,2,1.9\n')
    try:
        ps = load_plants_from_csv(csv)
        actual = (ps[0].id, ps[0].remaining_life_y, ps[0].name)
        status = "FAIL"
    except ValueError as exc:
        actual = f"ValueError: {exc}"
        status = "PASS"
    record("LOAD-002", "CSV fractional integers and blank name", "reject", actual, status)


def run_downstream_type_failures() -> None:
    system = sys_params(planning_horizon_y=1.5)
    validation = validation_outcome([plant()], system)
    try:
        prepare_model_data([plant()], system)
        downstream = "no exception"
    except Exception as exc:
        downstream = f"{type(exc).__name__}: {exc}"
    record(
        "TYPE-DOWNSTREAM-001",
        "fractional planning horizon rejected before range()",
        "validation error",
        {"validation": validation, "downstream": downstream},
        "PASS" if validation != "accepted" else "FAIL",
    )

    system = sys_params(start_year="2025")
    validation = validation_outcome([plant(life=1)], system)
    try:
        md = prepare_model_data([plant(life=1)], system)
        solution = build_and_solve_optimizations(md)
        assert solution is not None
        generate_results(md, solution)
        downstream = "no exception"
    except Exception as exc:
        downstream = f"{type(exc).__name__}: {exc}"
    record(
        "TYPE-DOWNSTREAM-002",
        "string start year rejected before result generation",
        "validation error",
        {"validation": validation, "downstream": downstream},
        "PASS" if validation != "accepted" else "FAIL",
    )


def run_export_checks() -> None:
    dangerous_name = '=HYPERLINK("file:///C:/Windows/win.ini","click")'
    md, _, generated = solve(
        [plant(name=dangerous_name, flow=2.0, cost=50.0, life=2)],
        sys_params(planning_horizon_y=2),
    )
    assert generated is not None
    payload = analytics(md, generated)

    xlsx = io.BytesIO()
    save_results_to_excel(*payload, xlsx)
    xlsx.seek(0)
    wb = load_workbook(xlsx, data_only=False, read_only=False)
    plant_sheet = wb["PlantResults"]
    headers = [cell.value for cell in plant_sheet[1]]
    name_col = headers.index("plant_name") + 1
    name_cell = plant_sheet.cell(2, name_col)
    record(
        "EXPORT-001",
        "Excel export treats user plant name as text",
        "cell data_type='s'",
        {"data_type": name_cell.data_type, "value": name_cell.value},
        "FAIL" if name_cell.data_type == "f" else "PASS",
    )

    archive = io.BytesIO()
    save_results_to_csv_zip(*payload, archive)
    archive.seek(0)
    with zipfile.ZipFile(archive) as zf:
        csv_text = zf.read("plant_results.csv").decode("utf-8")
        names = sorted(zf.namelist())
    record("EXPORT-002", "CSV archive contains five expected tables", 5, len(names), "PASS" if len(names) == 5 else "FAIL")
    import csv
    parsed_name = list(csv.DictReader(io.StringIO(csv_text)))[0]["plant_name"]
    record("EXPORT-003", "CSV neutralizes spreadsheet formula prefixes", "text not beginning with =,+,-,@", parsed_name, "FAIL" if parsed_name.startswith(("=", "+", "-", "@")) else "PASS")

    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "results.json"
        save_results_to_json(*payload, str(out))
        import json
        decoded = json.loads(out.read_text(encoding="utf-8"))
    decoded_name = decoded["plant_results"][0]["plant_name"]
    record("EXPORT-004", "JSON preserves Unicode/quoted names", dangerous_name, decoded_name, "PASS" if dangerous_name == decoded_name else "FAIL")

    plant_results, _, summary, _, yearly_df, _ = payload
    exported_total = sum(p.cumulative_captured_co2_mt for p in plant_results)
    chart_total = float(yearly_df["hub_load_mtpy"].sum())
    actual = (summary.total_captured_co2_mt, exported_total, chart_total)
    record("CONSIST-001", "summary/plant/yearly captured totals agree", "all equal", actual, "PASS" if max(actual) - min(actual) < 1e-9 else "FAIL")


def run_residual_co2_check() -> None:
    # Storage makes the three-year start infeasible, so the plant is connected
    # in year 2 for two years. It still physically emits unabated CO2 in year 1.
    md, _, generated = solve(
        [plant(flow=1.0, cost=10.0, life=3)],
        sys_params(
            planning_horizon_y=3,
            capture_efficiency=0.5,
            cumulative_storage_capacity_mt=1.0,
        ),
    )
    assert generated is not None
    plant_results, _, summary, flat_df, _, _ = analytics(md, generated)
    result = plant_results[0]
    pre_connection = flat_df.loc[flat_df["calendar_year"] == 2025].iloc[0]
    actual = {
        "start_year": result.start_calendar_year,
        "dto_cumulative_residual_mt": result.cumulative_residual_co2_mt,
        "pre_connection_generated_mtpy": pre_connection["generated_co2_mtpy"],
        "pre_connection_residual_mtpy": pre_connection["residual_co2_mtpy"],
    }
    expected = {
        "start_year": 2026,
        "horizon_residual_mt": 2.0,
        "pre_connection_generated_mtpy": 1.0,
        "pre_connection_residual_mtpy": 1.0,
    }
    co2_ok = (
        actual["start_year"] == expected["start_year"]
        and math.isclose(actual["dto_cumulative_residual_mt"], expected["horizon_residual_mt"])
        and math.isclose(actual["pre_connection_generated_mtpy"], expected["pre_connection_generated_mtpy"])
        and math.isclose(actual["pre_connection_residual_mtpy"], expected["pre_connection_residual_mtpy"])
    )
    record(
        "CO2-001",
        "pre-connection emissions are retained in residual/generated analytics",
        expected,
        actual,
        "PASS" if co2_ok else "FAIL",
    )


def run_solver_status_checks() -> None:
    md = prepare_model_data([plant()], sys_params())
    original_solve = pulp.LpProblem.solve
    for label, code in [
        ("Infeasible", pulp.LpStatusInfeasible),
        ("Unbounded", pulp.LpStatusUnbounded),
        ("Not Solved", pulp.LpStatusNotSolved),
        ("Undefined", pulp.LpStatusUndefined),
    ]:
        try:
            pulp.LpProblem.solve = lambda self, solver=None, _code=code, **kwargs: _code  # type: ignore[method-assign]
            actual = build_and_solve_optimizations(md)
            status = "PASS" if actual is None else "FAIL"
        except Exception as exc:
            actual = f"{type(exc).__name__}: {exc}"
            status = "FAIL"
        finally:
            pulp.LpProblem.solve = original_solve  # type: ignore[method-assign]
        record(f"SOLVER-{label}", f"Stage 1 {label} status", None, actual, status)

    calls = 0

    def stage2_fails(self, solver=None, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return original_solve(self, solver, **kwargs)
        return pulp.LpStatusInfeasible

    try:
        pulp.LpProblem.solve = stage2_fails  # type: ignore[method-assign]
        actual = build_and_solve_optimizations(md)
        status = "PASS" if actual is None else "FAIL"
    finally:
        pulp.LpProblem.solve = original_solve  # type: ignore[method-assign]
    record("SOLVER-STAGE2", "Stage 2 non-optimal status", None, actual, status)

    original_solver = pulp.PULP_CBC_CMD
    try:
        pulp.PULP_CBC_CMD = lambda *args, **kwargs: (_ for _ in ()).throw(pulp.PulpSolverError("synthetic solver failure"))  # type: ignore[assignment]
        try:
            actual = build_and_solve_optimizations(md)
        except Exception as exc:
            actual = f"{type(exc).__name__}: {exc}"
    finally:
        pulp.PULP_CBC_CMD = original_solver  # type: ignore[assignment]
    record(
        "SOLVER-ERROR",
        "solver exception handled inside optimization API",
        "controlled None/error object",
        actual,
        "PASS" if actual is None else "FAIL",
    )


def run_performance_check() -> None:
    ps = [plant(i + 1, name=f"P{i + 1}", flow=0.1 + (i % 5) * 0.01, cost=10 + i, life=25) for i in range(50)]
    system = sys_params(planning_horizon_y=25, annual_hub_capacity_mtpy=100.0, cumulative_storage_capacity_mt=10_000.0, minimum_connection_time_y=5)
    t0 = time.perf_counter()
    md = prepare_model_data(ps, system)
    build_seconds = time.perf_counter() - t0
    t1 = time.perf_counter()
    solution = build_and_solve_optimizations(md)
    solve_seconds = time.perf_counter() - t1
    actual = {"plants": len(ps), "years": 25, "binary_variables": len(md.allowed_starts), "build_s": round(build_seconds, 4), "solve_s": round(solve_seconds, 4), "solved": solution is not None}
    record("PERF-001", "50 plants x 25 years smoke/performance", "completes without hang", actual, "PASS" if solution is not None else "FAIL")


def main() -> None:
    run_manual_scenarios()
    run_time_and_capacity_checks()
    run_stage2_adversarial_checks()
    run_repeatability_checks()
    run_validation_matrix()
    run_nonfinite_and_extreme_checks()
    run_efficiency_and_float_checks()
    run_loader_checks()
    run_downstream_type_failures()
    run_export_checks()
    run_residual_co2_check()
    run_solver_status_checks()
    run_performance_check()
    counts: dict[str, int] = {}
    for result in RESULTS:
        counts[result["status"]] = counts.get(result["status"], 0) + 1
    print("SUMMARY", counts)


if __name__ == "__main__":
    main()
