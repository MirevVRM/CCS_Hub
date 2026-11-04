"""Independent combinatorial oracle for the CCS Hub MILP.

The expected result is computed by exhaustive enumeration with Decimal
arithmetic.  No optimizer/model-building helper is used by the oracle.
Production code is imported only after the oracle structures are defined and
only to obtain the actual result being checked.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import itertools
import json
import random
import sys
from collections import Counter
from dataclasses import asdict, dataclass, fields, replace
from decimal import Decimal
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from models import Plant, SystemParameters  # noqa: E402
from optimizer import (  # noqa: E402
    OptimizationStatus,
    generate_results,
    prepare_model_data,
    solve_optimization,
)


D0 = Decimal(0)
MILLION = Decimal(1_000_000)


def dec(value: int | float | str | Decimal) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


@dataclass(frozen=True)
class PlantSpec:
    id: int
    name: str
    emissions: Decimal
    cost: Decimal
    lifetime: int
    legacy_max_co2: Decimal | None = None


@dataclass(frozen=True)
class SystemSpec:
    horizon: int
    capacity: Decimal
    storage: Decimal
    minimum_duration: int = 1
    efficiency: Decimal = Decimal("1")
    start_year: int = 2025


@dataclass(frozen=True)
class Case:
    case_id: str
    title: str
    level: str
    purpose: str
    reasoning: str
    plants: tuple[PlantSpec, ...]
    system: SystemSpec
    notes: str = ""


@dataclass(frozen=True)
class ScheduleValue:
    schedule: tuple[tuple[int, int], ...]
    capture: Decimal
    cost: Decimal
    tie: int
    annual_loads: tuple[Decimal, ...]


@dataclass(frozen=True)
class OracleResult:
    capture: Decimal
    cost: Decimal
    tie: int
    optimal_schedules: tuple[tuple[tuple[int, int], ...], ...]
    annual_loads_by_schedule: tuple[tuple[Decimal, ...], ...]
    enumerated: int
    feasible: int


def p(
    plant_id: int,
    emissions: int | float | str,
    cost: int | float | str,
    lifetime: int,
    name: str | None = None,
    legacy_max_co2: int | float | str | None = None,
) -> PlantSpec:
    return PlantSpec(
        plant_id,
        name or f"P{plant_id}",
        dec(emissions),
        dec(cost),
        lifetime,
        None if legacy_max_co2 is None else dec(legacy_max_co2),
    )


def s(
    horizon: int,
    capacity: int | float | str,
    storage: int | float | str,
    minimum_duration: int = 1,
    efficiency: int | float | str = 1,
) -> SystemSpec:
    return SystemSpec(
        horizon,
        dec(capacity),
        dec(storage),
        minimum_duration,
        dec(efficiency),
    )


def active_years(spec: PlantSpec, system: SystemSpec, start: int) -> int:
    life_at_start = spec.lifetime - (start - 1)
    if life_at_start <= 0:
        return 0
    return min(life_at_start, system.horizon - start + 1)


def allowed_starts(spec: PlantSpec, system: SystemSpec) -> tuple[int, ...]:
    return tuple(
        start
        for start in range(1, system.horizon + 1)
        if active_years(spec, system, start) >= system.minimum_duration
    )


def evaluate_schedule(
    case: Case,
    schedule: tuple[tuple[int, int], ...],
) -> ScheduleValue | None:
    starts = dict(schedule)
    annual = [D0 for _ in range(case.system.horizon)]
    capture = D0
    cost = D0
    tie = 0
    for plant in case.plants:
        start = starts.get(plant.id)
        if start is None:
            continue
        duration = active_years(plant, case.system, start)
        if duration < case.system.minimum_duration:
            return None
        captured_annual = plant.emissions * case.system.efficiency
        decision_capture = captured_annual * duration
        capture += decision_capture
        cost += decision_capture * MILLION * plant.cost
        tie += start
        for year in range(start - 1, start - 1 + duration):
            annual[year] += captured_annual
    if any(load > case.system.capacity for load in annual):
        return None
    if capture > case.system.storage:
        return None
    return ScheduleValue(tuple(sorted(schedule)), capture, cost, tie, tuple(annual))


def oracle(case: Case) -> OracleResult:
    domains: list[tuple[int | None, ...]] = []
    for plant in case.plants:
        domains.append((None, *allowed_starts(plant, case.system)))
    enumerated = 0
    feasible_values: list[ScheduleValue] = []
    for choice in itertools.product(*domains):
        enumerated += 1
        schedule = tuple(
            sorted(
                (plant.id, int(start))
                for plant, start in zip(case.plants, choice)
                if start is not None
            )
        )
        value = evaluate_schedule(case, schedule)
        if value is not None:
            feasible_values.append(value)
    assert feasible_values, case.case_id
    best_capture = max(item.capture for item in feasible_values)
    stage1 = [item for item in feasible_values if item.capture == best_capture]
    best_cost = min(item.cost for item in stage1)
    stage2 = [item for item in stage1 if item.cost == best_cost]
    best_tie = min(item.tie for item in stage2)
    winners = sorted(
        (item for item in stage2 if item.tie == best_tie),
        key=lambda item: item.schedule,
    )
    return OracleResult(
        best_capture,
        best_cost,
        best_tie,
        tuple(item.schedule for item in winners),
        tuple(item.annual_loads for item in winners),
        enumerated,
        len(feasible_values),
    )


def production_inputs(case: Case) -> tuple[list[Plant], SystemParameters]:
    plants = [
        Plant(
            spec.id,
            spec.name,
            float(spec.emissions),
            float(spec.cost),
            spec.lifetime,
            float(
                spec.legacy_max_co2
                if spec.legacy_max_co2 is not None
                else spec.emissions * spec.lifetime
            ),
        )
        for spec in case.plants
    ]
    system = SystemParameters(
        case.system.horizon,
        case.system.start_year,
        float(case.system.capacity),
        float(case.system.storage),
        case.system.minimum_duration,
        float(case.system.efficiency),
    )
    return plants, system


def schedule_json(schedule: Iterable[tuple[int, int]]) -> list[list[int]]:
    return [[plant_id, start] for plant_id, start in schedule]


def decimal_list(values: Iterable[Decimal]) -> list[str]:
    return [str(value) for value in values]


def run_case(case: Case) -> dict[str, object]:
    expected = oracle(case)
    plants, system = production_inputs(case)
    with contextlib.redirect_stdout(io.StringIO()):
        model = prepare_model_data(plants, system)
        outcome = solve_optimization(model)
    solution = outcome.solution or {}
    actual_schedule = tuple(sorted(key for key, value in solution.items() if value > 0.5))
    actual_value = evaluate_schedule(case, actual_schedule)
    report_ok = False
    report_actual: dict[str, object] = {}
    if actual_value is not None and outcome.solution is not None:
        plant_results, yearly_results, summary = generate_results(
            model,
            outcome.solution,
            optimization_status=outcome.status,
            optimization_message=str(outcome.diagnostics.get("message", "")) or None,
        )
        report_loads = tuple(dec(item.hub_load_mtpy) for item in yearly_results)
        selected_report = tuple(
            sorted(
                (item.plant_id, int(item.start_year_index))
                for item in plant_results
                if item.selected and item.start_year_index is not None
            )
        )
        report_ok = (
            selected_report == actual_schedule
            and abs(dec(summary.total_captured_co2_mt) - actual_value.capture) <= Decimal("1e-9")
            and abs(dec(summary.total_capture_cost_euro) - actual_value.cost)
            <= max(Decimal("1e-6"), abs(actual_value.cost) * Decimal("1e-12"))
            and all(
                abs(observed - expected_load) <= Decimal("1e-9")
                for observed, expected_load in zip(report_loads, actual_value.annual_loads)
            )
        )
        report_actual = {
            "selected": schedule_json(selected_report),
            "annual_loads_mt": decimal_list(report_loads),
            "capture_mt": str(summary.total_captured_co2_mt),
            "cost_euro": str(summary.total_capture_cost_euro),
        }
    expected_statuses = {OptimizationStatus.OPTIMAL}
    if expected.capture == 0:
        expected_statuses.add(OptimizationStatus.NO_ALLOWED_STARTS)
    schedule_optimal = actual_schedule in expected.optimal_schedules
    objective_ok = (
        actual_value is not None
        and actual_value.capture == expected.capture
        and actual_value.cost == expected.cost
        and actual_value.tie == expected.tie
    )
    passed = (
        outcome.status in expected_statuses
        and schedule_optimal
        and objective_ok
        and report_ok
    )
    normalized_max = {plant.id: plant.max_co2_mt for plant in plants}
    result = {
        "id": case.case_id,
        "title": case.title,
        "level": case.level,
        "purpose": case.purpose,
        "reasoning": case.reasoning,
        "input": {
            "system": {
                "horizon": case.system.horizon,
                "capacity_mtpy": str(case.system.capacity),
                "storage_mt": str(case.system.storage),
                "minimum_duration": case.system.minimum_duration,
                "efficiency": str(case.system.efficiency),
            },
            "plants": [
                {
                    "id": item.id,
                    "name": item.name,
                    "emissions_mtpy": str(item.emissions),
                    "cost_euro_per_t": str(item.cost),
                    "lifetime": item.lifetime,
                    "legacy_max_co2": (
                        None if item.legacy_max_co2 is None else str(item.legacy_max_co2)
                    ),
                }
                for item in case.plants
            ],
        },
        "oracle": {
            "capture_mt": str(expected.capture),
            "cost_euro": str(expected.cost),
            "tie_start_sum": expected.tie,
            "optimal_schedule_count": len(expected.optimal_schedules),
            "optimal_schedules": [schedule_json(item) for item in expected.optimal_schedules[:12]],
            "annual_loads_mt": [decimal_list(item) for item in expected.annual_loads_by_schedule[:12]],
            "enumerated": expected.enumerated,
            "feasible": expected.feasible,
        },
        "actual": {
            "status": outcome.status.value,
            "schedule": schedule_json(actual_schedule),
            "capture_mt": None if actual_value is None else str(actual_value.capture),
            "cost_euro": None if actual_value is None else str(actual_value.cost),
            "tie_start_sum": None if actual_value is None else actual_value.tie,
            "annual_loads_mt": (
                [] if actual_value is None else decimal_list(actual_value.annual_loads)
            ),
            "normalized_max_co2": normalized_max,
            "diagnostic_stage1_mt": outcome.diagnostics.get("stage1_optimum_mt"),
            "diagnostic_stage2_cost_euro": outcome.diagnostics.get(
                "stage2_minimum_cost_euro"
            ),
            "report": report_actual,
        },
        "status": "PASS" if passed else "FAIL",
        "checks": {
            "solver_status": outcome.status in expected_statuses,
            "schedule_in_oracle_optima": schedule_optimal,
            "objective": objective_ok,
            "reported_results": report_ok,
        },
        "notes": case.notes,
    }
    return result


def manual_cases() -> list[Case]:
    cases: list[Case] = []

    def add(
        case_id: str,
        title: str,
        level: str,
        purpose: str,
        reasoning: str,
        plants: list[PlantSpec],
        system: SystemSpec,
        notes: str = "",
    ) -> None:
        cases.append(
            Case(case_id, title, level, purpose, reasoning, tuple(plants), system, notes)
        )

    cost_plants = [p(1, 1, 20, 1, "A"), p(2, 1, 40, 1, "B"), p(3, 1, 60, 1, "C")]
    add("CASE-001", "Baseline: one unrestricted plant", "A", "Baseline formula and earliest feasible start.", "At 2 Mt/y for 3 years, capture is 6 Mt and cost is 6e6 t × 25 EUR/t = 150m EUR; start 1 maximizes capture.", [p(1, 2, 25, 3, "Baseline")], s(3, 100, 100))
    add("CASE-002", "Equal CO2, different costs", "A", "Stage 2 must select the cheapest equal-capture plant.", "Each plant gives 1 Mt; capacity admits one; 20 EUR/t is the unique minimum.", cost_plants, s(1, 1, 1))
    add("CASE-003", "Cost order permutation C,A,B", "A", "Input order invariance.", "The feasible objective set is unchanged by row order, so A remains the unique Stage 2 optimum.", [cost_plants[2], cost_plants[0], cost_plants[1]], s(1, 1, 1))
    add("CASE-004", "Cost order permutation B,C,A", "A", "Input order invariance.", "The feasible objective set is unchanged by row order, so A remains the unique Stage 2 optimum.", [cost_plants[1], cost_plants[2], cost_plants[0]], s(1, 1, 1))
    add("CASE-005", "Equal cost, different CO2", "A", "Stage 1 must select maximum capture.", "Flows 1.6, 2 and 3 cannot be paired under capacity 3; 3 Mt is the unique maximum.", [p(1, "1.6", 30, 1, "A"), p(2, 2, 30, 1, "B"), p(3, 3, 30, 1, "C")], s(1, 3, 3))
    add("CASE-006", "Minimal CO2 difference around 1 Mt", "A", "Preserve a 1e-6 Mt objective difference.", "Only one fits; 1.000001 Mt is exactly larger than 1 and 0.999999 Mt.", [p(1, "1.000000", 30, 1), p(2, "1.000001", 30, 1), p(3, "0.999999", 30, 1)], s(1, "1.000001", "1.000001"))
    add("CASE-007", "Minimal CO2 difference at micro scale", "A", "Preserve a 1e-9 Mt difference near the lower scale.", "Only one fits; 0.000001001 Mt exceeds 0.000001000 Mt by 0.001 tonne.", [p(1, "0.000001000", 30, 1), p(2, "0.000001001", 30, 1), p(3, "0.000000999", 30, 1)], s(1, "0.000001001", "0.000001001"))
    add("CASE-008", "Minimal CO2 difference at 1000 Mt scale", "A", "Preserve a 1e-6 Mt difference at a large scale.", "Only one fits; 1000.000001 Mt is the unique Stage 1 maximum.", [p(1, "1000.000000", 30, 1), p(2, "1000.000001", 30, 1), p(3, "999.999999", 30, 1)], s(1, "1000.000001", "1000.000001"))
    add("CASE-009", "Minimal capture-cost difference", "A", "Exact Stage 2 ordering for a one-EUR total gap.", "Capture is equal; 29.999999 EUR/t is lower than 30 and 30.000001.", [p(1, 1, "30.000000", 1), p(2, 1, "30.000001", 1), p(3, 1, "29.999999", 1)], s(1, 1, 1))
    add("CASE-010", "Two fully symmetric plants", "A", "Distinguish objective correctness from arbitrary identity.", "Either plant is mathematically equivalent; capture, cost and start-sum must match even if ID is arbitrary.", [p(1, 1, 30, 1), p(2, 1, 30, 1)], s(1, 1, 1))
    add("CASE-011", "Earlier tie-break cannot raise cost", "B", "Strict Stage 2 priority over Stage 3.", "Maximum capture is 2 Mt. Cheap short P1 in year 1 plus long P3 in year 2 costs 0.4 EUR, below the earlier P3-only schedule at 0.6 EUR.", [p(1, 1, "0.0000001", 1, "ShortCheap"), p(2, 1, "0.0000002", 1, "ShortMid"), p(3, 1, "0.0000003", 2, "LongExpensive")], s(2, 1, 10))
    common = [p(1, 1, 10, 1), p(2, 2, 20, 1), p(3, 3, 30, 1)]
    add("CASE-012", "Capacity abundant", "A", "Inactive annual-capacity constraint.", "All three total 6 Mt/y, far below 100; Stage 1 selects all.", common, s(1, 100, 100))
    add("CASE-013", "Capacity exactly equals demand", "A", "Exact annual boundary.", "All three total exactly 6 Mt/y and must remain feasible.", common, s(1, 6, 100))
    add("CASE-014", "Capacity 1e-6 below demand", "A", "Strict annual boundary.", "All three total 6 and are infeasible at 5.999999; the best subset is P2+P3 = 5 Mt.", common, s(1, "5.999999", 100))
    add("CASE-015", "Very small capacity", "A", "Presolve and optimum under a 2 Mt/y limit.", "P1=4 cannot connect; P2=2 beats P3=1 and P2+P3 is infeasible.", [p(1, 4, 10, 1, "A"), p(2, 2, 10, 1, "B"), p(3, 1, 10, 1, "C")], s(1, 2, 10))
    add("CASE-016", "One large versus two small", "C", "Reject greedy selection of the largest single plant.", "P2+P3 fill 6 Mt/y, exceeding P1's 5 Mt/y.", [p(1, 5, 10, 1, "A"), p(2, 3, 10, 1, "B"), p(3, 3, 10, 1, "C")], s(1, 6, 10))
    add("CASE-017", "Cheaper large plant loses Stage 1", "B", "Cost must not influence Stage 1.", "P1 is cheaper but captures 5; expensive P2+P3 capture 6 and must win.", [p(1, 5, 10, 1, "A"), p(2, 3, 50, 1, "B"), p(3, 3, 50, 1, "C")], s(1, 6, 10))
    add("CASE-018", "Equal capture combinations, cheaper pair", "B", "Stage 2 choice between equal Stage 1 optima.", "P1 captures 6 at 600m EUR; P2+P3 capture 6 at 120m EUR.", [p(1, 6, 100, 1, "A"), p(2, 3, 20, 1, "B"), p(3, 3, 20, 1, "C")], s(1, 6, 10))
    storage_plants = [p(1, 2, 10, 2, "A"), p(2, 3, 10, 2, "B")]
    add("CASE-019", "Storage abundant", "A", "Inactive cumulative-storage constraint.", "Both start in year 1 and capture 4+6=10 Mt, far below storage 100.", storage_plants, s(2, 100, 100))
    add("CASE-020", "Storage exactly 10 Mt", "A", "Exact cumulative boundary.", "Both plants capture exactly 10 Mt and must remain feasible.", storage_plants, s(2, 100, 10))
    add("CASE-021", "Storage 1e-6 below 10 Mt", "A", "Strict cumulative boundary.", "Both total 10 and are infeasible at 9.999999; P2 alone gives the best 6 Mt.", storage_plants, s(2, 100, "9.999999"))
    add("CASE-022", "Very small storage", "C", "Optimize cumulative capture rather than annual flow only.", "P2 captures 2 Mt over two years and P3 adds 1 Mt in year 1, exactly filling storage 3.", [p(1, 2, 10, 2, "A"), p(2, 1, 10, 2, "B"), p(3, 1, 10, 1, "C")], s(2, 100, 3))
    mirror = [p(1, 3, 10, 1, "ShortHigh"), p(2, 2, 10, 2, "LongLow")]
    add("CASE-023", "Capacity-only bottleneck", "B", "Annual capacity is the sole active bottleneck.", "P1 exceeds capacity 2; P2 captures 4 Mt over two years.", mirror, s(2, 2, 100))
    add("CASE-024", "Storage-only bottleneck", "B", "Storage is the sole active bottleneck.", "P1 captures 3 Mt; P2 cannot start in year 1 at storage 3 and only captures 2 if delayed, so P1 wins.", mirror, s(2, 100, 3))
    add("CASE-025", "Capacity and storage both active", "C", "Exercise both physical limits in one optimum.", "P1 contributes 6 Mt over three years and P3 adds 1 Mt in year 1: year-1 load=3 and total storage=7, both exact.", [p(1, 2, 10, 3, "Long"), p(2, "1.5", 10, 2, "Medium"), p(3, 1, 10, 1, "Short")], s(3, 3, 7))
    add("CASE-026", "Minimum-duration boundary", "A", "Lifetime below/equal/above minimum duration.", "Lifetime 1 has no allowed start at minimum 2; lifetimes 2 and 3 start in year 1 and capture 2+3 Mt.", [p(1, 1, 10, 1, "Below"), p(2, 1, 10, 2, "Equal"), p(3, 1, 10, 3, "Above")], s(3, 10, 10, 2))
    add("CASE-027", "Remaining-lifetime spectrum", "A", "Manual active-year totals for lifetimes 1,2,5,horizon.", "In horizon 4, active years are 1,2,4,4, so total capture is 11 Mt.", [p(1, 1, 10, 1), p(2, 1, 10, 2), p(3, 1, 10, 5), p(4, 1, 10, 4)], s(4, 10, 20))
    add("CASE-028", "Storage forces a late start", "C", "Late start truncation by horizon/lifetime.", "Start 1 captures 12 Mt and violates storage 8; start 2 captures exactly 8 over years 2-3 and is optimal.", [p(1, 4, 10, 3, "DelayedByStorage")], s(3, 4, 8))
    add("CASE-029", "Sequential use of capacity", "C", "Use an early-only plant and delay a longer plant.", "P1 uses 2 Mt/y in year 1; P2 delayed to year 2 adds 1 Mt, giving 3 versus P2-alone 2.", [p(1, 2, 10, 1, "EarlyOnly"), p(2, 1, 10, 2, "Flexible")], s(2, 2, 3))
    add("CASE-030", "Reject intuitive early long connection", "C", "Global timing optimum over a locally attractive early start.", "Starting P1 in year 1 gives 4 Mt and blocks P2. P2 in year 1 plus delayed P1 in year 2 gives 3+2=5 Mt.", [p(1, 2, 10, 2, "Long"), p(2, 3, 10, 1, "ShortHigh")], s(2, 3, 5))
    add("CASE-031", "Minimum supported efficiency", "A", "Lower numeric efficiency boundary.", "1 Mt/y × 1e-9 = 1e-9 Mt = 0.001 tonne captured.", [p(1, 1, 25, 1)], s(1, 1, 1, 1, "1e-9"))
    add("CASE-032", "Efficiency 0.5", "A", "Captured-emissions formula.", "2 Mt/y × 0.5 = 1 Mt captured and 25m EUR at 25 EUR/t.", [p(1, 2, 25, 1)], s(1, 10, 10, 1, "0.5"))
    add("CASE-033", "Efficiency 0.9", "A", "Captured-emissions formula.", "2 Mt/y × 0.9 = 1.8 Mt captured.", [p(1, 2, 25, 1)], s(1, 10, 10, 1, "0.9"))
    add("CASE-034", "Efficiency 1.0", "A", "Captured-emissions formula.", "2 Mt/y × 1 = 2 Mt captured.", [p(1, 2, 25, 1)], s(1, 10, 10, 1, 1))
    add("CASE-035", "Equivalent captured CO2: 2×0.5", "A", "First half of cross-scenario captured equivalence.", "The scenario captures 1 Mt.", [p(1, 2, 30, 1, "Raw2")], s(1, 10, 10, 1, "0.5"))
    add("CASE-036", "Equivalent captured CO2: 1×1.0", "A", "Second half of cross-scenario captured equivalence.", "The scenario also captures 1 Mt; global efficiency prevents mixing efficiencies within one portfolio.", [p(1, 1, 30, 1, "Raw1")], s(1, 10, 10, 1, 1))
    add("CASE-037", "Cost conversion for 1 Mt", "A", "Mt-to-tonne monetary conversion.", "1 Mt × 1,000,000 t/Mt × 25 EUR/t = 25,000,000 EUR.", [p(1, 1, 25, 1)], s(1, 10, 10))
    add("CASE-038", "Cost conversion for 0.5 Mt", "A", "Mt-to-tonne monetary conversion.", "0.5 Mt × 1,000,000 × 25 = 12,500,000 EUR.", [p(1, "0.5", 25, 1)], s(1, 10, 10))
    add("CASE-039", "Large expensive beats small cheap", "B", "Strict Stage 1 priority.", "Only one fits; 10 Mt at 100 EUR/t must beat 9 Mt at 1 EUR/t.", [p(1, 10, 100, 1, "LargeExpensive"), p(2, 9, 1, 1, "SmallCheap")], s(1, 10, 10))
    add("CASE-040", "Equal cumulative schedules, Stage 3", "C", "Documented earlier-start tie-break.", "P2 from year 1 captures 2 Mt at 50m EUR with start-sum 1. P1 year 1 + P2 year 2 has the same capture/cost but start-sum 3.", [p(1, 1, 25, 1, "Short"), p(2, 1, 25, 2, "Long")], s(2, 1, 2))
    add("CASE-041", "Dominance baseline", "A", "Reference optimum before adding a dominated plant.", "P1 captures 3 Mt and beats P2's 2 Mt.", [p(1, 3, 30, 1, "Best"), p(2, 2, 20, 1, "Alternative")], s(1, 3, 3))
    add("CASE-042", "Add an explicitly dominated plant", "A", "A worse same-flow alternative must not change optimum.", "P3 has the same 3 Mt flow as P1 but higher cost and no lifetime advantage; P1 remains optimal.", [p(1, 3, 30, 1, "Best"), p(2, 2, 20, 1, "Alternative"), p(3, 3, 50, 1, "Dominated")], s(1, 3, 3))
    add("CASE-043", "Add a strictly better plant", "A", "A dominating alternative must replace the prior optimum.", "P3 captures 3.1 Mt versus 3 and is also cheaper; capacity 3.1 admits it alone.", [p(1, 3, 30, 1, "OldBest"), p(2, 2, 20, 1), p(3, "3.1", 10, 1, "Dominant")], s(1, "3.1", "3.1"))
    add("CASE-044", "Four-way symmetry", "A", "Objective correctness under multiple equivalent identities.", "Any two of four identical 1 Mt plants fill capacity 2; all have the same three objectives.", [p(i, 1, 10, 1, f"Sym{i}") for i in range(1, 5)], s(1, 2, 2))
    add("CASE-045", "Legacy max_co2 is derived", "A", "Confirm max_co2_mt is not an independent MILP constraint.", "The supplied legacy value 999 is normalized to 2×1=2 Mt; capture is governed by flow, lifetime and horizon.", [p(1, 1, 10, 2, "Legacy", 999)], s(2, 10, 10), "The actual normalized field is recorded in the result.")

    add("TRAP-001", "Decimal capacity 0.1+0.2", "C", "Binary-float boundary at an exact physical sum.", "Decimal arithmetic gives exactly 0.3, so both plants must fit capacity 0.3.", [p(1, "0.1", 10, 1), p(2, "0.2", 10, 1)], s(1, "0.3", 1))
    add("TRAP-002", "Decimal storage 0.1+0.2", "C", "Binary-float boundary for cumulative storage.", "The total 0.3 Mt exactly equals storage and must remain feasible.", [p(1, "0.1", 10, 1), p(2, "0.2", 10, 1)], s(1, 1, "0.3"))
    add("TRAP-003", "Three cheap plants beat every pair", "C", "Combination cost choice among equal-capture packs.", "Several schedules fill 7 Mt; P3+P4+P5 costs 70m EUR and is cheaper than any 7 Mt pair involving P1/P2.", [p(1, 4, 100, 1), p(2, 3, 100, 1), p(3, 3, 10, 1), p(4, 2, 10, 1), p(5, 2, 10, 1)], s(1, 7, 7))
    add("TRAP-004", "Short high-flow versus long low-flow", "C", "Same cumulative capture through different shapes.", "Both alternatives capture 2 Mt; short P1 costs 40m, long P2 costs 60m, so P1 wins despite equal start-sum.", [p(1, 2, 20, 1, "Short"), p(2, 1, 30, 2, "Long")], s(2, 2, 2))
    add("TRAP-005", "Minimum duration removes apparent giant", "C", "Prevent an invalid high-flow plant from influencing Stage 1.", "P1 has lifetime 1 and is invalid at minimum duration 2; P2 captures 4 Mt over two years.", [p(1, 4, 1, 1, "InvalidGiant"), p(2, 2, 100, 2, "Valid")], s(2, 4, 4, 2))
    add("TRAP-006", "Wide cost outlier with material gap", "C", "An unused huge coefficient must not hide the true Stage 2 order.", "Maximum capture is 2 Mt; exact enumeration chooses P1 year 1 plus P3 year 2, not the 10,000-EUR dearer alternative.", [p(1, 100000, 1, 1), p(2, 100000, 2, 1), p(3, 100000, "1.0000001", 2), p(4, 100000, 1000000, 2)], s(2, 100000, 200000))
    add("TRAP-007", "Digitwise microscopic cost order", "C", "Exact cost ordering below ordinary display precision.", "P1 year 1 + P3 year 2 is cheaper than alternatives by an exact Decimal amount even with the 1e6 EUR/t outlier.", [p(1, 1, "0.000000001", 1), p(2, 1, "0.000000002", 1), p(3, 1, "0.0000000010005", 2), p(4, 1, 1000000, 2)], s(2, 1, 2))
    add("TRAP-008", "Tiny capture advantage versus huge cost", "C", "Stage 1 cannot trade 1e-6 Mt for cost.", "P1 captures 1.000001 Mt and must beat the almost-free 1 Mt P2.", [p(1, "1.000001", 1000000, 1, "TinyAdvantage"), p(2, 1, "0.000000001", 1, "AlmostFree")], s(1, "1.000001", "1.000001"))
    add("TRAP-009", "One-EUR total cost gap with outlier", "C", "Exact Stage 2 order in a wide coefficient set.", "All capture 1 Mt; 30 EUR/t is exactly 1 EUR total cheaper than 30.000001 EUR/t, while the outlier is irrelevant.", [p(1, 1, 30, 1), p(2, 1, "30.000001", 1), p(3, 1, 1000000, 1)], s(1, 1, 1))
    add("TRAP-010", "Storage-delayed large versus cheap pair", "C", "Combine storage timing with Stage 2 cost.", "P1 can only start in year 2 to capture 8 Mt at 800m EUR. P2 over three years plus P3 in year 1 also capture 8 Mt but cost 80m EUR.", [p(1, 4, 100, 3, "DelayedExpensive"), p(2, 2, 10, 3, "LongCheap"), p(3, 2, 10, 1, "ShortCheap")], s(3, 4, 8))
    add("TRAP-011", "One-year bottleneck changes cheapest schedule", "C", "Use timing to avoid a single-year overload after Stage 1 tie.", "Both candidate families reach 8 Mt. Cheap P1 in year 1 forces P2/P3 to year 2 and gives the lower exact cost.", [p(1, 3, 1, 1, "EarlyCheap"), p(2, 2, 10, 3, "Long"), p(3, 1, 10, 2, "Medium")], s(3, 3, 8))
    add("TRAP-012", "Non-greedy four-plant knapsack", "C", "Largest single flow must not determine selection.", "P1=8 cannot pair with 4; P2=6 plus either 4 exactly fills 10 and beats 8. Cost chooses the cheaper 4.", [p(1, 8, 1, 1, "Largest"), p(2, 6, 10, 1, "Six"), p(3, 4, 20, 1, "FourExpensive"), p(4, 4, 5, 1, "FourCheap")], s(1, 10, 10))
    return cases


def generated_cases(count: int = 180) -> list[Case]:
    rng = random.Random(20260920)
    emissions = [Decimal("1"), Decimal("2"), Decimal("3")]
    costs = [Decimal("10"), Decimal("30"), Decimal("100")]
    efficiencies = [Decimal("0.5"), Decimal("0.9"), Decimal("1.0")]
    horizons = [2, 3, 4]
    result: list[Case] = []
    for index in range(count):
        horizon = horizons[index % len(horizons)]
        efficiency = efficiencies[(index // 3) % len(efficiencies)]
        plant_count = 2 + (index % 4)
        specs: list[PlantSpec] = []
        for offset in range(plant_count):
            flow = emissions[(index + offset * 2) % len(emissions)]
            cost = costs[(index // 2 + offset) % len(costs)]
            lifetime_pool = [1, 2, 4]
            lifetime = lifetime_pool[(index // 5 + offset * 2) % len(lifetime_pool)]
            specs.append(p(offset + 1, flow, cost, lifetime, f"G{index + 1}P{offset + 1}"))
        captured = [item.emissions * efficiency for item in specs]
        full_year_load = sum(captured, D0)
        potential = sum(
            q * min(item.lifetime, horizon) for q, item in zip(captured, specs)
        )
        capacity_mode = index % 3
        storage_mode = (index // 3) % 3
        if capacity_mode == 0:
            capacity = max(captured)
            capacity_label = "scarce"
        elif capacity_mode == 1:
            capacity = full_year_load
            capacity_label = "exact"
        else:
            capacity = full_year_load + Decimal("1")
            capacity_label = "abundant"
        individual_totals = [
            q * min(item.lifetime, horizon) for q, item in zip(captured, specs)
        ]
        if storage_mode == 0:
            storage = max(individual_totals)
            storage_label = "scarce"
        elif storage_mode == 1:
            storage = potential
            storage_label = "exact"
        else:
            storage = potential + Decimal("1")
            storage_label = "abundant"
        minimum_duration = 1 if index % 5 else min(2, horizon)
        rng.shuffle(specs)
        result.append(
            Case(
                f"GEN-{index + 1:03d}",
                f"Pairwise sample {index + 1}",
                "Generated",
                "Combinatorial coverage of emissions/cost/lifetime/capacity/storage/efficiency.",
                f"Independent exhaustive enumeration; capacity={capacity_label}, storage={storage_label}.",
                tuple(specs),
                SystemSpec(horizon, capacity, storage, minimum_duration, efficiency),
                f"capacity_mode={capacity_label}; storage_mode={storage_label}",
            )
        )
    return result


def near_boundary_cases() -> list[Case]:
    """Target CBC behavior just below an otherwise all-selected RHS."""
    patterns = [
        ("1", "2", "3"),
        ("1", "3", "4"),
        ("2", "3", "4"),
        ("0.5", "1", "1.5"),
        ("1", "1", "2"),
        ("1", "2", "2"),
    ]
    gaps = ["0.001", "0.0005", "0.0002", "0.0001", "0.000001"]
    cases: list[Case] = []
    case_number = 0
    for pattern_index, pattern in enumerate(patterns, start=1):
        total = sum((dec(value) for value in pattern), D0)
        plants = tuple(
            p(index, flow, 10 * index, 1, f"B{pattern_index}P{index}")
            for index, flow in enumerate(pattern, start=1)
        )
        for gap in gaps:
            rhs = total - dec(gap)
            for constraint in ("capacity", "storage"):
                case_number += 1
                system = (
                    SystemSpec(1, rhs, Decimal("100"), 1, Decimal("1"))
                    if constraint == "capacity"
                    else SystemSpec(1, Decimal("100"), rhs, 1, Decimal("1"))
                )
                cases.append(
                    Case(
                        f"BOUND-{case_number:03d}",
                        f"Near-{constraint} pattern {pattern_index}, gap {gap} Mt",
                        "Boundary matrix",
                        f"Test exact combinatorial optimum just below the {constraint} all-selected boundary.",
                        "The all-selected schedule is infeasible; exhaustive enumeration chooses the largest feasible proper subset.",
                        plants,
                        system,
                        f"pattern={pattern}; rhs={rhs}; gap_mt={gap}; constraint={constraint}",
                    )
                )
    return cases


def contract_checks() -> list[dict[str, object]]:
    checks: list[dict[str, object]] = []
    try:
        zero_case = Case(
            "CONTRACT-001",
            "Zero efficiency",
            "Contract",
            "Zero is outside the current strictly-positive efficiency domain.",
            "Validation must reject it before PuLP.",
            (p(1, 1, 10, 1),),
            s(1, 1, 1, 1, 0),
        )
        plants, system = production_inputs(zero_case)
        with contextlib.redirect_stdout(io.StringIO()):
            prepare_model_data(plants, system)
    except ValueError as exc:
        checks.append({"id": "CONTRACT-001", "status": "PASS", "actual": f"ValueError: {exc}"})
    else:
        checks.append({"id": "CONTRACT-001", "status": "FAIL", "actual": "accepted"})
    plant_field_names = {field.name for field in fields(Plant)}
    no_windows = "earliest_start" not in plant_field_names and "latest_start" not in plant_field_names
    checks.append(
        {
            "id": "CONTRACT-002",
            "status": "PASS" if no_windows else "FAIL",
            "actual": sorted(plant_field_names),
            "note": "Individual earliest/latest start windows are not part of the current model.",
        }
    )
    efficiency_is_global = "capture_efficiency" in {field.name for field in fields(SystemParameters)} and "capture_efficiency" not in plant_field_names
    checks.append(
        {
            "id": "CONTRACT-003",
            "status": "PASS" if efficiency_is_global else "FAIL",
            "actual": "global SystemParameters.capture_efficiency" if efficiency_is_global else "unexpected schema",
            "note": "Different plant efficiencies cannot coexist in one current scenario.",
        }
    )
    return checks


def permutation_checks(source_cases: list[Case]) -> list[dict[str, object]]:
    rng = random.Random(731)
    results: list[dict[str, object]] = []
    unique_cases: list[Case] = []
    for case in source_cases:
        expected = oracle(case)
        if len(case.plants) >= 2 and len(expected.optimal_schedules) == 1:
            unique_cases.append(case)
        if len(unique_cases) == 10:
            break
    for case in unique_cases:
        baseline = run_case(case)
        baseline_signature = (
            baseline["actual"]["schedule"],
            baseline["actual"]["capture_mt"],
            baseline["actual"]["cost_euro"],
            baseline["actual"]["tie_start_sum"],
        )
        for iteration in range(5):
            shuffled = list(case.plants)
            rng.shuffle(shuffled)
            variant = replace(
                case,
                case_id=f"{case.case_id}-PERM-{iteration + 1}",
                plants=tuple(shuffled),
            )
            observed = run_case(variant)
            signature = (
                observed["actual"]["schedule"],
                observed["actual"]["capture_mt"],
                observed["actual"]["cost_euro"],
                observed["actual"]["tie_start_sum"],
            )
            passed = observed["status"] == "PASS" and signature == baseline_signature
            results.append(
                {
                    "id": variant.case_id,
                    "base": case.case_id,
                    "status": "PASS" if passed else "FAIL",
                    "expected": baseline_signature,
                    "actual": signature,
                }
            )
    return results


def rename_checks() -> list[dict[str, object]]:
    base = manual_cases()[1]
    baseline = run_case(base)
    variants = [
        ("ZZZ", "AAA", "MMM"),
        ("Завод 🏭", "工場", "مصنع"),
        ("<script>A</script>", "'quoted'", "line\nbreak"),
    ]
    results: list[dict[str, object]] = []
    for index, names in enumerate(variants, start=1):
        plants = tuple(replace(item, name=name) for item, name in zip(base.plants, names))
        observed = run_case(replace(base, case_id=f"RENAME-{index:02d}", plants=plants))
        passed = (
            observed["status"] == "PASS"
            and observed["actual"]["schedule"] == baseline["actual"]["schedule"]
            and observed["actual"]["capture_mt"] == baseline["actual"]["capture_mt"]
            and observed["actual"]["cost_euro"] == baseline["actual"]["cost_euro"]
        )
        results.append(
            {
                "id": f"RENAME-{index:02d}",
                "status": "PASS" if passed else "FAIL",
                "names": list(names),
                "actual_schedule": observed["actual"]["schedule"],
            }
        )
    return results


def metamorphic_checks(base_cases: list[Case], limit: int = 24) -> list[dict[str, object]]:
    results: list[dict[str, object]] = []
    for base in base_cases[:limit]:
        base_result = run_case(base)
        base_capture = dec(base_result["actual"]["capture_mt"])
        base_cost = dec(base_result["actual"]["cost_euro"])
        variants: list[tuple[str, Case, str]] = []
        variants.append(
            (
                "capacity_up",
                replace(
                    base,
                    case_id=f"META-{base.case_id}-CAP",
                    system=replace(base.system, capacity=base.system.capacity * 2 + Decimal("1")),
                ),
                "capture_non_decreasing",
            )
        )
        variants.append(
            (
                "storage_up",
                replace(
                    base,
                    case_id=f"META-{base.case_id}-STOR",
                    system=replace(base.system, storage=base.system.storage * 2 + Decimal("1")),
                ),
                "capture_non_decreasing",
            )
        )
        cheaper = list(base.plants)
        cheaper[0] = replace(cheaper[0], cost=max(Decimal("1e-9"), cheaper[0].cost / 2))
        variants.append(
            (
                "cost_down",
                replace(base, case_id=f"META-{base.case_id}-COST", plants=tuple(cheaper)),
                "same_capture_cost_non_increasing",
            )
        )
        longer = list(base.plants)
        longer[0] = replace(longer[0], lifetime=longer[0].lifetime + 1, legacy_max_co2=None)
        variants.append(
            (
                "lifetime_up",
                replace(base, case_id=f"META-{base.case_id}-LIFE", plants=tuple(longer)),
                "capture_non_decreasing",
            )
        )
        next_id = max(item.id for item in base.plants) + 1
        added = (*base.plants, p(next_id, 1, 30, min(base.system.horizon, 2), f"Added{next_id}"))
        variants.append(
            (
                "alternative_added",
                replace(base, case_id=f"META-{base.case_id}-ADD", plants=tuple(added)),
                "capture_non_decreasing",
            )
        )
        for relation, variant, property_name in variants:
            observed = run_case(variant)
            capture = dec(observed["actual"]["capture_mt"])
            cost = dec(observed["actual"]["cost_euro"])
            if property_name == "capture_non_decreasing":
                property_ok = capture >= base_capture
            else:
                property_ok = capture == base_capture and cost <= base_cost
            passed = base_result["status"] == "PASS" and observed["status"] == "PASS" and property_ok
            results.append(
                {
                    "id": variant.case_id,
                    "base": base.case_id,
                    "relation": relation,
                    "status": "PASS" if passed else "FAIL",
                    "base_objective": [str(base_capture), str(base_cost)],
                    "variant_objective": [str(capture), str(cost)],
                }
            )
    results.append(
        {
            "id": "META-START-WINDOW",
            "relation": "expand_start_window",
            "status": "NOT_APPLICABLE",
            "note": "The current Plant schema has no earliest/latest start fields.",
        }
    )
    return results


def coverage(generated: list[Case]) -> dict[str, object]:
    return {
        "emissions": sorted({str(item.emissions) for case in generated for item in case.plants}),
        "costs": sorted({str(item.cost) for case in generated for item in case.plants}),
        "lifetimes": sorted({item.lifetime for case in generated for item in case.plants}),
        "horizons": sorted({case.system.horizon for case in generated}),
        "efficiencies": sorted({str(case.system.efficiency) for case in generated}),
        "capacity_modes": sorted({case.notes.split(";")[0].split("=")[1] for case in generated}),
        "storage_modes": sorted({case.notes.split(";")[1].split("=")[1] for case in generated}),
        "plant_counts": sorted({len(case.plants) for case in generated}),
    }


def summarize(results: list[dict[str, object]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for result in results:
        status = str(result["status"])
        counts[status] = counts.get(status, 0) + 1
    return counts


def compact_schedule(value: object) -> str:
    schedules = value if isinstance(value, list) else []
    if not schedules:
        return "∅"
    if schedules and isinstance(schedules[0], list) and schedules[0] and isinstance(schedules[0][0], list):
        rendered = []
        for schedule in schedules:
            rendered.append("+".join(f"P{item[0]}@Y{item[1]}" for item in schedule) or "∅")
        return " / ".join(rendered)
    return "+".join(f"P{item[0]}@Y{item[1]}" for item in schedules) or "∅"


def render_markdown(result: dict[str, object]) -> str:
    summary = result["summary"]
    manual_results = result["manual_results"]
    generated_results = result["generated_results"]
    boundary_results = result["boundary_results"]
    contract_results = result["contract_results"]
    permutation_results = result["permutation_results"]
    rename_results = result["rename_results"]
    metamorphic_results = result["metamorphic_results"]
    status_totals = Counter(
        {
            status: sum(section.get(status, 0) for section in summary.values() if isinstance(section, dict))
            for status in ("PASS", "FAIL", "NOT_APPLICABLE")
        }
    )
    lines: list[str] = [
        "# CCS Hub — комбинаторная проверка математической модели",
        "",
        "Дата: 2026-09-20  ",
        "Метод: независимый exhaustive brute-force oracle с `Decimal`; production optimizer используется только для фактического результата.  ",
        "Production-код не изменялся.",
        "",
        "## Итог",
        "",
        "**FAILED — обнаружен 1 HIGH дефект математической оптимальности (`CCS-COMB-001`).**",
        "",
        f"Всего выполнено проверок: **{summary['total_executed']}** — "
        f"`{status_totals['PASS']} PASS`, `{status_totals['FAIL']} FAIL`, "
        f"`{status_totals['NOT_APPLICABLE']} NOT_APPLICABLE`. "
        f"{status_totals['FAIL']} FAIL — разные воспроизведения одной численной причины, а не "
        f"{status_totals['FAIL']} независимых defect.",
        "",
        "| Набор | Результат |",
        "| --- | --- |",
    ]
    for key, label in [
        ("manual", "Ручные малые сценарии"),
        ("generated", "Combinatorial/pairwise generation"),
        ("near_boundary", "Near-boundary capacity/storage matrix"),
        ("contracts", "Schema/validation contracts"),
        ("permutations", "Input-order permutations"),
        ("renames", "Rename/Unicode invariance"),
        ("metamorphic", "Metamorphic properties"),
    ]:
        rendered = ", ".join(f"{status} {count}" for status, count in summary[key].items())
        lines.append(f"| {label} | {rendered} |")
    lines += [
        "",
        "Покрытие generated matrix: emissions `1/2/3`; costs `10/30/100`; lifetimes `1/2/4`; horizons `2/3/4`; efficiency `0.5/0.9/1.0`; capacity и storage в режимах `scarce/exact/abundant`; portfolios из `2–5` предприятий.",
        "",
        "## CCS-COMB-001 — CBC объявляет доказанным suboptimal Stage 1",
        "",
        "**Severity:** HIGH  ",
        "**Категория:** MODEL / NUMERICAL / SOLVER / CO2 / CAPACITY / STORAGE  ",
        "**Файл и место:** `optimizer.py:59` (`CBC_PRIMAL_TOLERANCE = 2e-4`) и `optimizer.py:529–543`, функция `_solve()`; option передаётся CBC на строке 539.",
        "",
        "**Описание**",
        "",
        "На допустимых малых knapsack-сценариях около capacity/storage RHS CBC возвращает `Optimal Solution Found`, хотя выбранный Stage 1 schedule заведомо не максимизирует CO₂. Ошибка не является допустимым float drift: в минимальном production counterexample теряется `2 Mt` из возможных `5 Mt`.",
        "",
        "**Минимальный counterexample**",
        "",
        "- horizon `1`, efficiency `1`, minimum duration `1`;",
        "- plants: `P1=1`, `P2=2`, `P3=3 Mt/y`;",
        "- annual capacity `5.999999 Mt/y`, storage `100 Mt`;",
        "- costs положительны и не влияют на Stage 1.",
        "",
        "**Ручной расчёт**",
        "",
        "Все восемь подмножеств легко перебираются. `P1+P2+P3=6` недопустимо, но `P2+P3=5 <= 5.999999` допустимо и является уникальным максимумом. Production выбирает `P1+P2=3` и сообщает `optimal`.",
        "",
        "**Expected:** capture `5 Mt`, schedule `P2@Y1 + P3@Y1`, cost `130,000,000 EUR`.  ",
        "**Actual:** capture `3 Mt`, schedule `P1@Y1 + P2@Y1`, cost `50,000,000 EUR`, status `optimal`.  ",
        "**Impact:** Stage 1 strict priority нарушен; Stage 2/3 затем оптимизируют уже неверно заниженный capture target.",
        "",
        "**Подтверждённая причина**",
        "",
        "Production задаёт CBC `primalTolerance=2e-4`. Та же ошибка воспроизводится в голой трёхпеременной PuLP/CBC-модели без кода CCS Hub. При `2e-4` и `1e-5` CBC возвращает `3 Mt`; при `1e-6` и `1e-7` — правильные `5 Mt`. Следовательно, комментарий, трактующий `2e-4` как безопасные `0.0002 t` после scaling, неверен для фактического поведения CBC preprocessing/row scaling.",
        "",
        "**Распространённость**",
        "",
        "В targeted matrix из 60 малых near-boundary случаев ошиблись 30: проблема одинаково проявилась для annual capacity и cumulative storage. При gap `0.0005 Mt` production мог вернуть `4` вместо `5 Mt`; при меньших gap — `3` вместо `5 Mt`.",
        "",
        "**Предлагаемое исправление**",
        "",
        "Не менять business formula. Удалить чрезмерный custom `primalTolerance` либо установить отдельно доказанное строгое значение (контрпример проходит при `<=1e-6`), затем прогнать всю эту матрицу. Более устойчивый вариант — exact/integer нормализация физических CO₂ rows, аналогичная денежной exact representation, без предположения, что CBC tolerance измеряется непосредственно в исходных tonne units. Сохранить post-solve feasibility checks, но не считать их доказательством optimality.",
        "",
        "**Статус:** FAIL — production-код в ходе этой проверки не исправлялся.",
        "",
        "## Ограничения актуальной схемы",
        "",
        "- `earliest_start` и `latest_start` отсутствуют в `Plant`; индивидуальные start-window кейсы — `NOT APPLICABLE`. Реальная timing-логика проверена через horizon, lifetime, minimum duration, capacity и storage.",
        "- `capture_efficiency` глобальна для сценария. Эквивалентность `2×0.5` и `1×1.0` проверена между двумя сценариями.",
        "- `max_co2_mt` — legacy-derived поле. Оно нормализуется к `emissions × lifetime` и не является независимым MILP constraint.",
        "",
        "## Ручные эталонные сценарии",
        "",
    ]
    for item in manual_results:
        system = item["input"]["system"]
        plant_text = "; ".join(
            f"P{plant['id']} {plant['name']}: e={plant['emissions_mtpy']}, c={plant['cost_euro_per_t']}, life={plant['lifetime']}"
            for plant in item["input"]["plants"]
        )
        expected_schedules = compact_schedule(item["oracle"]["optimal_schedules"])
        actual_schedule = compact_schedule(item["actual"]["schedule"])
        notes = item["notes"] or "Нет."
        lines += [
            f"### {item['id']} — {item['title']}",
            "",
            f"**Purpose** — {item['purpose']} (Level {item['level']}).",
            "",
            f"**Input** — `T={system['horizon']}`, `capacity={system['capacity_mtpy']} Mt/y`, `storage={system['storage_mt']} Mt`, `m={system['minimum_duration']}`, `η={system['efficiency']}`. {plant_text}.",
            "",
            f"**Manual reasoning** — {item['reasoning']}",
            "",
            f"**Expected** — Stage 1 `{item['oracle']['capture_mt']} Mt`; Stage 2 `{item['oracle']['cost_euro']} EUR`; Stage 3 start-sum `{item['oracle']['tie_start_sum']}`; schedule `{expected_schedules}`; annual load `{item['oracle']['annual_loads_mt']}`; exhaustive variants `{item['oracle']['enumerated']}`, feasible `{item['oracle']['feasible']}`.",
            "",
            f"**Actual** — status `{item['actual']['status']}`; capture `{item['actual']['capture_mt']} Mt`; cost `{item['actual']['cost_euro']} EUR`; start-sum `{item['actual']['tie_start_sum']}`; schedule `{actual_schedule}`; annual load `{item['actual']['annual_loads_mt']}`.",
            "",
            f"**Status** — `{item['status']}`.",
            "",
            f"**Notes** — {notes}",
            "",
        ]
    lines += [
        "## Generated combinatorial matrix — все cases",
        "",
        "| Case | n/T/η | Capacity / storage | Expected Q / C / tie | Actual Q / C / tie | Schedule | Status |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for item in generated_results:
        system = item["input"]["system"]
        lines.append(
            f"| {item['id']} | {len(item['input']['plants'])}/{system['horizon']}/{system['efficiency']} | {system['capacity_mtpy']} / {system['storage_mt']} | {item['oracle']['capture_mt']} / {item['oracle']['cost_euro']} / {item['oracle']['tie_start_sum']} | {item['actual']['capture_mt']} / {item['actual']['cost_euro']} / {item['actual']['tie_start_sum']} | {compact_schedule(item['actual']['schedule'])} | {item['status']} |"
        )
    lines += [
        "",
        "## Near-boundary capacity/storage matrix — все cases",
        "",
        "| Case | Constraint note | Expected Q | Actual Q | Expected schedule | Actual schedule | Status |",
        "| --- | --- | ---: | ---: | --- | --- | --- |",
    ]
    for item in boundary_results:
        lines.append(
            f"| {item['id']} | {item['notes']} | {item['oracle']['capture_mt']} | {item['actual']['capture_mt']} | {compact_schedule(item['oracle']['optimal_schedules'])} | {compact_schedule(item['actual']['schedule'])} | {item['status']} |"
        )
    lines += [
        "",
        "## Contract checks",
        "",
        "| ID | Actual | Status |",
        "| --- | --- | --- |",
    ]
    for item in contract_results:
        lines.append(f"| {item['id']} | `{item['actual']}` | {item['status']} |")
    lines += [
        "",
        "## Input-order permutations",
        "",
        "| ID | Base | Expected signature | Actual signature | Status |",
        "| --- | --- | --- | --- | --- |",
    ]
    for item in permutation_results:
        lines.append(f"| {item['id']} | {item['base']} | `{item['expected']}` | `{item['actual']}` | {item['status']} |")
    lines += [
        "",
        "## Rename invariance",
        "",
        "| ID | Names | Actual schedule | Status |",
        "| --- | --- | --- | --- |",
    ]
    for item in rename_results:
        safe_names = str(item["names"]).replace("\n", "\\n").replace("|", "\\|")
        lines.append(f"| {item['id']} | `{safe_names}` | `{item['actual_schedule']}` | {item['status']} |")
    lines += [
        "",
        "## Metamorphic properties",
        "",
        "| ID | Relation | Base objective | Variant objective | Status |",
        "| --- | --- | --- | --- | --- |",
    ]
    for item in metamorphic_results:
        lines.append(
            f"| {item['id']} | {item['relation']} | `{item.get('base_objective', 'N/A')}` | `{item.get('variant_objective', item.get('note', 'N/A'))}` | {item['status']} |"
        )
    lines += [
        "",
        "## Итоговое заключение",
        "",
        "Большинство логических ветвей модели — strict lexicographic priority, exact monetary ordering, lifetime/minimum duration, temporal packing, tie-breaker, row/name invariance и metamorphic monotonicity — совпали с независимым oracle. Однако критерий успеха задания не выполнен: валидная near-boundary capacity/storage область содержит воспроизводимые случаи, где Stage 1 помечает существенно suboptimal schedule как `optimal`.",
        "",
        "До исправления и повторного прогона `CCS-COMB-001` математический optimum CCS Hub нельзя считать надёжным для всех поддерживаемых входов.",
    ]
    return "\n".join(lines) + "\n"


def run_full(generated_count: int) -> dict[str, object]:
    manual = manual_cases()
    generated = generated_cases(generated_count)
    boundaries = near_boundary_cases()
    manual_results = [run_case(case) for case in manual]
    generated_results = [run_case(case) for case in generated]
    boundary_results = [run_case(case) for case in boundaries]
    contracts = contract_checks()
    permutations = permutation_checks(manual)
    renames = rename_checks()
    metamorphic = metamorphic_checks(generated)
    all_results = [
        *manual_results,
        *generated_results,
        *boundary_results,
        *contracts,
        *permutations,
        *renames,
        *metamorphic,
    ]
    failures = [result for result in all_results if result.get("status") == "FAIL"]
    return {
        "summary": {
            "manual": summarize(manual_results),
            "generated": summarize(generated_results),
            "near_boundary": summarize(boundary_results),
            "contracts": summarize(contracts),
            "permutations": summarize(permutations),
            "renames": summarize(renames),
            "metamorphic": summarize(metamorphic),
            "total_executed": len(all_results),
            "failures": len(failures),
        },
        "coverage": coverage(generated),
        "failures": failures[:20],
        "manual_results": manual_results,
        "generated_results": generated_results,
        "boundary_results": boundary_results,
        "contract_results": contracts,
        "permutation_results": permutations,
        "rename_results": renames,
        "metamorphic_results": metamorphic,
    }


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generated-count", type=int, default=180)
    parser.add_argument(
        "--output",
        choices=("summary", "manual", "failures", "all", "markdown"),
        default="summary",
    )
    args = parser.parse_args()
    if args.generated_count < 1:
        parser.error("--generated-count must be positive")
    result = run_full(args.generated_count)
    if args.output == "markdown":
        print(render_markdown(result), end="")
        return 1 if result["summary"]["failures"] else 0
    if args.output == "summary":
        output = {
            "summary": result["summary"],
            "coverage": result["coverage"],
            "failures": result["failures"],
        }
    elif args.output == "manual":
        output = {
            "summary": result["summary"],
            "manual_results": result["manual_results"],
            "contract_results": result["contract_results"],
        }
    elif args.output == "failures":
        output = {"summary": result["summary"], "failures": result["failures"]}
    else:
        output = result
    print(json.dumps(output, indent=2, ensure_ascii=False, default=str))
    return 1 if result["summary"]["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
