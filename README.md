# CCS Hub Optimization Tool (v1.0)

## Overview

The tool schedules industrial CO₂ capture connections to a shared hub. Its optimization priorities are strictly lexicographic:

1. maximize captured CO₂;
2. minimize monetary capture cost without reducing the Stage 1 optimum;
3. prefer earlier starts only among solutions that preserve both capture and cost: maximize connected plant-years inside the horizon, `sum(horizon + 1 − start index)` over selected plants.

The model enforces annual hub capacity, cumulative storage capacity, remaining plant life, and minimum connection duration.

## Documentation

- [User manual](docs/reference/USER_MANUAL.md)
- Russian documentation / документация на русском: [README](docs/ru/README.md), [руководство пользователя](docs/ru/USER_MANUAL.md), [логика оптимизации](docs/ru/OPTIMIZATION_LOGIC.md)
- [Optimization logic](docs/reference/OPTIMIZATION_LOGIC.md)
- [Previous audit closure](docs/audit/AUDIT_CLOSURE.md)
- [CCS-COMB-001 remediation report](docs/development/DEVELOPMENT_REPORT_CCS_COMB_001.md)
- [CCS-COMB-002 remediation report](docs/development/DEVELOPMENT_REPORT_CCS_COMB_002.md)
- [CCS-COMB-003 remediation report](docs/development/DEVELOPMENT_REPORT_CCS_COMB_003.md)
- [CCS-COMB-004 remediation report](docs/development/DEVELOPMENT_REPORT_CCS_COMB_004.md)
- [CCS-COMB-005/006 remediation report](docs/development/DEVELOPMENT_REPORT_CCS_COMB_005_006.md)
- [Round 6 report (post-review fixes)](docs/development/DEVELOPMENT_REPORT_ROUND6.md)
- [Complete documentation index](docs/README.md)

## Requirements and installation

- Python 3.10 or newer;
- dependencies pinned in `requirements.txt`.

Create a local environment after cloning or copying the source. A virtual environment is not a portable project artifact and is intentionally excluded from version control.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip check
```

On macOS/Linux, activate with `source .venv/bin/activate`.

## Web UI

```powershell
python -m streamlit run app.py
```

Use `cases/example_scenario.xlsx`, another validated JSON/XLSX scenario, or a CSV plant portfolio. File extensions are recognized in any letter case (`Scenario.XLSX`). Plant rows are read-only in the UI; edit the source file and upload it again. When optimality is not proven, the results warning states the actual reason (time budget, solver error or numerical failure). Any effective input change invalidates prior results and disables their export until a new optimization succeeds.

## CLI

The default input is `cases/test_scenario.json`:

```powershell
python main.py --output results.json
```

To run another scenario:

```powershell
python main.py cases/example_scenario.xlsx --output example.results.json
```

The CLI refuses to replace an existing output unless `--force` is given; this is checked before the optimization starts. Input, validation, optimization, and output failures return distinct non-zero exit codes. Exit code `6` means a feasible result was exported but full lexicographic optimality was not proven. JSON output is written atomically. Console rendering (CLI, and solver progress lines in any host such as the UI) uses a controlled replacement fallback when the active output encoding cannot represent a character such as `₂` or a Unicode plant name; the original Unicode remains unchanged in inputs and exports. When every plant is excluded during presolve, the CLI exports a zero-capture schedule with status `no_allowed_starts` and exits successfully. The summary and Decision Explanations identify the limiting constraints.

## Input formats

- JSON: complete scenario with `system_parameters` and `plants`.
- XLSX: `SystemParameters` and `Plants` worksheets.
- CSV: plant portfolio only; current UI system parameters remain unchanged.

Required plant columns are `id`, `name`, `co2_flow_mtpy`, `capture_cost_euro_per_t`, and `remaining_life_y`. Maximum generated CO₂ is derived as `co2_flow_mtpy × remaining_life_y`; it is not a user-controlled model parameter. A legacy `max_co2_mt` field is type/range checked and normalized to the derived value when an older scenario is loaded.

All integer fields must be exact integers. Booleans, numeric strings, missing values, `NaN`, and infinity are rejected. Real-valued fields must be finite and within the operational bounds shown in the UI. `capture_efficiency` is a fraction greater than 0 and no greater than 1.

## Output formats

- JSON: strict RFC-compatible JSON;
- XLSX: five worksheets (`Summary`, `PlantResults`, `YearlyResults`, `PlantYearContributions`, and `DecisionExplanations`);
- CSV ZIP: the same five tables;
- chart downloads in the UI: SVG and PNG at 300 dpi. Both are rendered on the server with a white background and black text. The PNG has the same physical size as the SVG placed in Word (CSS width ÷ 96 inches) and carries 300 dpi metadata. The chart's own “…” menu in the app exports the on-screen version (96 dpi, current theme); use the download buttons for documents.

User text is kept unchanged inside the model. At spreadsheet-export boundaries, XLSX strings are forced to text and formula-like CSV values are prefixed with an apostrophe to prevent formula execution.

## Time and CO₂ semantics

- A horizon of 25 years starting in 2025 covers calendar years 2025–2049 inclusive.
- Remaining life is measured from the first planning year, not from the connection year.
- A plant emits while it is operating, including years before its CCS connection.
- Before connection: captured CO₂ is 0 and residual CO₂ equals generated CO₂.
- During capture: captured CO₂ equals generated flow × capture efficiency; residual CO₂ is the balance.
- Cost is EUR per captured tonne. Mt-to-tonne conversion uses `1,000,000`.

## Operational guardrails

The validator caps the horizon, plant count, input magnitudes, and binary-decision count to prevent accidental pathological or numerically unsafe models. The minimum accepted positive real input is `1e-9` in its declared unit. A derived annual captured quantity must also be at least `1e-9 Mt/y`, and every retained start decision's derived total cost must be at least `1e-6 EUR` (starts already excluded by storage or capacity are not checked); unsupported combinations are rejected before PuLP/CBC. One 60-second monotonic time budget covers the complete optimization workflow, including every lexicographic, conditioning, and digitwise CBC sub-solve. Each CBC invocation receives only the remaining budget, and no further invocation starts after exhaustion. Process startup, LP serialization, and teardown can add a small wall-clock overrun beyond the configured solver budget. These are operational safeguards, not additional physical CCS assumptions.

Public CO₂ units remain Mt/Mt/y. Validated finite decimals are retained exactly for presolve, objectives, annual capacity, and cumulative storage. Every physical packing row is encoded as bounded base-1000 integer digits with a non-negative slack, so CBC does not receive a boundary-sensitive float inequality. Captured amounts are converted to GCD-reduced positive integer weights. When the complete start-choice space has at most `10,000` schedules, Stage 1 is proved directly by exhaustive enumeration using the same integer capacity and storage limits as the MILP (no CBC solve); larger spaces use exact digitwise Stage 1 from the most-significant base-1000 digit to the least-significant digit. This is a performance boundary between two exact algorithms, not a numerical tolerance. Stage 2 and Stage 3 fix every exact Stage 1 target digit, and the permitted capture shortfall is zero. All enumeration checks and CBC solves share the workflow deadline; an interrupted proof returns at most `feasible_not_proven_optimal`. Monetary costs use the same exact-integer principle, including digitwise minimization when required. Stage 3 fixes the exact minimum cost before applying the start-year tie-break. Because every plant is optional, the model is always feasible: a CBC answer such as `infeasible` is never reported as an infeasible scenario. After Stage 1 is proven, the best verified maximum-capture schedule is returned as `feasible_not_proven_optimal`; before that, the result is `numerical_error` (or `no_solution` when the time budget ran out). CBC is still run with `primalTolerance=1e-6`, but that solver setting no longer defines public physical limits or the capture priority. Result totals (captured CO₂, cost, yearly hub load, free capacity, storage used and remaining) are accumulated exactly and converted to float once, so an exactly full storage reports `0`. Rounding is presentation-only.

## Model assumptions and limitations

The current formulation assumes constant annual emissions, capture efficiency, and unit cost; immediate full-rate capture after connection; continuous operation until remaining life or the planning horizon ends; one scalar annual hub limit; and one total storage-volume limit. It does not model ramp-up, outages, shutdown/restart, injection-rate dynamics, transport-specific cost, CAPEX/OPEX separation, discounting, inflation, carbon price, or hub expansion.

The rule-based explanations check each plant's start options exactly against the returned schedule (annual hub capacity in every affected year and the remaining cumulative storage). `exact_in_current_schedule` means every alternative start would exceed a named limit with the other connections held fixed; `inferred` means an alternative would still fit, which can only happen when the schedule is not proven optimal. They describe the returned schedule but do not prove solver causality. If solutions remain equal after capture, cost, and earlier-start criteria, CBC may choose any equivalent plant identity.

SVG and PNG generation is covered by automated checks (valid XML; PNG signature, 300 dpi metadata and physical size). Microsoft Word insertion requires a separate manual Office check when Word is available.
