# CCS-COMB-003 development progress

## Reproduction

- Audit ID: `CCS-COMB-003` (`HIGH`).
- The unchanged independent harness failed consistently in `3/3` baseline runs for both annual-capacity and cumulative-storage variants.
- Input: horizon `1`; flows `50,000` and `50,000.00000002 Mt/y`; costs `10` and `20 EUR/t`; active physical limit `100,000.00000001 Mt` or Mt/y.
- Expected unique optimum: P2, `50,000.00000002 Mt`, `1,000,000,000,000.4 EUR`.
- Baseline behavior: Stage 1 found P2, Stage 2 accepted cheaper P1 under CBC row tolerance, and exact post-check returned `numerical_error` without a solution.

## Root cause

- The exact-Decimal Stage 1 target was represented to CBC as a float row scaled by `10`.
- The `2e-8 Mt` capture difference became `2e-7` solver units, below `primalTolerance=1e-6`.
- Physical-cover recovery did not apply because P1 was physically feasible; it violated only the lexicographic Stage 1 target.
- The exact post-check correctly prevented a false `optimal`, but no recovery path searched for the valid target-preserving optimum.

## Fix

- Business formulas, physical limits, CBC tolerance, scaling policy, and lexicographic priorities are unchanged.
- Conditioning, Stage 2, and Stage 3 now pass the exact-Decimal Stage 1 target into the common solver boundary.
- Every optimal or integer-feasible candidate is recomputed with exact Decimal capture before that stage accepts it.
- If a selected set `S` is below the target by more than the documented verification tolerance, the model adds `sum(x outside S) >= 1` and re-solves the same objective.
- The cut is valid because every capture coefficient is positive: `S` and all subsets of `S` have capture no greater than the deficient candidate, so every target-preserving schedule must contain at least one decision outside `S`.
- Recovery calls share the existing workflow deadline and are reported as `lexicographic_target_cuts`.
- A repeated candidate that should already be excluded is handled without an unbounded recovery loop; a time-limited incumbent retains its non-optimal semantic status.
- Capture-invariant diagnostics now retain exact Decimal target, candidate, and shortfall values.

## Regression tests

- Extended `tests/test_combinatorial_regressions.py` with:
  - the independent `50,000 / 50,000.00000002` cost-conflict case;
  - capacity and storage mirrors;
  - magnitudes `1`, `1,000`, and `50,000 Mt/y`;
  - capture advantages `2e-8`, `2e-7`, and `2e-6 Mt`;
  - exact capture, exact cost, selected schedule, and final `optimal` status;
  - verification that the counterexample is recovered in both Stage 2 and Stage 3;
  - deterministic deadline exhaustion after the first deficient Stage 2 incumbent.
- Focused combinatorial suite: `6/6 PASS`.
- The unchanged independent CCS-COMB-003 harness now reports `2 PASS / 0 FAIL` and succeeds in `3/3` repeated runs.

## Full verification

- Project suite: `55/55 PASS`.
- CCS-COMB-003 independent harness: `2/2 PASS`; repeatability `3/3 PASS`.
- Previous CCS-COMB-002 harness: `2/2 PASS`.
- Combinatorial oracle: `473 PASS / 0 FAIL / 1 NOT_APPLICABLE`.
- Runtime: `69 PASS / 1 WARNING`.
- UI AppTest: `11/11 PASS`.
- Adversarial: `7/7 PASS`; brute-force oracle `30/30 PASS`.
- Exact-Decimal oracle: `40/40 PASS`.
- Real `200 x 50` CBC timeout integration: PASS; no false `optimal`.
- Overall deadline/status harness: PASS.
- Article: `optimal`, `334.53 Mt`, `20,910,915,000 EUR`; no observed numerical drift.
- Fresh Python 3.12 environment installed from `requirements.txt`; `pip check` and `compileall` PASS.

## Remaining risks

- A deliberately adversarial instance can require multiple target-recovery solves. Every solve remains bounded by the single overall deadline; exhaustion cannot be reported as proven optimality.
- A PuLP/CBC upgrade requires rerunning the physical-boundary, lexicographic-boundary, and timeout matrices.
- Native Word was not rerun because no SVG/export code changed.
