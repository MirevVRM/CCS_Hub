"""Canonical parsing and validation for every CCS Hub input path."""

from __future__ import annotations

import math
import numbers
from collections.abc import Mapping, Sequence
from typing import Any

from models import Plant, SystemParameters


# Operational guardrails. They prevent accidental pathological MILPs and
# non-physical numeric magnitudes; they are not additional model assumptions.
MIN_MODEL_VALUE = 1e-9
MAX_PLANNING_HORIZON_Y = 100
MIN_START_YEAR = 1900
MAX_START_YEAR = 2500
MAX_ANNUAL_CAPACITY_MTPY = 1_000_000.0
MAX_STORAGE_CAPACITY_MT = 100_000_000.0
MAX_MINIMUM_CONNECTION_TIME_Y = MAX_PLANNING_HORIZON_Y
MAX_PLANT_ID = 2_147_483_647
MAX_PLANT_FLOW_MTPY = 100_000.0
MAX_CAPTURE_COST_EURO_PER_T = 1_000_000.0
MAX_REMAINING_LIFE_Y = 200
MAX_PLANT_CO2_MT = MAX_PLANT_FLOW_MTPY * MAX_REMAINING_LIFE_Y
MAX_PLANTS = 5_000
MAX_DECISION_VARIABLES = 100_000
SOLVER_TIME_LIMIT_SECONDS = 60


SYSTEM_PARAMETER_FIELDS = (
    "planning_horizon_y",
    "start_year",
    "annual_hub_capacity_mtpy",
    "cumulative_storage_capacity_mt",
    "minimum_connection_time_y",
    "capture_efficiency",
)
SYSTEM_PARAMETER_OPTIONAL_FIELDS = ("operating_policy",)
OPERATING_POLICIES = ("scheduled_starts", "early_common_stop")

PLANT_REQUIRED_FIELDS = (
    "id",
    "name",
    "co2_flow_mtpy",
    "capture_cost_euro_per_t",
    "remaining_life_y",
)


def _require_mapping(value: Any, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{field} must be an object")
    return value


def require_integer(
    value: Any,
    field: str,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int:
    """Return an exact finite integer and reject bool and fractional values."""
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise ValueError(f"{field} must be an integer (boolean and string values are not allowed)")
    if isinstance(value, numbers.Integral):
        result = int(value)
    else:
        try:
            numeric = float(value)
        except (OverflowError, TypeError, ValueError) as exc:
            raise ValueError(f"{field} must be a finite integer") from exc
        if not math.isfinite(numeric) or not numeric.is_integer():
            raise ValueError(f"{field} must be a finite integer")
        result = int(numeric)
    if minimum is not None and result < minimum:
        raise ValueError(f"{field} must be >= {minimum}")
    if maximum is not None and result > maximum:
        raise ValueError(f"{field} must be <= {maximum}")
    return result


def require_real(
    value: Any,
    field: str,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    """Return a finite real number and reject bool, strings, and containers."""
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise ValueError(f"{field} must be a real number (boolean and string values are not allowed)")
    if minimum is not None and value < minimum:
        raise ValueError(f"{field} must be >= {minimum}")
    if maximum is not None and value > maximum:
        raise ValueError(f"{field} must be <= {maximum}")
    try:
        result = float(value)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be finite and within the supported numeric range") from exc
    if not math.isfinite(result):
        raise ValueError(f"{field} must be finite")
    if minimum is not None and result < minimum:
        raise ValueError(f"{field} must be >= {minimum}")
    if maximum is not None and result > maximum:
        raise ValueError(f"{field} must be <= {maximum}")
    return result


def require_name(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string")
    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{field} must not be blank")
    return normalized


def _require_fields(data: Mapping[str, Any], fields: Sequence[str], context: str) -> None:
    missing = [field for field in fields if field not in data]
    if missing:
        raise ValueError(f"{context} is missing required field(s): {', '.join(missing)}")


def _validate_derived_finite(label: str, *values: float | int) -> float:
    result = math.prod(values)
    if not math.isfinite(result):
        raise ValueError(f"{label} overflows the supported numeric range")
    return float(result)


def parse_system_parameters(data: Mapping[str, Any], context: str = "system_parameters") -> SystemParameters:
    data = _require_mapping(data, context)
    _require_fields(data, SYSTEM_PARAMETER_FIELDS, context)
    policy = data.get("operating_policy", "scheduled_starts")
    if not isinstance(policy, str) or policy not in OPERATING_POLICIES:
        raise ValueError(
            f"{context}.operating_policy must be one of: " + ", ".join(OPERATING_POLICIES)
        )
    system = SystemParameters(
        planning_horizon_y=require_integer(
            data["planning_horizon_y"],
            f"{context}.planning_horizon_y",
            minimum=1,
            maximum=MAX_PLANNING_HORIZON_Y,
        ),
        start_year=require_integer(
            data["start_year"],
            f"{context}.start_year",
            minimum=MIN_START_YEAR,
            maximum=MAX_START_YEAR,
        ),
        annual_hub_capacity_mtpy=require_real(
            data["annual_hub_capacity_mtpy"],
            f"{context}.annual_hub_capacity_mtpy",
            minimum=MIN_MODEL_VALUE,
            maximum=MAX_ANNUAL_CAPACITY_MTPY,
        ),
        cumulative_storage_capacity_mt=require_real(
            data["cumulative_storage_capacity_mt"],
            f"{context}.cumulative_storage_capacity_mt",
            minimum=MIN_MODEL_VALUE,
            maximum=MAX_STORAGE_CAPACITY_MT,
        ),
        minimum_connection_time_y=require_integer(
            data["minimum_connection_time_y"],
            f"{context}.minimum_connection_time_y",
            minimum=1,
            maximum=MAX_MINIMUM_CONNECTION_TIME_Y,
        ),
        capture_efficiency=require_real(
            data["capture_efficiency"],
            f"{context}.capture_efficiency",
            minimum=MIN_MODEL_VALUE,
            maximum=1.0,
        ),
        operating_policy=policy,
    )
    return system


def parse_plant(data: Mapping[str, Any], context: str = "plant") -> Plant:
    data = _require_mapping(data, context)
    _require_fields(data, PLANT_REQUIRED_FIELDS, context)
    plant_id = require_integer(data["id"], f"{context}.id", minimum=1, maximum=MAX_PLANT_ID)
    name = require_name(data["name"], f"{context}.name")
    flow = require_real(
        data["co2_flow_mtpy"],
        f"{context}.co2_flow_mtpy",
        minimum=MIN_MODEL_VALUE,
        maximum=MAX_PLANT_FLOW_MTPY,
    )
    cost = require_real(
        data["capture_cost_euro_per_t"],
        f"{context}.capture_cost_euro_per_t",
        minimum=MIN_MODEL_VALUE,
        maximum=MAX_CAPTURE_COST_EURO_PER_T,
    )
    life = require_integer(
        data["remaining_life_y"],
        f"{context}.remaining_life_y",
        minimum=1,
        maximum=MAX_REMAINING_LIFE_Y,
    )
    expected_max = _validate_derived_finite(f"{context}.max_co2_mt", flow, life)
    if "max_co2_mt" in data:
        # Legacy scenarios may still carry this former input column. Validate
        # its type/range, then canonicalize it because it is derived data, not
        # an independent model parameter.
        require_real(
            data["max_co2_mt"],
            f"{context}.max_co2_mt",
            minimum=MIN_MODEL_VALUE,
            maximum=MAX_PLANT_CO2_MT,
        )
    _validate_derived_finite(f"{context} capture cost", flow, life, cost, 1_000_000)
    return Plant(
        id=plant_id,
        name=name,
        co2_flow_mtpy=flow,
        capture_cost_euro_per_t=cost,
        remaining_life_y=life,
        max_co2_mt=expected_max,
    )


def parse_plants(records: Sequence[Mapping[str, Any]], context: str = "plants") -> list[Plant]:
    if isinstance(records, (str, bytes)) or not isinstance(records, Sequence):
        raise ValueError(f"{context} must be an array")
    if len(records) > MAX_PLANTS:
        raise ValueError(f"{context} contains {len(records)} plants; maximum is {MAX_PLANTS}")
    plants = [parse_plant(record, f"{context}[{index}]") for index, record in enumerate(records, start=1)]
    validate_input_data(plants, None)
    return plants


def parse_scenario_payload(data: Mapping[str, Any]) -> tuple[list[Plant], SystemParameters]:
    data = _require_mapping(data, "scenario")
    _require_fields(data, ("system_parameters", "plants"), "scenario")
    system = parse_system_parameters(data["system_parameters"])
    plants = parse_plants(data["plants"])
    validate_input_data(plants, system)
    return plants, system


def validate_input_data(plants: list[Plant], system: SystemParameters | None) -> None:
    """Validate and normalize dataclass instances before any model/Pandas work."""
    if not isinstance(plants, list):
        raise ValueError("plants must be a list")
    if len(plants) > MAX_PLANTS:
        raise ValueError(f"plants contains {len(plants)} entries; maximum is {MAX_PLANTS}")

    if system is not None:
        normalized_system = parse_system_parameters(vars(system))
        for field in (*SYSTEM_PARAMETER_FIELDS, *SYSTEM_PARAMETER_OPTIONAL_FIELDS):
            setattr(system, field, getattr(normalized_system, field))

    seen_ids: set[int] = set()
    for index, plant in enumerate(plants, start=1):
        if not isinstance(plant, Plant):
            raise ValueError(f"plants[{index}] must be a Plant")
        # max_co2_mt is derived (flow x life) and recomputed by parse_plant;
        # a stale value on an in-memory Plant must not be validated as input.
        fields = {key: value for key, value in vars(plant).items() if key != "max_co2_mt"}
        normalized = parse_plant(fields, f"plants[{index}]")
        if normalized.id in seen_ids:
            raise ValueError(f"Duplicate Plant ID found: {normalized.id}. Each plant must have a unique ID.")
        seen_ids.add(normalized.id)
        for field in vars(normalized):
            setattr(plant, field, getattr(normalized, field))
