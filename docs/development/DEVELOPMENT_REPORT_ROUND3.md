# CCS Hub Optimization Tool — development report, round 3

Дата завершения: 2026-09-18.

Итоговый статус разработки: **READY FOR RE-AUDIT — ROUND 3**.

Это статус разработчика, а не независимый `ACCEPTED`.

## Audit findings

| Audit ID | Severity | Reproduced | Root Cause | Fix | Regression Test | Status |
| -------- | -------- | ---------- | ---------- | --- | --------------- | ------ |
| CCS-R2-001 | HIGH | Да: annual `+5.000038 t`, storage `+499.993563 t`; presentation скрывал превышения. | Scale-relative tolerance прибавлялся непосредственно к physical RHS и затем использовался для clamp/post-check. | Annual/storage RHS стали строгими. Post-check использует только фиксированные `0.0002 t`, независимо от масштаба и ниже minimum supported quantity `0.001 t`; материальный excess отклоняется. | Большие annual/storage контрпримеры, внешний недопустимый schedule, float-boundary strict-feasibility. | FIXED |
| CCS-R2-002 | HIGH | Да: Stage 1 доказал `20,000 Mt`, а Stage 2 с decision cost `1e16 EUR` вернул `Infeasible`. | Raw EUR coefficients `1e16–1e17` передавались CBC без денежного scaling. | Все денежные coefficients делятся на один положительный model-wide scale; max coefficient = `1,000,000` normalized units. Raw EUR остаются для Python post-check/reporting. | Known `2e16 EUR` optimum и matrix с single-start costs до `1e17 EUR`. | FIXED |
| CCS-R2-003 | MEDIUM | Да: Stage 2 `0.0020005 EUR`, Stage 3 `0.002001 EUR`, status `optimal`. | Stage 3 constraint и post-check разрешали абсолютное/относительное ухудшение monetary objective. | Stage 3 получает exact normalized Stage 2 target. Raw-EUR post-check разрешает только один IEEE-754 ULP; иначе сохраняется Stage 2 schedule. | Более ранний, но дороже на `5e-7 EUR` schedule больше не выбирается. | FIXED |
| CCS-R2-004 | LOW | Да: обязательный incumbent за `0.8 s` зависел от cold/warm host state. | Evidence script проверял performance/timing outcome вместо semantic status contract. | Real-CBC script принимает только внутренне согласованные proven-optimal, unproven-incumbent или no-incumbent outcomes; deterministic solution-file test остаётся проверкой timeout mapping. | Обновлённый `round2_timeout_integration.py` проходит при наблюдавшихся proven и incumbent outcomes. | FIXED |

## Formula and business-logic impact

Business objectives and cost/CO₂ formulas did not change: Stage 1 still maximizes captured CO₂, Stage 2 minimizes the same EUR cost, and Stage 3 only prefers earlier starts. The MILP numerical representation changed in three places: physical limits are no longer enlarged, monetary cost is multiplied by one common positive factor, and Stage 3 freezes the exact normalized Stage 2 optimum. A common positive cost scale preserves mathematical ordering.

## Tests

- Project suite: **45 passed, 0 failed, 0 skipped** (baseline `39`; six Round 3 regressions added).
- Project suite from a newly created clean Python 3.12 environment: **45 passed, 0 failed, 0 skipped**.
- Runtime harness: **69 PASS, 0 FAIL, 1 WARNING**. The unchanged warning is arbitrary plant identity among fully equal lexicographic optima.
- UI AppTest harness: **11 PASS, 0 FAIL**.
- Round 2 adversarial harness: **7/7 PASS**.
- Brute-force oracle: **30/30 models PASS**.
- Independent Round 2 counterexamples: annual excess `0 t`; storage excess `0 t`; large-cost scenario `optimal`; Stage 3 cost increase `0 EUR`.
- Real CBC `200 × 50` time-budget integration: **PASS** with internally consistent semantic status.
- Clean dependency installation: **PASS**.
- `pip check`: **No broken requirements found**.
- Clean-environment imports: **PASS**.
- Python compile gate for production/tests/evidence: **PASS**.

## Modified production files

- `optimizer.py` — strict physical RHS, fixed scale-independent post-check tolerance, model-wide monetary normalization, exact normalized Stage 2 target for Stage 3, one-ULP cost verification.

Documentation:

- `README.md` — strict physical-limit and monetary-scaling contract.
- `OPTIMIZATION_LOGIC.md` — units, exact RHS, fixed post-check tolerance, monetary normalization and strict Stage 3 semantics.

## Added or changed tests and evidence

- `tests/test_round3_regressions.py` — six regressions for the three model defects.
- `tests/test_optimizer_regressions.py` — corrected the obsolete expectation that an infeasible `16.8000000001 > 16.8` schedule should be accepted and hidden by display clamping.
- `audit_evidence/round2_timeout_integration.py` — host-independent semantic invariant; no mandatory incumbent within a wall-clock threshold.
- `DEVELOPMENT_TASK_ROUND3.md` — immutable copy of the Round 3 findings.
- `DEVELOPMENT_PROGRESS_ROUND3.md` — reproduction/root-cause/fix/test journal.

## Remaining limitations

- Native Microsoft Word was not re-tested in Round 3. No SVG/export production path changed; the latest native Word evidence remains the previous successful Word 16.0 insertion/save/reopen check.
- A fixed short CBC time budget can legitimately end as proven optimal, feasible-unproven, or no solution depending on host speed. The evidence test now verifies status/solution consistency rather than treating performance timing as a correctness assertion.
- No exhaustive benchmark at the `100,000` binary-decision guardrail was performed.
- Plant identity remains intentionally unspecified when capture, cost, and earlier-start objectives are all equal.

## Release gate

**READY FOR RE-AUDIT — ROUND 3**

Не присваивать проекту `ACCEPTED` без нового независимого аудита.
