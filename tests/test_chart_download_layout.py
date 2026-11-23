from __future__ import annotations

import re
import unittest
import xml.etree.ElementTree as ET

import altair as alt
import pandas as pd

from chart_export import (
    capture_cost_export_axis, chart_to_svg, hub_load_export_chart, storage_export_chart,
)


def fixture(start=2025, horizon=25, count=9):
    years = list(range(start, start + horizon))
    labels = [f'[{i}] Industrial source {i} with a full facility name' for i in range(1, count + 1)]
    active = pd.DataFrame([
        {'plant_id':i, 'plant_label':label, 'calendar_year':year,
         'contribution_to_hub_load_mtpy':1.0}
        for i, label in enumerate(labels, 1) for year in years
    ], columns=['plant_id','plant_label','calendar_year','contribution_to_hub_load_mtpy'])
    yearly = pd.DataFrame({
        'calendar_year':years, 'hub_load_mtpy':[float(count)] * horizon,
        'limit_mtpy':[16.8] * horizon,
        'cumulative_storage_used_mt':[float(count * (i + 1)) for i in range(horizon)],
    })
    scale=alt.Scale(domain=labels, scheme='tableau10')
    return active, yearly, scale


def render(chart):
    return ET.fromstring(chart_to_svg(chart))


def text_positions(root, class_name):
    found=[]
    def visit(node, x=0.0, y=0.0, in_group=False):
        for match in re.finditer(r'translate\(([-\d.e+]+)[ ,]+([-\d.e+]+)\)',node.get('transform','')):
            x+=float(match[1]); y+=float(match[2])
        in_group=in_group or class_name in node.get('class','').split()
        if node.tag.endswith('}text') and in_group:
            found.append((''.join(node.itertext()),x,y))
        for child in node:
            visit(child,x,y,in_group)
    visit(root)
    return found


class ChartDownloadLayoutTests(unittest.TestCase):
    def test_rendered_legend_is_spaced_and_capacity_is_below_the_sources(self):
        active, yearly, scale=fixture()
        svg=render(hub_load_export_chart(active,yearly,scale))
        labels=text_positions(svg,'role-legend-label')
        source_labels=[row for row in labels if row[0].startswith('[')]
        self.assertEqual([r[0] for r in source_labels],active.drop_duplicates('plant_id').plant_label.tolist())
        gaps=[b[2]-a[2] for a,b in zip(source_labels,source_labels[1:])]
        self.assertGreater(min(gaps),30)
        capacity=next(row for row in labels if row[0]=='Capacity 16.8 Mt/y')
        self.assertGreater(capacity[2]-source_labels[-1][2],30)
        self.assertAlmostEqual(capacity[1]-source_labels[-1][1],1,delta=2)

    def test_dashed_limit_starts_at_the_vertical_axis_and_reaches_the_far_edge(self):
        active, yearly, scale=fixture()
        for chart in (hub_load_export_chart(active,yearly,scale,width=720),
                      storage_export_chart(yearly,420,width=720)):
            with self.subTest(chart=chart.title):
                svg=render(chart)
                limit=next(e for e in svg.iter() if e.tag.endswith('}line')
                           and e.get('aria-roledescription')=='rule mark'
                           and e.get('stroke')=='#d62728')
                self.assertTrue(limit.get('transform').startswith('translate(0,'))
                self.assertEqual(float(limit.get('x2')),720)
                self.assertEqual(float(limit.get('y2')),0)
                self.assertTrue(limit.get('stroke-dasharray'))

    def test_rendered_axes_keep_both_horizon_ends_for_changed_parameters(self):
        for start,horizon in ((2025,25),(2032,17),(2029,22),(2100,200),(2045,1)):
            active, yearly, scale=fixture(start,horizon,count=1)
            for chart in (hub_load_export_chart(active,yearly,scale),storage_export_chart(yearly,420)):
                with self.subTest(start=start,horizon=horizon,chart=chart.title):
                    svg=render(chart)
                    ticks=[row[0] for row in text_positions(svg,'role-axis-label')]
                    self.assertIn(str(start),ticks)
                    self.assertIn(str(start+horizon-1),ticks)
                    self.assertLessEqual(len([t for t in ticks if t.isdigit() and len(t)==4]),13)

    def test_cost_units_are_in_the_title_and_ticks_are_numeric(self):
        for maximum,unit in ((9.85e9,'EUR billion'),(4.7e6,'EUR million'),(950,'EUR')):
            with self.subTest(unit=unit):
                chart=alt.Chart(pd.DataFrame({'total_capture_cost_euro':[maximum]})).mark_bar().encode(
                    x=capture_cost_export_axis(maximum),
                ).properties(width=700,height=50)
                svg=render(chart)
                titles=[row[0] for row in text_positions(svg,'role-axis-title')]
                ticks=[row[0] for row in text_positions(svg,'role-axis-label')]
                self.assertIn(f'Capture expenditure ({unit})',titles)
                self.assertTrue(ticks)
                for label in ticks:
                    float(label.replace(',','').replace('−','-'))

    def test_storage_has_a_separate_profile_and_inputs_remain_unchanged(self):
        active,yearly,scale=fixture()
        active_before=active.copy(deep=True)
        yearly_before=yearly.copy(deep=True)
        svg=render(storage_export_chart(yearly,420))
        self.assertTrue(any(e.get('fill')=='#bfd8e3' for e in svg.iter()))
        self.assertTrue(any(e.get('stroke')=='#2e6f96' for e in svg.iter()))
        hub_load_export_chart(active,yearly,scale).to_dict()
        pd.testing.assert_frame_equal(active,active_before)
        pd.testing.assert_frame_equal(yearly,yearly_before)

    def test_zero_capture_still_exports_the_complete_horizon_and_capacity(self):
        active,yearly,scale=fixture(count=0)
        svg=render(hub_load_export_chart(active,yearly,scale))
        texts=[''.join(e.itertext()) for e in svg.iter() if e.tag.endswith('}text')]
        self.assertIn('Capacity 16.8 Mt/y',texts)
        self.assertIn('2025',texts)
        self.assertIn('2049',texts)


if __name__=='__main__':
    unittest.main()
