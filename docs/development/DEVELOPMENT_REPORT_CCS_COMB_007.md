# CCS-COMB-007 development report

| Audit ID | Severity | Reproduced | Root Cause | Fix | Regression Test | Status |
| --- | --- | --- | --- | --- | --- | --- |
| CCS-COMB-007 | MEDIUM | Yes; direct `0.001 s` budget took `0.563 s`, controlled `0.1 s` workflow took `0.656 s`, and real `0.4 s` workflow took `0.781 s`. | Exact Decimal enumeration checked the shared monotonic deadline only after exhausting all combinations. | Check the deadline every 64 evaluated schedules and after the final partial batch; return the best verified incumbent with `completed=False` on expiry. | Deterministic 10,000-schedule bounded-search regression plus unchanged independent direct/controlled/real deadline probes. | FIXED |

## Modified production files

- `optimizer.py` — added bounded in-loop deadline checks to exact Decimal Stage 1 enumeration. Mathematical objectives, capacity/storage constraints, units, and solver-status mapping were not changed.

## Added regression coverage

- `tests/test_combinatorial_regressions.py`
  - proves the exact enumerator stops inside the combination loop at the shared deadline;
  - avoids a timing-dependent regular-suite assertion;
  - verifies the returned best-so-far schedule remains physically feasible.

## Test results

| Check | Result |
| --- | --- |
| Project suite | `57/57 PASS` |
| Independent CCS-COMB-005/006/007 harness | PASS; all threshold, oracle, presolve, and deadline sections |
| Direct enumeration deadline | PASS; `0.0031–0.0032 s` elapsed for `0.001 s` budget |
| Controlled workflow deadline | PASS; `0.1019–0.1036 s` elapsed for `0.1 s` budget |
| Real CBC workflow deadline | PASS; `0.4018–0.4020 s` elapsed for `0.4 s` budget; `feasible_not_proven_optimal` |
| Existing shared-deadline/status harness | PASS; all five sections |
| Combinatorial oracle | `473 PASS / 0 FAIL / 1 NOT_APPLICABLE` |
| Runtime harness | `69 PASS / 1 WARNING` |
| UI AppTest | `11/11 PASS` |
| Adversarial / brute-force oracle | `7/7 PASS`; `30/30 PASS` |
| Exact-Decimal monetary oracle | `40/40 PASS` |
| Article scenario | `optimal`, `334.53 Mt`, `20,910,915,000 EUR` |
| Compile / dependency consistency | `compileall PASS`; `pip check PASS` |

`ARTICLE REPRODUCIBILITY: PASS — NO NUMERICAL DRIFT`

## Unchanged areas

- No business formulas or lexicographic priorities changed.
- No changes to exact capacity/storage rows, Decimal presolve, Stage 2/3 target fixation, UI, export, or audit evidence.
- Existing `CCS-COMB-005` and `CCS-COMB-006` results remain independently reproducible.

## Remaining limitations

- Deadline enforcement is cooperative at the enumeration-batch boundary, so at most 64 schedule evaluations may complete after expiry is first crossed.
- Native Word was not rerun because export code was unchanged.

## Developer status

`READY FOR INDEPENDENT RE-AUDIT — CCS-COMB-007`
