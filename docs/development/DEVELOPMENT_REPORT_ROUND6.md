# CCS Hub development report — round 6

Short developer report for the fixes after an independent code review of the Round 5 release. Each change is a separate git commit; see `git log` for full messages.

| Commit | Issue | Fix | Regression tests (`tests/test_round6_regressions.py`) |
| ------ | ----- | --- | ------------------------------------------------------ |
| `9b44b0d` | `solve_optimization()` printed progress with `print()`. With a redirected Windows stdout in a legacy code page (cp1251), `CO₂` or a non-Latin plant name raised `UnicodeEncodeError` and aborted the solve (UI and library use; two existing tests failed on such a machine). | Console output escapes unrepresentable characters; `log_callback` still receives the original text; a closed stream is ignored. | `ConsoleEncodingTests` |
| `982ea94`, `39c6e35` | CBC answers `infeasible`, `unbounded`, solver errors or unverifiable incumbents were returned as the final status without a schedule, although the model is always feasible and, after Stage 1, a verified maximum-capture schedule is known. A time-limited CBC run could also surface as `infeasible`. | Stage 1 returns a verified partial incumbent, otherwise `numerical_error` (`no_solution` after the deadline). Stage 2 and its conditioning pass fall back to the best verified maximum-capture schedule as `feasible_not_proven_optimal`. The raw CBC answer is kept in `solver_reported_status`. | `FalseInfeasibilityTests` |
| `819d563` | Stage 3 minimized the plain sum of selected start indices, so an unselected plant counted as 0. With equal capture and cost, `{C from 2027}` beat `{A from 2025, B from 2027}`. | Stage 3 maximizes connected plant-years `sum(T + 1 − t)`; diagnostics report `stage3_objective` and `earlier_start_score`. | `EarlierStartTieBreakTests` |
| `f63cc2f` | A storage-driven delay was reported as unexplained, and non-selected plants were said to lose to "a more cost-effective combination" although capture is the first priority. | Every alternative start is checked exactly against the returned schedule for annual hub capacity and remaining storage; the text names the limit per start year. | `DecisionExplanationTests` |
| `39c6e35` | Quadratic loops in `prepare_model_data` / `_add_core_constraints` and per-term `lpSum` construction. At the validator limit (5,000 plants, 100,000 decisions) preparation took 9.7 s and each stage's core rows 20–27 s, outside the deadline checks. | One-pass grouping, direct `LpAffineExpression` rows, deadline re-check before each stage is built: 0.4 s and 4.5 s. | Full suite; measured with a 5,000-plant probe |
| `7986832` | Dead code and minor issues. | Small schedule spaces are enumerated without a preceding CBC solve; removed the unused float target branch and the former combined-objective fields; derived `max_co2_mt` no longer rejected on in-memory plants; numeric Excel plant names accepted; `raise … from e`; exclusive JSON write works without hard links. | `MinorInputOutputTests` |

## Optimization semantics

The lexicographic priority order is unchanged: maximum captured CO₂ (zero tolerance), then minimum exact monetary cost, then earlier start. Only the **earlier-start criterion** changed (plant-years instead of the plain start-index sum). Capture and cost results of all scenarios are unaffected; only the choice among equal-capture, equal-cost schedules can differ.

## Known limitations (not changed)

- Strict zero-tolerance capture maximization is a subset-sum-like problem against storage. Random portfolios of 15–25 plants (126–289 decisions) regularly end as `feasible_not_proven_optimal` within 60 s; a plain MILP formulation behaves the same. This was kept by design decision.
- Exact enumeration (≤ 10,000 schedules) covers only about 3–4 plants at a 25-year horizon.
- Scripts in `audit_evidence/` and `docs/audit/AUDITED_RELEASE_SHA256.md` document the Round 5 release. Some evidence oracles encode the old start-index tie-break or CBC call counts and are historical.

## Verification

`python -m unittest discover -s tests`: 75 tests, all passing (previously 64 tests with 2 errors on a cp1251 console). CLI smoke test on `cases/case_2.xlsx`: exit code 0.

## Follow-ups (done)

- Russian documentation moved from `RU/` to `docs/ru/` and rewritten from the current English documents.
- `cases/results_for_case_2/` regenerated with the current model through the UI export path; the schedule, capture and cost are unchanged.
