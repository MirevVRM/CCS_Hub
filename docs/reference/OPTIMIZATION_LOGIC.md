# CCS Hub optimization logic

## 1. Inputs and units

System parameters:

- `planning_horizon_y`: number of modeled years;
- `start_year`: first calendar year;
- `annual_hub_capacity_mtpy`: annual captured-CO₂ capacity in Mt/y;
- `cumulative_storage_capacity_mt`: total captured-CO₂ storage in Mt;
- `minimum_connection_time_y`: minimum active capture duration;
- `capture_efficiency`: fraction in `(0, 1]`.

Plant parameters:

- `co2_flow_mtpy`: generated CO₂ in Mt/y;
- `capture_cost_euro_per_t`: EUR per captured tonne;
- `remaining_life_y`: plant operating life measured from the first planning year.

All values pass the same strict finite/type/range validation before model preparation. One Mt equals `1,000,000` tonnes.

`max_co2_mt` is not an independent model input. Maximum generated CO₂ is derived as `co2_flow_mtpy × remaining_life_y`. A legacy supplied value is type/range checked and normalized to the derived value; it cannot alter the model or input fingerprint.

### Supported numeric range and scaling

- The minimum positive input is `1e-9` in the field's declared unit.
- Derived annual captured CO₂ must be at least `1e-9 Mt/y`.
- Every retained start decision must have derived total cost of at least `1e-6 EUR`.
- Public data and all results remain in Mt/Mt/y. No scaled float capture objective is solved. Physical limits and proven capture targets use exact finite-decimal integer formulations.
- Every annual/storage row is converted to a common decimal exponent and GCD-reduced integer coefficients. The selected activity plus a non-negative integer slack is fixed to the exact limit with bounded base-1000 digit/carry equations. All matrix coefficients in these rows are below `1000`; no absolute or relative capacity/storage slack is added.
- CBC 2.10.3 bundled with PuLP 3.3.0 reports a local default `primalTolerance` of `1e-7`. That default produces false infeasibility on some exact project boundaries, while the former `2e-4` override allows materially suboptimal boundary schedules. CCS Hub therefore sets `1e-6` explicitly. This value is a solver representation setting, not user-visible capacity/storage slack, and is regression-tested together with the scaling policy.
- CBC `primalTolerance` is not treated as proof of physical feasibility or objective optimality. Annual captured flows, cumulative capture, targets, and limits are retained as exact `Decimal` values derived from validated inputs. Every returned incumbent is recomputed before acceptance; physical-cover and target-recovery cuts remain defensive safeguards.
- Captured amounts are converted to a common decimal exponent and divided by their greatest common divisor, producing positive integer weights that preserve the exact ordering of every schedule.
- If the product of `(allowed starts for plant + no start)` is at most `10,000`, Stage 1 is proved directly by exhaustive enumeration on the same integer packing rows as the MILP; no CBC solve is used for Stage 1 in this branch. Otherwise Stage 1 uses bounded base-1000 digits with carry constraints and proves the maximum from the most-significant digit to the least-significant digit. The `10,000` boundary limits combinatorial runtime; both branches are exact and it is unrelated to value magnitude or precision.
- Stage 2 and Stage 3 always fix every exact Stage 1 target digit. Any post-solve positive shortfall remains a numerical error and can never be accepted as optimal.
- Monetary decision costs are computed from validated decimal inputs and converted into GCD-reduced positive integer weights. This preserves the ordering of all feasible schedules.
- If the full cost range is too wide, a normalized objective is used only for a conditioning pass that supplies a feasible cost upper bound. Because all decision costs are positive, a decision whose individual cost exceeds that bound cannot belong to a cheaper schedule and is safely excluded before the exact integer objective is rebuilt.
- If the largest possible selected weight sum is below 1000, the cost fits in a single integer digit. Larger sums use base-1000 equations. Stage 2 minimizes the digits from most to least significant so that MPS serialization preserves monetary differences.
- Stage 3 fixes the Stage 2 cost as a small integer equality or fixes each proven cost digit. It then maximizes the horizon-weighted connection score `sum(T + 1 − t)` (years from connection to the horizon end, irrespective of retirement) and verifies that the returned schedule has the same cost.
- Rounding occurs only in presentation copies; model data and exported numeric values are not rounded.

Values outside this contract, or combinations whose derived capture/cost falls below it, are rejected before PuLP/CBC rather than being interpreted as zero.

## 2. Derived values and allowed starts

For plant `p`:

- annual captured CO₂ `q_p = flow_p × efficiency`;
- capture-period annual residual CO₂ `r_p = flow_p − q_p`.

For candidate start `t`, active duration is:

`d_p,t = min(remaining_life_p − (t − 1), horizon − t + 1)`.

A start is retained only when:

- `d_p,t >= minimum_connection_time_y`;
- `q_p <= annual_hub_capacity_mtpy`;
- `q_p × d_p,t <= cumulative_storage_capacity_mt`.

Presolve records structured reasons when no start remains. A model larger than the supported binary-decision guardrail is rejected before CBC.

## 3. Shared MILP constraints

Binary variable `x_p,t` equals 1 when plant `p` starts in year index `t`.

- Single start: `sum_t x_p,t <= 1` for every plant.
- Annual hub capacity: the sum of `q_p` for starts active in each year cannot exceed the annual limit.
- Storage: the sum of `q_p × d_p,t × x_p,t` cannot exceed total storage.

All plants are optional. Therefore the all-zero vector is feasible for every validated model; “no selected plants,” “no allowed starts,” and solver failure are different outcomes.

## 4. Lexicographic optimization

### Stage 1 — captured CO₂

Maximize:

`Q = sum_p,t q_p × d_p,t × x_p,t`.

Only captured volume affects this objective.

The captured amounts form a finite exact Decimal set and are converted to GCD-reduced positive integer weights. Small schedule spaces are proved by exhaustive integer enumeration without CBC. Larger spaces prove the exact integer objective digit by digit in base 1000. No magnitude/precision threshold selects a float proof. A shared deadline covers both algorithms; interruption returns at most a verified feasible incumbent and never claims that maximum capture was proven.

### Stage 2 — monetary cost

Minimize:

`C = sum_p,t capture_cost_p × q_p × d_p,t × 1,000,000 × x_p,t`

subject to the shared constraints and `Q >= Q_stage1`.

Stage 2 uses exact GCD-reduced integer costs. For very wide objectives an optional conditioning solve provides a feasible upper bound for pruning individually more expensive decisions. The monetary proof uses a single small integer or minimizes base-1000 digits in order. Python independently recomputes the selected cost.

The previous `1e-5 Mt` relaxation and the later scale-relative verification tolerance were removed because any positive allowance can reverse a strict lexicographic priority. Python derives the Stage 1 target by recomputing the chosen binary schedule with `Decimal`, not from a rounded solver objective. The allowed Stage 1 shortfall is exactly zero.

Stage 2 and Stage 3 fix every GCD-reduced Stage 1 target digit regardless of how Stage 1 was proved. Python also recomputes every candidate exactly. Any strictly deficient candidate is rejected and is never silently accepted as optimal.

### Stage 3 — earlier-start tie-breaker

Maximize the horizon-weighted connection score (years from each connection to the horizon end, irrespective of retirement or a storage stop):

`S = sum_p,t (T + 1 − t) × x_p,t`

subject to:

- `Q >= Q_stage1`;
- `C <= C_stage2`;
- all shared constraints.

Stage 3 holds capture and cost at their proven target values and maximizes `S`. The final cost must equal the exact Stage 2 cost; diagnostics report `earlier_start_score = S`.

Earlier versions minimized the plain sum of selected start indices. Because an unselected plant contributed 0, that rule rewarded schedules merely for connecting fewer plants: with equal capture (72 Mt) and equal cost, `{C from 2027}` beat `{A from 2025, B from 2027}`. Plant-years prefer the schedule whose connections start earlier and never favour fewer connections for their own sake.

If plant identities are still equivalent after all three criteria, CBC may return any equivalent identity.

## 5. Solver outcomes

The optimization API centrally maps both `LpStatus` and `problem.sol_status` to a typed outcome:

- `optimal`;
- `feasible_not_proven_optimal`;
- `no_allowed_starts`;
- `infeasible`;
- `unbounded`;
- `no_solution`;
- `solver_error`;
- `numerical_error`.

The complete optimization workflow has one 60-second monotonic budget, shared by bounded exact enumeration, every digitwise Stage 1 solve, physical-cover recovery, lexicographic-target recovery, the optional conditioning pass, every digitwise Stage 2 solve, and Stage 3. Each CBC invocation receives only the remaining time; no new invocation starts after the deadline. Process startup, LP serialization, bounded enumeration, model construction, and teardown can add a small wall-clock overrun beyond that configured solver budget. The deadline is re-checked before each later stage is built, so no stage is constructed after the budget is spent. CBC uses zero relative/absolute MIP gap targets and explicit `primalTolerance=1e-6`. `optimal` requires completion of the selected exact Stage 1 proof, `LpSolutionOptimal` for required later solves, exact physical verification, and zero-shortfall target verification. PuLP's generic `LpStatusOptimal` alone is insufficient because CBC can use it for a time-limited integer incumbent. When the overall deadline interrupts Stage 1 enumeration or digit optimization, a verified incumbent may be returned as `feasible_not_proven_optimal`, but maximum capture is not claimed. When it interrupts Stage 2, the best previously verified maximum-capture schedule is returned as `feasible_not_proven_optimal`.

Every plant is optional and every decision is binary, so the model is always feasible and bounded. `infeasible` and `unbounded` therefore never describe the scenario itself:

- if CBC returns such an answer during digitwise Stage 1 after at least one digit was proven, the verified partial incumbent is returned as `feasible_not_proven_optimal`;
- without such an incumbent the result is `numerical_error`, or `no_solution` when the time budget is exhausted (a time-limited CBC run can label itself `Infeasible`);
- after Stage 1 is proven, any Stage 2 or conditioning failure (including a solver error, an incumbent that fails exact verification, an integer cost mismatch or a capture shortfall) returns the best verified maximum-capture schedule as `feasible_not_proven_optimal`.

Whenever a result is not proven, every fallback compares all schedules already verified in the workflow (the CBC incumbent, the Stage 1 partial incumbent, the proven Stage 1 schedule, the conditioning solution and earlier Stage 2 digit solutions) and returns the one with the highest capture, then the lowest exact cost. An exact enumeration that has evaluated every schedule counts as proven even if the deadline passed during its final batch.

The original CBC answer is kept in `solver_reported_status`, and a solver error message is appended to `message`. If Stage 2 was proven but Stage 3 cannot run or finish, the proven Stage 2 schedule is returned as `feasible_not_proven_optimal` with the tie-break explicitly marked unproven. Material annual-capacity or storage violations are never returned as solutions. Result totals, yearly hub load, free capacity and storage used/remaining are accumulated with `Decimal` from the model's exact values and converted to float once, so an exactly full storage reports `0` and the summary and yearly tables agree.

## 6. Result and emissions semantics

Generated, captured, and residual CO₂ are distinct:

- while a plant operates before connection: generated = full flow, captured = 0, residual = full flow;
- while capture is active: generated = full flow, captured = flow × efficiency, residual = generated − captured;
- after remaining life ends: all three annual values are 0;
- an unselected operating plant has captured = 0 and residual = generated.

`cumulative_residual_co2_mt` covers the plant's entire operating interval inside the planning horizon, including unabated years before a selected plant connects.

## 7. Current formulation scope

The model assumes constant annual flow, efficiency, and unit cost; immediate full-rate start; continuous capture after connection; one scalar annual hub limit; and a total-volume storage constraint. Ramp-up, outages, shutdown/restart, injection-rate/storage-site dynamics, transport cost, CAPEX/OPEX split, discounting, inflation, carbon price, and hub expansion are outside the current formulation.
