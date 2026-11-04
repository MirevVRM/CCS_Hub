# CCS Hub development progress — round 4

## 2026-09-18 — Initialization

- Audit IDs: `CCS-R3-001`, `CCS-R3-002`.
- Status: full independent report, audit progress, and independent counterexample reviewed; production unchanged.
- Reproduction: pending execution against the current workspace.
- Root cause: pending confirmation.
- Fix: none.
- Changed files: `DEVELOPMENT_TASK_ROUND4.md`, `DEVELOPMENT_PROGRESS_ROUND4.md` only.
- Remaining risks: exact Stage 2 monetary ordering over mixed-scale coefficients and host-independent timeout regression contract.

## 2026-09-18 — Reproduction and root cause

- `CCS-R3-001` reproduced with the unchanged independent harness: both microscopic and material mixed-scale scenarios fail in all 10 repetitions. The material schedule costs `200,000,020,000.00003 EUR` instead of the manual `200,000,010,000 EUR`; the error is already present in Stage 2.
- Root cause: maximum-only normalization maps the meaningful Stage 2 gap below CBC's objective resolution when an unused expensive decision widens the coefficient range. A raw-EUR comparison against the same wrong Stage 2 incumbent cannot detect this.
- `CCS-R3-002` reproduced 10/10 locally: CBC proved all stages optimal inside `0.1 s`, while the unit test allowed only timeout statuses. Production status semantics are correct; the test contract is not.
- Planned monetary strategy: derive costs with exact decimal arithmetic, convert each finite set of decision costs to GCD-reduced positive integer weights, and solve Stage 2/3 with an exact integer objective when its maximum possible sum is within IEEE-754's exact-integer range. If the full range is unsafe, obtain a feasible coarse cost upper bound, eliminate individually more expensive decisions, then rebuild the exact integer objective. Remaining unsupported conditioning must return a controlled numerical error rather than a false optimum.
- Changed files at this checkpoint: Round 4 task/progress only; production remains unchanged.

## 2026-09-18 — Implementation and focused regression

- `CCS-R3-001`: FIXED. Decision costs are now derived with `Decimal` and represented by GCD-reduced exact integer weights. For a range that is initially too wide, a normalized solve is used only to obtain a feasible upper bound; individually costlier positive decisions are then excluded and the exact objective rebuilt. If the remaining integer is wider than binary64's exact range, bounded base-1000 digit/carry constraints minimize it exactly from most to least significant digit.
- Stage 3 uses an exact combined cost/start objective when it is safe, or fixes every proven Stage 2 cost digit before minimizing start years for a wide integer. Both forms mathematically prevent the tie-break from increasing cost and remove monetary epsilon/ULP acceptance.
- `CCS-R3-002`: FIXED. The short-budget integration regression now accepts a legal `OPTIMAL` result when CBC proves the model before the deadline, while still verifying the semantic contract for timeout incumbents and no-solution outcomes.
- Added `tests/test_round4_regressions.py`, covering both independent mixed-scale examples and computed-float decimal tails. Updated the Round 2 timeout regression contract.
- Independent Round 3 harness after the fix: microscopic `10/10 PASS`; material `10/10 PASS`, selected starts `[(1, 1), (3, 2)]`, Stage 2 and final cost `200,000,010,000 EUR`.
- Project suite after the implementation: `47/47 PASS`.
- Modified files: `optimizer.py`, `tests/test_round2_regressions.py`, `tests/test_round4_regressions.py`, `README.md`, `OPTIMIZATION_LOGIC.md`.
- Remaining work: full runtime/UI/adversarial/oracle/environment regression, diff hygiene, and final Round 4 report.

## 2026-09-18 — Full regression and release gate

- A first runtime rerun exposed a controlled `NUMERICAL_ERROR` in `PERF-001`: computed float inputs such as `0.1 + 0.02` produced long decimal tails and an exact common integer wider than `2^53` after pruning. This was a limitation of the initial implementation, not an audit-harness error.
- Root cause was closed without rounding or relaxing the objective: wide exact integers are represented with base-1000 digit/carry constraints, Stage 2 minimizes digits from most to least significant, and Stage 3 fixes all proven cost digits before applying its tie-break.
- Added a regression scenario for computed-float decimal tails. Final project suite is `48/48 PASS` in both the development environment and a newly created clean Python 3.12 environment.
- Runtime harness: `69 PASS, 1 WARNING` (the pre-existing arbitrary identity warning for fully equal optima).
- UI AppTest: `11/11 PASS`.
- Adversarial harness: `7/7 PASS`; embedded brute-force oracle: `30/30 PASS`.
- Independent Round 3 counterexamples: microscopic and material cases each `10/10 PASS`; material optimum is exactly reported as `200,000,010,000 EUR` with selected starts `[(1, 1), (3, 2)]`.
- Independent Round 2 checks: strict annual-capacity excess `0 t`; strict storage excess `0 t`; Stage 3 cost increase `0 EUR`; documented large-cost matrix remains optimal.
- Real CBC `200 plants × 50 years` status smoke: `PASS`; this host proved `OPTIMAL`, with an incumbent and `Optimal Solution Found` consistently reported.
- Fresh dependency installation from `requirements.txt`: PASS. `pip check`: `No broken requirements found`. Required imports: PASS.
- Python compile gate: PASS. Streamlit HTTP smoke: health `200`, root `200`. SVG regression tests: `2/2 PASS`.
- Native Microsoft Word insertion was not repeated because no SVG/export production path changed in Round 4.
- Remaining work: final hygiene scan, removal of generated caches/temporary environment, and final report.

## 2026-09-18 — Final hygiene

- Exact integer construction was hardened to use `Decimal.as_tuple()` and Python integers, avoiding any implicit decimal-context rounding for long coefficients. Exact selected-cost summation uses an explicit 100-digit decimal context.
- The final clean-environment project suite, runtime harness, UI harness, adversarial/oracle harness, and independent Round 3 counterexamples all remained green after this hardening.
- Scope scan found no debug hooks, sleeps, TODO/FIXME markers, or local absolute paths in the changed production/test/documentation files.
- Removed generated workspace `__pycache__` directories, the temporary clean virtual environment, compile caches, and Streamlit smoke logs after validating their resolved locations.
- Final status: `CCS-R3-001 → FIXED`; `CCS-R3-002 → FIXED`. No Round 3 HIGH/LOW item is deferred.
