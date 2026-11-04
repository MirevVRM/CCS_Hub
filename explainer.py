from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import List, Optional
import pandas as pd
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
                          model_data: ModelData | None = None) -> List[DecisionExplanation]:
    
    explanations = []
    if model_data is None:
        model_data = prepare_model_data(plants, sys_params)
    starts_by_plant: dict[int, list[int]] = {}
    for plant_id, start in model_data.allowed_starts:
        starts_by_plant.setdefault(plant_id, []).append(sys_params.start_year + start - 1)
    hub_limit = Decimal(str(sys_params.annual_hub_capacity_mtpy))
    storage_limit = Decimal(str(sys_params.cumulative_storage_capacity_mt))
    with localcontext() as context:
        context.prec = 100
        free_by_year = {year: hub_limit for year in yearly_expanded_df["calendar_year"]}
        for result in opt_results:
            if result.selected:
                for year in range(result.start_calendar_year, result.start_calendar_year + result.active_years):
                    free_by_year[year] -= model_data.captured_co2_mtpy_decimal[result.plant_id]
    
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
                # Need to check why it was delayed
                blocked_years = []
                for y in theoretical_allowed_starts:
                    if y >= actual_start:
                        break
                    if any(free_by_year[year] < annual_exact for year in range(y, actual_start)):
                         blocked_years.append(y)
                
                exp.blocked_earlier_years = blocked_years
                
                if blocked_years:
                     exp.explanation_text = f"With the other connections held fixed, starting in {blocked_years} would exceed annual hub capacity before the selected start in {actual_start}."
                     exp.reason_type = "exact_in_current_schedule"
                else:
                     exp.explanation_text = f"The returned schedule starts this plant in {actual_start}. Annual hub capacity alone does not explain the delay."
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
            
            # Why was it rejected?
            if total_storage_remaining < min_storage_needed:
                exp.reason_type = "inferred"
                exp.explanation_text = f"The plant had {len(theoretical_allowed_starts)} feasible start options but was not included. The global Cumulative Storage Capacity was nearly exhausted, and this plant likely lost its place to a more cost-effective combination of competitors."
            else:
                exp.reason_type = "inferred"
                exp.explanation_text = f"The plant had {len(theoretical_allowed_starts)} individually feasible start options. It was not selected in the returned schedule."
                
            explanations.append(exp)

    return explanations
