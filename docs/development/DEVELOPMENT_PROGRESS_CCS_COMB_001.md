# CCS-COMB-001 development progress

## Reproduction

- Audit ID: `CCS-COMB-001` (`HIGH`).
- The unchanged independent harness reproduced the reported baseline exactly: `474` scenarios, `31 FAIL`, `442 PASS`, `1 NOT_APPLICABLE`.
- Minimal production counterexample: one year, flows `1/2/3 Mt/y`, annual capacity `5.999999 Mt/y`. CBC reported `optimal` for plants 1+2 (`3 Mt`, `50m EUR`) instead of plants 2+3 (`5 Mt`, `130m EUR`). The same class affected cumulative storage.

## Root cause investigation

- `CBC_PRIMAL_TOLERANCE = 2e-4` had been introduced during Round 2 after a stricter setting exposed a CBC presolve false-infeasible result at an exact `100 Mt` boundary. The value was chosen under the incorrect assumption that, after tonne scaling, it behaved as a direct `0.0002 t` physical allowance.
- CBC preprocessing/row scaling does not make that interpretation valid. The independent raw three-binary PuLP model reproduced the material loss with `2e-4`.
- PuLP 3.3.0 bundles CBC 2.10.3 in this environment. Interactive CBC parameter output reports a local default `primalTolerance=1e-7`; the current official CBC parameter reference documents `1e-6` as the default. Removing the override fixed all 31 new failures but reintroduced seven older boundary regressions. Therefore neither the former override nor an unqualified return to the bundled default is sufficient.
- A sweep over the merged old/new boundary matrix found `5e-7` through `5e-6` stable, while `1e-5` already reproduced material boundary failures. `1e-6` was selected as the documented value within that verified interval.
- Fixed tonne scaling combined with the corrected tolerance still produced false infeasibility for large-magnitude, `1e-6 Mt`-below-boundary rows. One common adaptive scale also created conflicts between Stage 1 objective discrimination and physical-row conditioning.
- The remaining two metamorphic failures after separating the scales were caused by building a Stage 2 target from binary floating-point objective arithmetic and by using the objective scale for a constraint row.

## Fix

- Production business formulas and the lexicographic MILP priorities are unchanged.
- Captured-CO₂ objective and physical/Stage-target rows now use separate positive power-of-ten scales derived from their respective model magnitudes and capped at `1e6`.
- Capacity, storage, and the Stage 1 preservation target share the constraint scale. Their right-hand sides remain strict; no solver tolerance is added to a physical limit.
- The proven Stage 1 schedule is recomputed with `Decimal`, and that exact schedule value supplies the Stage 2/3 target.
- CBC is explicitly configured with `primalTolerance=1e-6`, `gapRel=0`, and `gapAbs=0`.
- Existing post-solve physical and lexicographic verification remains active.

## Regression tests

- Added `tests/test_combinatorial_regressions.py`.
- Capacity and cumulative-storage matrices cover `6`, `5.9999999`, `5.999999`, `5.99999`, `5.9999`, and `5.999`.
- Additional magnitudes cover flows scaled by `0.001`, `1,000`, and `30,000` for both capacity and storage.
- Every case verifies semantic solver status, selected installations, captured objective, cost, generated results, and strict physical feasibility.

## Verification

- Project suite: `52/52 PASS`.
- Independent combinatorial harness, unchanged expected results: `474` executed, `473 PASS`, `1 NOT_APPLICABLE`, `0 FAIL`; all former 31 failures pass.
- Runtime: `69 PASS / 1 WARNING` (the documented arbitrary identity tie).
- UI AppTest: `11/11 PASS`.
- Adversarial: `7/7 PASS`; embedded brute-force oracle `30/30 PASS`.
- Exact-Decimal oracle: `40/40 PASS`.
- Round 3 mixed-cost counterexamples: microscopic and material `10/10 PASS` each.
- Real CBC `200 x 50` timeout integration: PASS with `no_solution`; no false `optimal`.
- Deterministic overall-deadline/status harness: all branches PASS.
- Fresh Python 3.12 environment installed from `requirements.txt`; `pip check` and `compileall` PASS.

## Article reproducibility

- Exact scenario: `cases/case_2.xlsx`.
- Current result: `optimal`, captured/storage used `334.53 Mt`, cost `20,910,915,000 EUR`.
- The repository's pre-change audit journal records the same `334.53 Mt` result for this scenario. The selected schedule and current cost are recorded in the final report for future byte-independent comparisons.
- `ARTICLE REPRODUCIBILITY: PASS — NO NUMERICAL DRIFT` for the documented article/audited key captured-CO₂ result.

## Remaining risks

- CBC behavior is version-specific; the regression suite pins PuLP/CBC through `requirements.txt` and should be rerun after solver upgrades.
- Native Microsoft Word was not retested because SVG/export code was not changed.

