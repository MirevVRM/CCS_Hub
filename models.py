from dataclasses import dataclass
from typing import List, Optional

@dataclass
class Plant:
    id: int
    name: str
    co2_flow_mtpy: float
    capture_cost_euro_per_t: float
    remaining_life_y: int
    max_co2_mt: float

@dataclass
class SystemParameters:
    planning_horizon_y: int
    start_year: int
    annual_hub_capacity_mtpy: float
    cumulative_storage_capacity_mt: float
    minimum_connection_time_y: int
    capture_efficiency: float
    operating_policy: str = "scheduled_starts"

@dataclass
class PlantOptResult:
    plant_id: int
    plant_name: str
    selected: bool
    start_year_index: Optional[int]
    start_calendar_year: Optional[int]
    active_years: int
    annual_generated_co2_mtpy: float
    annual_captured_co2_mtpy: float
    annual_residual_co2_mtpy: float
    cumulative_captured_co2_mt: float
    cumulative_residual_co2_mt: float
    total_capture_cost_euro: float
    # In the early/common-stop policy, active_years counts positive annual
    # rows, while capture_duration_y is the actual (possibly fractional) time.
    capture_duration_y: Optional[float] = None
    capture_end_time_y: Optional[float] = None
    capture_end_calendar_year: Optional[int] = None
    yearly_captured_co2_mt: Optional[dict[int, float]] = None

@dataclass
class YearlyOptResult:
    year_index: int
    calendar_year: int
    hub_load_mtpy: float
    free_capacity_mtpy: float
    peak_hub_throughput_mtpy: Optional[float] = None
    cumulative_storage_used_mt: Optional[float] = None
    storage_remaining_mt: Optional[float] = None

@dataclass
class SystemSummaryResult:
    total_captured_co2_mt: float
    total_capture_cost_euro: float
    average_capture_cost_euro_per_t: Optional[float]
    storage_used_mt: float
    storage_remaining_mt: float
    optimization_status: str = "optimal"
    optimization_message: Optional[str] = None
    operating_policy: str = "scheduled_starts"
    common_stop_time_y: Optional[float] = None
    common_stop_calendar_year: Optional[int] = None
    storage_filled: Optional[bool] = None
