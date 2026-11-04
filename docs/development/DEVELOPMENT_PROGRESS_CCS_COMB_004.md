# CCS-COMB-004 development progress

## Reproduction

- Audit ID: `CCS-COMB-004` (`HIGH`).
- The unchanged independent harness failed consistently in `3/3` baseline runs for both annual-capacity and cumulative-storage variants.
- Input: horizon `1`; flows `50,000` and `50,000.000000004 Mt/y`; costs `10` and `20 EUR/t`; active physical limit `100,000.000000002 Mt` or Mt/y.
- Expected strict Stage 1 optimum: P2, `50,000.000000004 Mt`.
- Baseline behavior: Stage 1 found P2, but Stage 2 selected cheaper P1 at `50,000 Mt`. The `4e-9 Mt` shortfall was below the scale-relative verification tolerance, so the deficient schedule was accepted as `optimal` and all three stages were incorrectly reported as proven.

## Root cause

- The prior post-solve policy allowed `max(1e-9 Mt, |Q_stage1| × 1e-13)` capture shortfall.
- At this scale the allowance was approximately `5e-9 Mt`, larger than the real `4e-9 Mt` distinction between two feasible schedules.
- A positive tolerance is incompatible with the declared strict lexicographic priority: Stage 2 must not exchange any captured CO₂ for lower cost.
- Simply setting the comparison tolerance to zero exposed a second conditioning issue: a single floating-point Stage 1 objective/target row could itself lose distinctions in the `1e-9` to `4e-9 Mt` range, depending on coefficient scale and input order.

## Fix

- The lexicographic capture tolerance is now exactly `Decimal(0)`.
- Captured amounts are converted to common-exponent, GCD-reduced positive integer weights.
- In numerically ordinary ranges, the existing scaled formulation remains and any exact-Decimal shortfall triggers the existing mathematically valid uplift cut.
- When one exact capture quantum is within the documented binary64 conditioning-risk region, or the integer range exceeds `2^53 - 1`, Stage 1 is solved exactly as bounded base-1000 digits from most to least significant.
- Stage 2 and Stage 3 then fix every exact Stage 1 target digit, so CBC row tolerance cannot authorize a lower-capture schedule.
- The risk thresholds choose the formulation only; they are not feasibility or objective tolerances.
- All digitwise solves use the existing single workflow deadline. Deadline exhaustion returns only a verified feasible incumbent with `feasible_not_proven_optimal`; it never claims a Stage 1 proof.
- Business formulas, physical capacity/storage definitions, cost logic, CBC `primalTolerance`, UI, exports, and article inputs are unchanged.

## Regression tests

- Extended `tests/test_combinatorial_regressions.py` with capacity and storage mirrors over:
  - magnitudes `1`, `1,000`, and `50,000 Mt/y`;
  - capture advantages `1e-9`, `2e-9`, `4e-9`, `2e-8`, and `2e-7 Mt`;
  - both plant input orders;
  - exact selected schedule, Decimal capture, exact cost, final status, and zero capture tolerance.
- The pre-existing deterministic recovery/deadline test still proves that a target-recovery solve shares the overall deadline and cannot return a false `optimal`.
- Focused combinatorial regression module: `6/6 PASS` with `60` strict-priority subcases in the expanded matrix.
- The unchanged independent CCS-COMB-004 harness now reports `3 PASS / 0 FAIL` in each of `3/3` repeated runs.

## Full verification

- Project suite: `55/55 PASS`.
- CCS-COMB-004 independent harness: `3/3 PASS`; repeatability `3/3 PASS`.
- Previous CCS-COMB-003 harness: `2/2 PASS`.
- Previous CCS-COMB-002 harness: `2/2 PASS`.
- Combinatorial oracle: `473 PASS / 0 FAIL / 1 NOT_APPLICABLE`.
- Runtime: `69 PASS / 1 WARNING`.
- UI AppTest: `11/11 PASS`.
- Adversarial: `7/7 PASS`; brute-force oracle `30/30 PASS`.
- Round 3 material cost optimum: `10/10 PASS`.
- Exact-Decimal oracle: `40/40 PASS`.
- Real `200 x 50` CBC timeout integration: PASS; no false `optimal`.
- Overall deadline/status harness: PASS.
- Article: `optimal`, `334.53 Mt`, `20,910,915,000 EUR`; selected starts unchanged.
- Fresh Python 3.12 environment installed from `requirements.txt`; `pip check` and `compileall` PASS.

## Remaining risks

- The exact digitwise path may require several CBC calls for an unusually fine capture lattice. Every call remains bounded by one common deadline, and an interrupted proof cannot be labelled `optimal`.
- A PuLP/CBC upgrade requires rerunning the strict-priority, physical-boundary, oracle, and timeout matrices.
- Native Word was not rerun because no SVG/export code changed.
