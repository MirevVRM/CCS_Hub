from __future__ import annotations

import unittest
import xml.etree.ElementTree as ET

import altair as alt
import pandas as pd

from chart_export import chart_to_svg


class SvgExportTests(unittest.TestCase):
    def assert_valid_svg(self, chart: alt.Chart) -> None:
        svg = chart_to_svg(chart)
        root = ET.fromstring(svg)
        self.assertEqual(root.tag.rsplit("}", 1)[-1], "svg")
        self.assertGreater(len(svg), 500)

    def test_svg_handles_empty_single_large_and_unicode_portfolios(self):
        portfolios = [
            pd.DataFrame({"plant": pd.Series(dtype=str), "captured": pd.Series(dtype=float)}),
            pd.DataFrame({"plant": ["Один завод"], "captured": [1.0]}),
            pd.DataFrame(
                {
                    "plant": [f"[{index}] Завод <&> " + "Д" * 80 for index in range(60)],
                    "captured": [float(index % 17) for index in range(60)],
                }
            ),
        ]
        for portfolio in portfolios:
            with self.subTest(rows=len(portfolio)):
                chart = alt.Chart(portfolio).mark_bar().encode(
                    x=alt.X("captured:Q"),
                    y=alt.Y("plant:N"),
                )
                self.assert_valid_svg(chart)

    def test_svg_handles_large_and_negative_numeric_domains(self):
        data = pd.DataFrame(
            {
                "year": [2025, 2026, 2027],
                "value": [-1e12, 0.0, 1e15],
            }
        )
        chart = alt.Chart(data).mark_line(point=True).encode(
            x=alt.X("year:O"),
            y=alt.Y("value:Q"),
        )
        self.assert_valid_svg(chart)


if __name__ == "__main__":
    unittest.main()
