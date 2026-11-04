"""Streamlit AppTest checks for CCS Hub Optimization Tool.

These checks exercise the real app script in Streamlit's supported test runner.
They do not mutate production source files.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="backslashreplace")


def record(test_id, check, expected, actual, status):
    print(f"{test_id} | {status} | {check} | expected={expected!r} | actual={actual!r}")


def fresh():
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()


def set_case(at, plants, **overrides):
    system = {
        "planning_horizon_y": 3,
        "start_year": 2025,
        "annual_hub_capacity_mtpy": 10.0,
        "cumulative_storage_capacity_mt": 100.0,
        "minimum_connection_time_y": 1,
        "capture_efficiency": 0.9,
    }
    system.update(overrides)
    at.session_state["sys_params"] = system
    at.session_state["plants_df"] = pd.DataFrame(plants)
    return at.run()


def run_button(at):
    button = next(button for button in at.button if button.label == "🚀 Run Lexicographic Optimization")
    return button.click().run(timeout=60)


def main():
    at = fresh()
    record("UI-001", "initial render", 0, len(at.exception), "PASS" if not at.exception else "FAIL")
    observed = [(x.label, x.value, x.min, x.max, x.step) for x in at.number_input]
    bounded = bool(at.number_input) and all(
        x.min not in (-9007199254740991.0, -1.7976931348623157e308)
        for x in at.number_input
    )
    record("UI-002", "numeric widgets have domain min/max", "business bounds", observed, "PASS" if bounded else "FAIL")

    at = fresh()
    at = run_button(at)
    record(
        "UI-003",
        "zero plants produces controlled message",
        "No valid plants found",
        [e.value for e in at.error],
        "PASS" if any("No valid plants" in e.value for e in at.error) and not at.exception else "FAIL",
    )

    long_name = "Завод <script>alert('x')</script> \"quote\" line\n" + "Д" * 300
    row = {
        "id": 1,
        "name": long_name,
        "co2_flow_mtpy": 2.0,
        "capture_cost_euro_per_t": 50.0,
        "remaining_life_y": 3,
        "max_co2_mt": 6.0,
    }
    at = set_case(fresh(), [row])
    at = run_button(at)
    total = at.session_state["run_results"]["summary"].total_captured_co2_mt
    charts = len(at.get("arrow_vega_lite_chart")) + len(at.get("vega_lite_chart"))
    record(
        "UI-004",
        "Unicode/HTML-like/long/newline plant name run and charts",
        {"exceptions": 0, "total": 5.4, "charts>=4": True},
        {"exceptions": len(at.exception), "errors": [e.value for e in at.error], "total": total, "charts": charts},
        "PASS" if not at.exception and not at.error and abs(total - 5.4) < 1e-9 else "FAIL",
    )

    old_summary = at.session_state["run_results"]["summary"].total_captured_co2_mt
    annual_capacity = next(x for x in at.number_input if x.label.startswith("Annual Hub Capacity"))
    at = annual_capacity.set_value(1.0).run(timeout=60)
    stale = at.session_state["run_results"] is not None
    old_metric_visible = any(m.label == "Total Captured CO₂" and m.value == "5.400 Mt" for m in at.metric)
    record(
        "UI-005",
        "changing system parameter invalidates previous result",
        {"run_results": None, "old_metric_visible": False},
        {"run_results_present": stale, "old_metric_visible": old_metric_visible, "new_capacity": at.session_state["sys_params"]["annual_hub_capacity_mtpy"], "old_capture": old_summary},
        "FAIL" if stale or old_metric_visible else "PASS",
    )

    # Re-running after the change does clear and replace the stale result.
    at = run_button(at)
    stale_warning_visible = any("Inputs changed" in warning.value for warning in at.warning)
    record(
        "UI-006",
        "explicit rerun after parameter change is controlled",
        "validation/optimization outcome without exception and no stale warning",
        {
            "exceptions": [e.message for e in at.exception],
            "errors": [e.value for e in at.error],
            "stale_warning_visible": stale_warning_visible,
        },
        "PASS" if not at.exception and not stale_warning_visible else "FAIL",
    )

    # A syntactically valid scenario dictionary can omit keys because JSON load
    # assigns it wholesale.  The next main render indexes missing keys directly.
    at = fresh()
    at.session_state["sys_params"] = {"planning_horizon_y": 3}
    at = at.run()
    partial_errors = [e.value for e in at.error]
    record(
        "UI-007",
        "partial system parameter object is rejected without page crash",
        "visible validation error",
        {"exceptions": [e.message for e in at.exception], "errors": partial_errors},
        "PASS" if not at.exception and any("missing required" in value for value in partial_errors) else "FAIL",
    )

    duplicate_rows = [
        {"id": 1, "name": "Same", "co2_flow_mtpy": 1.0, "capture_cost_euro_per_t": 10.0, "remaining_life_y": 1, "max_co2_mt": 1.0},
        {"id": 2, "name": "Same", "co2_flow_mtpy": 1.0, "capture_cost_euro_per_t": 20.0, "remaining_life_y": 1, "max_co2_mt": 1.0},
    ]
    at = set_case(fresh(), duplicate_rows, planning_horizon_y=1, annual_hub_capacity_mtpy=2.0)
    at = run_button(at)
    plant_filter = next((s for s in at.selectbox if s.label.startswith("Filter by Plant")), None)
    options = plant_filter.options if plant_filter else []
    record(
        "UI-008",
        "duplicate names remain distinguishable in analytics filter/legend",
        "two plant-specific options",
        options,
        "PASS" if "[1] Same" in options and "[2] Same" in options else "FAIL",
    )

    whitespace_row = dict(row)
    whitespace_row["name"] = "   "
    at = set_case(fresh(), [whitespace_row])
    at = run_button(at)
    accepted = at.session_state["run_results"] is not None
    record("UI-009", "whitespace-only plant name rejected", "error", "accepted" if accepted else [e.value for e in at.error], "FAIL" if accepted else "PASS")

    at = set_case(
        fresh(),
        [{"id": 1, "name": "StorageFiltered", "co2_flow_mtpy": 10.0, "capture_cost_euro_per_t": 1.0, "remaining_life_y": 2, "max_co2_mt": 20.0}],
        planning_horizon_y=2,
        annual_hub_capacity_mtpy=100.0,
        cumulative_storage_capacity_mt=1.0,
        minimum_connection_time_y=2,
    )
    at = run_button(at)
    messages = [e.value for e in at.error]
    mentions_storage = any("storage" in message.lower() for message in messages)
    record(
        "UI-010",
        "no-start message names storage as possible cause",
        "message mentions storage",
        messages,
        "PASS" if mentions_storage else "FAIL",
    )

    at = set_case(fresh(), [row], planning_horizon_y=-1)
    at = run_button(at)
    negative_errors = [e.value for e in at.error]
    record(
        "UI-011",
        "negative horizon produces clear validation error",
        "planning_horizon_y validation error",
        negative_errors,
        "PASS" if any("planning_horizon_y" in value for value in negative_errors) and not at.exception else "FAIL",
    )


if __name__ == "__main__":
    main()
