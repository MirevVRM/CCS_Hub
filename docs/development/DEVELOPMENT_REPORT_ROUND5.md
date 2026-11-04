# CCS Hub development report — round 5

Final developer status: **READY FOR RE-AUDIT — ROUND 5**

This is a developer handoff, not an independent acceptance decision.

| Audit ID | Severity | Reproduced | Root Cause | Fix | Regression Test | Status |
| -------- | -------- | ---------- | ---------- | --- | --------------- | ------ |
| CCS-R4-001 | MEDIUM | Yes. The unchanged probe produced 15 CBC calls each configured for 60 seconds and 10 calls each configured for 2 seconds; the `200 × 50` digitwise workflow took about 16 seconds. | `run_solver()` restarted the full configured time limit for every conditioning, digit, and tie-break solve. Digit count therefore multiplied the effective workflow ceiling. | `solve_optimization()` now creates one monotonic deadline. Every CBC invocation receives only the remaining workflow budget, and no new invocation starts after exhaustion. The best verified incumbent is returned as `feasible_not_proven_optimal` when available; otherwise the result is `no_solution`. Diagnostics record scope, budget, elapsed time, call count, and exhaustion. | `test_digitwise_cbc_calls_share_one_monotonic_budget`; unchanged `round4_performance_probe.py` now limits the `200 × 50` case to one CBC call and about 2.26 seconds for a 2-second solver budget. | FIXED |
| CCS-R4-002 | LOW | Yes. The Stage 2 section still described normalized `C / S_cost` as the final objective. | The Round 4 documentation update added the new formulation elsewhere but left the obsolete Stage 2 paragraph in place. | Stage 2 now consistently documents direct GCD-reduced integer minimization, normalization only for a feasible upper bound, and exact base-1000 digitwise minimization. It explicitly states that the normalized result never proves minimum cost. | Documentation comparison against `optimizer.py`; all exact-integer/digitwise regression and oracle checks remain green. | FIXED |

## Optimization semantics

No CCS business formula or lexicographic priority changed. The order remains maximum captured CO₂, minimum exact monetary cost, then earlier start. Annual hub capacity and cumulative storage remain strict.

The operational meaning of `solver_time_limit_seconds` changed from a per-CBC-call limit to one total budget for `solve_optimization()`. CBC process startup, LP serialization/model construction, and teardown may cause a small wall-clock overrun, but subsequent solver calls are never started after the monotonic deadline.

## Modified production files

- `optimizer.py` — shared monotonic solver deadline, remaining-time propagation, verified fallback policy, deadline diagnostics, and controlled compatibility with one-argument status-test solver substitutes.

## Modified documentation

- `OPTIMIZATION_LOGIC.md` — corrected current Stage 2 formulation and documented overall deadline semantics.
- `README.md` — documented the shared 60-second workflow budget and possible process overhead.
- `USER_MANUAL.md` — clarified that the time budget is not restarted per internal solver call.
- `DEVELOPMENT_TASK_ROUND5.md` — immutable Round 5 task copy.
- `DEVELOPMENT_PROGRESS_ROUND5.md` — reproduction, root cause, changes, and evidence journal.

## Added tests

- `tests/test_round5_regressions.py` — real-CBC digitwise integration path under a deterministic monotonic clock; verifies decreasing remaining limits, controlled feasible fallback, and no CBC call after deadline exhaustion.

## Tests

- Project suite, development environment: **49 passed, 0 failed, 0 skipped**.
- Project suite, newly created clean Python 3.12 environment: **49 passed, 0 failed, 0 skipped**.
- Runtime harness: **69 PASS, 0 FAIL, 1 WARNING**.
- UI AppTest harness: **11 PASS, 0 FAIL**.
- Adversarial harness: **7 PASS, 0 FAIL**.
- Legacy brute-force oracle: **30/30 PASS**.
- Exact-Decimal oracle: **40/40 PASS**; 24 digitwise, 8 pruned-integer, 8 direct-integer paths.
- Round 3 microscopic/material counterexamples: both **10/10 PASS**; material optimum remains `200,000,010,000 EUR`.
- Strict annual capacity/storage checks: **0 t excess**.
- Stage 3 exact-cost preservation: **0 EUR increase**.
- Final digitwise performance probe, `200 × 50`: **1 CBC call**, approximately `0.70 s` remaining passed to CBC, `feasible_not_proven_optimal`, approximately `2.26 s` wall time for a `2 s` solver budget.
- Clean install: **PASS**.
- `pip check`: **No broken requirements found**.
- Required imports: **PASS**.
- Compile gate: **PASS**.
- Streamlit HTTP health/root: **200/200**.

## Remaining limitations

- The shared deadline is a solver budget rather than an operating-system hard kill. CBC startup, LP serialization/model construction, and teardown can cause a small wall-clock overrun; the final probe observed roughly 0.26 seconds over a 2-second budget.
- The maximum allowed `100,000`-decision digitwise model was not solved exhaustively. The real `9,200`-decision `200 × 50` case is the current large digitwise deadline smoke.
- Native Microsoft Word SVG insertion/save/reopen was not repeated because Round 5 did not modify SVG/export code.
- Final quality acceptance remains the responsibility of an independent re-audit.
