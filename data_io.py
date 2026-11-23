import dataclasses
import hashlib
import io
import json
import math
import os
import re
import tempfile
import zipfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pandas as pd

from models import Plant, SystemParameters, PlantOptResult, YearlyOptResult, SystemSummaryResult
from validation import (
    SYSTEM_PARAMETER_FIELDS,
    SYSTEM_PARAMETER_OPTIONAL_FIELDS,
    parse_plants,
    parse_scenario_payload,
    parse_system_parameters,
    validate_input_data,
)


_SPREADSHEET_FORMULA_PREFIX = re.compile(r"^[\s\x00-\x1f]*[=+\-@]")


def _reject_json_constant(token: str) -> None:
    raise ValueError(f"Non-finite JSON number is not allowed: {token}")


def parse_scenario_json_bytes(content: bytes) -> Tuple[List[Plant], SystemParameters]:
    try:
        data = json.loads(content.decode("utf-8"), parse_constant=_reject_json_constant)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"Invalid scenario JSON: {exc}") from exc
    return parse_scenario_payload(data)

def load_data_from_json(filepath: str) -> Tuple[List[Plant], SystemParameters]:
    return parse_scenario_json_bytes(Path(filepath).read_bytes())

def print_results(plant_results: List[PlantOptResult], yearly_results: List[YearlyOptResult], summary: SystemSummaryResult):
    print("\n" + "="*80)
    print("PLANT RESULTS:")
    print("="*80)
    for pr in plant_results:
        status = 'Selected' if pr.selected else 'Not Selected'
        print(f"[{pr.plant_id}] {pr.plant_name} | {status}")
        if pr.selected:
            print(f"  -> Start Year: {pr.start_calendar_year} (Index: {pr.start_year_index})")
            print(f"  -> Active Years: {pr.active_years}")
            if getattr(pr, "capture_duration_y", None) is not None:
                print(f"  -> Capture Duration: {pr.capture_duration_y:.3f} years (last capture year: {pr.capture_end_calendar_year})")
            rate_label = "Nominal Annual Captured CO2" if getattr(pr, "capture_duration_y", None) is not None else "Annual Captured CO2"
            print(f"  -> {rate_label}: {pr.annual_captured_co2_mtpy:.3f} Mt/y (Remaining: {pr.annual_residual_co2_mtpy:.3f} Mt/y)")
            print(f"  -> Cumul. Captured CO2: {pr.cumulative_captured_co2_mt:.3f} Mt (Remaining: {pr.cumulative_residual_co2_mt:.3f} Mt)")
            print(f"  -> Total Capture Cost: {pr.total_capture_cost_euro:,.2f} Euro")
        print("-" * 80)

    print("\n" + "="*80)
    print("YEARLY HUB LOAD:")
    print("="*80)
    print(f"{'Year Index':<12} | {'Calendar Year':<15} | {'Hub Load (Mt/y)':<20} | {'Free Capacity (Mt/y)':<20}")
    print("-" * 80)
    for yr in yearly_results:
        print(f"{yr.year_index:<12} | {yr.calendar_year:<15} | {yr.hub_load_mtpy:<20.3f} | {yr.free_capacity_mtpy:<20.3f}")

    print("\n" + "="*80)
    print("SYSTEM SUMMARY:")
    print("="*80)
    print(f"Optimization Status: {summary.optimization_status}")
    print(f"Operating Policy: {getattr(summary, 'operating_policy', 'scheduled_starts')}")
    if getattr(summary, "common_stop_time_y", None) is not None and summary.total_captured_co2_mt > 0:
        print(f"Common Capture Stop: {summary.common_stop_time_y:.3f} years from horizon start (last capture year: {summary.common_stop_calendar_year})")
        print(f"Storage Filled: {summary.storage_filled}")
    if summary.optimization_message:
        print(f"Optimization Note: {summary.optimization_message}")
    print(f"Total Captured CO2: {summary.total_captured_co2_mt:.3f} Mt")
    print(f"Total Capture Cost: {summary.total_capture_cost_euro:,.2f} Euro")
    average = summary.average_capture_cost_euro_per_t
    print(f"Average Capture Cost: {average:.2f} Euro/t" if average is not None else "Average Capture Cost: N/A (no capture)")
    print(f"Storage Used: {summary.storage_used_mt:.3f} Mt")
    print(f"Storage Remaining: {summary.storage_remaining_mt:.3f} Mt")
    print("="*80 + "\n")

def save_results_to_json(
    plant_results: List[PlantOptResult],
    yearly_results: List[YearlyOptResult],
    summary: SystemSummaryResult,
    plant_year_df,
    yearly_expanded_df,
    explanations,
    filepath: str,
    *,
    overwrite: bool = True,
):
    output_data = {
        "system_summary": dataclasses.asdict(summary),
        "plant_results": [dataclasses.asdict(pr) for pr in plant_results],
        "yearly_hub_load": yearly_expanded_df.to_dict(orient="records"),
        "plant_year_contributions": plant_year_df.to_dict(orient="records"),
        "decision_explanations": [dataclasses.asdict(e) for e in explanations]
    }
    
    _write_json_atomic(output_data, filepath, overwrite=overwrite)


def _write_json_atomic(
    payload: object,
    filepath: str | os.PathLike[str],
    *,
    overwrite: bool = True,
) -> None:
    """Write strict JSON with atomic replace or atomic create-if-absent semantics."""
    destination = Path(filepath)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.",
        suffix=".tmp",
        dir=destination.parent,
        text=True,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(payload, stream, indent=2, ensure_ascii=False, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        if overwrite:
            os.replace(temporary, destination)
        else:
            # A same-filesystem hard link is an atomic exclusive publish: it
            # fails with FileExistsError instead of racing a prior exists check.
            try:
                os.link(temporary, destination)
            except FileExistsError:
                raise
            except OSError:
                # FAT32/exFAT and some network shares have no hard links.
                # Exclusive create still refuses to replace an existing file.
                _publish_exclusive_copy(temporary, destination)
            temporary.unlink()
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def _publish_exclusive_copy(source: Path, destination: Path) -> None:
    """Create ``destination`` only if absent and copy the finished ``source``."""
    payload = source.read_bytes()
    try:
        with open(destination, "xb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        raise
    except Exception:
        destination.unlink(missing_ok=True)
        raise


def _canonical_json_value(value: Any) -> Any:
    if dataclasses.is_dataclass(value):
        return _canonical_json_value(dataclasses.asdict(value))
    if isinstance(value, pd.DataFrame):
        return _canonical_json_value(value.to_dict(orient="records"))
    if isinstance(value, Mapping):
        return {str(key): _canonical_json_value(item) for key, item in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [_canonical_json_value(item) for item in value]
    if hasattr(value, "item") and callable(value.item):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Scenario fingerprint cannot contain NaN or Infinity")
    return value


def scenario_fingerprint(system_parameters: object, plants: object) -> str:
    """Hash the complete effective input state without a hand-maintained field list."""
    canonical = _canonical_json_value(
        {"system_parameters": system_parameters, "plants": plants}
    )
    serialized = json.dumps(
        canonical,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()

def load_scenario_from_excel(file_stream) -> Tuple[List[Plant], SystemParameters]:
    try:
        workbook = pd.ExcelFile(file_stream)
        sys_df = pd.read_excel(workbook, sheet_name="SystemParameters")
        expected_headers = ["Parameter", "Value"]
        if list(sys_df.columns) != expected_headers:
            raise ValueError(
                "SystemParameters must contain exactly the columns "
                f"{expected_headers}; received {list(sys_df.columns)}"
            )

        rows_by_parameter: dict[str, list[tuple[int, object]]] = {}
        for dataframe_index, row in sys_df.iterrows():
            excel_row = int(dataframe_index) + 2
            raw_parameter = row["Parameter"]
            if pd.isna(raw_parameter) or not isinstance(raw_parameter, str) or not raw_parameter.strip():
                raise ValueError(f"SystemParameters row {excel_row}: Parameter must not be blank")
            parameter = raw_parameter.strip()
            rows_by_parameter.setdefault(parameter, []).append((excel_row, row["Value"]))

        duplicates = {
            parameter: occurrences
            for parameter, occurrences in rows_by_parameter.items()
            if len(occurrences) > 1
        }
        if duplicates:
            details = []
            for parameter, occurrences in duplicates.items():
                rendered = ", ".join(
                    f"row {row_number}={value!r}" for row_number, value in occurrences
                )
                details.append(f"{parameter}: {rendered}")
            raise ValueError(
                "duplicate SystemParameters are not allowed: " + "; ".join(details)
            )

        actual_parameters = set(rows_by_parameter)
        required_parameters = set(SYSTEM_PARAMETER_FIELDS)
        missing = sorted(required_parameters - actual_parameters)
        unexpected = sorted(actual_parameters - required_parameters - set(SYSTEM_PARAMETER_OPTIONAL_FIELDS))
        if missing or unexpected:
            parts = []
            if missing:
                parts.append("missing: " + ", ".join(missing))
            if unexpected:
                parts.append("unexpected: " + ", ".join(unexpected))
            raise ValueError("invalid SystemParameters keys (" + "; ".join(parts) + ")")

        sys_dict = {
            parameter: occurrences[0][1]
            for parameter, occurrences in rows_by_parameter.items()
        }
        system_parameters = parse_system_parameters(sys_dict, "SystemParameters")
    except Exception as e:
        raise ValueError(f"Error parsing SystemParameters sheet: {e}") from e

    try:
        # Read names as text like the CSV path, so a numeric name such as
        # 2024 is not rejected as "must be a string".
        plants_df = pd.read_excel(workbook, sheet_name="Plants", dtype={"name": str})
        plants = parse_plants(plants_df.to_dict(orient="records"), "Plants rows")
    except Exception as e:
        raise ValueError(f"Error parsing Plants sheet: {e}") from e

    validate_input_data(plants, system_parameters)
    return plants, system_parameters

def load_plants_from_csv(file_stream) -> List[Plant]:
    try:
        plants_df = pd.read_csv(file_stream, float_precision="round_trip", dtype={"name": str})
        return parse_plants(plants_df.to_dict(orient="records"), "CSV rows")
    except Exception as e:
        raise ValueError(f"Error parsing Plants CSV: {e}") from e

def _plant_results_dataframe(plant_results) -> pd.DataFrame:
    """Represent a nested annual profile as JSON text in flat spreadsheet cells."""
    rows = []
    for result in plant_results:
        row = dataclasses.asdict(result)
        profile = row.get("yearly_captured_co2_mt")
        if profile is not None:
            row["yearly_captured_co2_mt"] = json.dumps(
                {str(year): mass for year, mass in profile.items()},
                sort_keys=True, allow_nan=False,
            )
        rows.append(row)
    return pd.DataFrame(rows)


def save_results_to_excel(plant_results, yearly_results, summary, plant_year_df, yearly_expanded_df, explanations, file_stream):
    with pd.ExcelWriter(
        file_stream,
        engine='xlsxwriter',
        engine_kwargs={"options": {"strings_to_formulas": False, "strings_to_urls": False}},
    ) as writer:
        summary_df = pd.DataFrame([dataclasses.asdict(summary)])
        summary_df.to_excel(writer, sheet_name="Summary", index=False)
        
        pr_df = _plant_results_dataframe(plant_results)
        pr_df.to_excel(writer, sheet_name="PlantResults", index=False)
        
        yearly_expanded_df.to_excel(writer, sheet_name="YearlyResults", index=False)
        plant_year_df.to_excel(writer, sheet_name="PlantYearContributions", index=False)
        
        exp_df = pd.DataFrame([dataclasses.asdict(e) for e in explanations])
        exp_df.to_excel(writer, sheet_name="DecisionExplanations", index=False)

def save_results_to_csv_zip(plant_results, yearly_results, summary, plant_year_df, yearly_expanded_df, explanations, file_stream):
    with zipfile.ZipFile(file_stream, 'w', zipfile.ZIP_DEFLATED) as zf:
        summary_df = pd.DataFrame([dataclasses.asdict(summary)])
        zf.writestr('summary.csv', _spreadsheet_safe_dataframe(summary_df).to_csv(index=False))
        
        pr_df = _plant_results_dataframe(plant_results)
        zf.writestr('plant_results.csv', _spreadsheet_safe_dataframe(pr_df).to_csv(index=False))
        
        zf.writestr('yearly_results.csv', _spreadsheet_safe_dataframe(yearly_expanded_df).to_csv(index=False))
        zf.writestr('plant_year_contributions.csv', _spreadsheet_safe_dataframe(plant_year_df).to_csv(index=False))
        
        exp_df = pd.DataFrame([dataclasses.asdict(e) for e in explanations])
        zf.writestr('decision_explanations.csv', _spreadsheet_safe_dataframe(exp_df).to_csv(index=False))


def neutralize_spreadsheet_formula(value: str) -> str:
    """Keep user text inert when a CSV is opened by spreadsheet software."""
    return f"'{value}" if _SPREADSHEET_FORMULA_PREFIX.match(value) else value


def _spreadsheet_safe_dataframe(dataframe: pd.DataFrame) -> pd.DataFrame:
    safe = dataframe.copy()
    for column in safe.columns:
        safe[column] = safe[column].map(
            lambda value: neutralize_spreadsheet_formula(value)
            if isinstance(value, str)
            else value
        )
    return safe

def create_excel_template() -> io.BytesIO:
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        sys_data = {
            "Parameter": [
                "planning_horizon_y", "start_year", "annual_hub_capacity_mtpy", 
                "cumulative_storage_capacity_mt", "minimum_connection_time_y", "capture_efficiency", "operating_policy"
            ],
            "Value": [25, 2025, 50.0, 1000.0, 10, 0.9, "early_common_stop"]
        }
        pd.DataFrame(sys_data).to_excel(writer, sheet_name="SystemParameters", index=False)
        
        plants_data = {
            "id": [1, 2],
            "name": ["Example Plant A", "Example Plant B"],
            "co2_flow_mtpy": [5.0, 3.0],
            "capture_cost_euro_per_t": [45.0, 50.0],
            "remaining_life_y": [20, 15]
        }
        pd.DataFrame(plants_data).to_excel(writer, sheet_name="Plants", index=False)
    output.seek(0)
    return output
