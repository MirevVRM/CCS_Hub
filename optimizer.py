from __future__ import annotations

import itertools
import math
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from decimal import Decimal, localcontext
from enum import Enum
from functools import reduce
from inspect import signature
from time import monotonic
from typing import Callable, Dict, Iterable, List, Optional, Tuple

import pulp

from models import (
    Plant,
    PlantOptResult,
    SystemParameters,
    SystemSummaryResult,
    YearlyOptResult,
)
from validation import (
    MAX_DECISION_VARIABLES,
    SOLVER_TIME_LIMIT_SECONDS,
    validate_input_data,
)


# Public inputs and outputs use Mt. A positive power-of-ten objective scale is
# retained only for the CBC candidate solve that precedes bounded exact integer
# enumeration. Physical limits and proven capture targets use exact base-1000
# integer formulations. The legacy constraint scale remains in ModelData for
# diagnostics/backward compatibility and for the defensive fallback target row.
CO2_MILP_MAX_SCALE = 1_000_000.0
CO2_OBJECTIVE_TARGET_MAX_COEFFICIENT = 2_000_000_000.0
CO2_CONSTRAINT_TARGET_MAX_ACTIVITY = 10_000_000.0

# Lexicographic priorities are exact over the Decimal coefficients derived
# from validated inputs. CBC feasibility tolerance is handled by recovery cuts
# and never authorizes a loss of the proven Stage 1 capture objective.
LEXICOGRAPHIC_CAPTURE_TOLERANCE_MT = Decimal(0)
# Exact physical digit rows enforce strict right-hand sides. This fixed
# post-solve allowance handles only binary64 result reconstruction noise and is
# 0.0002 t: five times below the minimum supported 0.001 t quantity.
CO2_CONSTRAINT_ABS_TOLERANCE_MT = 2e-10
# A normalized monetary objective is used only to obtain a feasible upper
# bound when the complete exact-integer objective is too wide for binary64.
# It is never accepted as proof of the minimum monetary cost.
COST_OBJECTIVE_TARGET_MAX_COEFFICIENT = 1_000_000.0
# Threshold for the optional cost-bound conditioning pass. The proof itself
# uses small coefficients even below this threshold.
MAX_EXACT_COST_INTEGER = 2**53 - 1
# A wide exact monetary integer is decomposed into small base-1000 digits.
# CBC then proves those digits from most to least significant, avoiding both
# large objective coefficients and any loss of monetary ordering.
COST_DIGIT_BASE = 1_000
CAPTURE_DIGIT_BASE = 1_000
# Small finite schedule spaces are proven directly with integer arithmetic.
# Larger spaces always use the exact digitwise capture formulation. This is a
# performance boundary between two exact algorithms, not a numeric tolerance.
MAX_EXACT_STAGE1_ENUMERATION_CHOICES = 10_000
# Exact enumeration checks the shared deadline in fixed batches. Sixty-four
# bounds an overrun to at most 64 schedule evaluations while avoiding a clock
# call for every small Decimal operation.
EXACT_STAGE1_DEADLINE_CHECK_INTERVAL = 64
MIN_SOLVER_CAPTURE_MTPY_MT = 1e-9
MIN_SOLVER_TOTAL_COST_EURO = 1e-6
# PuLP 3.3.0 bundles CBC 2.10.3, whose local default is 1e-7. That default
# rejects some exact feasible boundaries at project scales, while the former
# 2e-4 override corrupts near-boundary combinatorial optima. CBC's documented
# standard tolerance is 1e-6. Exact digit rows ensure that this backend setting
# neither relaxes public physical limits nor authorizes objective drift.
CBC_PRIMAL_TOLERANCE = 1e-6
WORKFLOW_DEADLINE_MESSAGE = (
    "Overall solver time budget exhausted before the next CBC solve."
)


class OptimizationStatus(str, Enum):
    OPTIMAL = "optimal"
    FEASIBLE_NOT_PROVEN_OPTIMAL = "feasible_not_proven_optimal"
    NO_ALLOWED_STARTS = "no_allowed_starts"
    INFEASIBLE = "infeasible"
    UNBOUNDED = "unbounded"
    NO_SOLUTION = "no_solution"
    # Retained for compatibility with earlier callers; current solver mapping
    # centralizes both states as NO_SOLUTION.
    NOT_SOLVED = "not_solved"
    UNDEFINED = "undefined"
    SOLVER_ERROR = "solver_error"
    NUMERICAL_ERROR = "numerical_error"


@dataclass
class OptimizationOutcome:
    status: OptimizationStatus
    solution: Optional[Dict[Tuple[int, int], float]] = None
    diagnostics: Dict[str, object] = field(default_factory=dict)

    @property
    def succeeded(self) -> bool:
        return self.status in {
            OptimizationStatus.OPTIMAL,
            OptimizationStatus.NO_ALLOWED_STARTS,
        }

    @property
    def has_feasible_solution(self) -> bool:
        return self.solution is not None and self.status in {
            OptimizationStatus.OPTIMAL,
            OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL,
            OptimizationStatus.NO_ALLOWED_STARTS,
        }


@dataclass(frozen=True)
class SolverTermination:
    status: OptimizationStatus
    pulp_status: str
    pulp_solution_status: str
    error: Optional[str] = None


@dataclass
class ModelData:
    plants: List[Plant]
    sys: SystemParameters
    captured_co2_mtpy: Dict[int, float]
    captured_co2_mtpy_decimal: Dict[int, Decimal]
    residual_co2_mtpy: Dict[int, float]
    allowed_starts: List[Tuple[int, int]]
    active_years_if_started: Dict[Tuple[int, int], int]
    captured_co2_if_started_mt: Dict[Tuple[int, int], float]
    captured_co2_if_started_decimal: Dict[Tuple[int, int], Decimal]
    capture_cost_if_started_euro: Dict[Tuple[int, int], float]
    capture_cost_if_started_decimal: Dict[Tuple[int, int], Decimal]
    co2_objective_scale: float
    co2_constraint_scale: float
    cost_scale_euro: float
    presolve_reasons: Dict[int, List[str]]


@dataclass(frozen=True)
class IntegerCostObjective:
    weights: Dict[Tuple[int, int], int]
    excluded_starts: frozenset[Tuple[int, int]]
    unit_euro: Decimal
    max_possible_value: int
    max_start_sum: int
    priority_multiplier: int
    max_combined_value: int


@dataclass(frozen=True)
class IntegerCaptureObjective:
    weights: Dict[Tuple[int, int], int]
    unit_mt: Decimal
    max_possible_value: int


def _constraint_tolerance(scale_mt: float) -> float:
    del scale_mt
    return CO2_CONSTRAINT_ABS_TOLERANCE_MT


def _co2_power_of_ten_scale(maximum_mt: float, target: float) -> float:
    maximum_safe_scale = target / maximum_mt
    if maximum_safe_scale >= CO2_MILP_MAX_SCALE:
        return CO2_MILP_MAX_SCALE
    return 10.0 ** math.floor(math.log10(maximum_safe_scale))


def prepare_model_data(plants: List[Plant], sys: SystemParameters) -> ModelData:
    validate_input_data(plants, sys)
    annual_capacity_decimal = Decimal(str(sys.annual_hub_capacity_mtpy))
    storage_capacity_decimal = Decimal(str(sys.cumulative_storage_capacity_mt))

    captured_co2_mtpy: Dict[int, float] = {}
    captured_co2_mtpy_decimal: Dict[int, Decimal] = {}
    residual_co2_mtpy: Dict[int, float] = {}
    allowed_starts: List[Tuple[int, int]] = []
    active_years_if_started: Dict[Tuple[int, int], int] = {}
    captured_co2_if_started_mt: Dict[Tuple[int, int], float] = {}
    captured_co2_if_started_decimal: Dict[Tuple[int, int], Decimal] = {}
    capture_cost_if_started_euro: Dict[Tuple[int, int], float] = {}
    capture_cost_if_started_decimal: Dict[Tuple[int, int], Decimal] = {}
    presolve_reasons: Dict[int, List[str]] = {}

    for plant in plants:
        with localcontext() as decimal_context:
            decimal_context.prec = 80
            captured_decimal = (
                Decimal(str(plant.co2_flow_mtpy))
                * Decimal(str(sys.capture_efficiency))
            )
        captured = float(captured_decimal)
        residual = plant.co2_flow_mtpy - captured
        if not math.isfinite(captured) or not math.isfinite(residual):
            raise ValueError(f"Plant {plant.id}: derived CO2 values must be finite")
        if captured_decimal < Decimal(str(MIN_SOLVER_CAPTURE_MTPY_MT)):
            raise ValueError(
                f"Plant {plant.id}: derived captured CO2 flow must be >= "
                f"{MIN_SOLVER_CAPTURE_MTPY_MT} Mt/y; co2_flow_mtpy * "
                "capture_efficiency is below the supported solver range"
            )
        captured_co2_mtpy[plant.id] = captured
        captured_co2_mtpy_decimal[plant.id] = captured_decimal
        residual_co2_mtpy[plant.id] = residual

        reasons: set[str] = set()
        plant_has_start = False
        if captured_decimal > annual_capacity_decimal:
            reasons.add("annual hub capacity")
            presolve_reasons[plant.id] = sorted(reasons)
            continue

        for year_index in range(1, sys.planning_horizon_y + 1):
            life_at_start = plant.remaining_life_y - (year_index - 1)
            if life_at_start <= 0:
                reasons.add("remaining lifetime")
                continue

            active_years = min(life_at_start, sys.planning_horizon_y - year_index + 1)
            if active_years < sys.minimum_connection_time_y:
                reasons.add("minimum connection time")
                continue

            with localcontext() as decimal_context:
                decimal_context.prec = 80
                cumulative_captured_decimal = captured_decimal * active_years
                capture_cost_decimal = (
                    Decimal(str(plant.capture_cost_euro_per_t))
                    * cumulative_captured_decimal
                    * Decimal(1_000_000)
                )
            cumulative_captured = float(cumulative_captured_decimal)
            capture_cost = float(capture_cost_decimal)
            if not math.isfinite(cumulative_captured) or not math.isfinite(capture_cost):
                raise ValueError(f"Plant {plant.id}: derived capture volume or cost is not finite")
            if capture_cost_decimal < Decimal(str(MIN_SOLVER_TOTAL_COST_EURO)):
                raise ValueError(
                    f"Plant {plant.id}: derived total capture cost for start year "
                    f"{year_index} must be >= {MIN_SOLVER_TOTAL_COST_EURO} Euro"
                )
            if cumulative_captured_decimal > storage_capacity_decimal:
                reasons.add("cumulative storage capacity")
                continue

            decision = (plant.id, year_index)
            plant_has_start = True
            allowed_starts.append(decision)
            active_years_if_started[decision] = active_years
            captured_co2_if_started_mt[decision] = cumulative_captured
            captured_co2_if_started_decimal[decision] = cumulative_captured_decimal
            capture_cost_if_started_euro[decision] = capture_cost
            capture_cost_if_started_decimal[decision] = capture_cost_decimal

        if not plant_has_start:
            presolve_reasons[plant.id] = sorted(reasons or {"no feasible start in horizon"})

    if len(allowed_starts) > MAX_DECISION_VARIABLES:
        raise ValueError(
            f"Model would create {len(allowed_starts)} binary decisions; "
            f"maximum supported is {MAX_DECISION_VARIABLES}"
        )

    cost_scale_euro = (
        max(capture_cost_if_started_euro.values())
        / COST_OBJECTIVE_TARGET_MAX_COEFFICIENT
        if capture_cost_if_started_euro
        else 1.0
    )
    largest_capture_coefficient_mt = max(
        captured_co2_if_started_mt.values(),
        default=1.0,
    )
    co2_objective_scale = _co2_power_of_ten_scale(
        largest_capture_coefficient_mt,
        CO2_OBJECTIVE_TARGET_MAX_COEFFICIENT,
    )
    largest_cumulative_by_plant: Dict[int, float] = {}
    for (plant_id, _), captured_mt in captured_co2_if_started_mt.items():
        largest_cumulative_by_plant[plant_id] = max(
            largest_cumulative_by_plant.get(plant_id, 0.0),
            captured_mt,
        )
    maximum_storage_activity_mt = sum(largest_cumulative_by_plant.values())
    allowed_plant_ids = set(largest_cumulative_by_plant)
    maximum_annual_activity_mt = sum(
        captured_co2_mtpy[plant_id] for plant_id in allowed_plant_ids
    )
    maximum_constraint_activity_mt = max(
        maximum_storage_activity_mt,
        maximum_annual_activity_mt,
        1.0,
    )
    co2_constraint_scale = _co2_power_of_ten_scale(
        maximum_constraint_activity_mt,
        CO2_CONSTRAINT_TARGET_MAX_ACTIVITY,
    )

    return ModelData(
        plants=plants,
        sys=sys,
        captured_co2_mtpy=captured_co2_mtpy,
        captured_co2_mtpy_decimal=captured_co2_mtpy_decimal,
        residual_co2_mtpy=residual_co2_mtpy,
        allowed_starts=allowed_starts,
        active_years_if_started=active_years_if_started,
        captured_co2_if_started_mt=captured_co2_if_started_mt,
        captured_co2_if_started_decimal=captured_co2_if_started_decimal,
        capture_cost_if_started_euro=capture_cost_if_started_euro,
        capture_cost_if_started_decimal=capture_cost_if_started_decimal,
        co2_objective_scale=co2_objective_scale,
        co2_constraint_scale=co2_constraint_scale,
        cost_scale_euro=cost_scale_euro,
        presolve_reasons=presolve_reasons,
    )


def format_presolve_reasons(model_data: ModelData) -> str:
    if not model_data.plants:
        return "The portfolio contains no plants. Total CO₂ captured is 0 Mt."
    conclusion = "No plant can connect under the current limits. Total CO₂ captured is 0 Mt."
    if not model_data.presolve_reasons:
        return conclusion
    details = []
    names = {plant.id: plant.name for plant in model_data.plants}
    for plant_id in sorted(model_data.presolve_reasons):
        reason_text = ", ".join(model_data.presolve_reasons[plant_id])
        details.append(f"[{plant_id}] {names.get(plant_id, 'Plant')}: {reason_text}")
    return conclusion + " " + "; ".join(details)


def _linear_expression(terms: Iterable[Tuple[pulp.LpVariable, float]]):
    """Build ``sum(coefficient * variable)`` directly from (variable, coefficient).

    ``lpSum(var * coef ...)`` creates and merges one temporary expression per
    term; with up to 100,000 decisions and one exact row per year and digit,
    that dominated model construction time. Keys must be unique.
    """
    return pulp.LpAffineExpression(list(terms))


def _decision_variables(model_data: ModelData, suffix: str):
    return pulp.LpVariable.dicts(
        f"start_{suffix}", model_data.allowed_starts, lowBound=0, upBound=1, cat=pulp.LpBinary
    )


def _captured_expression(
    model_data: ModelData,
    decisions,
    *,
    scale: float | None = None,
):
    if scale is None:
        scale = model_data.co2_objective_scale
    return pulp.lpSum(
        decisions[key]
        * model_data.captured_co2_if_started_mt[key]
        * scale
        for key in model_data.allowed_starts
    )


def _build_integer_capture_objective(
    model_data: ModelData,
) -> IntegerCaptureObjective:
    """Build exact GCD-reduced integer weights for captured CO2."""

    common_exponent = min(
        model_data.captured_co2_if_started_decimal[key].as_tuple().exponent
        for key in model_data.allowed_starts
    )
    integer_capture: Dict[Tuple[int, int], int] = {}
    for key in model_data.allowed_starts:
        decimal_tuple = model_data.captured_co2_if_started_decimal[key].as_tuple()
        coefficient = int("".join(str(digit) for digit in decimal_tuple.digits))
        if decimal_tuple.sign:
            coefficient = -coefficient
        integer_capture[key] = coefficient * 10 ** (
            decimal_tuple.exponent - common_exponent
        )

    common_divisor = reduce(math.gcd, integer_capture.values())
    weights = {
        key: value // common_divisor
        for key, value in integer_capture.items()
    }
    max_by_plant: Dict[int, int] = {}
    for (plant_id, _), weight in weights.items():
        max_by_plant[plant_id] = max(max_by_plant.get(plant_id, 0), weight)

    return IntegerCaptureObjective(
        weights=weights,
        unit_mt=Decimal(f"{common_divisor}e{common_exponent}"),
        max_possible_value=sum(max_by_plant.values()),
    )


def _capture_requires_digitwise_formulation(
    capture_objective: IntegerCaptureObjective,
) -> bool:
    del capture_objective
    return True


def _exact_stage1_choice_count(model_data: ModelData) -> int:
    starts_by_plant: Dict[int, int] = {}
    for plant_id, _ in model_data.allowed_starts:
        starts_by_plant[plant_id] = starts_by_plant.get(plant_id, 0) + 1
    choices = 1
    for start_count in starts_by_plant.values():
        choices *= start_count + 1
        if choices > MAX_EXACT_STAGE1_ENUMERATION_CHOICES:
            return choices
    return choices


def _enumerate_exact_stage1(
    model_data: ModelData,
    deadline: float,
) -> tuple[Dict[Tuple[int, int], float], bool]:
    """Prove maximum capture using the same exact packing rows as the MILP."""

    starts_by_plant: Dict[int, List[Tuple[int, int]]] = {}
    for key in model_data.allowed_starts:
        starts_by_plant.setdefault(key[0], []).append(key)
    choices = [
        [None, *starts_by_plant[plant_id]]
        for plant_id in sorted(starts_by_plant)
    ]
    storage = Decimal(str(model_data.sys.cumulative_storage_capacity_mt))
    capacity = Decimal(str(model_data.sys.annual_hub_capacity_mtpy))
    # Express both limits and all distinct volumes in one exact integer unit.
    quantities = {
        storage, capacity,
        *model_data.captured_co2_if_started_decimal.values(),
        *model_data.captured_co2_mtpy_decimal.values(),
    }
    exponent = min(value.as_tuple().exponent for value in quantities)
    with localcontext() as context:
        context.prec = 100
        units = {value: int(value.scaleb(-exponent)) for value in quantities}
    storage_limit = units[storage]
    annual_limit = units[capacity]
    best_capture = -1
    best_selected: Tuple[Tuple[int, int], ...] = ()
    completed = True
    checked_assignments = 0
    last_deadline_check_at = 0

    for checked_assignments, assignment in enumerate(
        itertools.product(*choices),
        start=1,
    ):
        if (
            checked_assignments > 1
            and (checked_assignments - 1)
            % EXACT_STAGE1_DEADLINE_CHECK_INTERVAL
            == 0
        ):
            last_deadline_check_at = checked_assignments - 1
            if monotonic() >= deadline:
                completed = False
                break
        selected = tuple(key for key in assignment if key is not None)
        capture = sum(units[model_data.captured_co2_if_started_decimal[key]] for key in selected)
        if capture > storage_limit:
            continue
        feasible = True
        for year_index in range(1, model_data.sys.planning_horizon_y + 1):
            annual_load = sum(
                units[model_data.captured_co2_mtpy_decimal[plant_id]]
                for plant_id, start_index in selected
                if start_index <= year_index
                < start_index + model_data.active_years_if_started[(plant_id, start_index)]
            )
            if annual_load > annual_limit:
                feasible = False
                break
        if feasible and capture > best_capture:
            best_capture = capture
            best_selected = selected

    if (
        completed
        and last_deadline_check_at != checked_assignments
        and monotonic() >= deadline
    ):
        completed = False

    solution = {
        key: float(key in best_selected)
        for key in model_data.allowed_starts
    }
    return solution, completed


def _add_capture_digit_constraints(
    problem: pulp.LpProblem,
    capture_objective: IntegerCaptureObjective,
    decisions,
    suffix: str,
) -> List[pulp.LpVariable]:
    """Represent exact selected capture as bounded base-1000 digits."""

    digit_count = 1
    remaining = capture_objective.max_possible_value
    while remaining >= CAPTURE_DIGIT_BASE:
        remaining //= CAPTURE_DIGIT_BASE
        digit_count += 1

    digits: List[pulp.LpVariable] = []
    carry_in = None
    carry_in_max = 0
    place = 1
    for digit_index in range(digit_count):
        digit = pulp.LpVariable(
            f"capture_digit_{suffix}_{digit_index}",
            lowBound=0,
            upBound=CAPTURE_DIGIT_BASE - 1,
            cat=pulp.LpInteger,
        )
        digits.append(digit)
        coefficients = {
            key: (weight // place) % CAPTURE_DIGIT_BASE
            for key, weight in capture_objective.weights.items()
        }
        max_digit_by_plant: Dict[int, int] = {}
        for (plant_id, _), coefficient in coefficients.items():
            max_digit_by_plant[plant_id] = max(
                max_digit_by_plant.get(plant_id, 0),
                coefficient,
            )
        carry_out_max = (
            sum(max_digit_by_plant.values()) + carry_in_max
        ) // CAPTURE_DIGIT_BASE
        carry_out = pulp.LpVariable(
            f"capture_carry_{suffix}_{digit_index + 1}",
            lowBound=0,
            upBound=carry_out_max,
            cat=pulp.LpInteger,
        )
        left = _linear_expression(
            (decisions[key], coefficient)
            for key, coefficient in coefficients.items()
            if coefficient
        )
        if carry_in is not None:
            left += carry_in
        problem += (
            left == digit + CAPTURE_DIGIT_BASE * carry_out,
            f"ExactCaptureDigit_{suffix}_{digit_index}",
        )
        carry_in = carry_out
        carry_in_max = carry_out_max
        place *= CAPTURE_DIGIT_BASE

    problem += (carry_in == 0, f"ExactCaptureFinalCarry_{suffix}")
    return digits


def _integerize_decimal_row(
    coefficients: Dict[Tuple[int, int], Decimal],
    limit: Decimal,
) -> tuple[Dict[Tuple[int, int], int], int]:
    """Return an exact GCD-reduced non-negative integer packing row."""

    values = [*coefficients.values(), limit]
    common_exponent = min(value.as_tuple().exponent for value in values)
    with localcontext() as decimal_context:
        decimal_context.prec = 100
        integer_coefficients = {
            key: int(value.scaleb(-common_exponent))
            for key, value in coefficients.items()
        }
        integer_limit = int(limit.scaleb(-common_exponent))
    common_divisor = reduce(
        math.gcd,
        [integer_limit, *integer_coefficients.values()],
    )
    return (
        {
            key: value // common_divisor
            for key, value in integer_coefficients.items()
        },
        integer_limit // common_divisor,
    )


def _add_exact_decimal_upper_bound(
    problem: pulp.LpProblem,
    decisions,
    coefficients: Dict[Tuple[int, int], Decimal],
    limit: Decimal,
    suffix: str,
) -> None:
    """Encode ``sum(coefficients * decisions) <= limit`` with small integers.

    The selected activity plus a non-negative integer slack is constrained to
    equal the exact limit in base 1000. This avoids both a binary64 packing row
    and coefficients whose magnitude can destabilize CBC.
    """

    integer_coefficients, integer_limit = _integerize_decimal_row(
        coefficients,
        limit,
    )
    max_by_plant: Dict[int, int] = {}
    for (plant_id, _), coefficient in integer_coefficients.items():
        max_by_plant[plant_id] = max(
            max_by_plant.get(plant_id, 0),
            coefficient,
        )
    maximum_activity = sum(max_by_plant.values())
    digit_count = 1
    remaining = max(integer_limit, maximum_activity)
    while remaining >= CAPTURE_DIGIT_BASE:
        remaining //= CAPTURE_DIGIT_BASE
        digit_count += 1

    carry_in = None
    carry_in_max = 0
    place = 1
    for digit_index in range(digit_count):
        row_coefficients = {
            key: (coefficient // place) % CAPTURE_DIGIT_BASE
            for key, coefficient in integer_coefficients.items()
        }
        max_digit_by_plant: Dict[int, int] = {}
        for (plant_id, _), coefficient in row_coefficients.items():
            max_digit_by_plant[plant_id] = max(
                max_digit_by_plant.get(plant_id, 0),
                coefficient,
            )
        slack_digit = pulp.LpVariable(
            f"physical_slack_{suffix}_{digit_index}",
            lowBound=0,
            upBound=CAPTURE_DIGIT_BASE - 1,
            cat=pulp.LpInteger,
        )
        maximum_left = (
            sum(max_digit_by_plant.values())
            + (CAPTURE_DIGIT_BASE - 1)
            + carry_in_max
        )
        carry_out_max = maximum_left // CAPTURE_DIGIT_BASE
        carry_out = pulp.LpVariable(
            f"physical_carry_{suffix}_{digit_index + 1}",
            lowBound=0,
            upBound=carry_out_max,
            cat=pulp.LpInteger,
        )
        left = _linear_expression(
            (decisions[key], coefficient)
            for key, coefficient in row_coefficients.items()
            if coefficient
        ) + slack_digit
        if carry_in is not None:
            left += carry_in
        target_digit = (
            integer_limit // place
        ) % CAPTURE_DIGIT_BASE
        problem += (
            left == target_digit + CAPTURE_DIGIT_BASE * carry_out,
            f"ExactPhysicalDigit_{suffix}_{digit_index}",
        )
        carry_in = carry_out
        carry_in_max = carry_out_max
        place *= CAPTURE_DIGIT_BASE

    problem += (
        carry_in == 0,
        f"ExactPhysicalFinalCarry_{suffix}",
    )


def _add_exact_capture_target(
    problem: pulp.LpProblem,
    model_data: ModelData,
    capture_objective: IntegerCaptureObjective,
    decisions,
    target_integer: int,
    target_decimal: Decimal,
    suffix: str,
    *,
    digitwise: bool,
) -> None:
    if not digitwise:
        target_scaled = float(
            target_decimal * Decimal(str(model_data.co2_constraint_scale))
        )
        problem += (
            _captured_expression(
                model_data,
                decisions,
                scale=model_data.co2_constraint_scale,
            )
            >= target_scaled,
            "Stage1CapturedTarget",
        )
        return

    digits = _add_capture_digit_constraints(
        problem,
        capture_objective,
        decisions,
        suffix,
    )
    for digit_index, digit in enumerate(digits):
        target_digit = (
            target_integer // CAPTURE_DIGIT_BASE**digit_index
        ) % CAPTURE_DIGIT_BASE
        problem += (
            digit == target_digit,
            f"Stage1CapturedTargetDigit_{digit_index}",
        )


def _earlier_start_weight(model_data: ModelData, key: Tuple[int, int]) -> int:
    """Stage 3 weight of a start: years from the start to the horizon end."""
    return model_data.sys.planning_horizon_y + 1 - key[1]


def earlier_start_score(
    model_data: ModelData,
    solution: Dict[Tuple[int, int], float],
) -> int:
    """Stage 3 objective value (larger is better) of a binary schedule."""
    return sum(
        _earlier_start_weight(model_data, key)
        for key in model_data.allowed_starts
        if solution.get(key, 0.0) > 0.5
    )


def _cost_expression(model_data: ModelData, decisions):
    """Return a coarse monetary objective used only to obtain a safe upper bound."""
    return pulp.lpSum(
        decisions[key]
        * (model_data.capture_cost_if_started_euro[key] / model_data.cost_scale_euro)
        for key in model_data.allowed_starts
    )


def _build_integer_cost_objective(
    model_data: ModelData,
    upper_bound_euro: Decimal | None = None,
    *,
    allow_wide: bool = False,
) -> IntegerCostObjective | None:
    """Build an exact GCD-reduced integer objective safe for binary64 CBC input."""
    eligible = [
        key
        for key in model_data.allowed_starts
        if upper_bound_euro is None
        or model_data.capture_cost_if_started_decimal[key] <= upper_bound_euro
    ]
    if not eligible:
        return None

    common_exponent = min(
        model_data.capture_cost_if_started_decimal[key].as_tuple().exponent
        for key in eligible
    )
    integer_costs: Dict[Tuple[int, int], int] = {}
    for key in eligible:
        decimal_tuple = model_data.capture_cost_if_started_decimal[key].as_tuple()
        coefficient = int("".join(str(digit) for digit in decimal_tuple.digits))
        if decimal_tuple.sign:
            coefficient = -coefficient
        integer_costs[key] = coefficient * 10 ** (
            decimal_tuple.exponent - common_exponent
        )

    common_divisor = reduce(math.gcd, integer_costs.values())
    weights = {key: value // common_divisor for key, value in integer_costs.items()}
    max_by_plant: Dict[int, int] = {}
    max_start_by_plant: Dict[int, int] = {}
    for (plant_id, _), weight in weights.items():
        max_by_plant[plant_id] = max(max_by_plant.get(plant_id, 0), weight)
    for plant_id, year_index in weights:
        max_start_by_plant[plant_id] = max(
            max_start_by_plant.get(plant_id, 0),
            year_index,
        )
    max_possible_value = sum(max_by_plant.values())
    max_start_sum = sum(max_start_by_plant.values())
    priority_multiplier = max_start_sum + 1
    max_combined_value = (
        max_possible_value * priority_multiplier + max_start_sum
    )
    if max_combined_value > MAX_EXACT_COST_INTEGER and not allow_wide:
        return None

    return IntegerCostObjective(
        weights=weights,
        excluded_starts=frozenset(set(model_data.allowed_starts) - set(eligible)),
        unit_euro=Decimal(f"{common_divisor}e{common_exponent}"),
        max_possible_value=max_possible_value,
        max_start_sum=max_start_sum,
        priority_multiplier=priority_multiplier,
        max_combined_value=max_combined_value,
    )


def _integer_cost_expression(cost_objective: IntegerCostObjective, decisions):
    return pulp.lpSum(
        decisions[key] * cost_objective.weights[key]
        for key in cost_objective.weights
    )


def _add_cost_domain_constraints(
    problem: pulp.LpProblem,
    cost_objective: IntegerCostObjective,
    decisions,
) -> None:
    for plant_id, year_index in cost_objective.excluded_starts:
        problem += (
            decisions[(plant_id, year_index)] == 0,
            f"CostUpperBound_P{plant_id}_Y{year_index}",
        )


def _add_cost_digit_constraints(
    problem: pulp.LpProblem,
    cost_objective: IntegerCostObjective,
    decisions,
    suffix: str,
) -> List[pulp.LpVariable]:
    """Represent the exact selected integer cost as bounded base-1000 digits."""
    digit_count = 1
    remaining = cost_objective.max_possible_value
    while remaining >= COST_DIGIT_BASE:
        remaining //= COST_DIGIT_BASE
        digit_count += 1

    digits: List[pulp.LpVariable] = []
    carry_in = None
    carry_in_max = 0
    place = 1
    for digit_index in range(digit_count):
        digit = pulp.LpVariable(
            f"cost_digit_{suffix}_{digit_index}",
            lowBound=0,
            upBound=COST_DIGIT_BASE - 1,
            cat=pulp.LpInteger,
        )
        digits.append(digit)
        coefficients = {
            key: (weight // place) % COST_DIGIT_BASE
            for key, weight in cost_objective.weights.items()
        }
        max_digit_by_plant: Dict[int, int] = {}
        for (plant_id, _), coefficient in coefficients.items():
            max_digit_by_plant[plant_id] = max(
                max_digit_by_plant.get(plant_id, 0),
                coefficient,
            )
        carry_out_max = (
            sum(max_digit_by_plant.values()) + carry_in_max
        ) // COST_DIGIT_BASE
        carry_out = pulp.LpVariable(
            f"cost_carry_{suffix}_{digit_index + 1}",
            lowBound=0,
            upBound=carry_out_max,
            cat=pulp.LpInteger,
        )
        left = _linear_expression(
            (decisions[key], coefficient)
            for key, coefficient in coefficients.items()
            if coefficient
        )
        if carry_in is not None:
            left += carry_in
        problem += (
            left == digit + COST_DIGIT_BASE * carry_out,
            f"ExactCostDigit_{suffix}_{digit_index}",
        )
        carry_in = carry_out
        carry_in_max = carry_out_max
        place *= COST_DIGIT_BASE

    problem += (carry_in == 0, f"ExactCostFinalCarry_{suffix}")
    return digits


def _add_core_constraints(problem: pulp.LpProblem, model_data: ModelData, decisions) -> None:
    # Group decisions in one pass: per-plant and per-year scans of the full
    # decision list were quadratic and dominated model construction.
    starts_by_plant: Dict[int, List[Tuple[int, int]]] = {}
    active_by_year: Dict[int, Dict[Tuple[int, int], Decimal]] = {}
    for key in model_data.allowed_starts:
        plant_id, start_index = key
        starts_by_plant.setdefault(plant_id, []).append(key)
        annual = model_data.captured_co2_mtpy_decimal[plant_id]
        for year_index in range(
            start_index,
            start_index + model_data.active_years_if_started[key],
        ):
            active_by_year.setdefault(year_index, {})[key] = annual

    for plant in model_data.plants:
        plant_starts = starts_by_plant.get(plant.id)
        if plant_starts:
            problem += (
                _linear_expression((decisions[key], 1) for key in plant_starts) <= 1,
                f"SingleStart_P{plant.id}",
            )

    _add_exact_decimal_upper_bound(
        problem,
        decisions,
        model_data.captured_co2_if_started_decimal,
        Decimal(str(model_data.sys.cumulative_storage_capacity_mt)),
        "StorageLimit",
    )

    for year_index in range(1, model_data.sys.planning_horizon_y + 1):
        active = active_by_year.get(year_index)
        if active:
            _add_exact_decimal_upper_bound(
                problem,
                decisions,
                active,
                Decimal(str(model_data.sys.annual_hub_capacity_mtpy)),
                f"HubCapacity_Y{year_index}",
            )


def interpret_solver_termination(
    problem: pulp.LpProblem,
    status_code: Optional[int],
    error: Optional[str],
) -> SolverTermination:
    """Map PuLP/CBC status plus solution status to one application contract."""
    if error == WORKFLOW_DEADLINE_MESSAGE:
        return SolverTermination(
            OptimizationStatus.NO_SOLUTION,
            "Not Solved",
            "No Solution Found",
            error,
        )
    if error is not None:
        return SolverTermination(
            OptimizationStatus.SOLVER_ERROR,
            "Solver Error",
            "No Solution Found",
            error,
        )

    raw_status_code = status_code if status_code is not None else problem.status
    pulp_status = pulp.LpStatus.get(raw_status_code, f"Unknown ({raw_status_code})")
    solution_code = getattr(problem, "sol_status", pulp.LpSolutionNoSolutionFound)
    pulp_solution_status = pulp.LpSolution.get(
        solution_code,
        f"Unknown ({solution_code})",
    )

    if raw_status_code == pulp.LpStatusInfeasible:
        semantic = OptimizationStatus.INFEASIBLE
    elif raw_status_code == pulp.LpStatusUnbounded:
        semantic = OptimizationStatus.UNBOUNDED
    elif solution_code == pulp.LpSolutionOptimal:
        semantic = OptimizationStatus.OPTIMAL
    elif solution_code == pulp.LpSolutionIntegerFeasible:
        semantic = OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL
    elif raw_status_code in {
        pulp.LpStatusNotSolved,
        pulp.LpStatusUndefined,
        pulp.LpStatusOptimal,
    }:
        semantic = OptimizationStatus.NO_SOLUTION
    else:
        semantic = OptimizationStatus.SOLVER_ERROR

    return SolverTermination(
        semantic,
        pulp_status,
        pulp_solution_status,
    )


def _termination_diagnostics(
    termination: SolverTermination,
    stage: int,
) -> Dict[str, object]:
    diagnostics: Dict[str, object] = {
        "stage": stage,
        "pulp_status": termination.pulp_status,
        "pulp_solution_status": termination.pulp_solution_status,
        "solver_status": termination.status.value,
    }
    if termination.error is not None:
        diagnostics["message"] = termination.error
    return diagnostics


def _solve_in_temp_directory(problem: pulp.LpProblem, solver) -> int:
    # PuLP splits its CBC command on whitespace. Give CBC local filenames and
    # a private working directory without changing the host process's cwd.
    with tempfile.TemporaryDirectory(dir=solver.tmpDir) as directory:
        mps = os.path.join(directory, "model.mps")
        sol = os.path.join(directory, "result.sol")
        variables, names, rows, _ = problem.writeMPS(mps, rename=True)
        args = [os.path.abspath(solver.path), "model.mps"]
        if problem.sense == pulp.LpMaximize:
            args.append("-max")
        args.extend(["-sec", str(solver.timeLimit)])
        for option in [*solver.options, *solver.getOptions()]:
            name, value = option.split(maxsplit=1)
            args.extend(["-" + name, value])
        args.extend(["-branch", "-printingOptions", "all", "-solution", "result.sol"])
        subprocess.run(
            args, cwd=directory, check=True, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        status, values, dj, pi, slack, solution_status = solver.readsol_MPS(
            sol, problem, variables, names, rows
        )
        problem.assignVarsVals(values)
        problem.assignVarsDj(dj)
        problem.assignConsPi(pi)
        problem.assignConsSlack(slack, activity=True)
        problem.assignStatus(status, solution_status)
        return status


def _solve(
    problem: pulp.LpProblem,
    time_limit_seconds: float = SOLVER_TIME_LIMIT_SECONDS,
) -> tuple[Optional[int], Optional[str]]:
    try:
        solver = pulp.PULP_CBC_CMD(
            msg=False,
            timeLimit=time_limit_seconds,
            gapRel=0.0,
            gapAbs=0.0,
            options=[f"primalTolerance {CBC_PRIMAL_TOLERANCE}"],
        )
        if any(char.isspace() for char in solver.tmpDir):
            return _solve_in_temp_directory(problem, solver), None
        return problem.solve(solver), None
    except (pulp.PulpSolverError, OSError, subprocess.CalledProcessError) as exc:
        return None, str(exc)


def _extract_solution(model_data: ModelData, decisions) -> Dict[Tuple[int, int], float]:
    return {key: float(pulp.value(decisions[key]) or 0.0) for key in model_data.allowed_starts}


def _evaluate_solution(
    model_data: ModelData, solution: Dict[Tuple[int, int], float]
) -> tuple[float, float]:
    capture = float(_evaluate_capture_decimal(model_data, solution))
    cost = _evaluate_solution_decimal(model_data, solution)
    return capture, float(cost)


def _evaluate_capture_decimal(
    model_data: ModelData,
    solution: Dict[Tuple[int, int], float],
) -> Decimal:
    return _sum_model_decimals(
        model_data.captured_co2_if_started_decimal[key]
        for key in model_data.allowed_starts
        if solution.get(key, 0.0) > 0.5
    )


def _sum_model_decimals(values: Iterable[Decimal]) -> Decimal:
    # Bounded input exponents, at most 100 years and 5,000 plants fit in 100 digits.
    with localcontext() as context:
        context.prec = 100
        return sum(values, Decimal(0))


def _capture_target_is_preserved(
    model_data: ModelData,
    solution: Dict[Tuple[int, int], float],
    target: Decimal,
) -> bool:
    return _evaluate_capture_decimal(model_data, solution) >= target


def _evaluate_solution_decimal(
    model_data: ModelData,
    solution: Dict[Tuple[int, int], float],
) -> Decimal:
    return _sum_model_decimals(
        model_data.capture_cost_if_started_decimal[key]
        for key in model_data.allowed_starts
        if solution.get(key, 0.0) > 0.5
    )


def _evaluate_integer_cost(
    cost_objective: IntegerCostObjective,
    solution: Dict[Tuple[int, int], float],
) -> int:
    return sum(
        weight
        for key, weight in cost_objective.weights.items()
        if solution.get(key, 0.0) > 0.5
    )


def _evaluate_integer_capture(
    capture_objective: IntegerCaptureObjective,
    solution: Dict[Tuple[int, int], float],
) -> int:
    return sum(
        weight
        for key, weight in capture_objective.weights.items()
        if solution.get(key, 0.0) > 0.5
    )


def _physical_violation_covers(
    model_data: ModelData,
    solution: Dict[Tuple[int, int], float],
) -> List[Tuple[str, Tuple[Tuple[int, int], ...]]]:
    """Return exact-Decimal binary covers that violate a physical limit.

    Every returned set is a valid cover: selecting all of its positive-flow
    decisions exceeds storage or one annual-capacity row. Consequently the
    inequality ``sum(cover) <= len(cover) - 1`` removes only physically
    infeasible schedules, independently of CBC's scaled-row tolerance.
    """

    selected_keys = tuple(
        key
        for key in model_data.allowed_starts
        if solution.get(key, 0.0) > 0.5
    )
    violations: List[Tuple[str, Tuple[Tuple[int, int], ...]]] = []

    storage_used = _sum_model_decimals(
        model_data.captured_co2_if_started_decimal[key] for key in selected_keys
    )
    storage_limit = Decimal(str(model_data.sys.cumulative_storage_capacity_mt))
    if selected_keys and storage_used > storage_limit:
        violations.append(("solution exceeds cumulative storage capacity", selected_keys))

    for year_index in range(1, model_data.sys.planning_horizon_y + 1):
        active_keys = tuple(
            key
            for key in selected_keys
            if key[1]
            <= year_index
            <= key[1] + model_data.active_years_if_started[key] - 1
        )
        annual_load = _sum_model_decimals(
            model_data.captured_co2_mtpy_decimal[plant_id] for plant_id, _ in active_keys
        )
        annual_limit = Decimal(str(model_data.sys.annual_hub_capacity_mtpy))
        if active_keys and annual_load > annual_limit:
            violations.append(
                (
                    f"solution exceeds annual hub capacity in year index {year_index}",
                    active_keys,
                )
            )

    return violations


def _solution_invariant_error(
    model_data: ModelData, solution: Dict[Tuple[int, int], float]
) -> Optional[str]:
    violations = _physical_violation_covers(model_data, solution)
    return violations[0][0] if violations else None


def _echo_progress(message: str) -> None:
    """Print a progress line without letting console encoding break a solve.

    Messages contain Unicode (``CO₂``, user plant names). A redirected stdout
    on Windows often uses a legacy code page such as cp1251, where a plain
    ``print`` raises ``UnicodeEncodeError``. Unrepresentable characters are
    escaped for the console only; callers still receive the original text.
    """

    stream = sys.stdout
    if stream is None:
        return
    try:
        print(message, file=stream)
    except UnicodeEncodeError:
        encoding = getattr(stream, "encoding", None) or "ascii"
        safe = message.encode(encoding, errors="backslashreplace").decode(encoding)
        try:
            print(safe, file=stream)
        except (OSError, ValueError):
            pass
    except (OSError, ValueError):
        # A closed or detached console must not abort the optimization.
        pass


def solve_optimization(
    model_data: ModelData,
    log_callback: Optional[Callable[[str], None]] = None,
    *,
    solver_time_limit_seconds: Optional[float] = None,
) -> OptimizationOutcome:
    """Solve capture, cost, and tie-break objectives lexicographically."""

    if solver_time_limit_seconds is None:
        workflow_time_budget_seconds = float(SOLVER_TIME_LIMIT_SECONDS)
    else:
        if solver_time_limit_seconds <= 0 or not math.isfinite(solver_time_limit_seconds):
            raise ValueError("solver_time_limit_seconds must be a positive finite number")
        workflow_time_budget_seconds = float(solver_time_limit_seconds)
    workflow_started = monotonic()
    workflow_deadline = workflow_started + workflow_time_budget_seconds
    solver_call_count = 0
    physical_cover_cut_count = 0
    lexicographic_target_cut_count = 0
    deadline_exhausted = False

    def log(message: str) -> None:
        if log_callback:
            log_callback(message)
        _echo_progress(message)

    def run_solver(
        problem: pulp.LpProblem,
        decisions=None,
        *,
        minimum_capture_decimal: Optional[Decimal] = None,
    ) -> tuple[Optional[int], Optional[str]]:
        nonlocal solver_call_count, physical_cover_cut_count
        nonlocal lexicographic_target_cut_count, deadline_exhausted
        excluded_physical_covers: set[frozenset[Tuple[int, int]]] = set()
        excluded_target_candidates: set[frozenset[Tuple[int, int]]] = set()
        while True:
            remaining_seconds = workflow_deadline - monotonic()
            if remaining_seconds <= 0:
                deadline_exhausted = True
                return pulp.LpStatusNotSolved, WORKFLOW_DEADLINE_MESSAGE
            solver_call_count += 1
            try:
                signature(_solve).bind(problem, remaining_seconds)
            except TypeError:
                # Preserve compatibility with controlled one-argument solver
                # substitutes used by status-contract integration harnesses.
                result = _solve(problem)
            else:
                result = _solve(problem, remaining_seconds)
            if monotonic() >= workflow_deadline:
                deadline_exhausted = True

            if decisions is None:
                return result
            status_code, error = result
            termination = interpret_solver_termination(problem, status_code, error)
            if termination.status not in {
                OptimizationStatus.OPTIMAL,
                OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL,
            }:
                return result

            candidate = _extract_solution(model_data, decisions)
            violations = _physical_violation_covers(model_data, candidate)
            candidate_capture_decimal = _evaluate_capture_decimal(model_data, candidate)
            target_shortfall = (
                minimum_capture_decimal - candidate_capture_decimal
                if minimum_capture_decimal is not None
                else Decimal(0)
            )
            target_violated = (
                minimum_capture_decimal is not None
                and target_shortfall > LEXICOGRAPHIC_CAPTURE_TOLERANCE_MT
            )
            if not violations and not target_violated:
                return result

            unique_covers: Dict[frozenset[Tuple[int, int]], str] = {}
            for message, cover in violations:
                unique_covers.setdefault(frozenset(cover), message)
            for cover_set in unique_covers:
                if cover_set in excluded_physical_covers:
                    if (
                        termination.status
                        == OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL
                    ):
                        return result
                    return None, (
                        "CBC repeated a candidate excluded by an exact physical "
                        "cover cut."
                    )
                excluded_physical_covers.add(cover_set)
                cover = tuple(sorted(cover_set))
                if not cover:
                    return None, "CBC returned an invalid empty physical cover"
                physical_cover_cut_count += 1
                problem += (
                    pulp.lpSum(decisions[key] for key in cover) <= len(cover) - 1,
                    f"ExactPhysicalCover_{physical_cover_cut_count}",
                )
            if unique_covers:
                log(
                    "CBC candidate failed exact physical verification; added "
                    f"{len(unique_covers)} valid binary cover cut(s) and re-solving."
                )

            if target_violated:
                selected = frozenset(
                    key
                    for key in model_data.allowed_starts
                    if candidate.get(key, 0.0) > 0.5
                )
                if selected in excluded_target_candidates:
                    if (
                        termination.status
                        == OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL
                    ):
                        return result
                    return None, (
                        "CBC repeated a candidate excluded by an exact Stage 1 "
                        "target recovery cut."
                    )
                excluded_target_candidates.add(selected)
                unselected = tuple(
                    key
                    for key in model_data.allowed_starts
                    if candidate.get(key, 0.0) <= 0.5
                )
                if not unselected:
                    return None, (
                        "CBC candidate failed the exact Stage 1 capture target, "
                        "but no valid lexicographic recovery cut exists."
                    )
                lexicographic_target_cut_count += 1
                problem += (
                    pulp.lpSum(decisions[key] for key in unselected) >= 1,
                    f"ExactCaptureTarget_{lexicographic_target_cut_count}",
                )
                log(
                    "CBC candidate failed exact Stage 1 target verification by "
                    f"{target_shortfall} Mt; added a valid lexicographic recovery "
                    "cut and re-solving."
                )

    def deadline_reached() -> bool:
        """Refresh the shared deadline flag before building the next stage.

        Model construction is not interruptible, so a stage is not built at
        all once the workflow budget is spent.
        """
        nonlocal deadline_exhausted
        if monotonic() >= workflow_deadline:
            deadline_exhausted = True
        return deadline_exhausted

    def finish(
        status: OptimizationStatus,
        *,
        solution: Optional[Dict[Tuple[int, int], float]] = None,
        diagnostics: Optional[Dict[str, object]] = None,
    ) -> OptimizationOutcome:
        elapsed_seconds = max(0.0, monotonic() - workflow_started)
        combined = dict(diagnostics or {})
        combined.update(
            {
                "solver_time_limit_scope": "overall_workflow",
                "solver_time_budget_seconds": workflow_time_budget_seconds,
                "solver_elapsed_seconds": elapsed_seconds,
                "solver_calls": solver_call_count,
                "physical_cover_cuts": physical_cover_cut_count,
                "lexicographic_target_cuts": lexicographic_target_cut_count,
                "solver_deadline_exhausted": deadline_exhausted,
            }
        )
        return OptimizationOutcome(status, solution=solution, diagnostics=combined)

    def deadline_fallback(
        solution: Dict[Tuple[int, int], float],
        *,
        stage: int,
        message: str,
        diagnostics: Optional[Dict[str, object]] = None,
    ) -> OptimizationOutcome:
        invariant_error = _solution_invariant_error(model_data, solution)
        combined = dict(diagnostics or {})
        combined.update({"stage": stage, "message": message})
        if invariant_error is not None:
            combined["message"] = (
                f"{message} The fallback incumbent failed verification: "
                f"{invariant_error}"
            )
            return finish(OptimizationStatus.NO_SOLUTION, diagnostics=combined)
        capture, cost = _evaluate_solution(model_data, solution)
        combined.update(
            {
                "solver_status": OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL.value,
                "final_capture_mt": capture,
                "final_cost_euro": cost,
            }
        )
        return finish(
            OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL,
            solution=solution,
            diagnostics=combined,
        )

    def stage2_failure_fallback(
        solution: Dict[Tuple[int, int], float],
        termination: SolverTermination,
        *,
        pass_name: str,
        fallback_name: str,
        diagnostics: Dict[str, object],
    ) -> OptimizationOutcome:
        """Return a verified schedule when a Stage 2 solve cannot be used.

        Stage 1 is already proven, so ``solution`` satisfies the Stage 2 model.
        CBC answers such as ``infeasible`` are therefore numerical failures and
        must not be reported to the user as an infeasible scenario.
        """

        if termination.status == OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL:
            message = (
                f"The incumbent of {pass_name} failed exact verification; "
                f"{fallback_name} is returned, but minimum cost was not proven."
            )
        elif deadline_exhausted:
            message = (
                f"Overall solver time budget was exhausted during {pass_name}; "
                f"{fallback_name} is returned, but minimum cost was not proven."
            )
        else:
            message = (
                f"CBC reported '{termination.status.value}' in {pass_name} "
                f"although {fallback_name} satisfies that model; it is returned, "
                "but minimum cost was not proven."
            )
        return deadline_fallback(
            solution,
            stage=2,
            message=message,
            diagnostics={
                **diagnostics,
                "solver_reported_status": termination.status.value,
            },
        )

    if not model_data.allowed_starts:
        message = format_presolve_reasons(model_data)
        log(message)
        return finish(
            status=OptimizationStatus.NO_ALLOWED_STARTS,
            solution={},
            diagnostics={"message": message, "presolve_reasons": model_data.presolve_reasons},
        )

    capture_objective = _build_integer_capture_objective(model_data)
    exact_stage1_choice_count = _exact_stage1_choice_count(model_data)
    capture_enumerated = (
        exact_stage1_choice_count <= MAX_EXACT_STAGE1_ENUMERATION_CHOICES
    )
    capture_digitwise = not capture_enumerated
    stage1 = pulp.LpProblem("Max_Captured_CO2_Exact_Integer", pulp.LpMaximize)
    decisions1 = _decision_variables(model_data, "stage1")
    capture_digits1: List[pulp.LpVariable] = []
    if capture_digitwise:
        capture_digits1 = _add_capture_digit_constraints(
            stage1,
            capture_objective,
            decisions1,
            "stage1",
        )
        stage1 += 0
    else:
        stage1 += _captured_expression(model_data, decisions1)
    _add_core_constraints(stage1, model_data, decisions1)
    log(f"Solving Stage 1 with {len(model_data.allowed_starts)} possible start decisions...")
    stage1_partial_solution = None
    if capture_digitwise:
        termination1 = None
        for digit_index in range(len(capture_digits1) - 1, -1, -1):
            stage1.setObjective(capture_digits1[digit_index])
            status_code, error = run_solver(stage1, decisions1)
            termination1 = interpret_solver_termination(stage1, status_code, error)
            if termination1.status != OptimizationStatus.OPTIMAL:
                break
            stage1_partial_solution = _extract_solution(model_data, decisions1)
            optimum_digit = int(
                round(float(pulp.value(capture_digits1[digit_index])))
            )
            stage1 += (
                capture_digits1[digit_index] == optimum_digit,
                f"ExactCaptureOptimumDigit_{digit_index}",
            )
        assert termination1 is not None
    else:
        status_code, error = run_solver(stage1, decisions1)
        termination1 = interpret_solver_termination(stage1, status_code, error)
    log(
        "Stage 1 solver status: "
        f"{termination1.status.value} "
        f"(PuLP={termination1.pulp_status}, solution={termination1.pulp_solution_status})"
    )
    enumerated_stage1_solution = None
    if (
        capture_enumerated
        and termination1.status == OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL
    ):
        incumbent = _extract_solution(model_data, decisions1)
        invariant_error = _solution_invariant_error(model_data, incumbent)
        if invariant_error is not None:
            return finish(
                OptimizationStatus.NO_SOLUTION,
                diagnostics={
                    **_termination_diagnostics(termination1, 1),
                    "message": (
                        "Stage 1 incumbent failed feasibility verification: "
                        f"{invariant_error}"
                    ),
                },
            )
        incumbent_capture, incumbent_cost = _evaluate_solution(
            model_data,
            incumbent,
        )
        return finish(
            OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL,
            solution=incumbent,
            diagnostics={
                **_termination_diagnostics(termination1, 1),
                "message": (
                    "Stage 1 returned a feasible incumbent; maximum capture "
                    "was not proven."
                ),
                "final_capture_mt": incumbent_capture,
                "final_cost_euro": incumbent_cost,
                "capture_conditioning": "exact_decimal_enumeration",
                "capture_enumeration_choices": exact_stage1_choice_count,
            },
        )
    if capture_enumerated and deadline_exhausted:
        if termination1.status == OptimizationStatus.OPTIMAL:
            incumbent = _extract_solution(model_data, decisions1)
            if _solution_invariant_error(model_data, incumbent) is None:
                return deadline_fallback(
                    incumbent,
                    stage=1,
                    message=(
                        "Overall solver time budget was exhausted before exact "
                        "Stage 1 enumeration; the CBC candidate is feasible, "
                        "but maximum capture was not independently proven."
                    ),
                    diagnostics={
                        "capture_conditioning": "exact_decimal_enumeration",
                        "capture_enumeration_choices": exact_stage1_choice_count,
                    },
                )
        diagnostics = _termination_diagnostics(termination1, 1)
        status = termination1.status
        if status in {OptimizationStatus.INFEASIBLE, OptimizationStatus.UNBOUNDED}:
            # A time-limited CBC run proves nothing about this always
            # feasible model; report the timeout instead.
            status = OptimizationStatus.NO_SOLUTION
            diagnostics.update(
                {
                    "message": (
                        "Overall solver time budget was exhausted before Stage 1 "
                        "found a verified incumbent."
                    ),
                    "solver_status": status.value,
                    "solver_reported_status": termination1.status.value,
                }
            )
        return finish(status, diagnostics=diagnostics)
    if capture_enumerated and termination1.status == OptimizationStatus.SOLVER_ERROR:
        return finish(
            termination1.status,
            diagnostics=_termination_diagnostics(termination1, 1),
        )
    if capture_enumerated:
        enumerated_stage1_solution, enumeration_completed = _enumerate_exact_stage1(
            model_data,
            workflow_deadline,
        )
        if enumeration_completed:
            log(
                "Stage 1 optimum independently proven by exact integer "
                f"enumeration of {exact_stage1_choice_count} schedules."
            )
        else:
            deadline_exhausted = True
            candidate = enumerated_stage1_solution
            if (
                termination1.status
                in {
                    OptimizationStatus.OPTIMAL,
                    OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL,
                }
            ):
                solver_candidate = _extract_solution(model_data, decisions1)
                if _solution_invariant_error(model_data, solver_candidate) is None:
                    candidate = solver_candidate
            return deadline_fallback(
                candidate,
                stage=1,
                message=(
                    "Overall solver time budget was exhausted before exact "
                    "Stage 1 enumeration completed; a verified feasible "
                    "incumbent is returned, but maximum capture was not proven."
                ),
                diagnostics={
                    "capture_conditioning": "exact_decimal_enumeration",
                    "capture_enumeration_choices": exact_stage1_choice_count,
                },
            )

    if not capture_enumerated and termination1.status != OptimizationStatus.OPTIMAL:
        incumbent = None
        diagnostics = _termination_diagnostics(termination1, 1)
        if termination1.status == OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL:
            incumbent = _extract_solution(model_data, decisions1)
            invariant_error = _solution_invariant_error(model_data, incumbent)
            if invariant_error is not None:
                diagnostics["message"] = (
                    "Stage 1 incumbent failed feasibility verification: "
                    f"{invariant_error}"
                )
                return finish(
                    OptimizationStatus.NO_SOLUTION,
                    diagnostics=diagnostics,
                )
            incumbent_capture, incumbent_cost = _evaluate_solution(model_data, incumbent)
            diagnostics.update(
                {
                    "message": "Stage 1 returned a feasible incumbent; maximum capture was not proven.",
                    "final_capture_mt": incumbent_capture,
                    "final_cost_euro": incumbent_cost,
                }
            )
        elif stage1_partial_solution is not None:
            # Earlier digits were proven; their verified schedule remains a
            # valid incumbent whatever stopped the next digit solve.
            incumbent = stage1_partial_solution
            invariant_error = _solution_invariant_error(model_data, incumbent)
            if invariant_error is not None:
                diagnostics["message"] = (
                    "Stage 1 partial digitwise incumbent failed feasibility "
                    f"verification: {invariant_error}"
                )
                return finish(
                    OptimizationStatus.NO_SOLUTION,
                    diagnostics=diagnostics,
                )
            incumbent_capture, incumbent_cost = _evaluate_solution(
                model_data,
                incumbent,
            )
            if deadline_exhausted:
                message = (
                    "Overall solver time budget was exhausted during exact "
                    "digitwise Stage 1; a feasible incumbent is returned, "
                    "but maximum capture was not proven."
                )
            else:
                message = (
                    f"CBC reported '{termination1.status.value}' during exact "
                    "digitwise Stage 1 although the model is always feasible; "
                    "the last verified incumbent is returned, but maximum "
                    "capture was not proven."
                )
            diagnostics.update(
                {
                    "message": message,
                    "solver_status": (
                        OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL.value
                    ),
                    "solver_reported_status": termination1.status.value,
                    "final_capture_mt": incumbent_capture,
                    "final_cost_euro": incumbent_cost,
                }
            )
            return finish(
                OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL,
                solution=incumbent,
                diagnostics=diagnostics,
            )
        elif termination1.status in {
            OptimizationStatus.INFEASIBLE,
            OptimizationStatus.UNBOUNDED,
        } and deadline_exhausted:
            # CBC stopped by a tiny time limit can label the run
            # "Infeasible" without proving anything: report the timeout.
            diagnostics.update(
                {
                    "message": (
                        "Overall solver time budget was exhausted before Stage 1 "
                        "found a verified incumbent."
                    ),
                    "solver_status": OptimizationStatus.NO_SOLUTION.value,
                    "solver_reported_status": termination1.status.value,
                }
            )
            return finish(OptimizationStatus.NO_SOLUTION, diagnostics=diagnostics)
        elif termination1.status in {
            OptimizationStatus.INFEASIBLE,
            OptimizationStatus.UNBOUNDED,
        }:
            # Every plant is optional and every binary is bounded, so the
            # empty schedule is feasible and the objective is finite. Such a
            # CBC answer is a numerical failure, not a property of the input.
            diagnostics.update(
                {
                    "message": (
                        f"CBC reported '{termination1.status.value}' at Stage 1, "
                        "but this model is always feasible and bounded (the "
                        "empty schedule satisfies every constraint). This is a "
                        "solver numerical failure, not an infeasible scenario."
                    ),
                    "solver_status": OptimizationStatus.NUMERICAL_ERROR.value,
                    "solver_reported_status": termination1.status.value,
                }
            )
            return finish(
                OptimizationStatus.NUMERICAL_ERROR,
                diagnostics=diagnostics,
            )
        return finish(
            termination1.status,
            solution=incumbent,
            diagnostics=diagnostics,
        )
    stage1_solution = (
        enumerated_stage1_solution
        if enumerated_stage1_solution is not None
        else _extract_solution(model_data, decisions1)
    )
    stage1_optimum_integer = _evaluate_integer_capture(
        capture_objective,
        stage1_solution,
    )
    if capture_digitwise:
        solver_capture_integer = sum(
            int(round(float(pulp.value(digit))))
            * CAPTURE_DIGIT_BASE**digit_index
            for digit_index, digit in enumerate(capture_digits1)
        )
        if solver_capture_integer != stage1_optimum_integer:
            return finish(
                OptimizationStatus.NUMERICAL_ERROR,
                diagnostics={
                    "stage": 1,
                    "message": (
                        "Stage 1 integer objective failed exact post-solve "
                        "verification."
                    ),
                    "solver_capture_integer": solver_capture_integer,
                    "recomputed_capture_integer": stage1_optimum_integer,
                },
            )
    stage1_optimum_decimal = _evaluate_capture_decimal(model_data, stage1_solution)
    stage1_optimum = float(stage1_optimum_decimal)
    log(f"Stage 1 completed. Maximum captured CO2: {stage1_optimum:.9f} Mt")
    if capture_enumerated:
        # One logical exact target cut is installed in every later stage by
        # fixing the GCD-reduced Stage 1 integer digits. Keep the historical
        # diagnostic counter inclusive of this target constraint.
        lexicographic_target_cut_count += 1
    if deadline_reached():
        return deadline_fallback(
            stage1_solution,
            stage=2,
            message=(
                "Overall solver time budget was exhausted after Stage 1; the "
                "maximum-capture schedule is returned, but minimum cost and "
                "the earlier-start tie-break were not proven."
            ),
            diagnostics={"stage1_optimum_mt": stage1_optimum},
        )

    cost_objective = _build_integer_cost_objective(model_data)
    cost_conditioning = "direct_integer"
    if cost_objective is None:
        coarse_stage2 = pulp.LpProblem("Min_Cost_Coarse_Upper_Bound", pulp.LpMinimize)
        coarse_decisions = _decision_variables(model_data, "stage2_coarse")
        coarse_stage2 += _cost_expression(model_data, coarse_decisions)
        _add_core_constraints(coarse_stage2, model_data, coarse_decisions)
        _add_exact_capture_target(
            coarse_stage2,
            model_data,
            capture_objective,
            coarse_decisions,
            stage1_optimum_integer,
            stage1_optimum_decimal,
            "stage2_coarse",
            digitwise=True,
        )
        log("Solving Stage 2 conditioning pass (feasible cost upper bound)...")
        status_code, error = run_solver(
            coarse_stage2,
            coarse_decisions,
            minimum_capture_decimal=stage1_optimum_decimal,
        )
        coarse_termination = interpret_solver_termination(coarse_stage2, status_code, error)
        log(
            "Stage 2 conditioning status: "
            f"{coarse_termination.status.value} "
            f"(PuLP={coarse_termination.pulp_status}, "
            f"solution={coarse_termination.pulp_solution_status})"
        )
        if coarse_termination.status != OptimizationStatus.OPTIMAL:
            diagnostics = _termination_diagnostics(coarse_termination, 2)
            diagnostics["stage1_optimum_mt"] = stage1_optimum
            diagnostics["cost_conditioning"] = "coarse_upper_bound"
            if coarse_termination.status == OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL:
                candidate = _extract_solution(model_data, coarse_decisions)
                candidate_capture, candidate_cost = _evaluate_solution(model_data, candidate)
                if (
                    _capture_target_is_preserved(
                        model_data,
                        candidate,
                        stage1_optimum_decimal,
                    )
                    and _solution_invariant_error(model_data, candidate) is None
                ):
                    diagnostics.update(
                        {
                            "message": (
                                "Stage 2 conditioning pass returned a feasible incumbent; "
                                "minimum cost was not proven."
                            ),
                            "final_capture_mt": candidate_capture,
                            "final_cost_euro": candidate_cost,
                        }
                    )
                    return finish(
                        OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL,
                        solution=candidate,
                        diagnostics=diagnostics,
                    )
            return stage2_failure_fallback(
                stage1_solution,
                coarse_termination,
                pass_name="the Stage 2 conditioning pass",
                fallback_name="the proven Stage 1 schedule",
                diagnostics=diagnostics,
            )

        coarse_solution = _extract_solution(model_data, coarse_decisions)
        coarse_capture, _ = _evaluate_solution(model_data, coarse_solution)
        if (
            not _capture_target_is_preserved(
                model_data,
                coarse_solution,
                stage1_optimum_decimal,
            )
            or _solution_invariant_error(model_data, coarse_solution) is not None
        ):
            return finish(
                OptimizationStatus.NUMERICAL_ERROR,
                diagnostics={
                    "stage": 2,
                    "message": "Stage 2 conditioning solution failed feasibility verification.",
                },
            )
        stage2_fallback_solution = coarse_solution
        if deadline_reached():
            return deadline_fallback(
                coarse_solution,
                stage=2,
                message=(
                    "Overall solver time budget was exhausted after the Stage 2 "
                    "conditioning pass; its feasible maximum-capture schedule is "
                    "returned, but exact minimum cost was not proven."
                ),
                diagnostics={
                    "stage1_optimum_mt": stage1_optimum,
                    "cost_conditioning": "coarse_upper_bound",
                },
            )
        coarse_upper_bound = _evaluate_solution_decimal(model_data, coarse_solution)
        cost_objective = _build_integer_cost_objective(
            model_data,
            upper_bound_euro=coarse_upper_bound,
        )
        cost_conditioning = "coarse_upper_bound_then_integer"
        if cost_objective is None:
            cost_objective = _build_integer_cost_objective(
                model_data,
                upper_bound_euro=coarse_upper_bound,
                allow_wide=True,
            )
            cost_conditioning = "coarse_upper_bound_then_digitwise_integer"
            if cost_objective is None:
                return finish(
                    OptimizationStatus.NUMERICAL_ERROR,
                    diagnostics={
                        "stage": 2,
                        "message": (
                            "The monetary objective could not be represented as "
                            "an exact finite integer after safe cost-bound pruning."
                        ),
                        "stage1_optimum_mt": stage1_optimum,
                        "coarse_cost_upper_bound_euro": float(coarse_upper_bound),
                    },
                )
    else:
        stage2_fallback_solution = stage1_solution

    stage2 = pulp.LpProblem("Min_Cost_Exact_Integer", pulp.LpMinimize)
    decisions2 = _decision_variables(model_data, "stage2")
    # PuLP writes MPS coefficients with 13 significant digits. Keep direct
    # monetary rows within one base digit; wider values use bounded equations.
    digitwise_cost = cost_objective.max_possible_value >= COST_DIGIT_BASE
    if digitwise_cost and cost_conditioning == "direct_integer":
        cost_conditioning = "digitwise_integer"
    elif digitwise_cost and cost_conditioning == "coarse_upper_bound_then_integer":
        cost_conditioning = "coarse_upper_bound_then_digitwise_integer"
    cost2 = None
    cost_digits2: List[pulp.LpVariable] = []
    if digitwise_cost:
        cost_digits2 = _add_cost_digit_constraints(
            stage2,
            cost_objective,
            decisions2,
            "stage2",
        )
        stage2 += 0
    else:
        cost2 = _integer_cost_expression(cost_objective, decisions2)
        stage2 += cost2
    _add_core_constraints(stage2, model_data, decisions2)
    _add_cost_domain_constraints(stage2, cost_objective, decisions2)
    _add_exact_capture_target(
        stage2,
        model_data,
        capture_objective,
        decisions2,
        stage1_optimum_integer,
        stage1_optimum_decimal,
        "stage2",
        digitwise=True,
    )
    if digitwise_cost:
        log("Solving Stage 2 (exact digitwise integer minimum monetary cost)...")
        termination2 = None
        for digit_index in range(len(cost_digits2) - 1, -1, -1):
            stage2.setObjective(cost_digits2[digit_index])
            status_code, error = run_solver(
                stage2,
                decisions2,
                minimum_capture_decimal=stage1_optimum_decimal,
            )
            termination2 = interpret_solver_termination(stage2, status_code, error)
            if termination2.status != OptimizationStatus.OPTIMAL:
                break
            stage2_fallback_solution = _extract_solution(model_data, decisions2)
            optimum_digit = int(round(float(pulp.value(cost_digits2[digit_index]))))
            stage2 += (
                cost_digits2[digit_index] == optimum_digit,
                f"ExactCostOptimumDigit_{digit_index}",
            )
        assert termination2 is not None
    else:
        log("Solving Stage 2 (exact integer minimum monetary cost)...")
        status_code, error = run_solver(
            stage2,
            decisions2,
            minimum_capture_decimal=stage1_optimum_decimal,
        )
        termination2 = interpret_solver_termination(stage2, status_code, error)
    log(
        "Stage 2 solver status: "
        f"{termination2.status.value} "
        f"(PuLP={termination2.pulp_status}, solution={termination2.pulp_solution_status})"
    )
    if termination2.status != OptimizationStatus.OPTIMAL:
        diagnostics = _termination_diagnostics(termination2, 2)
        diagnostics["stage1_optimum_mt"] = stage1_optimum
        diagnostics["cost_conditioning"] = cost_conditioning
        if termination2.status == OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL:
            candidate = _extract_solution(model_data, decisions2)
            candidate_capture, candidate_cost = _evaluate_solution(model_data, candidate)
            if (
                _capture_target_is_preserved(
                    model_data,
                    candidate,
                    stage1_optimum_decimal,
                )
                and _solution_invariant_error(model_data, candidate) is None
            ):
                diagnostics.update(
                    {
                        "message": (
                            "Stage 2 returned a feasible incumbent; minimum cost "
                            "was not proven."
                        ),
                        "final_capture_mt": candidate_capture,
                        "final_cost_euro": candidate_cost,
                    }
                )
                return finish(
                    OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL,
                    solution=candidate,
                    diagnostics=diagnostics,
                )
        return stage2_failure_fallback(
            stage2_fallback_solution,
            termination2,
            pass_name="Stage 2",
            fallback_name="the best previously verified maximum-capture schedule",
            diagnostics=diagnostics,
        )

    stage2_solution = _extract_solution(model_data, decisions2)
    stage2_integer_cost = _evaluate_integer_cost(cost_objective, stage2_solution)
    if digitwise_cost:
        solver_integer_cost = sum(
            int(round(float(pulp.value(digit)))) * COST_DIGIT_BASE**digit_index
            for digit_index, digit in enumerate(cost_digits2)
        )
    else:
        solver_integer_cost = int(round(float(pulp.value(cost2))))
    if solver_integer_cost != stage2_integer_cost:
        return finish(
            OptimizationStatus.NUMERICAL_ERROR,
            diagnostics={
                "stage": 2,
                "message": "Stage 2 integer objective failed exact post-solve verification.",
                "solver_integer_cost": solver_integer_cost,
                "recomputed_integer_cost": stage2_integer_cost,
            },
        )
    stage2_cost_decimal = _evaluate_solution_decimal(model_data, stage2_solution)
    stage2_capture_decimal = _evaluate_capture_decimal(model_data, stage2_solution)
    stage2_capture, stage2_cost = _evaluate_solution(model_data, stage2_solution)
    stage2_capture_shortfall = stage1_optimum_decimal - stage2_capture_decimal
    if stage2_capture_shortfall > LEXICOGRAPHIC_CAPTURE_TOLERANCE_MT:
        message = (
            "Stage 2 failed the post-solve capture invariant: "
            f"{stage2_capture_decimal} Mt < {stage1_optimum_decimal} Mt "
            f"(shortfall {stage2_capture_shortfall} Mt)"
        )
        log(message)
        return finish(
            OptimizationStatus.NUMERICAL_ERROR,
            diagnostics={
                "stage": 2,
                "message": message,
                "stage1_optimum_mt": stage1_optimum,
                "stage2_capture_mt": stage2_capture,
            },
        )
    if deadline_reached():
        return deadline_fallback(
            stage2_solution,
            stage=3,
            message=(
                "Overall solver time budget was exhausted after Stage 2 proved "
                "maximum capture and minimum cost; the Stage 2 schedule is returned, "
                "but the earlier-start tie-break was not proven."
            ),
            diagnostics={
                "stage1_optimum_mt": stage1_optimum,
                "stage2_minimum_cost_euro": stage2_cost,
                "cost_conditioning": cost_conditioning,
                "stage3_status": "not_started_deadline",
            },
        )

    # Earlier-start preference: maximize connected plant-years inside the
    # horizon, i.e. sum(horizon + 1 - start_index) over selected plants.
    # Unlike minimizing the plain sum of start indices, this never rewards
    # a schedule merely for connecting fewer plants.
    stage3 = pulp.LpProblem("Tie_Break_Earlier_Start", pulp.LpMaximize)
    decisions3 = _decision_variables(model_data, "stage3")
    start_sum3 = pulp.lpSum(
        decisions3[key] * _earlier_start_weight(model_data, key)
        for key in cost_objective.weights
    )
    if digitwise_cost:
        cost_digits3 = _add_cost_digit_constraints(
            stage3,
            cost_objective,
            decisions3,
            "stage3",
        )
        for digit_index, digit in enumerate(cost_digits3):
            target_digit = (
                stage2_integer_cost // COST_DIGIT_BASE**digit_index
            ) % COST_DIGIT_BASE
            stage3 += (
                digit == target_digit,
                f"Stage2CostDigitTarget_{digit_index}",
            )
    else:
        cost3 = _integer_cost_expression(cost_objective, decisions3)
        stage3 += (cost3 == stage2_integer_cost, "Stage2CostTarget")
    stage3 += start_sum3
    _add_core_constraints(stage3, model_data, decisions3)
    _add_cost_domain_constraints(stage3, cost_objective, decisions3)
    _add_exact_capture_target(
        stage3,
        model_data,
        capture_objective,
        decisions3,
        stage1_optimum_integer,
        stage1_optimum_decimal,
        "stage3",
        digitwise=True,
    )
    log("Solving Stage 3 (earlier-start tie-breaker)...")
    status_code, error = run_solver(
        stage3,
        decisions3,
        minimum_capture_decimal=stage1_optimum_decimal,
    )

    termination3 = interpret_solver_termination(stage3, status_code, error)
    log(
        "Stage 3 solver status: "
        f"{termination3.status.value} "
        f"(PuLP={termination3.pulp_status}, solution={termination3.pulp_solution_status})"
    )

    final_solution = stage2_solution
    final_status = OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL
    stage3_status = "fallback_to_proven_stage2"
    if termination3.status == OptimizationStatus.OPTIMAL:
        candidate = _extract_solution(model_data, decisions3)
        candidate_capture, candidate_cost = _evaluate_solution(model_data, candidate)
        candidate_cost_decimal = _evaluate_solution_decimal(model_data, candidate)
        capture_ok = _capture_target_is_preserved(
            model_data,
            candidate,
            stage1_optimum_decimal,
        )
        cost_ok = candidate_cost_decimal == stage2_cost_decimal
        if capture_ok and cost_ok:
            final_solution = candidate
            stage3_status = "optimal"
            final_status = OptimizationStatus.OPTIMAL
        else:
            stage3_status = "post_solve_invariant_failed"
    else:
        stage3_status = termination3.status.value

    invariant_error = _solution_invariant_error(model_data, final_solution)
    if invariant_error:
        log(f"Post-solve invariant failure: {invariant_error}")
        return finish(
            OptimizationStatus.NUMERICAL_ERROR,
            diagnostics={"stage": 3, "message": invariant_error},
        )

    final_capture, final_cost = _evaluate_solution(model_data, final_solution)
    if final_status == OptimizationStatus.OPTIMAL:
        log("Optimization completed with a proven optimal solution.")
        message = "All three lexicographic stages were proven optimal."
    else:
        log(
            "Feasible Stage 2 solution returned; the Stage 3 tie-break result "
            "was not proven."
        )
        if deadline_exhausted:
            message = (
                "Overall solver time budget was exhausted after capture and cost "
                "were proven; the Stage 2 schedule is returned and the earlier-start "
                "tie-break is not proven."
            )
        else:
            message = (
                "Capture and cost objectives were proven at Stage 2; "
                "the final earlier-start tie-break was not proven."
            )
    return finish(
        final_status,
        solution=final_solution,
        diagnostics={
            "stage1_optimum_mt": stage1_optimum,
            "capture_integer_unit_mt": float(capture_objective.unit_mt),
            "capture_integer_max_possible": capture_objective.max_possible_value,
            "capture_conditioning": (
                "exact_decimal_enumeration"
                if capture_enumerated
                else "digitwise_exact"
            ),
            "capture_enumeration_choices": exact_stage1_choice_count,
            "stage2_minimum_cost_euro": stage2_cost,
            "cost_scale_euro": model_data.cost_scale_euro,
            "cost_conditioning": cost_conditioning,
            "cost_integer_unit_euro": float(cost_objective.unit_euro),
            "cost_integer_max_possible": cost_objective.max_possible_value,
            "cost_integer_priority_multiplier": cost_objective.priority_multiplier,
            "cost_integer_max_combined": cost_objective.max_combined_value,
            "final_capture_mt": final_capture,
            "final_cost_euro": final_cost,
            "stage3_status": stage3_status,
            "stage3_objective": "max_connected_plant_years",
            "earlier_start_score": earlier_start_score(model_data, final_solution),
            "stage3_pulp_status": termination3.pulp_status,
            "stage3_pulp_solution_status": termination3.pulp_solution_status,
            "message": message,
            "co2_tolerance_mt": float(LEXICOGRAPHIC_CAPTURE_TOLERANCE_MT),
            "cost_tolerance_euro": 0.0,
        },
    )


def build_and_solve_optimizations(
    model_data: ModelData,
    log_callback: Optional[Callable[[str], None]] = None,
) -> Optional[Dict[Tuple[int, int], float]]:
    """Compatibility wrapper returning the historical solution/None contract."""
    outcome = solve_optimization(model_data, log_callback=log_callback)
    return outcome.solution if outcome.succeeded else None


def generate_results(
    model_data: ModelData,
    solution: Dict[Tuple[int, int], float],
    *,
    optimization_status: OptimizationStatus | str = OptimizationStatus.OPTIMAL,
    optimization_message: Optional[str] = None,
) -> Tuple[List[PlantOptResult], List[YearlyOptResult], SystemSummaryResult]:
    invariant_error = _solution_invariant_error(model_data, solution)
    if invariant_error:
        raise ValueError(f"Invalid solver solution: {invariant_error}")

    assigned_starts = {
        plant_id: year_index
        for (plant_id, year_index), value in solution.items()
        if value is not None and value > 0.5
    }
    plant_results: List[PlantOptResult] = []
    total_captured = 0.0
    total_cost = 0.0

    for plant in model_data.plants:
        operating_years = min(plant.remaining_life_y, model_data.sys.planning_horizon_y)
        total_generated = plant.co2_flow_mtpy * operating_years
        start_index = assigned_starts.get(plant.id)
        if start_index is not None:
            decision = (plant.id, start_index)
            active_years = model_data.active_years_if_started[decision]
            annual_captured = model_data.captured_co2_mtpy[plant.id]
            annual_residual = model_data.residual_co2_mtpy[plant.id]
            cumulative_captured = model_data.captured_co2_if_started_mt[decision]
            cumulative_residual = total_generated - cumulative_captured
            capture_cost = model_data.capture_cost_if_started_euro[decision]
            result = PlantOptResult(
                plant_id=plant.id,
                plant_name=plant.name,
                selected=True,
                start_year_index=start_index,
                start_calendar_year=model_data.sys.start_year + start_index - 1,
                active_years=active_years,
                annual_generated_co2_mtpy=plant.co2_flow_mtpy,
                annual_captured_co2_mtpy=annual_captured,
                annual_residual_co2_mtpy=annual_residual,
                cumulative_captured_co2_mt=cumulative_captured,
                cumulative_residual_co2_mt=cumulative_residual,
                total_capture_cost_euro=capture_cost,
            )
            total_captured += cumulative_captured
            total_cost += capture_cost
        else:
            result = PlantOptResult(
                plant_id=plant.id,
                plant_name=plant.name,
                selected=False,
                start_year_index=None,
                start_calendar_year=None,
                active_years=0,
                annual_generated_co2_mtpy=plant.co2_flow_mtpy,
                annual_captured_co2_mtpy=0.0,
                annual_residual_co2_mtpy=plant.co2_flow_mtpy,
                cumulative_captured_co2_mt=0.0,
                cumulative_residual_co2_mt=total_generated,
                total_capture_cost_euro=0.0,
            )
        plant_results.append(result)

    yearly_results: List[YearlyOptResult] = []
    for year_index in range(1, model_data.sys.planning_horizon_y + 1):
        hub_load = 0.0
        for plant_id, start_index in assigned_starts.items():
            active_years = model_data.active_years_if_started[(plant_id, start_index)]
            if start_index <= year_index <= start_index + active_years - 1:
                hub_load += model_data.captured_co2_mtpy[plant_id]
        if (
            hub_load > model_data.sys.annual_hub_capacity_mtpy
            and hub_load - model_data.sys.annual_hub_capacity_mtpy
            <= _constraint_tolerance(model_data.sys.annual_hub_capacity_mtpy)
        ):
            hub_load = model_data.sys.annual_hub_capacity_mtpy
        free_capacity = model_data.sys.annual_hub_capacity_mtpy - hub_load
        if (
            free_capacity < 0.0
            and abs(free_capacity)
            <= _constraint_tolerance(model_data.sys.annual_hub_capacity_mtpy)
        ):
            free_capacity = 0.0
        yearly_results.append(
            YearlyOptResult(
                year_index=year_index,
                calendar_year=model_data.sys.start_year + year_index - 1,
                hub_load_mtpy=hub_load,
                free_capacity_mtpy=free_capacity,
            )
        )

    average_cost = total_cost / (total_captured * 1_000_000) if total_captured else None
    storage_remaining = model_data.sys.cumulative_storage_capacity_mt - total_captured
    if (
        storage_remaining < 0.0
        and abs(storage_remaining)
        <= _constraint_tolerance(model_data.sys.cumulative_storage_capacity_mt)
    ):
        storage_remaining = 0.0
    status_value = (
        optimization_status.value
        if isinstance(optimization_status, OptimizationStatus)
        else str(optimization_status)
    )
    summary = SystemSummaryResult(
        total_captured_co2_mt=total_captured,
        total_capture_cost_euro=total_cost,
        average_capture_cost_euro_per_t=average_cost,
        storage_used_mt=total_captured,
        storage_remaining_mt=storage_remaining,
        optimization_status=status_value,
        optimization_message=optimization_message,
    )
    return plant_results, yearly_results, summary
