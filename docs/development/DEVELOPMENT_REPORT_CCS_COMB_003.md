# CCS-COMB-003 development report

| Audit ID | Severity | Reproduced | Root Cause | Fix | Regression Test | Status |
| --- | --- | --- | --- | --- | --- | --- |
| CCS-COMB-003 | HIGH | Yes; capacity and storage failed in `3/3` baseline repetitions. | The exact Stage 1 target became a float CBC row whose `2e-7` scaled distinction was below `primalTolerance=1e-6`. Exact post-check rejected the cheaper deficient schedule, but no lexicographic recovery existed. | Exact-Decimal target verification now runs inside conditioning, Stage 2, and Stage 3. A deficient positive-capture selection is excluded with a valid uplift cut and the same objective is re-solved within the shared deadline. | Independent capacity/storage counterexamples; `magnitude × capture advantage × cost conflict` matrix; Stage 2/3 recovery and deadline test. | FIXED |

## Mathematical safety

Let `S` be a selected schedule whose exact capture is below the accepted Stage 1 target. Every decision has a strictly positive capture coefficient. Therefore every subset of `S` also misses the target, and every target-preserving schedule must select at least one decision outside `S`. The recovery inequality

`sum(x_j for j outside S) >= 1`

removes only the deficient schedule and its deficient subsets. It does not relax the Stage 1 target, physical capacity/storage, cost objective, or tie-break priority.

## Modified production files

- `optimizer.py` — exact Stage 1 target verification at the solver boundary, valid lexicographic recovery cuts, shared-deadline diagnostics, and precise shortfall reporting.

No UI, export, emissions formula, cost formula, physical-limit definition, CBC tolerance, scaling constant, or optimization priority changed.

## Added regression coverage

- `tests/test_combinatorial_regressions.py`
  - capacity and storage variants;
  - magnitudes `1`, `1,000`, and `50,000 Mt/y`;
  - target advantages `2e-8`, `2e-7`, and `2e-6 Mt` against a cheaper lower-capture alternative;
  - exact selection, capture, cost, final status, Stage 2/3 recovery count;
  - deterministic common-deadline exhaustion during target recovery.

## Test results

| Check | Result |
| --- | --- |
| Project suite | `55/55 PASS` |
| CCS-COMB-003 independent reproducer | `2 PASS / 0 FAIL`; `3/3` repeated runs |
| Previous CCS-COMB-002 reproducer | `2 PASS / 0 FAIL` |
| Combinatorial oracle | `473 PASS / 0 FAIL / 1 NOT_APPLICABLE` |
| Runtime harness | `69 PASS / 1 WARNING` |
| UI AppTest | `11/11 PASS` |
| Adversarial harness | `7/7 PASS` |
| Brute-force oracle | `30/30 PASS` |
| Exact-Decimal oracle | `40/40 PASS` |
| Real CBC timeout integration | PASS; no false `optimal` |
| Overall deadline/status harness | PASS |
| Article scenario | `optimal`, `334.53 Mt`, `20,910,915,000 EUR` |
| Fresh install from `requirements.txt` | PASS |
| `pip check` | PASS |
| `compileall` | PASS |

## Remaining limitations

- Target recovery can add CBC calls for multiple distinct deficient selections, but every call shares the existing overall deadline.
- Native Word was not rerun because SVG/export code was unchanged.

## Developer status

`READY FOR INDEPENDENT RE-AUDIT — CCS-COMB-003`
