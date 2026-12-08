"""Publication charts of the candidate sources, before a connection schedule is chosen."""

from __future__ import annotations

import math
import textwrap

import altair as alt
import pandas as pd


def _treemap_boxes(flows, side):
    """Squarify descending flows into a square. Keep even the smallest source."""
    # Suffix sums avoid losing the remaining area when successive flows differ greatly.
    tail = [0.0] * (len(flows) + 1)
    for i in reversed(range(len(flows))):
        tail[i] = tail[i + 1] + flows[i]
    factor = side * side / tail[0]
    left = bottom = 0.0
    width = height = side
    start = 0
    boxes = []
    while start < len(flows):
        short = min(width, height)
        first = flows[start] * factor
        area = first
        end = start + 1
        worst = max(short * short / first, first / (short * short))
        while end < len(flows):
            last = flows[end] * factor
            combined = area + last
            ratio = max(short * short * first / combined**2, combined**2 / (short * short * last))
            if ratio > worst:
                break
            area, worst = combined, ratio
            end += 1
        strip = area / short
        vertical = width >= height
        offset = 0.0
        for flow in flows[start:end]:
            length = flow * factor / strip
            if vertical:
                boxes.append((left, side - bottom - offset - length, strip, length))
            else:
                boxes.append((left + offset, side - bottom - strip, length, strip))
            offset += length
        remaining = tail[end] * factor / short
        if vertical:
            left += strip
            width = remaining
        else:
            bottom += strip
            height = remaining
        start = end
    return boxes


def _tile_chart(rows, boxes, width, height, color, *, costs):
    tiles = []
    labels = []
    for row, (x, y, w, h) in zip(rows, boxes):
        gap = min(2 if costs else 0, w / 4, h / 4)
        tiles.append(dict(row, left=x + gap, right=x + w - gap, top=y + gap, bottom=y + h - gap))
        # Small treemap cells keep their true area. The legend and tooltip identify the source.
        if (not costs and row["share"] < 0.02) or min(w, h) < 32:
            continue
        if costs:
            cost = row["capture_cost_euro_per_t"]
            values = [f"{cost:.2f}" if cost >= 0.01 else "<0.01"]
        else:
            flow = row["co2_flow_mtpy"]
            values = [f"{flow:.3f} Mt/y" if flow >= 0.001 else "<0.001 Mt/y", f"{row['share']:.2%}"]
        for size, name in ((18, row["source"]), (16, row["source"]), (14, row["source"]),
                           (12, row["source"]), (12, f"[{row['id']}]")):
            chars = max(1, int((w - 10) / (size * 0.63)))
            names = textwrap.wrap(name, chars, break_long_words=False)
            lines = names + values
            leading = size * 1.22
            gap_y = 7 if costs else 2
            if len(lines) * leading + gap_y + 6 > h or any(len(line) > chars for line in lines):
                continue
            first_y = y + h / 2 - ((len(lines) - 1) * leading + gap_y) / 2
            for i, line in enumerate(lines):
                is_name = i < len(names)
                labels.append(dict(x=x + w / 2, y=first_y + i * leading + (0 if is_name else gap_y),
                                   text=line, size=size, name=is_name))
            break

    def x_axis(field):
        return alt.X(field, axis=None, scale=alt.Scale(domain=[0, width], nice=False))

    def y_axis(field):
        return alt.Y(field, axis=None, scale=alt.Scale(domain=[0, height], nice=False, reverse=True))

    tooltips = [alt.Tooltip("source:N", title="Source"),
                alt.Tooltip("capture_cost_euro_per_t:Q", title="Unit capture cost (EUR/t)", format=".2f")]
    if not costs:
        tooltips = [tooltips[0], alt.Tooltip("co2_flow_mtpy:Q", title="Pre-capture CO₂ (Mt/y)", format=".3f"),
                    alt.Tooltip("share:Q", title="Share", format=".2%")]
    rectangles = alt.Chart(pd.DataFrame(tiles)).mark_rect(stroke="#fff", strokeWidth=0.6).encode(
        x=x_axis("left:Q"), x2="right:Q", y=y_axis("top:Q"), y2="bottom:Q",
        color=color, tooltip=tooltips,
    )
    texts = alt.Chart(pd.DataFrame(labels, columns=["x", "y", "text", "size", "name"])).encode(
        x=x_axis("x:Q"), y=y_axis("y:Q"), text="text:N",
        size=alt.Size("size:Q", scale=None, legend=None),
    )
    names = texts.transform_filter(alt.datum.name).mark_text(fontWeight="bold", color="black")
    numbers = texts.transform_filter(~alt.datum.name).mark_text(color="black")
    return (rectangles + names + numbers).properties(width=width, height=height)


def source_input_charts(plants: pd.DataFrame, palette: list[str]):
    """Build both charts from the same validated inputs and flow-ranked source colors."""
    ranked = plants.sort_values(["co2_flow_mtpy", "id"], ascending=[False, True]).copy()
    if ranked.empty:
        raise ValueError("At least one source is required for input charts.")
    ranked["source"] = ranked["name"]
    if not ranked["name"].is_unique:
        ranked["source"] = "[" + ranked["id"].astype(str) + "] " + ranked["name"]
    flows = ranked["co2_flow_mtpy"].tolist()
    ranked["share"] = ranked["co2_flow_mtpy"] / math.fsum(flows)
    rows = ranked.to_dict(orient="records")
    side = 540
    legend = alt.Legend(
        title="Source", rowPadding=max(4, min(48, (side - 32) // len(rows) - 17)), labelLimit=380
    ) if len(rows) <= 30 else None
    sources = alt.Color("source:N", legend=legend, scale=alt.Scale(domain=ranked.source.tolist(), range=palette))
    flow_chart = _tile_chart(rows, _treemap_boxes(flows, side), side, side, sources, costs=False)

    columns = math.ceil(math.sqrt(len(rows)))
    if len(rows) % columns and len(rows) % (columns + 1) == 0:
        columns += 1
    cell = min(150, 810 / columns)
    height = math.ceil(len(rows) / columns) * cell
    grid = [(i % columns * cell, i // columns * cell, cell, cell) for i in range(len(rows))]
    costs = ranked["capture_cost_euro_per_t"]
    # Both article cases share a color scale. Extend its ends for other scenarios.
    cost_color = alt.Color("capture_cost_euro_per_t:Q",
        scale=alt.Scale(domain=[min(14, costs.min()), 30, 80, max(130, costs.max())],
                        range=["#ffffff", "#fff7ec", "#fdae61", "#d84a28"], nice=False),
        legend=alt.Legend(title="EUR/t CO₂", gradientLength=min(320, round(height * 0.8))),
    )
    cost_chart = _tile_chart(rows, grid, columns * cell, height, cost_color, costs=True)
    return flow_chart, cost_chart
