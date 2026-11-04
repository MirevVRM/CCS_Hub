# CCS-COMB-005/006 development progress

## Reproduction

- `CCS-COMB-005` (`HIGH`) reproduced from the unchanged independent harness: the `4e-8 Mt` advantage failed for capacity and storage, depended on plant order, and was returned as `optimal`.
- `CCS-COMB-006` (`HIGH`) reproduced in `3/3` runs and both input orders: CBC returned `infeasible` although the null schedule and the manually checked `3000.000000192 Mt` Long schedule were feasible.
- Baseline independent results matched the report: threshold matrix `30 PASS / 2 FAIL`; seeded Decimal oracle `18 PASS / 6 FAIL`; project suite `55/55 PASS`.

## Root causes

### CCS-COMB-005

- The scaled Stage 1 branch was selected by an empirical magnitude/quantum threshold.
- Its binary64 objective did not preserve a `4e-8 Mt` distinction at the accepted `50,000 Mt` scale.
- Exact verification in Stage 2/3 could only preserve the already incorrect Stage 1 target.
- Increasing the threshold would merely move the failure boundary; it would not prove exactness over the supported input domain.

### CCS-COMB-006

- The digitwise objective used small integer digit/carry rows, but annual capacity and storage remained scaled float inequalities in the same MILP.
- CBC found the physically violating top-digit combination and subsequently reported the entire mixed-scale model as infeasible, despite known feasible schedules.
- Trusting this backend status contradicted the model invariant that the all-zero schedule is always feasible.

## Fix

- Removed the magnitude/precision heuristic as a source of Stage 1 proof.
- Finite exact Stage 1 search spaces up to `10,000` schedules are proved by independent exhaustive Decimal enumeration. CBC's scaled solve supplies only a candidate and cannot establish `optimal` by itself in this branch.
- Larger spaces always use exact base-1000 digitwise Stage 1.
- Annual capacity and cumulative storage are converted to exact common-exponent, GCD-reduced integer rows.
- Each physical inequality is encoded as `selected activity + non-negative slack = exact limit` with bounded base-1000 digit/carry variables. This keeps physical-row coefficients below `1000` and removes the boundary-sensitive float inequality.
- Presolve capacity/storage comparisons now use the same exact Decimal values.
- Stage 2 and Stage 3 always fix every exact Stage 1 target digit.
- The `10,000` choice ceiling is a combinatorial runtime guard between two exact algorithms, not a numeric tolerance.
- Existing overall deadline and solver-status semantics are retained. A time-limited incumbent is never upgraded to `optimal` by enumeration unless the exact enumeration itself completes within the deadline.

## Regression tests

- Expanded `test_stage1_target_survives_cost_conflict_across_scales` with `4e-8 Mt`, both capacity/storage mirrors, three magnitudes, and both row orders.
- Added the exact `CCS-COMB-006` mixed-lifetime scenario for both row orders, asserting status, selected start, capture, and cost.
- Project suite now contains `56` tests.
- The unchanged independent Round 4 harness now reports threshold matrix `32/32 PASS`, seeded Decimal oracle `24/24 PASS`, both targeted counterexamples PASS, and deadline probe PASS.

## Verification

- Project suite: `56/56 PASS`.
- CCS-COMB-005/006 independent harness: all five sections PASS.
- Threshold matrix: `32/32 PASS`.
- Seeded Decimal oracle: `24/24 PASS`.
- CCS-COMB-001/002/003/004 independent harnesses: PASS.
- Combinatorial oracle: `473 PASS / 0 FAIL / 1 NOT_APPLICABLE`.
- Runtime: `69 PASS / 1 WARNING`.
- UI AppTest: `11/11 PASS`.
- Adversarial: `7/7 PASS`; brute-force oracle `30/30 PASS`.
- Exact-Decimal cost oracle: `40/40 PASS`.
- Overall deadline/status harness: PASS.
- Real `200 x 50` timeout integration: PASS; no false `optimal`.
- Article: `optimal`, `334.53 Mt`, `20,910,915,000 EUR`; no observed drift.
- Fresh Python 3.12 environment, `pip check`, and `compileall`: PASS.

## Remaining risks

- Models above the exact-enumeration ceiling require several digitwise CBC solves; all remain subject to the single overall deadline.
- A PuLP/CBC upgrade requires rerunning both exact-algorithm branches, the independent oracles, and timeout/status harnesses.
- Native Word was not rerun because SVG/export code was unchanged.
