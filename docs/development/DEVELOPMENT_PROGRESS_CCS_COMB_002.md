# CCS-COMB-002 development progress

## Reproduction

- Audit ID: `CCS-COMB-002` (`HIGH`).
- The unchanged independent reproducer failed consistently in `3/3` runs for both annual capacity and cumulative storage.
- Input: horizon `1`, flows `50,000` and `50,001 Mt/y`, physical limit `100,000.99999999 Mt` or Mt/y.
- Expected unique optimum: P2, `50,001 Mt`, `1,000,020,000,000 EUR`.
- Actual baseline: `numerical_error`, no solution; CBC first selected both plants and the post-solve invariant rejected their `1e-8 Mt` excess.

## Root cause

- The physical constraint scale was `10`, so the `1e-8 Mt` excess became `1e-7` solver units, below explicit `primalTolerance=1e-6`.
- The strict RHS and post-solve rejection were correct but incomplete: after detecting a bad CBC candidate, the optimizer stopped instead of finding the next physically feasible optimum.
- Globally increasing the scale or lowering `primalTolerance` is not a general solution. Earlier evidence already showed false infeasibility for large rows under stricter tolerances and fixed high scaling.

## Fix

- Business formulas, feasible-set definitions, and lexicographic objectives are unchanged.
- Annual captured quantities are retained in exact `Decimal` form alongside cumulative captured quantities.
- Every optimal or integer-feasible CBC candidate is checked with the Decimal-derived physical values before the stage accepts it.
- A violating storage set or annual active set becomes a binary cover cut: `sum(selected cover variables) <= cover size - 1`.
- The cut is mathematically valid because all capture coefficients are positive: selecting the complete cover, or any superset, necessarily violates the same physical limit.
- The same stage is re-solved after adding the cut. Recovery calls consume the existing single workflow deadline and cannot create a false `optimal` after timeout.
- Diagnostics include `physical_cover_cuts`.

## Regression tests

- Extended `tests/test_combinatorial_regressions.py` with a Cartesian matrix:
  - constraint: capacity and storage;
  - magnitudes: `1`, `1,000`, `50,000 Mt/y`;
  - gaps: exact boundary, `1e-9`, `1e-8`, `1e-7`, `1e-6 Mt`.
- Tests verify status, selected starts, exact captured objective, exact cost, exported result DTOs, and physical feasibility.
- The unchanged independent `ccs_comb_001_reaudit_checks.py` now reports `2 PASS / 0 FAIL`.

## Verification

- Project suite: `53/53 PASS`.
- Independent CCS-COMB-002 reproducer: `2/2 PASS`.
- Previous combinatorial oracle: `473 PASS / 0 FAIL / 1 NOT_APPLICABLE`.
- Runtime: `69 PASS / 1 WARNING`.
- UI: `11/11 PASS`.
- Adversarial: `7/7 PASS`; brute-force oracle `30/30 PASS`.
- Exact-Decimal oracle: `40/40 PASS`.
- Real CBC `200 x 50` timeout integration: PASS, no false `optimal`.
- Deterministic deadline/status harness: PASS.
- Article: `optimal`, `334.53 Mt`, `20,910,915,000 EUR`; no observed drift.
- Fresh Python 3.12 environment installed from `requirements.txt`; `pip check` and `compileall` PASS.

## Remaining risks

- Physical-cover recovery can require additional CBC calls on adversarial inputs with many distinct violating covers. Those calls remain bounded by the common workflow deadline; exhaustion cannot be reported as proven optimality.
- A PuLP/CBC upgrade requires rerunning the combined magnitude/precision and timeout matrices.
