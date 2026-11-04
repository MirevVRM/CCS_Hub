# CCS Hub development progress — round 2

## 2026-09-18 — Initialization

- Audit IDs: pending exact inventory from `RE_AUDIT_REPORT.md`.
- Status: task preserved before production changes.
- Reproduction: not started.
- Root cause: pending independent reproduction.
- Fix: none.
- Changed files: `DEVELOPMENT_TASK_ROUND2.md`, `DEVELOPMENT_PROGRESS_ROUND2.md` only.
- Regression tests: none yet.
- Test results: not run yet.
- Remaining risks: seven reported HIGH/MEDIUM findings require source-level reproduction; previously accepted behavior must remain unchanged.

## 2026-09-18 — Source review and baseline reproduction

- Audit IDs reviewed: `CCS-REAUDIT-001` through `CCS-REAUDIT-007` from `RE_AUDIT_REPORT.md`; the prior development report/progress and the complete adversarial harness were also reviewed before production changes.
- Reproduction:
  - `READV-CP1251-UNICODE`: FAIL, exit `1`, result file created, `UnicodeEncodeError` raised while rendering a valid plant name.
  - `READV-TINY-BOUNDARY`: FAIL, CBC returned a zero decision and zero captured CO2 for an accepted `1e-9 Mt` case.
  - `READV-TIME-LIMIT-STATUS`: FAIL, PuLP exposed `LpStatus=Optimal` with `LpSolution=Solution Found`, and the optimizer reported `optimal`.
  - `READV-HUGE-INT`: FAIL, direct parse raised unhandled `OverflowError`; CLI exited `1` with traceback.
  - `READV-DUP-SYSTEM-ROW`: FAIL, conflicting annual capacity rows were accepted with implicit last-wins value `1.0`.
  - `READV-CONTRADICTORY-MAX`: FAIL, a supplied `max_co2_mt=1` was accepted while the model captured `100 Mt`.
  - `CCS-REAUDIT-007`: source-level reproduction confirmed the Hub Load chart filters to `active_in_year == True`, so zero-load years have no source row.
  - The same harness retained its independent brute-force baseline: all `30` enumerated models PASS.
- Root causes confirmed: stdout/stderr have no safe encoding boundary; MILP CO2 coefficients remain in Mt and fall below CBC's reliable objective scale; `_solve()` ignores `problem.sol_status`; integer validation converts to float before bounds; workbook rows are collapsed with `dict(zip(...))`; `max_co2_mt` is treated as editable input despite being derived; the chart source is built only from active plant-year rows.
- Numeric strategy decision: preserve the accepted `1e-9 Mt` contract by scaling CO2 coefficients/constraints inside CBC rather than silently rejecting the value or increasing a magic minimum.
- Changed files: `DEVELOPMENT_TASK_ROUND2.md`, `DEVELOPMENT_PROGRESS_ROUND2.md` only. Production code is still unchanged at this checkpoint.
- Added tests: none yet.
- Remaining: implement seven fixes, add behavioral regressions, rerun adversarial/project/runtime/UI/oracle/environment gates, and create `DEVELOPMENT_REPORT_ROUND2.md`.
- Risks: solver termination semantics must be propagated consistently through CLI, UI, and exports; Stage 1/2 must stop on an unproven incumbent, while Stage 3 must fall back to the proven Stage 2 solution without overstating final lexicographic optimality.

## 2026-09-18 — Implementation and focused regression tests

- Audit IDs fixed in production code: `CCS-REAUDIT-001`–`007`.
- Root causes and fixes:
  - `001`: CLI configures stdout/stderr with a `backslashreplace` output-boundary fallback; model/export strings retain original Unicode.
  - `002`: public Mt values remain unchanged, while every CBC CO2 coefficient and limit is scaled to tonnes. The accepted `1e-9 Mt` is therefore `0.001 t` in the MILP. Derived capture below `1e-9 Mt/y` and derived decision cost below `1e-6 EUR` are rejected before PuLP. Positive unused capacity/storage is no longer zero-clamped.
  - `003`: `interpret_solver_termination()` maps both `LpStatus` and `problem.sol_status`; integer-feasible incumbents receive `feasible_not_proven_optimal`. Stage 1/2 stop; Stage 3 falls back to the proven Stage 2 schedule. CLI, Streamlit, and exported Summary receive the same semantic status.
  - `004`: exact integral bounds are checked without a float conversion; real conversion failures are wrapped as validation errors.
  - `005`: XLSX `SystemParameters` requires exact headers/key set and rejects all duplicate keys (same or conflicting) with row/value diagnostics.
  - `006`: `max_co2_mt` is no longer a user-controlled UI/scenario field. It remains an internal/legacy derived value; a supplied legacy numeric value is normalized to `flow × life` and cannot affect the model or fingerprint, while invalid types/ranges still fail validation.
  - `007`: Hub Load uses a full-horizon scaffold dataframe with explicit zero load and a limit value for every model year; sparse plant bars are layered on that scaffold.
- Changed production files: `app.py`, `analytics.py`, `data_io.py`, `main.py`, `models.py`, `optimizer.py`, `validation.py`; documentation: `README.md`, `OPTIMIZATION_LOGIC.md`, `USER_MANUAL.md`.
- Added regression tests: `tests/test_round2_regressions.py` covers CP1251/UTF-8 multilingual CLI, tiny/below/derived boundaries, huge JSON numbers, real CBC short timeout, solution-file status semantics, Stage 3 fallback, CLI/UI/export status, workbook duplicates, derived max CO2, and full-horizon Hub Load data.
- Test results:
  - focused adversarial harness after implementation: all six defect checks PASS; brute-force oracle `30/30 PASS`;
  - project suite expanded from `24` to `39` tests: `39 passed / 0 failed / 0 skipped`;
  - compact real CBC timeout: `80 plants × 30 years`, `2,320` decisions, `0.1 s` limit → feasible incumbent correctly reported as `feasible_not_proven_optimal`.
- Regression preserved: the existing `8.4 + 8.4000000001` capacity-noise case remains proven optimal and displays exact `16.8 / 0.0`; Stage 1→2 scale cases and monetary-cost tie-break tests remain green.
- Remaining: run complete adversarial/runtime/UI suites, a recorded `200×50` real timeout integration, compile/environment/export/hygiene checks, verify immutable task hash, and create the final round-2 report.
- Risks: the compact timeout test intentionally exercises CBC timing and may be host-speed-sensitive; the dependency solution-file test and the larger integration run provide deterministic/real-backend complementary evidence.

## 2026-09-18 — Full regression, environment, and closeout

- Audit IDs: `CCS-REAUDIT-001`–`007` all `FIXED`; no HIGH/MEDIUM item deferred.
- Final tests from a newly created Python 3.12 environment outside the repository:
  - project suite: `39 passed / 0 failed / 0 skipped`;
  - runtime harness: `69 PASS / 0 FAIL / 1 WARNING`;
  - UI AppTest harness: `11 PASS / 0 FAIL`;
  - unchanged re-audit adversarial harness: `7/7 READV PASS`, including brute-force oracle `30/30 PASS`;
  - real CBC integration: `200 plants × 50 years`, `9,200` binaries, `0.8 s` forced timeout → `feasible_not_proven_optimal`, incumbent present;
  - exact dependency installation: PASS; `pip check`: `No broken requirements found`.
- Regression details: previous annual capacity/storage, cost, CO2, off-by-one, Stage 1→2, monetary tie-break, stale state, spreadsheet injection and SVG tests remain green.
- Numeric follow-up: direct right-hand-side tolerance plus an overly strict tonne-scale CBC primal tolerance initially exposed a CBC presolve false-infeasible at exactly `100 Mt`. The final documented policy uses tonne scaling, representation-only RHS/post-check slack, and `2e-4 t` CBC primal tolerance (five times below the `0.001 t` minimum supported quantity). Exact `100 Mt`, the old `16.8 Mt` float-noise case, `1e-9 Mt`, and two competing `1e-9 Mt` plants all pass.
- Hygiene: immutable task SHA-256 remains `269532DB620A2AB2FF98B34DE22C456252B1066BAEDE316FDCC657C52183FA71`; repository caches/generated artifacts were removed; no bundled environment was created; no unexplained absolute source paths or debug/sleep hacks remain.
- Native Word: the Windows native-app surface was unavailable in this session. `chart_export.py` was unchanged; application SVG conversion and XML tests pass, and the prior independent Word 16.0 insertion/save/reopen remains the latest native evidence. This is recorded as a remaining manual limitation, not marked as a defect.
- Deliverable: `DEVELOPMENT_REPORT_ROUND2.md` created with the required all-ID table, modified files, tests and remaining limitations.
- Final developer status: `READY FOR RE-AUDIT — ROUND 2`.
