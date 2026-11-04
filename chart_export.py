"""Validated SVG serialization shared by all chart download buttons."""

from __future__ import annotations

import io
import xml.etree.ElementTree as ET

import altair as alt


def chart_to_svg(chart: alt.Chart) -> str:
    """Serialize an Altair chart and reject malformed or non-SVG output."""
    stream = io.StringIO()
    chart.save(stream, format="svg")
    svg = stream.getvalue()
    root = ET.fromstring(svg)
    if root.tag.rsplit("}", 1)[-1].lower() != "svg":
        raise ValueError("Chart renderer did not return an SVG document")
    return svg
