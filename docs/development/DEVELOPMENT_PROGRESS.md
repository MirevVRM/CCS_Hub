# CCS Hub development progress

## 2026-09-18 — Initialization

- AUDIT-ID: pending complete inventory from `AUDIT_REPORT.md`.
- Reproduction: not started; task and progress files created before production changes.
- Root cause: pending.
- Changed files: `DEVELOPMENT_TASK.md`, `DEVELOPMENT_PROGRESS.md` only.
- Added tests: none yet.
- Test results: not run yet.
- Remaining: inspect all audit sources, reproduce each confirmed issue, implement fixes, add regressions, run complete verification, create `DEVELOPMENT_REPORT.md`.
- Risks: supplied `venv` is known broken; a clean usable Python runtime must be selected without treating the environment as a portable project artifact.

## 2026-09-18 — Audit inventory and baseline reproduction

- AUDIT-ID reviewed: `CCS-AUDIT-001` through `CCS-AUDIT-023`.
- Reproduction:
  - `audit_evidence/runtime_checks.py`: `38 PASS / 18 FAIL / 14 WARNING` on a clean temporary Python 3.12 runtime with the exact `requirements.txt` pins.
  - `audit_evidence/ui_checks.py`: reproduced missing bounds, stale results, partial-state crash, duplicate-name ambiguity, whitespace-name acceptance, and incomplete storage-filter message.
  - CP1251 subprocess: reproduced `UnicodeEncodeError` in `optimizer.py` before Stage 1 solve, exit code 1.
  - Clean dependency install: exact pins installed successfully outside the repository; `pip check` returned `No broken requirements found`.
- Root causes confirmed: match `AUDIT_REPORT.md` for `001–015`; the supplied audit evidence directly reproduced the reported failures.
- Additional adjacent defect: a one-year result reaches `st.slider(min_value == max_value)` and raises `StreamlitAPIException`. This will be fixed and regression-tested because it is an off-by-one/UI boundary adjacent to the audited time scenarios.
- Changed files: `DEVELOPMENT_TASK.md`, `DEVELOPMENT_PROGRESS.md` only. Production code remains unchanged at this checkpoint.
- Added tests: none yet.
- Remaining: implement centralized parsing/validation; lexicographic three-stage solve; result analytics service; state fingerprint; safe spreadsheet export; CLI/status/timeout handling; project hygiene/docs; regression suite; repeat audit evidence and UI/native gates.
- Risks: the workspace is not a Git repository, so final change review must use captured SHA-256 baselines and direct file comparison/inventory rather than `git diff`.

## 2026-09-18 — Core remediation and first regression suite

- AUDIT-ID addressed in code: `CCS-AUDIT-001`–`014`, `016`–`020`; documentation/status classification for `015`, `021`–`023` remains.
- Root causes and fixes:
  - `001`: decorative Unicode in optimizer stdout replaced by ASCII technical messages; CP1251 subprocess now exits 0.
  - `002`, `010`, `014`, `019`: new `validation.py` is the canonical exact-integer/finite-real/name/range layer for JSON, XLSX, CSV, UI, CLI, and optimizer entry; derived products and model size are guarded.
  - `003`, `004`: optimizer now uses Stage 1 capture, Stage 2 monetary cost, and Stage 3 earlier-start tie-breaker as separate lexicographic models with strict target constraints and post-solve invariants.
  - `005`, `016`: `analytics.py` centralizes UI/CLI tables and keeps generated/residual emissions before capture starts; selected DTO cumulative residual covers the whole operating period.
  - `006`: XLSX disables string-to-formula and URL conversion; CSV text is neutralized at export only for formula-like prefixes, including leading whitespace/control characters.
  - `007`: results store a deterministic SHA-256 of the complete system mapping and all plant record fields; mismatches invalidate results and exports.
  - `008`: scenario JSON is fully parsed and validated before session state commit; invalid in-memory state is rejected without a page crash.
  - `011`, `012`: CLI uses argparse, non-zero status codes, overwrite protection, atomic strict JSON; solver returns typed status/diagnostics and has a 60-second CBC limit.
  - `013`, `018`, `020`: normalized names, ID-prefixed UI identity, structured presolve reasons, scalable color generation/heights, and one-year slider handling.
  - `017`: post-solve invariants reject material violations; display-only floating noise is clamped.
- Changed production files: `app.py`, `data_io.py`, `optimizer.py`, `main.py`; added `validation.py`, `analytics.py`.
- Added tests: 21 `unittest` regressions across validation, Stage 1/2/3, CP1251, analytics, exports, CLI, fingerprint/state, partial JSON, and one-year UI.
- Test result: `21 passed, 0 failed, 0 skipped`.
- Remaining: update preserved audit evidence from baseline-report mode into conditional regression mode; synchronize documentation; add `.gitignore` and remove supplied `venv`; rerun complete audit evidence/project tests/CLI/server/native UI; create final report.
- Potential risks: native Word SVG insertion remains environment-dependent; Stage 3 falls back to the proven Stage 2 solution if its own post-solve capture/cost invariants fail, preserving the first two priorities.

## 2026-09-18 — Audit evidence, documentation, packaging, and native UI gate

- AUDIT-ID completed in implementation/documentation: `CCS-AUDIT-001`–`020`; `021`–`023` classified as documented model assumptions or non-applicable observations rather than code defects.
- Reproduction and regression:
  - Updated conditional `audit_evidence/runtime_checks.py` rerun: `68 PASS / 0 FAIL / 2 WARNING`; remaining warnings explicitly describe arbitrary identity among mathematically identical plants and the supported duplicate-name rule with ID-based UI disambiguation.
  - Updated `audit_evidence/ui_checks.py` rerun: `11 PASS / 0 FAIL`.
  - Project suite after UI follow-up fixes: `22 passed / 0 failed / 0 skipped`.
  - Native in-app-browser Streamlit run loaded `cases/test_scenario.json`, solved successfully (`139.086 Mt` at efficiency `0.90`), invalidated the result after changing efficiency, and recalculated to `131.359 Mt` at efficiency `0.85`.
  - Native inspection exposed a stale warning that remained rendered after a successful rerun and raw binary float noise in result tables. Root cause: an already-rendered warning container was not cleared during the same Streamlit run, and presentation copies were not rounded. Both were fixed and regression-tested; the launch label was aligned with the three-stage lexicographic model.
- Changed files: `README.md`, `OPTIMIZATION_LOGIC.md`, `USER_MANUAL.md`, `.gitignore`, `audit_evidence/runtime_checks.py`, `audit_evidence/ui_checks.py`, `app.py`, plus the production/test files listed in the preceding checkpoint.
- Packaging: removed the repository-local broken `venv` (471,275,722 bytes before removal); it is reproducibly replaceable from `requirements.txt` and is now ignored. A clean temporary Python 3.12 environment installed exact pins and `pip check` reported no broken requirements.
- Added/expanded tests: successful stale-result rerun and warning removal; display rounding remains isolated from calculation/export values; UI evidence now resolves the project root independently and can print evidence safely under a CP1251 console.
- Remaining: final runtime/UI/unit/CLI/compile sweep, Word availability check, task-file hash and workspace hygiene review, final all-ID report.
- Potential risks: Microsoft Word insertion of generated SVG remains a manual environment gate; exact-equal mathematical solutions may select either plant identity, but all higher-priority objectives and constraints remain invariant.

## 2026-09-18 — Final verification and report

- AUDIT-ID disposition: `001`–`020` FIXED; `021` and `022` NOT A BUG with documented contracts; `023` NOT APPLICABLE. No BLOCKER/HIGH/MEDIUM item is deferred.
- Additional root-cause work: CLI overwrite protection was upgraded from a check-then-replace sequence to atomic create-if-absent via a same-filesystem hard link; `--force` retains atomic replacement.
- Final project suite: `24 passed / 0 failed / 0 skipped`.
- Final audit evidence:
  - runtime: `69 PASS / 0 FAIL / 1 WARNING` (only arbitrary plant identity among otherwise exactly equal schedules);
  - UI: `11 PASS / 0 FAIL`.
- Other gates: compile-all PASS; exact dependency pins `pip check` PASS; CP1251 subprocess exit 0; CLI valid/missing/protected-overwrite/force exits `0/2/5/0`; protected file SHA-256 unchanged.
- SVG/Office: four application SVG downloads generated under AppTest; XML edge tests pass for empty/single/>30 Unicode/long-label and extreme numeric charts. Installed Microsoft Word 16.0 inserted a temporary 10,070-byte SVG, saved/reopened a 55,068-byte DOCX with one shape, and the temporary files were deleted.
- Hygiene: supplied `venv/` removed; generated `__pycache__/` removed after the final run; no source absolute paths, debug markers, new IDE files, or Unicode-dependent production console messages found. Pre-existing `.idea/` was not modified and is ignored.
- Deliverable: `DEVELOPMENT_REPORT.md` created with every audit ID, modified files, added tests, exact results, remaining risks, and status `READY FOR RE-AUDIT`.
- Remaining risks: equivalent-solution plant identity has no fourth business priority; performance evidence is smoke-level rather than worst-case certification; release environments other than installed Word 16.0 require their own Office rendering check.
