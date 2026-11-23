from __future__ import annotations

import contextlib
from dataclasses import replace
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from unittest.mock import patch

import pandas as pd
from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest

from analytics import build_hub_load_chart_data, build_result_analytics
from data_io import (
    create_excel_template, load_scenario_from_excel, parse_scenario_json_bytes,
    print_results,
    save_results_to_csv_zip, save_results_to_excel, save_results_to_json,
)
from main import main
from models import Plant, SystemParameters
from optimizer import generate_results, prepare_model_data, solve_optimization

ROOT = Path(__file__).resolve().parents[1]


def partial_case():
    system = SystemParameters(5, 2025, 1.0, 1.25, 1, 0.5, operating_policy="early_common_stop")
    plants = [Plant(1, "Source", 1.0, 10.0, 5, 5.0)]
    model = prepare_model_data(plants, system)
    outcome = solve_optimization(model)
    if not outcome.succeeded:
        raise AssertionError(outcome.diagnostics)
    results = generate_results(model, outcome.solution)
    return model, results, build_result_analytics(model, *results)


class EarlyIntegrationTests(unittest.TestCase):
    def test_partial_capture_and_post_stop_emissions_use_actual_profile(self):
        _, results, analytics = partial_case()
        plant = results[0][0]
        frame, yearly = analytics[3:5]
        self.assertEqual(plant.start_calendar_year, 2025)
        self.assertEqual(plant.active_years, 3)
        self.assertEqual(plant.capture_duration_y, 2.5)
        self.assertEqual(plant.capture_end_calendar_year, 2027)
        self.assertEqual(frame.captured_co2_mt.tolist(), [0.5, 0.5, 0.25, 0.0, 0.0])
        self.assertEqual(frame.capture_fraction.tolist(), [1.0, 1.0, 0.5, 0.0, 0.0])
        self.assertEqual(frame.generated_co2_mtpy.tolist(), [1.0] * 5)
        self.assertEqual(frame.residual_co2_mtpy.tolist(), [0.5, 0.5, 0.75, 1.0, 1.0])
        self.assertEqual(yearly.cumulative_storage_used_mt.tolist(), [0.5, 1.0, 1.25, 1.25, 1.25])
        self.assertEqual(yearly.storage_remaining_mt.tolist(), [0.75, 0.25, 0.0, 0.0, 0.0])
        self.assertEqual(yearly.peak_hub_throughput_mtpy.tolist(), [0.5, 0.5, 0.5, 0.0, 0.0])
        self.assertEqual(plant.cumulative_residual_co2_mt, 3.75)
        self.assertTrue(results[2].storage_filled)
        self.assertIn("common storage stop", analytics[-1][0].explanation_text)
        self.assertTrue(analytics[-1][0].passes_min_connection)

    def test_calendar_string_keys_round_trip_without_recreating_full_year(self):
        model, results, expected = partial_case()
        first = results[0][0]
        restored = replace(first, yearly_captured_co2_mt=json.loads(json.dumps(first.yearly_captured_co2_mt)))
        actual = build_result_analytics(model, [restored], *results[1:])
        pd.testing.assert_frame_equal(expected[3], actual[3])
        pd.testing.assert_frame_equal(expected[4], actual[4])

    def test_retirement_releases_capacity_for_a_justified_later_start(self):
        system = SystemParameters(5, 2025, 0.5, 1.5, 1, 0.5, operating_policy="early_common_stop")
        plants = [Plant(1, "Short cheap", 1.0, 1.0, 2, 2.0), Plant(2, "Long", 1.0, 100.0, 5, 5.0)]
        model = prepare_model_data(plants, system)
        outcome = solve_optimization(model)
        self.assertTrue(outcome.succeeded, outcome.diagnostics)
        results = generate_results(model, outcome.solution)
        analytics = build_result_analytics(model, *results)
        by_id = {result.plant_id: result for result in results[0]}
        self.assertEqual(by_id[1].start_calendar_year, 2025)
        self.assertEqual(by_id[2].start_calendar_year, 2027)
        explanation = next(item for item in analytics[-1] if item.plant_id == 2)
        self.assertEqual(explanation.blocked_earlier_years, [2025, 2026])
        self.assertEqual(explanation.reason_type, "exact_in_current_schedule")
        self.assertIn("instantaneous hub capacity", explanation.explanation_text)
        retired = analytics[3].query("plant_id == 1 and calendar_year >= 2027")
        self.assertTrue((retired.generated_co2_mtpy == 0).all())

    def test_partial_stop_cannot_be_counted_as_three_actual_years(self):
        system = SystemParameters(5, 2025, 1.0, 1.25, 3, 0.5, operating_policy="early_common_stop")
        model = prepare_model_data([Plant(1, "Source", 1.0, 10.0, 5, 5.0)], system)
        outcome = solve_optimization(model)
        self.assertTrue(outcome.succeeded, outcome.diagnostics)
        results = generate_results(model, outcome.solution)
        analytics = build_result_analytics(model, *results)
        self.assertEqual(results[2].total_captured_co2_mt, 0)
        self.assertFalse(analytics[-1][0].passes_storage_capacity_alone)
        self.assertFalse(analytics[-1][0].selected_in_final_optimum)
        console = io.StringIO()
        with contextlib.redirect_stdout(console):
            print_results(*results)
        self.assertNotIn("Common Capture Stop:", console.getvalue())

    def test_exports_preserve_fractional_duration_and_canonical_storage(self):
        _, _, payload = partial_case()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "results.json"
            save_results_to_json(*payload, str(path))
            exported = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(exported["plant_results"][0]["capture_duration_y"], 2.5)
        self.assertEqual(exported["plant_results"][0]["yearly_captured_co2_mt"]["2027"], 0.25)
        self.assertEqual(exported["yearly_hub_load"][-1]["storage_remaining_mt"], 0.0)
        self.assertEqual(exported["plant_year_contributions"][-1]["residual_co2_mtpy"], 1.0)
        xlsx = io.BytesIO()
        save_results_to_excel(*payload, xlsx)
        workbook = load_workbook(io.BytesIO(xlsx.getvalue()), data_only=True)
        rows = list(workbook["PlantResults"].values)
        row = dict(zip(rows[0], rows[1]))
        self.assertEqual(row["capture_duration_y"], 2.5)
        self.assertEqual(json.loads(row["yearly_captured_co2_mt"])["2027"], 0.25)
        archive = io.BytesIO()
        save_results_to_csv_zip(*payload, archive)
        with zipfile.ZipFile(io.BytesIO(archive.getvalue())) as zipped:
            table = pd.read_csv(io.BytesIO(zipped.read("plant_results.csv")))
        self.assertEqual(table.capture_duration_y.iloc[0], 2.5)
        self.assertEqual(json.loads(table.yearly_captured_co2_mt.iloc[0])["2027"], 0.25)

    def test_template_is_explicit_new_policy_and_missing_policy_remains_legacy(self):
        _, system = load_scenario_from_excel(create_excel_template())
        self.assertEqual(system.operating_policy, "early_common_stop")
        scenario = {
            "system_parameters": {"planning_horizon_y": 5, "start_year": 2025,
                "annual_hub_capacity_mtpy": 1.0, "cumulative_storage_capacity_mt": 1.25,
                "minimum_connection_time_y": 1, "capture_efficiency": 0.5},
            "plants": [{"id": 1, "name": "Source", "co2_flow_mtpy": 1.0,
                "capture_cost_euro_per_t": 10.0, "remaining_life_y": 5}],
        }
        _, legacy = parse_scenario_json_bytes(json.dumps(scenario).encode())
        self.assertEqual(legacy.operating_policy, "scheduled_starts")
        with tempfile.TemporaryDirectory() as directory:
            source, output = Path(directory)/"source.json", Path(directory)/"output.json"
            source.write_text(json.dumps(scenario), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                code = main([str(source), "--operating-policy", "early_common_stop", "--output", str(output)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["system_summary"]["total_captured_co2_mt"], 1.25)

    def test_chart_scaffold_keeps_zero_years_and_peak_alignment(self):
        _, _, payload = partial_case()
        chart = build_hub_load_chart_data(payload[4].iloc[::-1], 1.0)
        self.assertEqual(chart.calendar_year.tolist(), list(range(2025, 2030)))
        self.assertEqual(chart.hub_load_mtpy.tolist(), [0.5, 0.5, 0.25, 0.0, 0.0])
        self.assertEqual(chart.peak_hub_throughput_mtpy.tolist(), [0.5, 0.5, 0.5, 0.0, 0.0])


class EarlyPolicyUITests(unittest.TestCase):
    def test_ui_default_partial_results_and_policy_change_invalidation(self):
        # This checks UI wiring, not the separately tested chart renderer.
        with patch("chart_export.chart_to_svg", return_value="<svg xmlns='http://www.w3.org/2000/svg'/>"), patch("chart_export.chart_to_png", return_value=b"test-png"):
            app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state["sys_params"]["operating_policy"], "early_common_stop")
            app.session_state["sys_params"] = {
                "planning_horizon_y": 5, "start_year": 2025,
                "annual_hub_capacity_mtpy": 1.0, "cumulative_storage_capacity_mt": 1.25,
                "minimum_connection_time_y": 1, "capture_efficiency": 0.5,
                "operating_policy": "early_common_stop",
            }
            app.session_state["plants_df"] = pd.DataFrame([{
                "id": 1, "name": "Source", "co2_flow_mtpy": 1.0,
                "capture_cost_euro_per_t": 10.0, "remaining_life_y": 5,
            }])
            app = app.run()
            button = next(b for b in app.button if b.label == "🚀 Run Lexicographic Optimization")
            app = button.click().run(timeout=30)
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state["run_results"]["summary"].total_captured_co2_mt, 1.25)
            self.assertTrue(any("Common capture stop" in item.value for item in app.info))
            policy = next(item for item in app.selectbox if item.label == "Capture operating policy")
            app = policy.set_value("scheduled_starts").run()
            self.assertFalse(app.exception)
            self.assertIsNone(app.session_state["run_results"])
            self.assertTrue(app.session_state["results_stale"])


if __name__ == "__main__":
    unittest.main()
