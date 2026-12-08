from dataclasses import dataclass
from decimal import Decimal, localcontext
from fractions import Fraction
from typing import List, Optional
import pandas as pd
from early_deployment import EarlyScheduleEvaluation, evaluate_result_schedule
from models import Plant, SystemParameters, PlantOptResult
from optimizer import ModelData, prepare_model_data

@dataclass
class DecisionExplanation:
    plant_id: int
    plant_name: str
    status: str # "Selected", "Not Selected", "Filtered Out Early"
    reason_type: str # "exact", "exact_in_current_schedule", "inferred"
    explanation_text: str
    
    # Supporting Facts
    earliest_feasible_start: Optional[int] = None
    latest_feasible_start: Optional[int] = None
    actual_selected_start: Optional[int] = None
    remaining_life_at_earliest: Optional[int] = None
    remaining_life_at_selected: Optional[int] = None
    active_years: Optional[int] = None
    capture_duration_y: Optional[float] = None
    capture_end_time_y: Optional[float] = None
    capture_end_calendar_year: Optional[int] = None
    annual_captured_co2_mtpy: Optional[float] = None
    max_possible_cumulative_co2_mt: Optional[float] = None
    cumulative_captured_co2_mt: Optional[float] = None
    capture_cost_euro_per_t: Optional[float] = None
    total_capture_cost_euro: Optional[float] = None
    
    # Constraint Diagnostics
    passes_min_connection: bool = False
    passes_hub_capacity_alone: bool = False
    passes_storage_capacity_alone: bool = False
    has_feasible_starts: bool = False
    selected_in_final_optimum: bool = False
    
    # Feasible Start Analysis
    feasible_start_count: int = 0
    blocked_earlier_years: Optional[List[int]] = None

def generate_explanations(plants: List[Plant], 
                          opt_results: List[PlantOptResult], 
                          sys_params: SystemParameters, 
                          yearly_expanded_df: pd.DataFrame,
                          total_storage_remaining: float, *,
                          model_data: ModelData | None = None,
                          early_schedule: EarlyScheduleEvaluation | None = None) -> List[DecisionExplanation]:
    
    explanations = []
    if model_data is None:
        model_data = prepare_model_data(plants, sys_params)
    if getattr(sys_params, "operating_policy", "scheduled_starts") == "early_common_stop":
        return _generate_common_stop_explanations(
            plants, opt_results, sys_params, model_data,
            early_schedule if early_schedule is not None else evaluate_result_schedule(model_data, opt_results),
        )
    starts_by_plant: dict[int, list[int]] = {}
    for plant_id, start in model_data.allowed_starts:
        starts_by_plant.setdefault(plant_id, []).append(sys_params.start_year + start - 1)
    hub_limit = Decimal(str(sys_params.annual_hub_capacity_mtpy))
    storage_limit = Decimal(str(sys_params.cumulative_storage_capacity_mt))
    with localcontext() as context:
        context.prec = 100
        free_by_year = {year: hub_limit for year in yearly_expanded_df["calendar_year"]}
        storage_free = storage_limit
        for result in opt_results:
            if result.selected:
                for year in range(result.start_calendar_year, result.start_calendar_year + result.active_years):
                    free_by_year[year] -= model_data.captured_co2_mtpy_decimal[result.plant_id]
                storage_free -= model_data.captured_co2_if_started_decimal[
                    (result.plant_id, result.start_year_index)
                ]

    def start_index(calendar_year: int) -> int:
        return calendar_year - sys_params.start_year + 1

    def blocking_limits(
        plant_id: int,
        years: range,
        extra_storage: Decimal,
    ) -> list[str]:
        """Exact limits exceeded by adding capture in ``years`` to the schedule."""
        annual = model_data.captured_co2_mtpy_decimal[plant_id]
        limits = []
        if any(free_by_year[year] < annual for year in years):
            limits.append("annual hub capacity")
        if storage_free < extra_storage:
            limits.append("cumulative storage capacity")
        return limits

    def describe_blocks(blocks: dict[int, list[str]]) -> str:
        by_limit: dict[str, list[int]] = {}
        for year, limits in blocks.items():
            for limit in limits:
                by_limit.setdefault(limit, []).append(year)
        return "; ".join(
            f"{limit} for start year(s) {years}" for limit, years in by_limit.items()
        )
    
    # Create a quick lookup for results
    result_dict = {res.plant_id: res for res in opt_results}
    
    for plant in plants:
        res = result_dict.get(plant.id)
        
        min_conn = sys_params.minimum_connection_time_y
        annual_cap = model_data.captured_co2_mtpy[plant.id]
        annual_exact = model_data.captured_co2_mtpy_decimal[plant.id]
        passes_min_conn = min(plant.remaining_life_y, sys_params.planning_horizon_y) >= min_conn
        passes_hub_cap = annual_exact <= hub_limit
        with localcontext() as context:
            context.prec = 100
            min_storage_needed = annual_exact * min_conn
        passes_storage = min_storage_needed <= storage_limit
        theoretical_allowed_starts = starts_by_plant.get(plant.id, [])

        if not theoretical_allowed_starts:
            reasons = ", ".join(model_data.presolve_reasons[plant.id])
            explanations.append(DecisionExplanation(
                plant_id=plant.id, plant_name=plant.name, status="Filtered Out Early",
                reason_type="exact",
                explanation_text=f"No connection year satisfies the constraints for this plant ({reasons}).",
                annual_captured_co2_mtpy=annual_cap,
                capture_cost_euro_per_t=plant.capture_cost_euro_per_t,
                passes_min_connection=passes_min_conn,
                passes_hub_capacity_alone=passes_hub_cap,
                passes_storage_capacity_alone=passes_storage,
            ))
            continue

        earliest_start = theoretical_allowed_starts[0]
        latest_start = theoretical_allowed_starts[-1]
        storage_shrunk_starts = earliest_start > sys_params.start_year
        early_life = plant.remaining_life_y - (earliest_start - sys_params.start_year)
        max_possible_cum = min(early_life, sys_params.start_year + sys_params.planning_horizon_y - earliest_start) * annual_cap
        
        # Status B/C: Reached optimizer
        if res and res.selected:
            # Plant is Selected
            actual_start = res.start_calendar_year
            rem_life_sel = plant.remaining_life_y - (actual_start - sys_params.start_year)
            
            exp = DecisionExplanation(
                plant_id=plant.id, plant_name=plant.name, status="Selected",
                earliest_feasible_start=earliest_start,
                latest_feasible_start=latest_start,
                actual_selected_start=actual_start,
                remaining_life_at_earliest=early_life,
                remaining_life_at_selected=rem_life_sel,
                active_years=res.active_years,
                annual_captured_co2_mtpy=res.annual_captured_co2_mtpy,
                max_possible_cumulative_co2_mt=max_possible_cum,
                cumulative_captured_co2_mt=res.cumulative_captured_co2_mt,
                capture_cost_euro_per_t=plant.capture_cost_euro_per_t,
                total_capture_cost_euro=res.total_capture_cost_euro,
                reason_type="exact",
                explanation_text="",
                passes_min_connection=passes_min_conn,
                passes_hub_capacity_alone=passes_hub_cap,
                passes_storage_capacity_alone=passes_storage,
                has_feasible_starts=True,
                selected_in_final_optimum=True,
                feasible_start_count=len(theoretical_allowed_starts),
                blocked_earlier_years=[]
            )
            
            if actual_start == earliest_start:
                if storage_shrunk_starts:
                    exp.explanation_text = f"Plant was selected and started at the earliest mathematically allowed year ({actual_start}). Earlier connection years were explicitly forbidden by the algorithm because the plant's cumulative captured CO2 over its active lifetime would have exceeded the entire global storage capacity of the hub."
                else:
                    exp.explanation_text = "Plant was selected and started at the earliest feasible year. There were no conflicting constraints blocking early connection."
            else:
                # Starting earlier only adds the years before the selected
                # start (the end year is fixed by life/horizon), so check
                # those years and the extra storage they would need.
                selected_capture = model_data.captured_co2_if_started_decimal[
                    (plant.id, start_index(actual_start))
                ]
                blocks: dict[int, list[str]] = {}
                unblocked: list[int] = []
                for y in theoretical_allowed_starts:
                    if y >= actual_start:
                        break
                    with localcontext() as context:
                        context.prec = 100
                        extra_storage = (
                            model_data.captured_co2_if_started_decimal[(plant.id, start_index(y))]
                            - selected_capture
                        )
                    limits = blocking_limits(plant.id, range(y, actual_start), extra_storage)
                    if limits:
                        blocks[y] = limits
                    else:
                        unblocked.append(y)

                exp.blocked_earlier_years = sorted(blocks)

                if blocks and not unblocked:
                    exp.explanation_text = (
                        f"With the other connections held fixed, every earlier feasible start "
                        f"would exceed a limit before the selected start in {actual_start}: "
                        f"{describe_blocks(blocks)}."
                    )
                    exp.reason_type = "exact_in_current_schedule"
                else:
                    exp.explanation_text = (
                        f"The returned schedule starts this plant in {actual_start}. With the other "
                        f"connections held fixed, it could also start in {unblocked} without "
                        "exceeding annual hub capacity or cumulative storage; the delay is not "
                        "explained by these limits (the schedule may not be proven optimal)."
                    )
                    exp.reason_type = "inferred"
                     
            explanations.append(exp)
            
        else:
            # Plant is Not Selected
            exp = DecisionExplanation(
                plant_id=plant.id, plant_name=plant.name, status="Not Selected",
                earliest_feasible_start=earliest_start,
                latest_feasible_start=latest_start,
                remaining_life_at_earliest=early_life,
                annual_captured_co2_mtpy=annual_cap,
                max_possible_cumulative_co2_mt=max_possible_cum,
                capture_cost_euro_per_t=plant.capture_cost_euro_per_t,
                reason_type="", explanation_text="",
                passes_min_connection=passes_min_conn,
                passes_hub_capacity_alone=passes_hub_cap,
                passes_storage_capacity_alone=passes_storage,
                has_feasible_starts=True,
                selected_in_final_optimum=False,
                feasible_start_count=len(theoretical_allowed_starts),
                blocked_earlier_years=[]
            )
            
            # Why was it not selected? Check every individually feasible
            # start exactly against the returned schedule.
            blocks = {}
            fitting: list[int] = []
            for y in theoretical_allowed_starts:
                key = (plant.id, start_index(y))
                years = range(y, y + model_data.active_years_if_started[key])
                limits = blocking_limits(
                    plant.id,
                    years,
                    model_data.captured_co2_if_started_decimal[key],
                )
                if limits:
                    blocks[y] = limits
                else:
                    fitting.append(y)
            option_count = len(theoretical_allowed_starts)
            if not fitting:
                exp.reason_type = "exact_in_current_schedule"
                exp.explanation_text = (
                    f"The plant had {option_count} individually feasible start option(s), but "
                    "with the selected connections held fixed every one of them would exceed a "
                    f"limit: {describe_blocks(blocks)}. Captured CO2 is maximized first and "
                    "cost only decides between equal-capture schedules, so the plant did not "
                    "fit into the returned combination of connections."
                )
            else:
                exp.reason_type = "inferred"
                exp.explanation_text = (
                    f"The plant had {option_count} individually feasible start option(s) and "
                    f"could still be added starting in {fitting} without exceeding annual hub "
                    "capacity or cumulative storage. It was not selected in the returned "
                    "schedule, which may not be proven capture-optimal."
                )
                
            explanations.append(exp)

    return explanations


def _generate_common_stop_explanations(
    plants, opt_results, sys_params, model_data, evaluation,
) -> List[DecisionExplanation]:
    """Describe actual deployment without assuming fixed full-life capture."""
    by_id = {result.plant_id: result for result in opt_results}
    efficiency = Fraction(str(sys_params.capture_efficiency))
    rates = {plant.id: Fraction(str(plant.co2_flow_mtpy)) * efficiency for plant in plants}
    capacity = Fraction(str(sys_params.annual_hub_capacity_mtpy))
    storage = Fraction(str(sys_params.cumulative_storage_capacity_mt))
    starts = {}
    for plant_id, start in model_data.allowed_starts:
        starts.setdefault(plant_id, []).append(sys_params.start_year + start - 1)

    def captured(result, year):
        profile = result.yearly_captured_co2_mt or {}
        return profile.get(year, profile.get(str(year), 0.0))

    explanations = []
    for plant in plants:
        result = by_id.get(plant.id)
        feasible = sorted(starts.get(plant.id, []))
        rate = rates[plant.id]
        selected = bool(result and result.selected)
        duration = getattr(result, "capture_duration_y", None) if result else None
        minimum_possible = min(plant.remaining_life_y, sys_params.planning_horizon_y) >= sys_params.minimum_connection_time_y
        passes_minimum = duration >= sys_params.minimum_connection_time_y if selected and duration is not None else minimum_possible
        exp = DecisionExplanation(
            plant_id=plant.id, plant_name=plant.name,
            status="Selected" if selected else ("Not Selected" if feasible else "Filtered Out Early"),
            reason_type="exact" if selected or not feasible else "inferred",
            explanation_text="",
            earliest_feasible_start=feasible[0] if feasible else None,
            latest_feasible_start=feasible[-1] if feasible else None,
            actual_selected_start=result.start_calendar_year if selected else None,
            remaining_life_at_earliest=plant.remaining_life_y - (feasible[0] - sys_params.start_year) if feasible else None,
            remaining_life_at_selected=plant.remaining_life_y - (result.start_calendar_year - sys_params.start_year) if selected else None,
            active_years=result.active_years if selected else None,
            capture_duration_y=duration,
            capture_end_time_y=getattr(result, "capture_end_time_y", None) if selected else None,
            capture_end_calendar_year=getattr(result, "capture_end_calendar_year", None) if selected else None,
            annual_captured_co2_mtpy=float(rate),
            max_possible_cumulative_co2_mt=float(min(storage, rate * min(plant.remaining_life_y, sys_params.planning_horizon_y))),
            cumulative_captured_co2_mt=result.cumulative_captured_co2_mt if selected else 0.0,
            capture_cost_euro_per_t=plant.capture_cost_euro_per_t,
            total_capture_cost_euro=result.total_capture_cost_euro if selected else None,
            passes_min_connection=passes_minimum,
            passes_hub_capacity_alone=rate <= capacity,
            passes_storage_capacity_alone=rate * sys_params.minimum_connection_time_y <= storage,
            has_feasible_starts=bool(feasible), selected_in_final_optimum=selected,
            feasible_start_count=len(feasible), blocked_earlier_years=[],
        )
        if not feasible:
            reasons = ", ".join(model_data.presolve_reasons.get(plant.id, []))
            exp.explanation_text = f"No connection year satisfies the standalone constraints ({reasons})."
        elif selected:
            earlier = [year for year in feasible if year < result.start_calendar_year]
            blocked = []
            for year in earlier:
                occupied = sum(
                    rates[other.plant_id]
                    for other in opt_results
                    if other.plant_id != plant.id and other.selected and captured(other, year) > 0
                )
                if occupied + rate > capacity:
                    blocked.append(year)
            exp.blocked_earlier_years = blocked
            if not earlier:
                deployment = f"Connected at the earliest admissible year ({result.start_calendar_year})."
            elif len(blocked) == len(earlier):
                deployment = (
                    f"Connected in {result.start_calendar_year}; every earlier admissible year "
                    "lacked sufficient instantaneous hub capacity with the other connections held fixed."
                )
                exp.reason_type = "exact_in_current_schedule"
            else:
                deployment = (
                    f"Connected in {result.start_calendar_year}. This rule-based check does not "
                    "establish a capacity justification for every earlier admissible year."
                )
                exp.reason_type = "inferred"
            exp.explanation_text = (
                f"{deployment} Actual capture duration is {duration:.3f} years across "
                f"{result.active_years} calendar-year interval(s), ending in {result.capture_end_calendar_year}. "
                f"The minimum actual duration is {sys_params.minimum_connection_time_y} years."
            )
            operating_end = min(plant.remaining_life_y, sys_params.planning_horizon_y)
            if evaluation.stop_time < operating_end:
                exp.explanation_text += " Capture ends at the common storage stop; the industrial source continues generating emissions."
            elif evaluation.storage_filled and evaluation.stop_time == operating_end:
                boundary = "source retirement" if plant.remaining_life_y <= sys_params.planning_horizon_y else "the planning-horizon boundary"
                exp.explanation_text += f" Storage fills exactly at {boundary}."
            elif plant.remaining_life_y <= sys_params.planning_horizon_y:
                exp.explanation_text += " Capture ends when the source reaches the end of its remaining operating life."
            else:
                exp.explanation_text += " Capture ends at the planning-horizon boundary."
        else:
            exp.explanation_text = (
                "Not selected in the returned lexicographic schedule. Source selection, capacity-justified "
                "start years and the common storage stop are evaluated jointly. An isolated cost or "
                "capacity cause is not established by this rule-based explanation."
            )
        explanations.append(exp)
    return explanations
