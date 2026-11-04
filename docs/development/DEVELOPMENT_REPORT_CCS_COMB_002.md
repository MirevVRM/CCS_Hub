# CCS-COMB-002 development report

| Audit ID | Severity | Reproduced | Root Cause | Fix | Regression Test | Status |
| --- | --- | --- | --- | --- | --- | --- |
| CCS-COMB-002 | HIGH | Yes; capacity and storage failed in `3/3` baseline repetitions. | At large row magnitude, adaptive scaling transformed the valid `1e-8 Mt` distinction to `1e-7` solver units, below CBC `primalTolerance=1e-6`. CBC accepted an invalid cover; post-check rejected it without searching for the next valid optimum. | Decimal-derived physical verification is performed inside every solver stage. A violating positive-flow binary cover is excluded by a valid cover inequality and the same objective is re-solved within the shared deadline. | Independent capacity/storage counterexamples plus Cartesian `magnitude x gap x constraint` matrix. | FIXED |

## Why the fix is mathematically safe

For a violating selected set `S`, every coefficient in a capacity/storage row is positive and:

`sum(a_i for i in S) > limit`.

Therefore the inequality:

`sum(x_i for i in S) <= |S| - 1`

removes only `S` and its infeasible supersets. It does not relax a physical limit, change an objective, or remove a feasible schedule. CBC must prove the stage again after every added cut. A candidate is never labelled `optimal` until exact physical verification succeeds.

## Modified production files

- `optimizer.py` — Decimal annual-capture representation, exact physical-cover detection, recovery re-solves, and `physical_cover_cuts` diagnostics.

No UI, export, cost formula, emissions formula, capacity/storage definition, or optimization priority changed.

## Added regression coverage

- `tests/test_combinatorial_regressions.py`
  - capacity and storage;
  - magnitudes `1`, `1,000`, and `50,000`;
  - exact boundary and gaps `1e-9`, `1e-8`, `1e-7`, `1e-6 Mt`;
  - status, installation choice, capture, cost, DTO consistency, and physical feasibility.

## Test results

| Check | Result |
| --- | --- |
| Project suite | `53/53 PASS` |
| CCS-COMB-002 independent reproducer | `2 PASS / 0 FAIL` |
| Previous combinatorial oracle | `473 PASS / 0 FAIL / 1 NOT_APPLICABLE` |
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

- Cover recovery may add solver calls for multiple distinct invalid covers, but every call shares the existing overall deadline. Deadline exhaustion retains the established `feasible_not_proven_optimal`/`no_solution` semantics.
- Native Word was not rerun because SVG/export code was unchanged.

## Developer status

`READY FOR INDEPENDENT RE-AUDIT — CCS-COMB-002`
