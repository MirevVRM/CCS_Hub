"""Inspect the real AppTest Hub Load chart after a forced late start."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="backslashreplace")


def main() -> None:
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    app.session_state["sys_params"] = {
        "planning_horizon_y": 2,
        "start_year": 2025,
        "annual_hub_capacity_mtpy": 10.0,
        "cumulative_storage_capacity_mt": 4.0,
        "minimum_connection_time_y": 1,
        "capture_efficiency": 1.0,
    }
    app.session_state["plants_df"] = pd.DataFrame(
        [
            {
                "id": 1,
                "name": "Завод late <tag>",
                "co2_flow_mtpy": 4.0,
                "capture_cost_euro_per_t": 2.0,
                "remaining_life_y": 2,
            }
        ]
    )
    app = app.run()
    button = next(
        item for item in app.button if item.label == "🚀 Run Lexicographic Optimization"
    )
    app = button.click().run(timeout=60)
    charts = app.get("arrow_vega_lite_chart") + app.get("vega_lite_chart")
    observed = []

    def collect_domains(value):
        domains = []
        if isinstance(value, dict):
            scale = value.get("scale")
            if isinstance(scale, dict) and isinstance(scale.get("domain"), list):
                domains.append(scale["domain"])
            for child in value.values():
                domains.extend(collect_domains(child))
        elif isinstance(value, list):
            for child in value:
                domains.extend(collect_domains(child))
        return domains

    for chart in charts:
        spec_text = getattr(chart.proto, "spec", "")
        try:
            spec = json.loads(spec_text)
        except (TypeError, json.JSONDecodeError):
            continue
        if spec.get("title") == "Hub Load Contributions by Plant (Stacked)":
            datasets = spec.get("datasets", {})
            years = sorted(
                {
                    int(row["calendar_year"])
                    for rows in datasets.values()
                    for row in rows
                    if "calendar_year" in row
                }
            )
            limits = sorted(
                {
                    float(row["limit_mtpy"])
                    for rows in datasets.values()
                    for row in rows
                    if "limit_mtpy" in row
                }
            )
            observed.append(
                {
                    "years": years,
                    "limits": limits,
                    "contains_unicode_name": "Завод late <tag>" in spec_text,
                    "spec_length": len(spec_text),
                    "scale_domains": collect_domains(spec),
                    "proto_fields": [field.name for field, _ in chart.proto.ListFields()],
                    "proto_dataset_count": len(getattr(chart.proto, "datasets", [])),
                    "proto_datasets": [
                        {
                            "fields": [field.name for field, _ in dataset.ListFields()],
                            "name": getattr(dataset, "name", None),
                            "data_fields": [
                                field.name
                                for field, _ in getattr(dataset, "data").ListFields()
                            ],
                            "data_length": len(
                                getattr(getattr(dataset, "data"), "data", b"")
                            ),
                        }
                        for dataset in getattr(chart.proto, "datasets", [])
                    ],
                }
            )
    print(
        "R2-INDEP-HUB-CHART",
        {
            "exceptions": [item.message for item in app.exception],
            "errors": [item.value for item in app.error],
            "matching_charts": observed,
            "download_buttons": [
                getattr(item, "label", None) for item in app.get("download_button")
            ],
        },
    )


if __name__ == "__main__":
    main()
