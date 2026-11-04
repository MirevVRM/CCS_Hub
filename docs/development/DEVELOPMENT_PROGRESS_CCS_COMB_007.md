# CCS-COMB-007 development progress

## Reproduction

- `CCS-COMB-007` (`MEDIUM`) reproduced with the unchanged independent harness.
- Exact Decimal Stage 1 with `10,000` schedules and a `0.001 s` direct budget took `0.563 s`.
- The controlled public workflow with instant CBC and a `0.1 s` budget took `0.656 s`.
- The real-CBC public workflow with a `0.4 s` budget took `0.781 s`.
- Public status remained conservative (`feasible_not_proven_optimal`); no false `optimal` was reproduced.

## Root cause

- `_enumerate_exact_stage1` accepted the shared absolute monotonic deadline but did not inspect it inside `itertools.product`.
- The only time check ran after all combinations had been evaluated, so it could classify the result as late but could not stop the CPU-bound Decimal search.
- This was a deadline/performance defect, not a change to the exact optimum.

## Fix

- Exact enumeration now checks the shared deadline after each fixed batch of `64` evaluated schedules.
- The batch size bounds deadline overshoot to at most 64 schedule evaluations while avoiding a clock call for every small Decimal operation.
- A final time check covers a partial last batch.
- On expiry the enumerator immediately returns the best exactly verified schedule found so far with `completed=False`.
- The public workflow retains the existing `feasible_not_proven_optimal`/`no_solution` contract and never upgrades an interrupted proof to `optimal`.
- An initial per-assignment implementation was refined to batched checks after the unchanged Round 5 fake-clock harness demonstrated that extra clock calls altered its intended simulated stage boundary. No audit harness was edited.

## Regression test

- Added `test_exact_enumeration_stops_inside_loop_at_overall_deadline`.
- The test uses the exact `10,000`-schedule counterexample, an expired controlled clock, and counted Decimal coefficient reads.
- It proves the search stops after the first bounded batch, returns `completed=False`, and preserves a physically feasible incumbent without relying on host timing.

## Verification

- Project suite: `57/57 PASS`.
- Unchanged `ccs_comb_005_006_reaudit_checks.py`: all sections PASS.
  - direct enumeration: `0.0031–0.0032 s` for a `0.001 s` budget;
  - controlled public workflow: `0.1019–0.1036 s` for a `0.1 s` budget;
  - real CBC workflow: `0.4018–0.4020 s` for a `0.4 s` budget;
  - real timeout status: `feasible_not_proven_optimal`.
- Exact threshold/digitwise checks: `10,000`, `14,641`, and `16,807` schedules PASS.
- Additional digitwise oracle: `12/12 PASS`.
- Existing Round 5 deadline/status harness: all five sections PASS.
- Combinatorial oracle: `473 PASS / 0 FAIL / 1 NOT_APPLICABLE`.
- Runtime harness: `69 PASS / 1 WARNING`.
- UI AppTest: `11/11 PASS`.
- Adversarial harness: `7/7 PASS`; brute-force oracle: `30/30 PASS`.
- Exact-Decimal monetary oracle: `40/40 PASS`.
- Article scenario: `optimal`, `334.53 Mt`, `20,910,915,000 EUR`.
- `compileall`: PASS.
- `pip check`: PASS (`No broken requirements found`).

## Remaining risks

- Deadline checks are cooperative: one in-progress batch of at most 64 schedules completes before interruption.
- OS scheduling and CBC process shutdown can add small wall-clock overhead outside the enumeration loop; no false `optimal` is permitted.
- Native Word was not rerun because SVG/export code was unchanged.

## Developer status

`READY FOR INDEPENDENT RE-AUDIT — CCS-COMB-007`
