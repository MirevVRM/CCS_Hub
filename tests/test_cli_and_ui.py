from __future__ import annotations

import os
import json
import io
from contextlib import redirect_stdout
from unittest.mock import patch
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd
import streamlit as st
from streamlit.testing.v1 import AppTest

from chart_export import chart_to_svg
from main import EXIT_INPUT_ERROR, EXIT_OUTPUT_ERROR, main


ROOT = Path(__file__).resolve().parents[1]


class CliAndRuntimeTests(unittest.TestCase):
    def test_no_connections_exports_a_successful_zero_schedule(self):
        scenario = json.loads((ROOT / "cases/test_scenario.json").read_text(encoding="utf-8"))
        scenario["system_parameters"]["annual_hub_capacity_mtpy"] = 0.01
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "scenario.json"
            output = Path(directory) / "results.json"
            source.write_text(json.dumps(scenario), encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main([str(source), "--output", str(output)]), 0)
            report = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(report["system_summary"]["optimization_status"], "no_allowed_starts")
        self.assertEqual(report["system_summary"]["total_captured_co2_mt"], 0)
        self.assertEqual(report["system_summary"]["total_capture_cost_euro"], 0)
        self.assertIsNone(report["system_summary"]["average_capture_cost_euro_per_t"])
        self.assertEqual(len(report["yearly_hub_load"]), scenario["system_parameters"]["planning_horizon_y"])
        self.assertTrue(all(row["hub_load_mtpy"] == 0 for row in report["yearly_hub_load"]))
        self.assertEqual(len(report["decision_explanations"]), len(scenario["plants"]))
        self.assertTrue(all("annual hub capacity" in row["explanation_text"] for row in report["decision_explanations"]))
        self.assertTrue(any(row["residual_co2_mtpy"] > 0 for row in report["plant_year_contributions"]))

    def test_cp1251_stdout_does_not_interrupt_optimization(self):
        code = (
            "from models import Plant,SystemParameters;"
            "from optimizer import prepare_model_data,build_and_solve_optimizations;"
            "p=Plant(1,'P',1.0,10.0,1,1.0);"
            "s=SystemParameters(1,2025,1.0,1.0,1,1.0);"
            "assert build_and_solve_optimizations(prepare_model_data([p],s)) is not None"
        )
        environment = os.environ.copy()
        environment["PYTHONIOENCODING"] = "cp1251"
        completed = subprocess.run(
            [sys.executable, "-c", code],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=False,
            timeout=30,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr.decode("cp1251", errors="replace"))

    def test_cli_uses_nonzero_exit_codes_and_refuses_silent_overwrite(self):
        self.assertEqual(main(["missing.json"]), EXIT_INPUT_ERROR)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "existing.json"
            output.write_text("keep", encoding="utf-8")
            result = main(
                [
                    str(ROOT / "cases" / "test_scenario.json"),
                    "--output",
                    str(output),
                ]
            )
            self.assertEqual(result, EXIT_OUTPUT_ERROR)
            self.assertEqual(output.read_text(encoding="utf-8"), "keep")


class StreamlitStateTests(unittest.TestCase):
    def fresh(self):
        return AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()

    @staticmethod
    def set_case(app, *, horizon=3, capacity=10.0):
        app.session_state["sys_params"] = {
            "planning_horizon_y": horizon,
            "start_year": 2025,
            "annual_hub_capacity_mtpy": capacity,
            "cumulative_storage_capacity_mt": 100.0,
            "minimum_connection_time_y": 1,
            "capture_efficiency": 0.9,
        }
        app.session_state["plants_df"] = pd.DataFrame(
            [
                {
                    "id": 1,
                    "name": "Plant",
                    "co2_flow_mtpy": 2.0,
                    "capture_cost_euro_per_t": 50.0,
                    "remaining_life_y": horizon,
                    "max_co2_mt": 2.0 * horizon,
                }
            ]
        )
        return app.run()

    @staticmethod
    def run_optimization(app):
        button = next(button for button in app.button if button.label == "🚀 Run Lexicographic Optimization")
        return button.click().run(timeout=60)

    def test_contribution_charts_omit_unconnected_plants_but_table_keeps_them(self):
        app = self.set_case(self.fresh())
        plants = app.session_state["plants_df"]
        # Same facility name, distinct IDs. Only the first fits the hub.
        app.session_state["plants_df"] = pd.concat(
            [plants, plants.assign(id=2, co2_flow_mtpy=20.0)], ignore_index=True
        )
        app.run()
        show_chart = st.altair_chart
        ui_labels = {}

        def capture_chart(chart, **kwargs):
            if chart.title.startswith(("Total Captured", "Total Capture Cost", "Hub Load Contributions")):
                svg = ET.fromstring(chart_to_svg(chart))
                ui_labels[chart.title] = {
                    node.text for node in svg.iter() if node.tag.endswith("}text")
                }
            return show_chart(chart, **kwargs)

        with patch.object(st, "altair_chart", capture_chart):
            app = self.run_optimization(app)
        self.assertFalse(app.exception)
        self.assertEqual(len(ui_labels), 3)
        for title, labels in ui_labels.items():
            with self.subTest(title=title):
                self.assertIn("[1] Plant", labels)
                self.assertNotIn("[2] Plant", labels)
        table = next(f.value for f in app.dataframe if "start_calendar_year" in f.value.columns)
        self.assertEqual(dict(zip(table.plant_id, table.selected)), {1: True, 2: False})

    def test_stale_result_is_invalidated_and_rerun_uses_new_inputs(self):
        app = self.run_optimization(self.set_case(self.fresh()))
        self.assertIsNotNone(app.session_state["run_results"])
        capacity = next(widget for widget in app.number_input if widget.label.startswith("Annual Hub Capacity"))
        app = capacity.set_value(1.0).run(timeout=60)
        self.assertIsNone(app.session_state["run_results"])
        self.assertFalse(any(metric.value == "5.400 Mt" for metric in app.metric))
        app = self.run_optimization(app)
        result = app.session_state["run_results"]
        self.assertEqual(result["summary"].optimization_status, "no_allowed_starts")
        self.assertEqual(result["summary"].total_captured_co2_mt, 0)
        self.assertTrue(any("No plant can connect" in item.value for item in app.info))
        self.assertIn("annual hub capacity", result["explanations"][0].explanation_text)
        self.assertFalse(app.exception)

    def test_scenario_download_contains_the_current_widget_value(self):
        download = st.download_button
        capacities = []

        def capture(label, *args, **kwargs):
            if label == "Download JSON Scenario":
                capacities.append(json.loads(kwargs["data"])["system_parameters"]["annual_hub_capacity_mtpy"])
            return download(label, *args, **kwargs)

        with patch.object(st, "download_button", capture):
            app = self.fresh()
            widget = next(item for item in app.number_input if item.label.startswith("Annual Hub Capacity"))
            app = widget.set_value(17.0).run(timeout=60)
        self.assertFalse(app.exception)
        self.assertEqual(capacities[-1], 17.0)

    def test_partial_state_is_controlled_and_one_year_view_does_not_crash(self):
        app = self.fresh()
        app.session_state["sys_params"] = {"planning_horizon_y": 3}
        app = app.run()
        self.assertFalse(app.exception)
        self.assertTrue(any("missing required" in error.value for error in app.error))

        app = self.run_optimization(self.set_case(self.fresh(), horizon=1, capacity=2.0))
        self.assertFalse(app.exception)
        self.assertIsNotNone(app.session_state["run_results"])

    def test_successful_rerun_removes_stale_warning_and_updates_result(self):
        app = self.run_optimization(self.set_case(self.fresh()))
        efficiency = next(widget for widget in app.number_input if widget.label.startswith("Capture Efficiency"))
        app = efficiency.set_value(0.8).run(timeout=60)
        self.assertIsNone(app.session_state["run_results"])
        self.assertTrue(any("Inputs changed" in warning.value for warning in app.warning))

        app = self.run_optimization(app)
        self.assertIsNotNone(app.session_state["run_results"])
        self.assertAlmostEqual(
            app.session_state["run_results"]["summary"].total_captured_co2_mt,
            4.8,
        )
        self.assertFalse(any("Inputs changed" in warning.value for warning in app.warning))


if __name__ == "__main__":
    unittest.main()
