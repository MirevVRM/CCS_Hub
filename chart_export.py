"""Validated SVG and PNG serialization shared by all chart download buttons."""

from __future__ import annotations

import io
import struct
import xml.etree.ElementTree as ET

import altair as alt
import pandas as pd

# Print resolution for raster exports (journals and Word usually ask for 300).
PNG_EXPORT_DPI = 300
# Vega sizes are CSS pixels; Word and browsers place an SVG at 96 px per inch.
# Rendering at this scale gives the PNG the same physical size as the SVG.
CSS_PIXELS_PER_INCH = 96
# vl-convert treats one Vega pixel as 1/72 inch when it applies ``ppi``.
_VL_CONVERT_BASE_PPI = 72

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _year_ticks(years: list[int], width: int) -> list[int]:
    """Keep both horizon ends and leave space between annual tick labels."""
    first, last = years[0], years[-1]
    if first == last:
        return [first]
    target_step = (last - first) / max(1, width // 80)
    magnitude = 1
    while 5 * magnitude < target_step:
        magnitude *= 10
    step = next(factor * magnitude for factor in (1, 2, 5, 10)
                if factor * magnitude >= target_step)
    # Drop a nearby interior tick rather than letting Vega hide an endpoint.
    interior = [year for year in years if year % step == 0
                and year - first >= step / 2 and last - year >= step / 2]
    return [first, *interior, last]


def hub_load_export_chart(
    active_plants: pd.DataFrame,
    timeline: pd.DataFrame,
    plant_color_scale: alt.Scale,
    *,
    width: int = 900,
    height: int = 450,
    load_axis_title: str = 'Hub Load (Mt/y)',
) -> alt.LayerChart:
    """Build the document version with a spaced legend and full-width limit."""
    years = sorted(int(year) for year in timeline['calendar_year'].unique())
    labels = (
        active_plants.sort_values('plant_id')['plant_label']
        .drop_duplicates().tolist()
    )
    height = max(height, 24 * max(0, len(labels) - 1) + 90)
    # Spread source labels down the right side, reserving the bottom for
    # the capacity key. Explicit positions prevent Vega packing both keys.
    legend_step = (height - 75) / max(1, len(labels) - 1)
    plant_legend = alt.Legend(
        title=None, orient='none', legendX=width + 22, legendY=0,
        rowPadding=max(6, legend_step - 16), labelFontSize=14,
        labelLimit=1000, symbolSize=160, padding=0,
    ) if labels else None
    if plant_legend is not None:
        plant_legend.values = labels
    x = alt.X(
        'calendar_year:O', title='Calendar Year',
        axis=alt.Axis(values=_year_ticks(years, width), labelAngle=0, labelOverlap=False),
        scale=alt.Scale(domain=years, paddingInner=0.04, paddingOuter=0),
    )
    scaffold = alt.Chart(timeline).mark_bar(opacity=0).encode(
        x=x, y=alt.Y('hub_load_mtpy:Q', title=load_axis_title),
    )
    bars = alt.Chart(active_plants).mark_bar().encode(
        x=x,
        y=alt.Y('contribution_to_hub_load_mtpy:Q', title=load_axis_title),
        color=alt.Color('plant_label:N', scale=plant_color_scale, legend=plant_legend),
        order=alt.Order('plant_id:Q', sort='ascending'),
    )
    capacity = float(timeline['limit_mtpy'].iloc[0])
    capacity_label = f'Capacity {capacity:g} Mt/y'
    limit_data = pd.DataFrame({'limit': [capacity], 'capacity_label': [capacity_label]})
    # Pixel endpoints start the first dash at the vertical axis. A line
    # through year centres leaves a half-column gap at either end.
    limit = alt.Chart(limit_data).mark_rule(color='#d62728', strokeWidth=1.6).encode(
        x=alt.value(0), x2=alt.value(width), y='limit:Q',
        strokeDash=alt.StrokeDash(
            'capacity_label:N',
            scale=alt.Scale(domain=[capacity_label], range=[[6, 4]]),
            legend=alt.Legend(
                title=None, orient='none', legendX=width + 22,
                legendY=height - 20, symbolType='stroke',
                symbolStrokeColor='#d62728', labelFontSize=14,
                labelLimit=1000, padding=0,
            ),
        ),
    )
    return (scaffold + bars + limit).properties(
        title='Hub Load Contributions by Plant (Stacked)', width=width, height=height,
    )


def storage_export_chart(
    yearly: pd.DataFrame,
    capacity_mt: float,
    *,
    width: int = 900,
    height: int = 450,
) -> alt.LayerChart:
    """Build a continuous filled profile with a distinct blue boundary."""
    data = yearly.sort_values('calendar_year').copy()
    years = [int(year) for year in data['calendar_year']]
    domain = [years[0], years[-1]]
    if len(years) == 1:
        domain = [years[0] - 0.5, years[0] + 0.5]
    x = alt.X(
        'calendar_year:Q', title='Calendar Year',
        scale=alt.Scale(domain=domain, zero=False, nice=False),
        axis=alt.Axis(values=_year_ticks(years, width), format='d', labelAngle=0,
                      labelOverlap=False, labelFlush=True, grid=False),
    )
    base = alt.Chart(data).encode(
        x=x, y=alt.Y('cumulative_storage_used_mt:Q', title='Cumulative Storage (Mt)'),
    )
    area = base.mark_area(color='#bfd8e3', opacity=1, interpolate='linear')
    boundary = base.mark_line(color='#2e6f96', strokeWidth=2, interpolate='linear')
    capacity_data = pd.DataFrame({
        'limit': [float(capacity_mt)], 'calendar_year': [years[0]],
        'text': [f'Scenario capacity {capacity_mt:g} Mt'],
    })
    limit = alt.Chart(capacity_data).mark_rule(
        color='#d62728', strokeWidth=1.6, strokeDash=[6, 4],
    ).encode(x=alt.value(0), x2=alt.value(width), y='limit:Q')
    limit_label = alt.Chart(capacity_data).mark_text(
        align='left', baseline='bottom', dx=7, dy=-7,
        color='#d62728', size=14,
    ).encode(x=x, y='limit:Q', text='text:N')
    final = data.iloc[[-1]].copy()
    final['text'] = final['cumulative_storage_used_mt'].map(lambda value: f'{value:.3f} Mt')
    used_label = alt.Chart(final).mark_text(
        align='right', baseline='bottom', dx=-7, dy=-10,
        color='#000000', size=14,
    ).encode(x=x, y='cumulative_storage_used_mt:Q', text='text:N')
    return (area + boundary + limit + limit_label + used_label).properties(
        title='Cumulative Storage Used vs. Capacity', width=width, height=height,
    )


def capture_cost_export_axis(maximum_cost_euro: float) -> alt.X:
    """Put the currency scale in the axis title, leaving numeric tick labels."""
    if maximum_cost_euro >= 1e9:
        divisor, unit = 1e9, 'EUR billion'
    elif maximum_cost_euro >= 1e6:
        divisor, unit = 1e6, 'EUR million'
    else:
        divisor, unit = 1, 'EUR'
    return alt.X(
        'total_capture_cost_euro:Q', title=f'Capture expenditure ({unit})',
        scale=alt.Scale(domain=[0, maximum_cost_euro * 1.30]),
        axis=alt.Axis(labelExpr=f"format(datum.value / {divisor:g}, ',~g')", tickCount=5),
    )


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
