# CCS Hub Optimization Tool (v1.0)

## Overview

The tool schedules industrial CO₂ capture connections to a shared hub. Its optimization priorities are strictly lexicographic:

1. maximize captured CO₂;
2. minimize monetary capture cost without reducing the Stage 1 optimum;
3. prefer earlier starts only among solutions that preserve both capture and cost: maximize the horizon-weighted connection score `sum(horizon + 1 − start index)` over selected plants, i.e. the years from each connection to the horizon end, irrespective of retirement or a storage stop. One early connection can outweigh two late ones.

The model enforces annual hub capacity, cumulative storage capacity, remaining plant life, and minimum connection duration.

New UI scenarios use early deployment with a common capture stop. Imported scenarios without an explicit policy retain the original scheduled-start formulation.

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

To apply the new policy explicitly to an existing scenario:

```powershell
python main.py cases/example_scenario.xlsx --operating-policy early_common_stop --output early.results.json
```

### Reproducing the two CCS Hub manuscript cases

Both workbooks specify `early_common_stop`. Run these commands from the repository root after installing the pinned dependencies:

```sh
python main.py cases/case_2.xlsx --output illustrative.results.json
python main.py cases/case_3.xlsx --output pavlodar.results.json
```

| Manuscript case | Selected sources | Captured CO₂ | Capture expenditure | Average cost |
| --- | ---: | ---: | ---: | ---: |
| Illustrative portfolio (`case_2.xlsx`) | 7 of 10 | 338.580 Mt | EUR 20,823.66 million | EUR 61.50/t |
| Pavlodar (`case_3.xlsx`) | 5 of 9 | 250.000 Mt | EUR 23,695.17 million (2023) | EUR 94.78/t (2023) |

In the illustrative case the steel mill starts in 2040. In the Pavlodar scenario all five selected groups start in 2025. The 10.4 Mt/y hub and 250 Mt storage limits give a common stop 24.049518 years after the start of the horizon.

### Reproducing the manuscript figures

Figures are produced by the web UI download buttons (SVG and 300 dpi PNG):

1. `python -m streamlit run app.py`, then in the sidebar upload `cases/case_2.xlsx` (illustrative case, Figures 1, 2, 5–8) or `cases/case_3.xlsx` (Pavlodar, Figures 3, 4, 9–12) and press **Load Uploaded File**.
2. **🏭 Plants Configuration** → switch on **Show source input charts** → download `source_flows` (Figure 1 / 3) and `unit_capture_costs` (Figure 2 / 4). These charts show every candidate source.
3. **🚀 Optimization Summary** → **Run Lexicographic Optimization** → download `co2_share` (Figure 7 / 11) and `cost_share` (Figure 8 / 12). These charts show connected sources only.
4. **📊 Detailed Analytics** → download `hub_load` (Figure 5 / 9) and `cumulative_storage` (Figure 6 / 10). When the schedule contains a partial final year, the hub-load axis reads “Calendar-year average captured CO₂ (Mt/y)”.

Source colours are assigned by descending gross flow, so a source keeps the same colour in the input and result charts of its case.

The CLI refuses to replace an existing output unless `--force` is given; this is checked before the optimization starts. Input, validation, optimization, and output failures return distinct non-zero exit codes. Exit code `6` means a feasible result was exported but full lexicographic optimality was not proven. JSON output is written atomically. Console rendering (CLI, and solver progress lines in any host such as the UI) uses a controlled replacement fallback when the active output encoding cannot represent a character such as `₂` or a Unicode plant name; the original Unicode remains unchanged in inputs and exports. When every plant is excluded during presolve, the CLI exports a zero-capture schedule with status `no_allowed_starts` and exits successfully. The summary and Decision Explanations identify the limiting constraints.

## Input formats

- JSON: complete scenario with `system_parameters` and `plants`.
- XLSX: `SystemParameters` and `Plants` worksheets.
- CSV: plant portfolio only; current UI system parameters remain unchanged.

Required plant columns are `id`, `name`, `co2_flow_mtpy`, `capture_cost_euro_per_t`, and `remaining_life_y`. Maximum generated CO₂ is derived as `co2_flow_mtpy × remaining_life_y`; it is not a user-controlled model parameter. A legacy `max_co2_mt` field is type/range checked and normalized to the derived value when an older scenario is loaded.

All integer fields must be exact integers. Booleans, numeric strings, missing values, `NaN`, and infinity are rejected. Real-valued fields must be finite and within the operational bounds shown in the UI. `capture_efficiency` is a fraction greater than 0 and no greater than 1.

The optional system parameter `operating_policy` accepts `early_common_stop` or `scheduled_starts`. New UI scenarios and the downloadable Excel template explicitly select `early_common_stop`. A JSON/XLSX scenario that omits this parameter defaults to `scheduled_starts` for compatibility; the UI shows which policy is loaded. Changing the policy invalidates previous results. CSV imports retain the currently selected system policy.

## Output formats

- JSON: strict RFC-compatible JSON;
- XLSX: five worksheets (`Summary`, `PlantResults`, `YearlyResults`, `PlantYearContributions`, and `DecisionExplanations`);
- CSV ZIP: the same five tables;
- chart downloads in the UI: SVG and PNG at 300 dpi. Both are rendered on the server with a white background and black text. The PNG has the same physical size as the SVG placed in Word (CSS width ÷ 96 inches) and carries 300 dpi metadata. The chart's own “…” menu in the app exports the on-screen version (96 dpi, current theme); use the download buttons for documents.
  Hub-load downloads spread the source legend down the right side, with a separate capacity key below it and a dashed limit spanning the full plot. Storage downloads use a light-blue fill with a separate blue profile line and a dashed capacity limit.
  Timeline axes retain the first and last planning years and adapt intermediate ticks to the horizon. Cost downloads put EUR, EUR million or EUR billion in the axis title and use numeric ticks without repeated currency symbols.

User text is kept unchanged inside the model. At spreadsheet-export boundaries, XLSX strings are forced to text and formula-like CSV values are prefixed with an apostrophe to prevent formula execution.

## Time and CO₂ semantics

- A horizon of 25 years starting in 2025 covers calendar years 2025–2049 inclusive.
- Remaining life is measured from the first planning year, not from the connection year.
- A plant emits while it is operating, including years before its CCS connection.
- Before connection: captured CO₂ is 0 and residual CO₂ equals generated CO₂.
- During capture: captured CO₂ equals generated flow × capture efficiency; residual CO₂ is the balance.
- Cost is EUR per captured tonne. Mt-to-tonne conversion uses `1,000,000`.

With `early_common_stop`, a selected source connects in the earliest year permitted by instantaneous hub throughput. A later start is permitted only if the other selected connections leave insufficient throughput in every earlier admissible year; retirement may release throughput. Storage availability cannot justify an artificial delay. Capture ends at source retirement, the horizon, or the common time at which cumulative storage fills, whichever occurs first. The last capture year may be partial. Every selected source must still have at least the specified minimum **actual** capture duration, including its fractional last year. Industrial emissions continue after capture stops until the source retires.

New-policy plant results include `capture_duration_y` (actual elapsed capture time), `capture_end_time_y` (elapsed time from the start of the horizon), `capture_end_calendar_year` (last calendar year with positive capture), and `yearly_captured_co2_mt` (a complete map of calendar year to captured mass). JSON represents calendar-year keys as strings. `active_years` remains an integer count of calendar-year intervals with positive capture, so it can exceed the actual duration when the final year is partial. These optional profile fields are absent or null for legacy results.

Yearly `hub_load_mtpy` and `free_capacity_mtpy` describe annual averages over a one-year interval. `peak_hub_throughput_mtpy` records the instantaneous rate while capture is operating, including a partial year; this is the quantity constrained by the hub rate limit. Hub charts use annual averages. Storage profiles and result totals come from the same exact schedule, and emissions tables include both pre-connection and post-capture emissions. The summary records the policy, common stop time and whether storage filled. Flat XLSX/CSV plant tables encode the nested annual map as JSON text; the separate plant-year table provides one row per source and year.

## Operational guardrails

The validator caps the horizon, plant count, input magnitudes, and binary-decision count to prevent accidental pathological or numerically unsafe models. The minimum accepted positive real input is `1e-9` in its declared unit. A derived annual captured quantity must also be at least `1e-9 Mt/y`, and every retained start decision's derived total cost must be at least `1e-6 EUR` (starts already excluded by storage or capacity are not checked); unsupported combinations are rejected before PuLP/CBC. One 60-second monotonic time budget covers the complete optimization workflow, including every lexicographic, conditioning, and digitwise CBC sub-solve. Each CBC invocation receives only the remaining budget, and no further invocation starts after exhaustion. Process startup, LP serialization, and teardown can add a small wall-clock overrun beyond the configured solver budget. These are operational safeguards, not additional physical CCS assumptions.

Public CO₂ units remain Mt/Mt/y. The `scheduled_starts` formulation retains validated finite decimals exactly for presolve, objectives, annual capacity, and cumulative storage. Every physical packing row is encoded as bounded base-1000 integer digits with a non-negative slack, so CBC does not receive a boundary-sensitive float inequality. Captured amounts are converted to GCD-reduced positive integer weights. When the complete start-choice space has at most `10,000` schedules, Stage 1 is proved directly by exhaustive enumeration using the same integer capacity and storage limits as the MILP (no CBC solve); larger spaces use exact digitwise Stage 1 from the most-significant base-1000 digit to the least-significant digit. This is a performance boundary between two exact algorithms, not a numerical tolerance. Stage 2 and Stage 3 fix every exact Stage 1 target digit, and the permitted capture shortfall is zero. All enumeration checks and CBC solves share the workflow deadline; an interrupted proof returns at most `feasible_not_proven_optimal`. Monetary costs use the same exact-integer principle, including digitwise minimization when required. Stage 3 fixes the exact minimum cost before applying the start-year tie-break. Because every plant is optional, the model is always feasible: a CBC answer such as `infeasible` is never reported as an infeasible scenario. After Stage 1 is proven, the best verified maximum-capture schedule is returned as `feasible_not_proven_optimal`; before that, the result is `numerical_error` (or `no_solution` when the time budget ran out). CBC is still run with `primalTolerance=1e-6`, but that solver setting no longer defines public physical limits or the capture priority. Result totals (captured CO₂, cost, yearly hub load, free capacity, storage used and remaining) are accumulated exactly and converted to float once, so an exactly full storage reports `0`. Rounding is presentation-only.

The `early_common_stop` evaluator uses exact rational arithmetic internally because a storage-filling time can be a non-terminating decimal. Public results contain ordinary finite numbers. Canonical per-year masses, peak rates, cumulative storage and remaining storage are computed from that same schedule; analytics never extends a partial capture year to a full year.

The early-deployment search branches over unselected sources, inserts each at its earliest throughput-feasible connection, and compares every feasible schedule by capture, cost and the connection score. States are identified by complete source–connection-time pairs. A minimum-duration violation at fixed connections cannot be repaired by adding sources and is pruned. A completed search proves the lexicographic optimum without CBC. This policy shares the overall time budget and additionally caps the search at 100,000 states; reaching either limit returns a verified feasible incumbent with unproven optimality. The legacy digit-based solver described above remains specific to `scheduled_starts`.

## Model assumptions and limitations

Both policies assume constant annual emissions, capture efficiency, and unit cost; immediate full-rate capture after connection; one scalar instantaneous hub-throughput limit; and one total storage-volume limit. The scheduled-start policy continues capture until source retirement or horizon end; the early-deployment policy also permits the common storage stop described above. Neither policy models ramp-up, outages, shutdown/restart, injection-rate dynamics, transport-specific cost, CAPEX/OPEX separation, discounting, inflation, carbon price, or hub expansion.

For the legacy policy, rule-based explanations check each plant's start options against annual hub capacity and remaining cumulative storage in the returned schedule. For early deployment, they report the actual fractional duration, stopping boundary and capacity blocking of earlier starts. An unselected source is described without inventing a separate cost cause: adding it could alter the common stop and the captured amounts of other sources. `exact_in_current_schedule` describes the explicitly checked throughput limits with other connections fixed; `inferred` marks a reason not established by that check. These explanations do not prove solver causality. If solutions remain equal after all three criteria, an equivalent plant identity may be returned.

SVG and PNG generation is covered by automated checks (valid XML; PNG signature, 300 dpi metadata and physical size). Microsoft Word insertion requires a separate manual Office check when Word is available.
