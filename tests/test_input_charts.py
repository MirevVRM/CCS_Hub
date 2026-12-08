import unittest
import xml.etree.ElementTree as ET

import pandas as pd

from chart_export import chart_to_svg
from input_charts import _treemap_boxes, source_input_charts


class SourceInputChartTests(unittest.TestCase):
    def test_treemap_preserves_flow_areas_without_overlapping_sources(self):
        for flows in ([2], [4, 4, 1], [100000, 1, 1e-9, 1e-9]):
            boxes = _treemap_boxes(flows, 1)
            self.assertEqual(len(boxes), len(flows))
            for i, (x, y, width, height) in enumerate(boxes):
                self.assertAlmostEqual(width * height / (flows[i] / sum(flows)), 1)
                self.assertGreaterEqual(min(x, y), -1e-12)
                self.assertLessEqual(max(x + width, y + height), 1 + 1e-12)
                for ox, oy, ow, oh in boxes[:i]:
                    overlap_x = max(0, min(x + width, ox + ow) - max(x, ox))
                    overlap_y = max(0, min(y + height, oy + oh) - max(y, oy))
                    self.assertLessEqual(overlap_x * overlap_y, 1e-12)

    def test_export_identifies_every_candidate_and_labels_costs_independently_of_area(self):
        plants = pd.DataFrame([
            {"id": 2, "name": "Plant", "co2_flow_mtpy": 0.001, "capture_cost_euro_per_t": 12.34},
            {"id": 1, "name": "Plant", "co2_flow_mtpy": 2.0, "capture_cost_euro_per_t": 201.25},
        ])
        before = plants.copy()
        flow, costs = source_input_charts(plants, ["#80b1d3", "#b3de69"])
        for chart in (flow, costs):
            marks = ET.fromstring(chart_to_svg(chart))
            tooltips = [el.get("aria-label", "") for el in marks.iter()
                        if el.get("aria-roledescription") == "rect mark"]
            self.assertEqual(len(tooltips), 2)
            for source in ("[1] Plant", "[2] Plant"):
                self.assertTrue(any("Source: " + source + ";" in tip for tip in tooltips))
        tiles = costs.layer[0].data
        self.assertEqual((tiles.right - tiles.left).nunique(), 1)
        self.assertEqual((tiles.bottom - tiles.top).nunique(), 1)
        text = {node.text for node in marks.iter() if node.tag.endswith("}text")}
        self.assertTrue({"12.34", "201.25"} <= text)
        pd.testing.assert_frame_equal(plants, before)
