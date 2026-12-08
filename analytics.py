"""Single source of truth for result tables used by CLI, UI, and exports."""

from __future__ import annotations

from dataclasses import asdict
from decimal import Decimal, localcontext
from fractions import Fraction
from typing import List, Tuple

import pandas as pd

from early_deployment import evaluate_result_schedule
from explainer import DecisionExplanation, generate_explanations
from models import PlantOptResult, SystemSummaryResult, YearlyOptResult
from optimizer import ModelData


def build_hub_load_chart_data(
    yearly_df: pd.DataFrame,
    annual_capacity_mtpy: float,
) -> pd.DataFrame:
    """Return one explicit Hub Load row per model year, including zero years."""
    required = {"calendar_year", "hub_load_mtpy"}
    missing = sorted(required - set(yearly_df.columns))
    if missing:
        raise ValueError(f"Hub Load chart data is missing columns: {', '.join(missing)}")
    columns = ["calendar_year", "hub_load_mtpy"]
    if "peak_hub_throughput_mtpy" in yearly_df:
        columns.append("peak_hub_throughput_mtpy")
    chart_data = yearly_df.loc[:, columns].copy()
    if chart_data["calendar_year"].duplicated().any():
        raise ValueError("Hub Load chart data must contain exactly one row per model year")
    chart_data = chart_data.sort_values("calendar_year").reset_index(drop=True)
    chart_data["hub_load_mtpy"] = chart_data["hub_load_mtpy"].fillna(0.0)
    chart_data["limit_mtpy"] = float(annual_capacity_mtpy)
    return chart_data


def build_result_analytics(
    model_data: ModelData,
    plant_results: List[PlantOptResult],
    yearly_results: List[YearlyOptResult],
    summary: SystemSummaryResult,
) -> Tuple[
    List[PlantOptResult],
    List[YearlyOptResult],
    SystemSummaryResult,
    pd.DataFrame,
    pd.DataFrame,
    List[DecisionExplanation],
]:
    yearly_df = pd.DataFrame([asdict(result) for result in yearly_results])
    common_stop = getattr(model_data.sys, "operating_policy", "scheduled_starts") == "early_common_stop"
    # Accumulate exactly: a float cumsum left +/-1e-9 Mt noise, so a full
    # storage showed a small positive remainder here but a negative one in
    # the summary.
    storage_limit = Decimal(str(model_data.sys.cumulative_storage_capacity_mt))
    cumulative_used: list[float] = []
    storage_remaining: list[float] = []
    early_schedule = evaluate_result_schedule(model_data, plant_results) if common_stop else None
    if common_stop:
        for year in yearly_results:
            used = getattr(year, "cumulative_storage_used_mt", None)
            remaining = getattr(year, "storage_remaining_mt", None)
            if used is None or remaining is None:
                raise ValueError("Common-stop results require the canonical yearly storage profile")
            cumulative_used.append(float(used))
            storage_remaining.append(float(remaining))
    else:
        with localcontext() as context:
            context.prec = 100
            used = Decimal(0)
            for year in yearly_results:
                for result in plant_results:
                    if (
                        result.selected
                        and result.start_year_index is not None
                        and result.start_year_index
                        <= year.year_index
                        < result.start_year_index + result.active_years
                    ):
                        used += model_data.captured_co2_mtpy_decimal[result.plant_id]
                cumulative_used.append(float(used))
                storage_remaining.append(float(max(storage_limit - used, Decimal(0))))
    yearly_df["cumulative_storage_used_mt"] = cumulative_used
    yearly_df["storage_remaining_mt"] = storage_remaining

    source_by_id = {plant.id: plant for plant in model_data.plants}
    flat_rows = []
    for result in plant_results:
        source = source_by_id[result.plant_id]
        cumulative_captured = 0
        capture_profile = getattr(result, "yearly_captured_co2_mt", None)
        if common_stop and capture_profile is None:
            raise ValueError("Common-stop plant results require a yearly capture profile")
        if common_stop:
            gross_flow = Fraction(str(source.co2_flow_mtpy))
            exact_profile = early_schedule.plant_year_capture.get(result.plant_id)
        for year in yearly_results:
            operating = year.year_index <= min(
                source.remaining_life_y,
                model_data.sys.planning_horizon_y,
            )
            nominal_active = bool(
                operating
                and result.selected
                and result.start_year_index is not None
                and result.start_year_index
                <= year.year_index
                < result.start_year_index + result.active_years
            )
            generated = source.co2_flow_mtpy if operating else 0.0
            if common_stop:
                # JSON converts integer keys to strings. The profile uses
                # calendar years, not start indices or inferred whole years.
                captured = float(capture_profile.get(
                    year.calendar_year, capture_profile.get(str(year.calendar_year), 0.0)
                ))
                quantity = exact_profile[year.year_index - 1] if exact_profile is not None else 0
                if captured != float(quantity):
                    raise ValueError(f"Capture profile for plant {result.plant_id} disagrees with its schedule in {year.calendar_year}")
                # Near 100% capture, subtracting rounded public masses can erase the residual.
                residual = float(gross_flow - quantity) if operating else 0.0
                cumulative_captured += quantity
                capture_active = captured > 0.0
            else:
                captured = result.annual_captured_co2_mtpy if nominal_active else 0.0
                capture_active = nominal_active
                residual = generated - captured
                cumulative_captured += captured
            fraction = (
                captured / result.annual_captured_co2_mtpy
                if capture_active and result.annual_captured_co2_mtpy > 0 else 0.0
            )
            flat_rows.append(
                {
                    "plant_id": result.plant_id,
                    "plant_name": result.plant_name,
                    "calendar_year": year.calendar_year,
                    "selected": result.selected,
                    "active_in_year": capture_active,
                    "generated_co2_mtpy": generated,
                    "captured_co2_mtpy": captured,
                    "captured_co2_mt": captured,
                    "capture_fraction": fraction,
                    "peak_capture_rate_mtpy": result.annual_captured_co2_mtpy if capture_active else 0.0,
                    "residual_co2_mtpy": residual,
                    "contribution_to_hub_load_mtpy": captured,
                    "cumulative_captured_to_date_by_plant": float(cumulative_captured),
                }
            )
    plant_year_df = pd.DataFrame(flat_rows)
    explanations = generate_explanations(
        model_data.plants,
        plant_results,
        model_data.sys,
        yearly_df,
        summary.storage_remaining_mt,
        model_data=model_data,
        early_schedule=early_schedule,
    )
    return (
        plant_results,
        yearly_results,
        summary,
        plant_year_df,
        yearly_df,
        explanations,
    )
