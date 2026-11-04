# CCS Hub development progress — round 3

## 2026-09-18 — Initialization

- Audit IDs: `CCS-R2-001` through `CCS-R2-004`.
- Status: task and independent audit findings reviewed; production code unchanged.
- Reproduction: pending execution of the independent Round 2 checks.
- Root causes: pending independent confirmation against current code.
- Fix: none.
- Changed files: `DEVELOPMENT_TASK_ROUND3.md`, `DEVELOPMENT_PROGRESS_ROUND3.md` only.
- Regression tests: none yet.
- Remaining risks: strict physical feasibility, large-cost numeric stability, strict Stage 2 cost preservation, and host-independent timeout evidence.

## 2026-09-18 — Independent reproduction and root cause

- `CCS-R2-001` reproduced: the annual counterexample selected all 11 plants and exceeded the strict limit by `5.000038 t`; the storage counterexample exceeded its strict limit by `499.993563 t`. Yearly/storage remaining values were clamped, hiding the violation. Root cause: `max(1e-15 Mt, abs(limit) * 1e-11)` is added to the MILP right-hand side and reused as a post-solve business slack.
- `CCS-R2-002` reproduced: the documented `10,000 Mt/y × 1,000,000 EUR/t` scenario proved Stage 1 capture `20,000 Mt`, then CBC returned `Infeasible / No Solution Exists` at Stage 2. Root cause: Stage 2 sends raw coefficients up to `1e16 EUR` to CBC instead of a common dimensionless monetary scale.
- `CCS-R2-003` reproduced: Stage 2 minimum was `0.0020005 EUR`, while Stage 3 returned `0.002001 EUR` and `optimal`. Root cause: the model and post-check both permit `max(1e-6 EUR, abs(cost) * 1e-12)` objective degradation.
- `CCS-R2-004` reproduced from evidence contract: the current `0.8 s` script requires an incumbent even though a correct cold run may terminate as `no_solution`. The production mapping is correct; the script asserts a host-timing outcome rather than the semantic invariant.
- Changed files at this checkpoint: progress/task files only; production remains unchanged.
- Planned numeric strategy: strict physical RHS with only a fixed absolute post-check allowance below the supported `0.001 t` quantum; a common positive cost scale that keeps CBC coefficients near a documented target; exact Stage 2 normalized target in Stage 3 plus only one-ULP post-check allowance; timeout evidence accepts both internally consistent unproven timeout states and rejects false `optimal`.

## 2026-09-18 — Implementation and focused regression

- `CCS-R2-001`: annual/storage RHS no longer include any tolerance. Post-solve feasibility uses only a fixed `2e-10 Mt = 0.0002 t` allowance, independent of the physical limit scale and five times below the minimum supported `0.001 t` quantity. The independent examples now select strict loads of exactly `1,000,000 Mt/y` and `90,000,000 Mt`, with `0 t` excess.
- `CCS-R2-002`: all solver monetary coefficients are divided by one model-wide positive scale whose maximum coefficient is `1,000,000`; Python reporting still uses original EUR. The independent matrix through `1e17 EUR` and the known `2e16 EUR` optimum are now `optimal`.
- `CCS-R2-003`: Stage 3 constrains its normalized cost expression to the exact normalized Stage 2 objective. Its Python post-check permits only one IEEE-754 ULP, not an absolute/relative business tolerance. The counterexample now retains the `0.0020005 EUR` Stage 2 schedule with zero increase.
- `CCS-R2-004`: the real-CBC time-budget script now accepts internally consistent proven-optimal, unproven-incumbent, and no-incumbent outcomes. The deterministic solution-file regression remains responsible for the forced timeout/incumbent mapping contract.
- Regression tests added: `tests/test_round3_regressions.py` (six tests covering large annual/storage limits, external invalid-solution rejection, large-cost matrix, and strict Stage 3 cost preservation).
- Test correction: the prior float-noise test required accepting a mathematically infeasible `16.8000000001 > 16.8` schedule and masking it as `16.8`. Under the new independently required strict physical contract this expectation is wrong; it now verifies that the selected schedule itself remains within `16.8`.
- Focused results: new Round 3 tests `6/6 PASS`; independent Round 2 counterexamples all show corrected behavior; timeout evidence PASS under both observed proven and incumbent outcomes.
- Changed production file: `optimizer.py`. Changed developer evidence/test files: `audit_evidence/round2_timeout_integration.py`, `tests/test_optimizer_regressions.py`, `tests/test_round3_regressions.py`.

## 2026-09-18 — Full regression and closeout

- Final project suite: `45 passed / 0 failed / 0 skipped`; the same `45/45` passed again from a newly created clean Python 3.12 environment.
- Runtime harness: `69 PASS / 0 FAIL / 1 WARNING`; warning remains the documented arbitrary identity among fully equal optima.
- UI AppTest: `11 PASS / 0 FAIL`.
- Existing adversarial harness: `7/7 PASS`; brute-force oracle `30/30 PASS`.
- Independent counterexamples: annual/storage excess both `0 t`; large-cost matrix through `1e17 EUR` is optimal; Stage 3 cost increase is `0 EUR`.
- Real `200 × 50` time-budget evidence: PASS with internally consistent status/solution state.
- Clean exact dependency installation, clean imports and `pip check`: PASS. Compile gate: PASS.
- Documentation updated in `README.md` and `OPTIMIZATION_LOGIC.md`; business objectives/formulas are unchanged, while their numerical MILP representation is now strict/scaled.
- Immutable Round 3 task SHA-256: `11D5CD978CF52124113CA191CAC537530451640DE207D4AF49ED641F96BD4CAC`.
- Hygiene: removed two repository `__pycache__` directories and the verified temporary clean environment/compile cache; no new venv, `.pyc`, debug output, generated export artifact, or absolute production path remains.
- Native Word was not repeated because no SVG/export production code changed; this remains a manual limitation, not a defect.
- Deliverable: `DEVELOPMENT_REPORT_ROUND3.md`.
- Final developer status: `READY FOR RE-AUDIT — ROUND 3`.
