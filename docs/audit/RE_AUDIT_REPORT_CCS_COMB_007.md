# Independent re-audit report — CCS-COMB-007

Date: 2026-09-23  
Scope: exact Decimal Stage 1 enumeration deadline, public timeout/status contract, and regression of the CCS Hub lexicographic model.  
Mode: production code read-only; only new audit evidence and audit documentation were added.

## Verdict

`CCS-COMB-007`: **VERIFIED / FIXED**.

Final status for the combinatorial mathematical-model validation:

`ACCEPTED`

No new BLOCKER, HIGH, MEDIUM, or LOW defect was found. The previous sole open defect, `CCS-COMB-007` (`MEDIUM`), is closed by independent reproduction.

## Source and evidence integrity

| Item | SHA-256 / result |
| --- | --- |
| `optimizer.py` | `69C51AFF4F0C725349EED50911A1212F15EFF63A6E3C3295215D715E2D69E14F` — matches developer handoff |
| `models.py` | `4C7224ADFD117F1BB734A5A3778540614702290D55647041B158E3199D06C00F` |
| `validation.py` | `6DA5E5FDE3D46EF80BE6EA10929719B133E5C917215341E2B51B92E89AB73D84` |
| Unchanged independent harness `ccs_comb_005_006_reaudit_checks.py` | `A226F3CC07C758928EBEABD51C50855763E11A9FE6E3E0F7A2F099DE98953911` |
| Unchanged counterexample `CCS-COMB-007.json` | `2AE76DEE4A6B7D9B923A404DF9C67C00368BB7A13761D00536818635581BF899` |
| Unchanged prior re-audit report | `5C49FF32F932CAB446E41E7131D41869035FF719933602454AB2E405F65506C2` |
| Source validation task | `D12334478480D39D285FDEB8BD4EEE196906872D5B73DAB63A2C05B3A82B46F1` |

The first three saved independent artifacts above retained their prior hashes. The new boundary harness is `audit_evidence/ccs_comb_007_reaudit_checks.py`.

## Code review of the correction

The fixed implementation is in `_enumerate_exact_stage1`:

- `EXACT_STAGE1_DEADLINE_CHECK_INTERVAL = 64` at `optimizer.py:67`;
- an in-loop deadline check executes before the 65th, 129th, and subsequent batch-leading assignments at `optimizer.py:432-443`;
- therefore no storage `continue` or annual-capacity `break` can skip the check;
- a final check at `optimizer.py:474-479` covers the last partial or exact 64-item batch;
- expiry sets `completed=False` and returns only the best already verified feasible schedule;
- the public workflow maps interrupted proof to `feasible_not_proven_optimal` or `no_solution`, never to `optimal`.

The change does not alter capture, cost, capacity, storage, lifetime, or tie-break objective formulas.

## Independent targeted checks

The new audit harness checks the 64-item boundary with deterministic clocks rather than relying only on wall time.

| Check | Expected | Actual | Status |
| --- | --- | --- | --- |
| Expired storage fast-path, 63 choices | final check, `completed=False` | 62 non-null schedules evaluated; one clock check | PASS |
| Expired storage fast-path, 64 choices | final check, `completed=False` | 63 non-null schedules evaluated; one clock check | PASS |
| Expired storage fast-path, 65 choices | stop before choice 65 | only 63 non-null schedules evaluated | PASS |
| Expired capacity fast-path, 63/64/65 choices | same batch semantics | exact expected evaluation/read counts | `3/3 PASS` |
| Live clock, 63/64/65 choices | complete exact enumeration | all schedules evaluated; `completed=True` | `3/3 PASS` |
| Public API after instant optimal CBC but interrupted enumeration | no false `optimal` | `feasible_not_proven_optimal`, verified solution, one CBC call | PASS |

Targeted total: `10 PASS / 0 FAIL`.

The unchanged deadline reproducer was run three complete times:

| Probe | Budget | Independent elapsed | Result |
| --- | ---: | ---: | --- |
| Direct exact enumeration | `0.001 s` | `0.015–0.016 s` | `3/3 PASS`, `completed=False` |
| Controlled public workflow | `0.1 s` | `0.109–0.110 s` | `3/3 PASS`, `feasible_not_proven_optimal` |
| Real CBC public workflow | `0.4 s` | `0.406–0.407 s` | `3/3 PASS`, `feasible_not_proven_optimal` |

The absolute times differ from the developer machine but remain within the unchanged harness limits. The prior `0.73–0.75 s` real-CBC enumeration overrun was not reproduced.

## Regression results

| Check | Independent result |
| --- | --- |
| Fresh isolated install from pinned `requirements.txt` | PASS; Python `3.12.14` |
| `pip check` | PASS |
| Clean source compile | PASS |
| Project suite | `57/57 PASS` |
| Unchanged CCS-COMB-005/006/007 harness | three complete runs PASS |
| Exact threshold / above threshold | `10,000` and `14,641` schedules PASS |
| Digitwise conflict and reverse order | `2/2 PASS`; `16,807` schedules each |
| Additional seeded digitwise oracle | `12/12 PASS`; `16,807` schedules each |
| Decimal presolve boundaries | `4/4 PASS` |
| Combinatorial oracle | `473 PASS / 0 FAIL / 1 NOT_APPLICABLE` |
| Runtime harness | `69 PASS / 1 WARNING` |
| UI AppTest | `11/11 PASS` |
| Adversarial harness | `7/7 PASS` |
| Brute-force oracle | `30/30 PASS` |
| Exact-Decimal monetary oracle | `40/40 PASS` |
| Shared deadline/status harness | PASS |
| Real CBC `200 x 50`, `9,200` decisions | PASS; controlled `no_solution`, no false `optimal` |
| Streamlit HTTP health | PASS; HTTP `200` |
| Article `cases/case_2.xlsx` | `optimal`, `334.53 Mt`, `EUR 20,910,915,000` |

The runtime warning is the documented identity ambiguity among mathematically symmetric optima. It does not change the Stage 1, Stage 2, or Stage 3 objective values.

## Defect counts

| Severity | Open defects found in this re-audit |
| --- | ---: |
| BLOCKER | 0 |
| HIGH | 0 |
| MEDIUM | 0 |
| LOW | 0 |
| INFO | 0 |

`CCS-COMB-007` (`MEDIUM`) is closed.

## Not tested and residual risk

- Native Microsoft Word SVG insertion was not repeated because neither this correction nor the audited scope changed export code.
- Deadline enforcement remains cooperative: an in-progress batch of at most 64 schedule evaluations finishes before interruption.
- CBC process startup/shutdown and OS scheduling can add small wall-clock overhead; conservative status semantics prevent such overhead from producing a false `optimal` result.
- A mathematically symmetric optimum may select a different plant identity where no ID-based priority is specified; objective values remain deterministic.

## Final conclusion

The saved counterexample no longer reproduces the deadline defect. Both early-exit paths are covered, the 64-schedule boundary is correct, an interrupted exact proof cannot be reported as optimal, and the full model/oracle regression remains green. Within the combinatorial mathematical-model audit scope, the project is **ACCEPTED**.
