from __future__ import annotations

import csv
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from openpyxl import load_workbook

from analytics import build_result_analytics
from data_io import save_results_to_csv_zip, save_results_to_excel, save_results_to_json
from models import Plant, SystemParameters
from optimizer import generate_results, prepare_model_data, solve_optimization


class AnalyticsAndExportTests(unittest.TestCase):
    def solve_late_start(self, name="Plant"):
        source = Plant(1, name, 1.0, 10.0, 3, 3.0)
        system = SystemParameters(3, 2025, 10.0, 1.0, 1, 0.5)
        model = prepare_model_data([source], system)
        outcome = solve_optimization(model)
        self.assertTrue(outcome.succeeded, outcome.diagnostics)
        results = generate_results(model, outcome.solution)
        return model, results, build_result_analytics(model, *results)

    def test_preconnection_emissions_remain_in_analytics(self):
        _, results, analytics = self.solve_late_start()
        plant_result = results[0][0]
        plant_year_df = analytics[3]
        first_year = plant_year_df.loc[plant_year_df["calendar_year"] == 2025].iloc[0]
        self.assertEqual(plant_result.start_calendar_year, 2026)
        self.assertEqual(first_year["generated_co2_mtpy"], 1.0)
        self.assertEqual(first_year["captured_co2_mtpy"], 0.0)
        self.assertEqual(first_year["residual_co2_mtpy"], 1.0)
        self.assertEqual(plant_result.cumulative_residual_co2_mt, 2.0)

    def test_csv_and_xlsx_formula_prefixes_are_inert(self):
        dangerous_names = [
            "=1+1",
            '=HYPERLINK("file:///C:/Windows/win.ini","click")',
            "+SUM(1,1)",
            "-1+2",
            "@SUM(1,1)",
            " \t=1+1",
        ]
        for dangerous_name in dangerous_names:
            with self.subTest(name=dangerous_name):
                _, _, payload = self.solve_late_start(dangerous_name)
                xlsx = io.BytesIO()
                save_results_to_excel(*payload, xlsx)
                xlsx.seek(0)
                workbook = load_workbook(xlsx, data_only=False)
                sheet = workbook["PlantResults"]
                headers = [cell.value for cell in sheet[1]]
                cell = sheet.cell(2, headers.index("plant_name") + 1)
                self.assertEqual(cell.data_type, "s")
                self.assertEqual(cell.value, dangerous_name.strip())

                archive = io.BytesIO()
                save_results_to_csv_zip(*payload, archive)
                archive.seek(0)
                with zipfile.ZipFile(archive) as zipped:
                    text = zipped.read("plant_results.csv").decode("utf-8")
                exported_name = list(csv.DictReader(io.StringIO(text)))[0]["plant_name"]
                self.assertTrue(exported_name.startswith("'"), exported_name)
                self.assertEqual(payload[0][0].plant_name, dangerous_name.strip())

    def test_json_export_rejects_nonfinite_data_without_destination(self):
        _, _, payload = self.solve_late_start()
        payload[4].loc[0, "hub_load_mtpy"] = float("nan")
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "results.json"
            with self.assertRaises(ValueError):
                save_results_to_json(*payload, str(destination))
            self.assertFalse(destination.exists())

    def test_json_export_is_rfc_compliant(self):
        _, _, payload = self.solve_late_start("Юникод")
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "results.json"
            save_results_to_json(*payload, str(destination))
            parsed = json.loads(
                destination.read_text(encoding="utf-8"),
                parse_constant=lambda token: self.fail(f"non-standard token: {token}"),
            )
            self.assertEqual(parsed["plant_results"][0]["plant_name"], "Юникод")


if __name__ == "__main__":
    unittest.main()
