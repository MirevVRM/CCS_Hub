# CCS-COMB-004 development report

| Audit ID | Severity | Reproduced | Root Cause | Fix | Regression Test | Status |
| --- | --- | --- | --- | --- | --- | --- |
| CCS-COMB-004 | HIGH | Yes; capacity and storage failed in `3/3` baseline repetitions. | A positive scale-relative verification tolerance treated a real `4e-9 Mt` Stage 1 advantage as zero. A zero-only comparison also required a stronger Stage 1 representation for fine capture quanta. | Stage 1 capture is represented by exact GCD-reduced integers. In the conditioning-risk region it is maximized digitwise in base 1000, and Stage 2/3 fix the exact target digits. Elsewhere strict Decimal verification and valid recovery cuts remain. The permitted capture shortfall is zero. | Independent capacity/storage reproducer plus a 60-case `magnitude × precision × input-order` matrix and the existing shared-deadline recovery test. | FIXED |

## Mathematical safety

Every retained start decision has a strictly positive finite captured amount. Converting all finite Decimal coefficients to a common exponent and dividing by their greatest common divisor preserves the exact order and equality of every possible schedule total.

For a fine capture lattice, the resulting non-negative integer total is represented by bounded base-1000 digits and carry equations. Maximizing digits from most to least significant is lexicographically identical to maximizing the full non-negative integer. Fixing every proven Stage 1 digit in Stage 2 and Stage 3 is exact equality to that optimum; no solver feasibility allowance is subtracted from the public Mt target.

For an ordinary scaled target, exact post-solve verification permits no positive shortfall. The existing uplift inequality `sum(x_j for j outside S) >= 1` excludes a deficient selected set `S` and its deficient subsets without excluding any target-preserving schedule.

## Modified production files

- `optimizer.py` — exact integer capture representation, conditional digitwise Stage 1/target constraints, strict zero-shortfall verification, and common-deadline fallback semantics.

No emissions formula, capture-efficiency formula, cost formula, physical capacity/storage definition, CBC tolerance, UI, import/export contract, or business priority changed.

## Added regression coverage

- `tests/test_combinatorial_regressions.py`
  - annual-capacity and cumulative-storage variants;
  - magnitudes `1`, `1,000`, and `50,000 Mt/y`;
  - advantages `1e-9`, `2e-9`, `4e-9`, `2e-8`, and `2e-7 Mt`;
  - both input orders;
  - selected installation, exact Decimal capture/cost, solver status, and zero lexicographic tolerance;
  - shared-deadline behavior during non-digitwise target recovery.

## Test results

| Check | Result |
| --- | --- |
| Project suite | `55/55 PASS` |
| CCS-COMB-004 independent reproducer | `3 PASS / 0 FAIL`; `3/3` repeated runs |
| Previous CCS-COMB-003 reproducer | `2 PASS / 0 FAIL` |
| Previous CCS-COMB-002 reproducer | `2 PASS / 0 FAIL` |
| Combinatorial oracle | `473 PASS / 0 FAIL / 1 NOT_APPLICABLE` |
| Runtime harness | `69 PASS / 1 WARNING` |
| UI AppTest | `11/11 PASS` |
| Adversarial harness | `7/7 PASS` |
| Brute-force oracle | `30/30 PASS` |
| Round 3 material-cost counterexample | `10/10 PASS` |
| Exact-Decimal oracle | `40/40 PASS` |
| Real CBC timeout integration | PASS; no false `optimal` |
| Overall deadline/status harness | PASS |
| Article scenario | `optimal`, `334.53 Mt`, `20,910,915,000 EUR`; schedule unchanged |
| Fresh install from `requirements.txt` | PASS |
| `pip check` | PASS |
| `compileall` | PASS |

`ARTICLE REPRODUCIBILITY: PASS — NO NUMERICAL DRIFT`

## Remaining limitations

- An unusually fine capture lattice can require multiple exact digit solves, but every solve shares the existing overall deadline and an interrupted proof is not reported as optimal.
- Native Word was not rerun because SVG/export code was unchanged.

## Developer status

`READY FOR INDEPENDENT RE-AUDIT — CCS-COMB-004`
