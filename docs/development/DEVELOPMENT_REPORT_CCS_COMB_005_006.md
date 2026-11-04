# CCS-COMB-005/006 development report

| Audit ID | Severity | Reproduced | Root Cause | Fix | Regression Test | Status |
| --- | --- | --- | --- | --- | --- | --- |
| CCS-COMB-005 | HIGH | Yes; capacity/storage and row-order variants failed repeatedly. | A heuristic threshold allowed CBC's scaled float Stage 1 objective to stand as proof although it lost a real `4e-8 Mt` distinction. | Small finite search spaces receive an independent exhaustive Decimal proof; larger spaces always use exact digitwise Stage 1. A float candidate is never the proof. | `4e-8 Mt` added to the magnitude × limit × row-order matrix; independent 32-case transition matrix and 24-case seeded oracle. | FIXED |
| CCS-COMB-006 | HIGH | Yes; `3/3` in both row orders. | Exact objective digits were mixed with scaled float physical rows; CBC rejected the combined model despite known feasible schedules. | Annual capacity/storage are exact GCD-reduced base-1000 digit equations with non-negative slack; presolve uses Decimal; Stage 2/3 fix exact capture digits. | Original mixed-lifetime counterexample in both row orders plus independent seeded oracle. | FIXED |

## Mathematical safety

For small models, exhaustive enumeration visits every combination of one allowed start or no start for each plant. Feasibility, capture, cost, and start sum are evaluated with the exact Decimal values created from validated inputs. Therefore the maximum-capture proof is independent of CBC objective scaling and variable order.

For larger models, captured amounts are represented by GCD-reduced non-negative integers. Base-1000 digit maximization from most to least significant is equivalent to maximizing the complete integer.

For a physical row, exact integerization produces coefficients `a_j` and limit `L`. The base-1000 equations enforce `sum(a_j x_j) + s = L` for an integer `s >= 0`. Such a slack exists exactly when `sum(a_j x_j) <= L`; final carry zero prevents modular wraparound. Thus the formulation neither relaxes nor tightens annual capacity or storage.

## Modified production files

- `optimizer.py` — exact Stage 1 algorithm selection, exhaustive Decimal proof for bounded schedule spaces, exact digitwise physical rows, Decimal presolve boundaries, and preserved deadline/status semantics.

Business formulas, units, capture efficiency, cost calculation, horizon/lifetime semantics, UI, and export code were not changed.

## Added regression coverage

- `tests/test_combinatorial_regressions.py`
  - `4e-8 Mt` capacity/storage and row-order variants;
  - exact `CCS-COMB-006` mixed-lifetime scenario in both plant orders;
  - exact selected schedule, capture, cost, and final status.

## Test results

| Check | Result |
| --- | --- |
| Project suite | `56/56 PASS` |
| Independent CCS-COMB-005/006 harness | PASS; all five sections |
| Threshold transition matrix | `32/32 PASS` |
| Seeded Decimal oracle | `24/24 PASS` |
| Previous CCS-COMB-001…004 harnesses | PASS |
| Combinatorial oracle | `473 PASS / 0 FAIL / 1 NOT_APPLICABLE` |
| Runtime harness | `69 PASS / 1 WARNING` |
| UI AppTest | `11/11 PASS` |
| Adversarial / brute-force oracle | `7/7 PASS`; `30/30 PASS` |
| Exact-Decimal cost oracle | `40/40 PASS` |
| Overall deadline/status harness | PASS |
| Real CBC timeout integration | PASS; no false `optimal` |
| Article scenario | `optimal`, `334.53 Mt`, `20,910,915,000 EUR` |
| Fresh install / `pip check` / `compileall` | PASS |

`ARTICLE REPRODUCIBILITY: PASS — NO NUMERICAL DRIFT`

## Remaining limitations

- Large exact capture lattices can require multiple digitwise solves, but every call shares the existing overall deadline and an interrupted proof cannot return `optimal`.
- Native Word was not rerun because SVG/export code was unchanged.

## Developer status

`READY FOR INDEPENDENT RE-AUDIT — CCS-COMB-005 / CCS-COMB-006`
