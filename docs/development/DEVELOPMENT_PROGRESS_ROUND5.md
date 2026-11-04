# CCS Hub development progress — round 5

## 2026-09-18 — Initialization

- Audit IDs: `CCS-R4-001` (MEDIUM), `CCS-R4-002` (LOW).
- Reviewed: `RE_AUDIT_REPORT_ROUND4.md`, relevant `AUDIT_PROGRESS.md`, `round4_independent_checks.py`, `round4_performance_probe.py`, current optimizer, tests, and optimization documentation.
- Baseline independently reported: project `48/48`, exact-Decimal oracle `40/40`, both Round 3 counterexamples `10/10`.
- Planned policy: one monotonic wall-clock budget for the entire `solve_optimization()` workflow; every CBC call receives only the remaining budget. Exhaustion must stop further CBC calls and return a consistent feasible-unproven/no-solution outcome according to the best verified incumbent available.
- Production changes: none at this checkpoint.

## 2026-09-18 — Reproduction and root cause

- `CCS-R4-001` reproduced with the unchanged `round4_performance_probe.py`.
- Small digitwise case: `15` CBC calls, every call received `60 s`, configured aggregate ceiling `900 s`.
- `200 × 50` digitwise case: `10` CBC calls, every call received `2 s`, wall time about `16.04 s`, configured aggregate ceiling `20 s`.
- Root cause: nested `run_solver()` restarted the full configured limit for every CBC invocation; digit count therefore multiplied the effective workflow ceiling.
- `CCS-R4-002` reproduced by comparing the Stage 2 section of `OPTIMIZATION_LOGIC.md` with production: the section still claimed final minimization of `C / S_cost`, although normalization is now conditioning-only.

## 2026-09-18 — Fix and focused verification

- `CCS-R4-001`: added one monotonic deadline at entry to `solve_optimization()`. The default `60 s` or explicit `solver_time_limit_seconds` now applies to the complete workflow. Every CBC call receives only the remaining time; a new call is not started once the deadline is exhausted.
- Added consistent deadline fallbacks: no Stage 1 incumbent yields `no_solution`; after a proven Stage 1 or conditioning/digit solve, the best verified schedule is returned as `feasible_not_proven_optimal`; after proven Stage 2, the Stage 2 schedule is returned with the Stage 3 tie-break marked unproven.
- Added diagnostics: time-limit scope, total budget, elapsed time, CBC call count, and deadline-exhausted flag. Timeout messages flow through existing CLI/UI/export status handling.
- Added compatibility for controlled one-argument `_solve(problem)` status doubles while production and the performance probe receive remaining time explicitly.
- Added `tests/test_round5_regressions.py`: a real-CBC digitwise workflow with a deterministic monotonic clock proves that call limits decrease (`3.0`, `1.9`, `0.8`) and no fourth CBC invocation occurs after deadline exhaustion.
- Unchanged performance probe after the fix: the `200 × 50` case made `1` CBC call, received only the remaining approximately `0.7 s`, returned a verified feasible-unproven schedule, and completed in about `2.22 s` for a `2 s` solver budget. The documented small process/serialization overhead remains outside a hard wall-clock guarantee.
- `CCS-R4-002`: replaced the obsolete Stage 2 paragraph with the direct exact-integer, conditioning-only, and digitwise branches. README, optimization logic, and user manual now describe one overall workflow budget.
- Focused tests and evidence: new regression PASS; unchanged adversarial harness `7/7 PASS`; Round 3 counterexamples both PASS; exact-Decimal oracle `40/40 PASS` with all three monetary paths exercised.

## 2026-09-18 — Full regression and environment gate

- Project suite in development environment: `49/49 PASS`.
- Project suite in newly created clean Python 3.12 environment: `49/49 PASS`.
- Runtime harness: `69 PASS, 1 WARNING` (unchanged equal-optimum identity warning).
- UI AppTest: `11/11 PASS`.
- Adversarial harness: `7/7 PASS`; embedded legacy oracle `30/30 PASS`.
- Round 4 exact-Decimal evidence: forced digitwise PASS, digitwise Stage 3 tie PASS, randomized exact oracle `40/40 PASS`; path coverage remains 24 digitwise, 8 pruned-integer, 8 direct.
- Round 3 counterexamples: microscopic and material scenarios both PASS; material optimum remains `200,000,010,000 EUR`.
- Round 2 independent checks: strict annual/storage excess `0 t`; Stage 3 cost increase `0 EUR`; large-cost scenario optimal.
- Final unchanged performance probe: small 15-call case finished optimal in about `1.16 s` under the shared `60 s` deadline; passed limits decrease with elapsed time. The probe's legacy `aggregate_configured_budget_s` sum is no longer a valid ceiling because those values are successive remainders of the same deadline. Large `200 × 50` case made one CBC call with about `0.70 s` remaining, returned `feasible_not_proven_optimal`, and finished in about `2.26 s` for a `2 s` solver budget.
- Clean dependency installation: PASS; `pip check`: no broken requirements; required imports: PASS.
- Compile gate: PASS. Streamlit health/root HTTP smoke: `200/200`.
- Native Word was not repeated because no SVG/export path changed.
- Remaining work: final report, scope/hygiene scan, and generated-artifact cleanup.

## 2026-09-18 — Final hygiene and status

- Scope scan found no stale normalized-Stage-2 claim, local absolute paths, debug hooks, sleeps, TODO/FIXME markers, or temporary code in the changed files.
- Historical task files retained their recorded SHA-256 values; Round 5 task SHA-256 is `383893AFD255A8645C32D39A3F428C561B16B851603DC4E1A589AA5292B5116E`.
- Removed generated workspace `__pycache__` directories, the temporary clean virtual environment, compile cache, and Streamlit smoke logs after validating resolved paths.
- Final statuses: `CCS-R4-001 → FIXED`; `CCS-R4-002 → FIXED`. No Round 4 MEDIUM/LOW item is deferred.
- Developer handoff status: `READY FOR RE-AUDIT — ROUND 5`.
