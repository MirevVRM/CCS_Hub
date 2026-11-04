"""Validated SVG and PNG serialization shared by all chart download buttons."""

from __future__ import annotations

import io
import struct
import xml.etree.ElementTree as ET

import altair as alt

# Print resolution for raster exports (journals and Word usually ask for 300).
PNG_EXPORT_DPI = 300
# Vega sizes are CSS pixels; Word and browsers place an SVG at 96 px per inch.
# Rendering at this scale gives the PNG the same physical size as the SVG.
CSS_PIXELS_PER_INCH = 96
# vl-convert treats one Vega pixel as 1/72 inch when it applies ``ppi``.
_VL_CONVERT_BASE_PPI = 72

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def chart_to_svg(chart: alt.Chart) -> str:
    """Serialize an Altair chart and reject malformed or non-SVG output."""
    stream = io.StringIO()
    chart.save(stream, format="svg")
    svg = stream.getvalue()
    root = ET.fromstring(svg)
    if root.tag.rsplit("}", 1)[-1].lower() != "svg":
        raise ValueError("Chart renderer did not return an SVG document")
    return svg


def chart_to_png(chart: alt.Chart, dpi: int = PNG_EXPORT_DPI) -> bytes:
    """Render a print-resolution PNG with the same physical size as the SVG.

    The pixel size is ``CSS width × dpi / 96`` and the file carries ``dpi``
    in its pHYs header, so Word inserts it at the SVG's size but sharp.
    """
    stream = io.BytesIO()
    chart.save(
        stream,
        format="png",
        ppi=dpi,
        scale_factor=_VL_CONVERT_BASE_PPI / CSS_PIXELS_PER_INCH,
    )
    png = stream.getvalue()
    if not png.startswith(_PNG_SIGNATURE):
        raise ValueError("Chart renderer did not return a PNG image")
    if png_dpi(png) != dpi:
        raise ValueError(f"PNG export does not carry {dpi} dpi metadata")
    return png


def png_dpi(png: bytes) -> float | None:
    """Return the horizontal DPI stored in a PNG pHYs chunk, if any."""
    index = png.find(b"pHYs")
    if index < 0:
        return None
    pixels_per_unit, _, unit = struct.unpack(">IIB", png[index + 4 : index + 13])
    if unit != 1:  # 1 = metre
        return None
    return round(pixels_per_unit * 0.0254)
