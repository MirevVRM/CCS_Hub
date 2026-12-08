"""Exact early-connection schedules with one common storage-filling stop.

Connections are justified by nominal hub capacity, independently of storage.
Capture then runs continuously until source retirement or the first common
storage-filling time. All comparisons and the fractional final year use
Fraction; conversion to float occurs only at the public result boundary.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import math
from time import monotonic
from typing import TYPE_CHECKING, Mapping

from models import PlantOptResult, SystemSummaryResult, YearlyOptResult
from validation import SOLVER_TIME_LIMIT_SECONDS

if TYPE_CHECKING:
    from optimizer import ModelData

# This is an honest work/memory boundary, not a restriction on scientific
# inputs and not an optimality tolerance. Reaching it returns an incumbent.
MAX_EARLY_ENUMERATION_STATES = 100_000


def _fraction(value) -> Fraction:
    return Fraction(str(value))


@dataclass(frozen=True)
class EarlyScheduleEvaluation:
    starts: dict[int, int]
    stop_time: Fraction
    storage_filled: bool
    captured_mt: Fraction
    cost_euro: Fraction
    earlier_start_score: int
    nominal_loads: tuple[Fraction, ...]
    yearly_capture: tuple[Fraction, ...]
    yearly_peak: tuple[Fraction, ...]
    cumulative_storage: tuple[Fraction, ...]
    storage_remaining: tuple[Fraction, ...]
    plant_duration: dict[int, Fraction]
    plant_end: dict[int, Fraction]
    plant_capture: dict[int, Fraction]
    plant_year_capture: dict[int, tuple[Fraction, ...]]


class EarlySchedule(dict):
    """Keep the existing selected-(plant,start) mapping API and exact stop."""

    def __init__(self, evaluation: EarlyScheduleEvaluation):
        super().__init__({(pid, start): 1.0 for pid, start in evaluation.starts.items()})
        self.stop_time = evaluation.stop_time
        self.evaluation = evaluation


class _Context:
    def __init__(self, model_data: ModelData):
        self.model = model_data
        self.system = model_data.sys
        self.horizon = self.system.planning_horizon_y
        self.minimum = self.system.minimum_connection_time_y
        self.annual = _fraction(self.system.annual_hub_capacity_mtpy)
        self.storage = _fraction(self.system.cumulative_storage_capacity_mt)
        self.plants = {p.id: p for p in model_data.plants}
        self.rates = {pid: _fraction(value) for pid, value in model_data.captured_co2_mtpy_decimal.items()}
        self.costs = {p.id: _fraction(p.capture_cost_euro_per_t) for p in model_data.plants}
        self.ends = {p.id: min(p.remaining_life_y, self.horizon) for p in model_data.plants}
        self.allowed = set(model_data.allowed_starts)
        self.eligible = sorted({pid for pid, _ in self.allowed}, key=lambda pid: (self.costs[pid], pid))


def _selected_starts(context: _Context, solution: Mapping) -> dict[int, int]:
    starts = {}
    for key, value in solution.items():
        if value not in (0, 1, 0.0, 1.0):
            raise ValueError('Early-policy decisions must be binary')
        if not value:
            continue
        if key not in context.allowed:
            raise ValueError(f'Unknown or inadmissible connection decision: {key}')
        pid, start = key
        if pid in starts:
            raise ValueError(f'Source {pid} has more than one selected connection')
        starts[pid] = start
    return starts


def _evaluate(context: _Context, starts: dict[int, int]) -> EarlyScheduleEvaluation:
    horizon = context.horizon
    nominal = [Fraction(0) for _ in range(horizon)]
    for pid, start in starts.items():
        for year in range(start - 1, context.ends[pid]):
            nominal[year] += context.rates[pid]
    if any(load > context.annual for load in nominal):
        raise ValueError('Nominal throughput exceeds annual hub capacity')
    for pid, start in starts.items():
        if start > 1 and nominal[start - 2] + context.rates[pid] <= context.annual:
            raise ValueError(f'Source {pid} could connect earlier without exceeding annual hub capacity')

    potential = sum(nominal, Fraction(0))
    stop = Fraction(horizon)
    filled = potential >= context.storage
    if filled:
        before = Fraction(0)
        for year, load in enumerate(nominal):
            if load and before + load >= context.storage:
                stop = Fraction(year) + (context.storage - before) / load
                break
            before += load
    fractions = [max(Fraction(0), min(Fraction(1), stop - year)) for year in range(horizon)]
    plant_duration, plant_end, plant_capture, plant_year_capture = {}, {}, {}, {}
    captured, cost = Fraction(0), Fraction(0)
    score = 0
    for pid, start in starts.items():
        end = min(stop, Fraction(context.ends[pid]))
        duration = end - (start - 1)
        if duration < context.minimum:
            raise ValueError(f'Source {pid} has less than the minimum actual capture duration before the common stop')
        values = tuple(context.rates[pid] * fractions[year] if start - 1 <= year < context.ends[pid] else Fraction(0)
                       for year in range(horizon))
        q = sum(values, Fraction(0))
        assert q == context.rates[pid] * duration
        plant_duration[pid], plant_end[pid] = duration, end
        plant_capture[pid], plant_year_capture[pid] = q, values
        captured += q
        cost += q * context.costs[pid] * 1_000_000
        score += horizon + 1 - start
    yearly = tuple(load * fraction for load, fraction in zip(nominal, fractions))
    peaks = tuple(load if fraction else Fraction(0) for load, fraction in zip(nominal, fractions))
    assert sum(yearly, Fraction(0)) == captured == min(potential, context.storage)
    cumulative, remaining = [], []
    used = Fraction(0)
    for q in yearly:
        used += q
        cumulative.append(used)
        remaining.append(context.storage - used)
    return EarlyScheduleEvaluation(dict(starts), stop, filled, captured, cost, score, tuple(nominal),
                                   yearly, peaks, tuple(cumulative), tuple(remaining), plant_duration,
                                   plant_end, plant_capture, plant_year_capture)


def evaluate_early_schedule(model_data: ModelData, solution: Mapping) -> EarlyScheduleEvaluation:
    """Re-evaluate the mapping; never trust a possibly stale cached profile."""
    context = _Context(model_data)
    return _evaluate(context, _selected_starts(context, solution))


def evaluate_result_schedule(model_data: ModelData, results: list[PlantOptResult]) -> EarlyScheduleEvaluation:
    """Recover exact annual masses and stopping time from exported connection decisions."""
    selected = {(row.plant_id, row.start_year_index): 1 for row in results if row.selected}
    return evaluate_early_schedule(model_data, selected)


def _earliest_extension(context: _Context, evaluation: EarlyScheduleEvaluation, pid: int):
    # Moving a continuous stream earlier only adds it before its actual start.
    # It must therefore start after the last conflicting nominal-capacity year.
    last_conflict = -1
    free_needed = context.annual - context.rates[pid]
    for year in range(context.ends[pid]):
        if evaluation.nominal_loads[year] > free_needed:
            last_conflict = year
    start = last_conflict + 2
    return start if (pid, start) in context.allowed else None


def solve_early_deployment(model_data: ModelData, log_callback=None, *, solver_time_limit_seconds=None):
    """Exhaust early-capacity-justified states, retaining an exact incumbent.

    Completeness: insert any admissible final schedule in connection order.
    Every source's preceding year is blocked by sources already inserted, so
    the earliest extension recovers its exact start. Adding further streams
    cannot remove that block. A prefix that stops before M cannot be repaired:
    further streams can only advance the storage-filling time.
    """
    from optimizer import OptimizationOutcome, OptimizationStatus, _echo_progress

    budget = float(SOLVER_TIME_LIMIT_SECONDS if solver_time_limit_seconds is None else solver_time_limit_seconds)
    if budget <= 0 or not math.isfinite(budget):
        raise ValueError('solver_time_limit_seconds must be a positive finite number')
    started = monotonic()
    deadline = started + budget

    def log(message):
        if log_callback:
            log_callback(message)
        _echo_progress(message)

    context = _Context(model_data)
    best = _evaluate(context, {})
    best_key = (best.captured_mt, -best.cost_euro, best.earlier_start_score)
    seen = {()}
    pending = [()]
    evaluated = 0
    invalid_minimum = 0
    duplicates = 0
    deadline_exhausted = False
    state_limit_reached = False
    log(f'Exact early-deployment search with {len(context.eligible)} eligible sources; a common fractional storage stop is allowed.')
    while pending:
        # With no admissible sources, the empty schedule already proves all three objectives.
        if context.eligible and monotonic() >= deadline:
            deadline_exhausted = True
            break
        state = pending.pop()
        try:
            evaluation = _evaluate(context, dict(state))
        except ValueError as exc:
            if 'minimum actual capture duration' not in str(exc):
                raise
            invalid_minimum += 1
            continue
        evaluated += 1
        key = (evaluation.captured_mt, -evaluation.cost_euro, evaluation.earlier_start_score)
        if key > best_key:
            best, best_key = evaluation, key
        for pid in reversed(context.eligible):
            if pid in evaluation.starts:
                continue
            if monotonic() >= deadline:
                deadline_exhausted = True
                break
            start = _earliest_extension(context, evaluation, pid)
            if start is None:
                continue
            child = tuple(sorted((*state, (pid, start))))
            if child in seen:
                duplicates += 1
                continue
            if len(seen) >= MAX_EARLY_ENUMERATION_STATES:
                state_limit_reached = True
                break
            seen.add(child)
            pending.append(child)
        if deadline_exhausted or state_limit_reached:
            break
    complete = not pending and not deadline_exhausted and not state_limit_reached
    if not context.eligible:
        status = OptimizationStatus.NO_ALLOWED_STARTS
        message = 'No source satisfies nominal annual capacity, lifetime and minimum actual capture/storage requirements.'
    elif complete:
        status = OptimizationStatus.OPTIMAL
        message = 'All three lexicographic objectives were proven by exact early-deployment enumeration with a common storage-filling stop.'
    else:
        status = OptimizationStatus.FEASIBLE_NOT_PROVEN_OPTIMAL
        reason = 'overall time budget' if deadline_exhausted else 'exact-search state limit'
        message = f'A verified feasible early-deployment schedule is returned; the {reason} was reached before optimality was proven.'
    solution = EarlySchedule(best)
    diagnostics = {
        'message': message, 'operating_policy': 'early_common_stop', 'solver_backend': 'exact_fraction_early_DFS',
        'solver_time_limit_scope': 'overall_workflow', 'solver_time_budget_seconds': budget,
        'solver_elapsed_seconds': max(0.0, monotonic() - started), 'solver_calls': 0,
        'solver_deadline_exhausted': deadline_exhausted, 'search_state_limit_reached': state_limit_reached,
        'search_state_limit': MAX_EARLY_ENUMERATION_STATES, 'search_states_seen': len(seen),
        'search_states_evaluated': evaluated, 'minimum_duration_pruned_states': invalid_minimum,
        'duplicate_states': duplicates, 'all_three_objectives_proven': complete,
        'stage1_status': 'optimal' if complete else 'not_proven',
        'stage2_status': 'optimal' if complete else 'not_proven',
        'stage3_status': 'optimal' if complete else 'not_proven',
        'stage1_optimum_mt': float(best.captured_mt) if complete else None,
        'final_capture_mt': float(best.captured_mt), 'final_cost_euro': float(best.cost_euro),
        'capture_exact_mt': str(best.captured_mt), 'cost_exact_euro': str(best.cost_euro),
        'earlier_start_score': best.earlier_start_score, 'common_stop_time_y_exact': str(best.stop_time),
        'storage_filled': best.storage_filled, 'presolve_reasons': model_data.presolve_reasons,
    }
    log(message)
    return OptimizationOutcome(status, solution=solution, diagnostics=diagnostics)


def _last_calendar_year(start_year: int, end: Fraction) -> int:
    return start_year + math.ceil(end) - 1


def generate_early_results(model_data: ModelData, solution: Mapping, *, optimization_status='optimal', optimization_message=None):
    evaluation = evaluate_early_schedule(model_data, solution)
    system = model_data.sys
    plant_results = []
    zero_values = tuple(Fraction(0) for _ in range(system.planning_horizon_y))
    for plant in model_data.plants:
        selected = plant.id in evaluation.starts
        start = evaluation.starts.get(plant.id)
        rate = _fraction(model_data.captured_co2_mtpy_decimal[plant.id])
        flow = _fraction(plant.co2_flow_mtpy)
        q = evaluation.plant_capture.get(plant.id, Fraction(0))
        values = evaluation.plant_year_capture.get(plant.id, zero_values)
        end = evaluation.plant_end.get(plant.id)
        generated = flow * min(plant.remaining_life_y, system.planning_horizon_y)
        cost = q * _fraction(plant.capture_cost_euro_per_t) * 1_000_000
        plant_results.append(PlantOptResult(
            plant_id=plant.id, plant_name=plant.name, selected=selected,
            start_year_index=start,
            start_calendar_year=system.start_year + start - 1 if selected else None,
            active_years=sum(value > 0 for value in values),
            annual_generated_co2_mtpy=plant.co2_flow_mtpy,
            annual_captured_co2_mtpy=float(rate) if selected else 0.0,
            annual_residual_co2_mtpy=float(flow - rate) if selected else plant.co2_flow_mtpy,
            cumulative_captured_co2_mt=float(q), cumulative_residual_co2_mt=float(generated - q),
            total_capture_cost_euro=float(cost),
            capture_duration_y=float(evaluation.plant_duration.get(plant.id, Fraction(0))),
            capture_end_time_y=float(end) if end is not None else None,
            capture_end_calendar_year=_last_calendar_year(system.start_year, end) if end is not None else None,
            yearly_captured_co2_mt={system.start_year + i: float(value) for i, value in enumerate(values)},
        ))
    annual = _fraction(system.annual_hub_capacity_mtpy)
    yearly = [YearlyOptResult(
        year_index=i + 1, calendar_year=system.start_year + i, hub_load_mtpy=float(value),
        free_capacity_mtpy=float(annual - value), peak_hub_throughput_mtpy=float(evaluation.yearly_peak[i]),
        cumulative_storage_used_mt=float(evaluation.cumulative_storage[i]),
        storage_remaining_mt=float(evaluation.storage_remaining[i]),
    ) for i, value in enumerate(evaluation.yearly_capture)]
    status = getattr(optimization_status, 'value', optimization_status)
    summary = SystemSummaryResult(
        total_captured_co2_mt=float(evaluation.captured_mt), total_capture_cost_euro=float(evaluation.cost_euro),
        average_capture_cost_euro_per_t=float(evaluation.cost_euro / (evaluation.captured_mt * 1_000_000)) if evaluation.captured_mt else None,
        storage_used_mt=float(evaluation.captured_mt), storage_remaining_mt=float(_fraction(system.cumulative_storage_capacity_mt) - evaluation.captured_mt),
        optimization_status=status, optimization_message=optimization_message, operating_policy='early_common_stop',
        common_stop_time_y=float(evaluation.stop_time),
        common_stop_calendar_year=_last_calendar_year(system.start_year, evaluation.stop_time),
        storage_filled=evaluation.storage_filled,
    )
    return plant_results, yearly, summary
