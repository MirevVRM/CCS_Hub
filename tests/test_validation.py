from __future__ import annotations

import io
import json
import unittest

import pandas as pd

from data_io import (
    load_plants_from_csv,
    load_scenario_from_excel,
    parse_scenario_json_bytes,
    scenario_fingerprint,
)
from validation import (
    MAX_PLANNING_HORIZON_Y,
    parse_plant,
    parse_system_parameters,
)


def valid_system(**overrides):
    values = {
        "planning_horizon_y": 3,
        "start_year": 2025,
        "annual_hub_capacity_mtpy": 10.0,
        "cumulative_storage_capacity_mt": 100.0,
        "minimum_connection_time_y": 1,
        "capture_efficiency": 0.9,
    }
    values.update(overrides)
    return values


def valid_plant(**overrides):
    values = {
        "id": 1,
        "name": "Plant",
        "co2_flow_mtpy": 1.0,
        "capture_cost_euro_per_t": 20.0,
        "remaining_life_y": 3,
        "max_co2_mt": 3.0,
    }
    values.update(overrides)
    return values


class ValidationTests(unittest.TestCase):
    def test_integer_field_matrix(self):
        valid = [1, 10, float(MAX_PLANNING_HORIZON_Y)]
        invalid = [
            0,
            -1,
            MAX_PLANNING_HORIZON_Y + 1,
            True,
            False,
            float("nan"),
            float("inf"),
            float("-inf"),
            None,
            "1",
            "arbitrary",
            1.5,
            [],
            {},
        ]
        for value in valid:
            with self.subTest(valid=value):
                parsed = parse_system_parameters(valid_system(planning_horizon_y=value))
                self.assertEqual(parsed.planning_horizon_y, int(value))
        for value in invalid:
            with self.subTest(invalid=value):
                with self.assertRaises(ValueError):
                    parse_system_parameters(valid_system(planning_horizon_y=value))

    def test_real_field_matrix(self):
        valid = [1, 1.5, 1e-6, 0.0]
        invalid = [
            True,
            False,
            float("nan"),
            float("inf"),
            float("-inf"),
            None,
            "1.5",
            "arbitrary",
            [],
            {},
        ]
        for value in valid:
            with self.subTest(valid=value):
                if value == 0.0:
                    with self.assertRaises(ValueError):
                        parse_plant(valid_plant(co2_flow_mtpy=value))
                else:
                    parsed = parse_plant(
                        valid_plant(
                            co2_flow_mtpy=value,
                            max_co2_mt=value * 3,
                        )
                    )
                    self.assertEqual(parsed.co2_flow_mtpy, float(value))
        for value in invalid:
            with self.subTest(invalid=value):
                with self.assertRaises(ValueError):
                    parse_plant(valid_plant(co2_flow_mtpy=value))

    def test_none_and_nonfinite_optional_max_are_rejected(self):
        for value in [None, float("nan"), float("inf"), float("-inf"), True, "3"]:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    parse_plant(valid_plant(max_co2_mt=value))

    def test_name_is_trimmed_and_blank_or_non_string_is_rejected(self):
        self.assertEqual(parse_plant(valid_plant(name="  Plant A  ")).name, "Plant A")
        for value in ["", "   ", None, True, [], {}]:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    parse_plant(valid_plant(name=value))

    def test_excel_and_csv_do_not_truncate_fractional_integers(self):
        excel = io.BytesIO()
        with pd.ExcelWriter(excel, engine="xlsxwriter") as writer:
            pd.DataFrame(
                {
                    "Parameter": list(valid_system()),
                    "Value": list(valid_system().values()),
                }
            ).to_excel(writer, sheet_name="SystemParameters", index=False)
            pd.DataFrame([valid_plant(id=1.9)]).to_excel(writer, sheet_name="Plants", index=False)
        excel.seek(0)
        with self.assertRaisesRegex(ValueError, "finite integer"):
            load_scenario_from_excel(excel)

        csv_data = io.BytesIO(
            b"id,name,co2_flow_mtpy,capture_cost_euro_per_t,remaining_life_y\n"
            b"1.9,Plant,1,2,3\n"
        )
        with self.assertRaisesRegex(ValueError, "finite integer"):
            load_plants_from_csv(csv_data)

    def test_blank_imported_name_is_rejected_with_row_context(self):
        csv_data = io.BytesIO(
            b"id,name,co2_flow_mtpy,capture_cost_euro_per_t,remaining_life_y\n"
            b"1,,1,2,3\n"
        )
        with self.assertRaisesRegex(ValueError, r"CSV rows\[1\]\.name"):
            load_plants_from_csv(csv_data)

    def test_partial_and_nonfinite_json_are_rejected(self):
        partial = json.dumps(
            {"system_parameters": {"planning_horizon_y": 3}, "plants": []}
        ).encode()
        with self.assertRaisesRegex(ValueError, "missing required"):
            parse_scenario_json_bytes(partial)
        with self.assertRaisesRegex(ValueError, "Non-finite JSON"):
            parse_scenario_json_bytes(
                b'{"system_parameters":{"planning_horizon_y":NaN},"plants":[]}'
            )

    def test_fingerprint_covers_complete_input_and_is_order_stable(self):
        system = valid_system()
        plants = [valid_plant()]
        baseline = scenario_fingerprint(system, plants)
        reordered = scenario_fingerprint(dict(reversed(list(system.items()))), plants)
        self.assertEqual(baseline, reordered)
        for changed in [
            ({**system, "capture_efficiency": 0.8}, plants),
            (system, [{**plants[0], "capture_cost_euro_per_t": 21.0}]),
            (system, [{**plants[0], "future_field": "included"}]),
        ]:
            with self.subTest(changed=changed):
                self.assertNotEqual(baseline, scenario_fingerprint(*changed))


if __name__ == "__main__":
    unittest.main()
