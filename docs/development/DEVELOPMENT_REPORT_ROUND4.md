# CCS Hub development report — round 4

Final developer status: **READY FOR RE-AUDIT — ROUND 4**

This is a developer handoff, not an independent acceptance decision.

| Audit ID | Severity | Reproduced | Root Cause | Fix | Regression Test | Status |
| -------- | -------- | ---------- | ---------- | --- | --------------- | ------ |
| CCS-R3-001 | HIGH | Yes. Both independent mixed-scale scenarios failed in all 10 repetitions; the material schedule cost `200,000,020,000.00003 EUR` instead of `200,000,010,000 EUR`. | Dividing every cost by the single largest coefficient preserved ordering algebraically, but placed a meaningful cost gap below CBC's effective objective resolution. Comparing Stage 3 against the already-wrong Stage 2 incumbent could not detect the loss. | Costs are derived with `Decimal`, converted to GCD-reduced exact integers, and solved directly when the full lexicographic objective fits binary64's exact-integer range. A normalized solve is only a safe upper-bound conditioning pass; individually costlier positive decisions are excluded. A remaining wide integer is represented by base-1000 digit/carry constraints and minimized from most to least significant digit. Stage 3 either uses an exact combined objective or fixes every Stage 2 cost digit before minimizing start years. No monetary tolerance remains. | `test_unused_expensive_decision_does_not_hide_microscopic_cost_gap`; `test_unused_expensive_decision_does_not_hide_material_cost_gap`; `test_exact_cost_order_survives_computed_float_decimal_tails`; unchanged independent `round3_independent_checks.py` now passes both cases 10/10. | FIXED |
| CCS-R3-002 | LOW | Yes. The short-budget test failed 10/10 locally because CBC legally proved `OPTIMAL` within `0.1 s`, while the test accepted only timeout outcomes. | The regression asserted a host-performance outcome instead of the solver-status semantic contract. | The real-CBC test accepts every internally consistent outcome: proven `OPTIMAL` with `Optimal Solution Found`, feasible-unproven with an incumbent, or `NO_SOLUTION` without one. The deterministic CBC solution-file regression still verifies that an integer-feasible timeout incumbent is never mapped to `OPTIMAL`. | `test_real_cbc_short_time_budget_has_consistent_status_and_solution`; `round2_timeout_integration.py` on `200 × 50`. | FIXED |

## Optimization semantics

The business objectives and constraints did not change:

1. maximize captured CO₂;
2. minimize monetary cost while preserving the proven Stage 1 capture optimum;
3. prefer earlier starts only among equal-capture, equal-cost schedules;
4. enforce annual hub capacity and cumulative storage as strict physical limits.

Only the numerical representation of the monetary objectives changed. Exact decimal/integer and digitwise formulations prevent CBC coefficient scaling from changing the Stage 2 ordering or allowing Stage 3 to increase cost.

## Modified production files

- `optimizer.py` — exact decimal cost derivation; GCD-reduced integer objective; safe upper-bound pruning; exact digitwise fallback; exact Stage 3 priority; controlled incumbent handling.

## Modified documentation

- `README.md` — documents the exact monetary conditioning strategy.
- `OPTIMIZATION_LOGIC.md` — documents direct and digitwise Stage 2/Stage 3 formulations and the absence of monetary tolerance.
- `DEVELOPMENT_TASK_ROUND4.md` — immutable copy of the Round 4 assignment.
- `DEVELOPMENT_PROGRESS_ROUND4.md` — reproduction, root-cause, implementation, and verification journal.

## Added or updated tests

- `tests/test_round4_regressions.py` — microscopic and material mixed-scale counterexamples plus computed-float decimal-tail coverage.
- `tests/test_round2_regressions.py` — host-independent real-CBC short-budget status contract.

## Tests

- Project suite, development environment: **48 passed, 0 failed, 0 skipped**.
- Project suite, newly created clean Python 3.12 environment: **48 passed, 0 failed, 0 skipped**.
- Runtime harness: **69 PASS, 0 FAIL, 1 WARNING**. The warning is the unchanged arbitrary identity of a fully equal optimum.
- UI AppTest harness: **11 PASS, 0 FAIL**.
- Adversarial harness: **7 PASS, 0 FAIL**.
- Brute-force oracle: **30/30 models PASS**.
- Independent Round 3 mixed-scale harness: microscopic **10/10 PASS**; material **10/10 PASS** at `200,000,010,000 EUR`.
- Independent physical-limit checks: annual-capacity excess **0 t**; cumulative-storage excess **0 t**.
- Real CBC `200 × 50` status smoke: **PASS**; observed outcome `OPTIMAL` with an internally consistent proven solution.
- Clean dependency installation: **PASS**.
- `pip check`: **No broken requirements found**.
- Required dependency imports: **PASS**.
- Python compile gate: **PASS**.
- Streamlit HTTP smoke: health **200**, root **200**.
- SVG regression tests: **2/2 PASS**.

## Remaining limitations

- Native Microsoft Word SVG insertion/save/reopen was not repeated in Round 4 because the SVG/export code path was not modified. It remains outside this round's verified evidence.
- No exhaustive performance benchmark was run at the maximum allowed `100,000` binary decisions. The existing `200 plants × 50 years` scenario remains the large-model status smoke.
- Final quality acceptance remains the responsibility of an independent re-audit.
