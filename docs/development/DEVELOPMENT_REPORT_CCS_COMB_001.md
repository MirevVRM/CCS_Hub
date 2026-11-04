# CCS-COMB-001 development report

| Audit ID | Severity | Reproduced | Root Cause | Fix | Regression Test | Status |
| --- | --- | --- | --- | --- | --- | --- |
| CCS-COMB-001 | HIGH | Yes. Unchanged harness: 31 failures; minimal capacity case returned `3 Mt / 50m EUR` instead of `5 Mt / 130m EUR`; storage failed analogously. | The `2e-4` CBC primal tolerance was treated as a direct tonne allowance, but CBC preprocessing/row scaling made it large enough to certify materially suboptimal boundary solutions. A single fixed scale could not simultaneously condition small objective differences and large physical rows. | Separate positive power-of-ten objective and constraint scales; strict physical RHS; exact-Decimal Stage 1 schedule target in the constraint scale; explicit tested CBC `primalTolerance=1e-6`. Business formulas are unchanged. | Capacity/storage boundary matrices from exact `6` through `5.999`, plus three other magnitudes; unchanged 474-scenario independent harness. | FIXED |

## Numerical policy

- External units remain Mt/Mt/y.
- Solver transformations multiply expressions and their right-hand sides by positive constants only, so the feasible set and optimization priorities are unchanged.
- Objective scale: power of ten, maximum `1e6`, selected so the largest decision coefficient targets at most `2e9` solver units.
- Constraint scale: power of ten, maximum `1e6`, selected so maximum possible annual/storage activity targets at most `1e7` solver units.
- Capacity, storage, and the Stage 1 preservation row use the same constraint scale.
- Stage 1 target capture is recomputed from the selected binary schedule with `Decimal`.
- CBC uses `primalTolerance=1e-6`; this is not added to any physical right-hand side. The earlier `2e-4` setting is removed.
- The bundled CBC 2.10.3 reports a local default `1e-7`; current official CBC documentation lists `1e-6`. The merged regression sweep, not the default alone, is the basis for the explicit setting: <https://github.com/coin-or/Cbc/blob/master/doc/cbc-parameters.md>.

## Modified production files

- `optimizer.py` — corrected CBC/CO₂ numerical representation and exact Stage 1 target construction.

No business formula, capacity/storage rule, cost formula, UI behavior, export format, or solver-status mapping was changed.

## Documentation

- `README.md` — current CO₂ scaling and CBC tolerance contract.
- `docs/reference/OPTIMIZATION_LOGIC.md` — units, scale selection, Stage target, physical RHS, and solver setting.
- `docs/development/DEVELOPMENT_PROGRESS_CCS_COMB_001.md` — reproduction, experiments, root cause, fix, and evidence.
- `docs/development/DEVELOPMENT_REPORT_CCS_COMB_001.md` — final implementation report.

## Added tests

- `tests/test_combinatorial_regressions.py`
  - exact and just-below capacity boundaries;
  - exact and just-below cumulative-storage boundaries;
  - small, ordinary, large, and upper-range magnitudes;
  - objective, selected installations, cost, status, result DTOs, and physical feasibility.

## Test results

| Check | Result |
| --- | --- |
| Project suite | `52/52 PASS` |
| Independent combinatorial harness | `473 PASS / 0 FAIL / 1 NOT_APPLICABLE` (`474` total) |
| Former CCS-COMB-001 reproductions | `31/31 PASS` |
| Runtime harness | `69 PASS / 1 WARNING` |
| UI AppTest | `11/11 PASS` |
| Adversarial harness | `7/7 PASS` |
| Brute-force oracle | `30/30 PASS` |
| Exact-Decimal oracle | `40/40 PASS` |
| Round 3 cost counterexamples | microscopic `10/10 PASS`; material `10/10 PASS` |
| Real CBC timeout integration | PASS; `no_solution`, no false `optimal` |
| Overall deadline/status harness | PASS |
| Fresh install from requirements | PASS |
| `pip check` | PASS |
| `compileall` | PASS |

## Article reproducibility

`cases/case_2.xlsx` was rerun through the CLI on the corrected version:

- status: `optimal`;
- captured CO₂ / storage used: `334.53 Mt`;
- total capture cost: `20,910,915,000 EUR`;
- selected starts: `P1@1, P3@1, P4@1, P5@1, P6@1, P7@1, P8@16, P9@1, P10@11`.

The earlier audit journal records `334.53 Mt` for the same exact workbook, so the published/audited key captured-CO₂ result is unchanged.

`ARTICLE REPRODUCIBILITY: PASS — NO NUMERICAL DRIFT`

## Remaining limitations

- Native Word was not rerun because no SVG/export production path changed.
- A future PuLP/CBC upgrade requires rerunning the complete boundary and status suites before adopting the new solver version.

## Developer status

`READY FOR INDEPENDENT RE-AUDIT — CCS-COMB-001`

