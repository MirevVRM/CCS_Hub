# CCS Hub — progress комбинаторной проверки

Дата начала: 2026-09-20

## Scope и ограничения актуальной модели

- Production baseline сверяется с `docs/audit/AUDITED_RELEASE_SHA256.md`; production-код не изменяется.
- `Plant` не содержит `earliest_start`/`latest_start`: индивидуальные start windows в актуальной модели отсутствуют. Доступные старты определяются horizon, remaining lifetime и minimum connection time. Соответствующие требования будут проверены в ближайшей эквивалентной постановке и отмечены `NOT APPLICABLE` там, где нужен отсутствующий параметр.
- `capture_efficiency` является одним глобальным system parameter, а не полем предприятия. Сравнение разных efficiencies выполняется между отдельными сценариями, не внутри одного portfolio.
- `max_co2_mt` не является decision constraint: validator нормализует legacy input к `co2_flow_mtpy × remaining_life_y`; production optimizer использует flow, efficiency, lifetime и horizon.

## Завершено

- Сохранён источник требований: `COMBINATORIAL_MODEL_VALIDATION_TASK.md`.
- Подтверждены baseline hashes production: `optimizer.py = B1806B6C0955DDDA24ADC6EA5592C873ADEB3FE0DA8350EBCBE60114552C11E7`; `models.py = 4C7224ADFD117F1BB734A5A3778540614702290D55647041B158E3199D06C00F`; `validation.py = 6DA5E5FDE3D46EF80BE6EA10929719B133E5C917215341E2B51B92E89AB73D84`.

## Статус этапов

- Независимый exhaustive oracle и named manual scenarios: завершено.
- Pairwise/combinatorial generation, permutations, rename/symmetry и metamorphic checks: завершено.
- Минимальный counterexample и ручное доказательство mismatch: сохранены.
- Полный отчёт, counts и verdict: сформированы.

## Выполненная проверка

- Создан `audit_evidence/combinatorial_model_checks.py`. Expected result вычисляется собственным exhaustive enumeration на `Decimal`; production helpers не используются для oracle.
- Ручные сценарии: `56 PASS / 1 FAIL`. Включены Level A/B/C, 12 дополнительных traps, boundary/timing/cost/efficiency/tie cases.
- Автоматическая combinatorial/pairwise матрица: `180/180 PASS`; emissions `1/2/3`, costs `10/30/100`, lifetimes `1/2/4`, horizons `2/3/4`, efficiency `0.5/0.9/1.0`, scarce/exact/abundant capacity и storage, `2–5` plants.
- Input-order permutations: `50/50 PASS`. Rename/Unicode invariance: `3/3 PASS`.
- Metamorphic checks: `120 PASS`; расширение индивидуального start window — `NOT APPLICABLE`, поскольку поля отсутствуют в schema.
- Contract checks: `3/3 PASS`: efficiency `0` отклоняется; start-window fields отсутствуют; efficiency глобальна.
- Targeted near-boundary matrix: `30 PASS / 30 FAIL` из 60; annual capacity и cumulative storage затронуты одинаково.
- Всего: `474` checks; `442 PASS`, `31 FAIL`, `1 NOT_APPLICABLE`.

## Подтверждённый дефект

- `CCS-COMB-001` HIGH — `CBC_PRIMAL_TOLERANCE = 2e-4` приводит к доказанно suboptimal Stage 1, который CBC/PuLP маркируют `Optimal Solution Found`.
- Минимальный counterexample: horizon 1, flows `[1,2,3]`, efficiency 1, capacity `5.999999`, storage 100. Oracle/manual optimum `P2+P3 = 5 Mt`; production возвращает `P1+P2 = 3 Mt`, status `optimal`.
- Ошибка независимо воспроизведена в голой трёхпеременной PuLP/CBC модели. Tolerance sweep: `2e-4` и `1e-5` → неверные `3 Mt`; `1e-6` и `1e-7` → правильные `5 Mt`.
- Сохранён counterexample: `audit_evidence/counterexamples/CCS-COMB-001.json`.
- Production-код не изменялся.

## Итоговые артефакты

- Полный отчёт с каждым ручным case, 180 generated rows, 60 boundary rows, permutations, rename и metamorphic tables: `COMBINATORIAL_MODEL_VALIDATION.md`.
- Verdict: `FAILED — 1 HIGH defect`; 31 failing cases являются проявлениями одной общей численной причины.
- До remediation и независимого повторного прогона математический optimum нельзя считать надёжным для всех поддерживаемых входов.

## Финальный контроль артефактов

- Harness успешно компилируется Python `3.12.14`; focused повторный запуск `CASE-014` снова дал oracle `5 Mt / EUR 130,000,000` и production `3 Mt / EUR 50,000,000`, а boundary matrix — `30 PASS / 30 FAIL`.
- Production hashes после проверки совпадают с исходной baseline: `optimizer.py = B1806B6C0955DDDA24ADC6EA5592C873ADEB3FE0DA8350EBCBE60114552C11E7`; `models.py = 4C7224ADFD117F1BB734A5A3778540614702290D55647041B158E3199D06C00F`; `validation.py = 6DA5E5FDE3D46EF80BE6EA10929719B133E5C917215341E2B51B92E89AB73D84`.
- SHA-256 задания: `D12334478480D39D285FDEB8BD4EEE196906872D5B73DAB63A2C05B3A82B46F1`.
- SHA-256 отчёта: `33745FE413B49879BA47DE484E811005915F2DF11D8A7E34BA6070DE129ECA71`.
- SHA-256 harness: `A88CC838C6A610BCEAE3A253F54E105F43BAD1ED1DD787B2859ACEA3E494D937`.
- SHA-256 counterexample: `B8E757C5ACC36D9454741694AD85E27215FA6CDC08F77D103599766E2E4BB21E`.
- Изолированный временный Python environment и созданные проверкой `__pycache__` удалены; существующий workspace `.venv` не изменялся.

## Independent re-audit CCS-COMB-001 — 2026-09-20

- Исправленный исходный `CASE-014`: PASS; oracle и production выбрали `P2+P3 = 5 Mt`, `EUR 130,000,000`.
- Неизменённый combinatorial harness: `473 PASS / 0 FAIL / 1 NOT_APPLICABLE`; все прежние 31 воспроизведение проходят.
- Project suite: `52/52 PASS`; runtime: `69 PASS / 1 WARNING`; UI: `11/11 PASS`; adversarial: `7/7 PASS`; brute-force: `30/30 PASS`; exact-Decimal: `40/40 PASS`; deadline/status: PASS.
- Article `cases/case_2.xlsx`: `optimal`, `334.53 Mt`, `EUR 20,910,915,000`; observed drift отсутствует.
- Создан дополнительный независимый cross-test `magnitude × precision`: `audit_evidence/ccs_comb_001_reaudit_checks.py`.
- Обнаружен `CCS-COMB-002` HIGH. Минимальный case: 2 plants, horizon 1, flows `50000/50001 Mt/y`, limit `100000.99999999 Mt/y`. Oracle выбирает P2 (`50001 Mt`); production возвращает `numerical_error`. Storage mirror воспроизводится аналогично.
- Причина: `co2_constraint_scale=10` превращает gap `1e-8 Mt` в `1e-7` CBC units, что меньше `primalTolerance=1e-6`; post-solve check обнаруживает нарушение, но допустимый optimum не возвращается.
- Repeatability: capacity и storage counterexamples повторены по три раза; результат воспроизведён в `3/3` запусков каждого case.
- Counterexample: `audit_evidence/counterexamples/CCS-COMB-002.json`.
- Отчёт: `docs/audit/RE_AUDIT_REPORT_CCS_COMB_001.md`.
- Verdict: `REJECTED — CCS-COMB-002 HIGH`; production-код не изменялся.
- Final compile: PASS; isolated `pip check`: PASS.
- Production SHA-256 после re-audit: `optimizer.py = 3C1D44DF1A3E27E9A854C34721C8E715BEC1725061D8D56DB35629EE882C3CF6`; `models.py = 4C7224ADFD117F1BB734A5A3778540614702290D55647041B158E3199D06C00F`; `validation.py = 6DA5E5FDE3D46EF80BE6EA10929719B133E5C917215341E2B51B92E89AB73D84`.
- Evidence SHA-256: re-audit harness `B2AE03FEB072F2749D3C275BB4F788711224C009AA6A8F66C8EB8B9800A6D724`; counterexample `353EF7284D4D27602061C48E27BBA03790C440F248783E01903745CD0207CFE2`; report `E037935D1330EB7F8D08A5EC201E6A12B46C2FEEA12537F79872083B1BDAD4D1`.
- Временное clean-install окружение и его article output удалены после проверки; workspace caches не созданы.

## Independent re-audit CCS-COMB-002 — 2026-09-22

- Fresh isolated Python `3.12.14` environment создан из `requirements.txt`; `pip check`: PASS.
- Project suite: `53/53 PASS`.
- Исходный `CCS-COMB-002` capacity/storage reproducer: `2 PASS / 0 FAIL`; оба варианта повторены трижды, `3/3 PASS` каждый.
- Exact recovery подтверждён: по одному physical cover cut, итоговый status `optimal`; deadline-exhaustion branch не запускает новый CBC-вызов и не публикует invalid candidate как `optimal`.
- Неизменённый combinatorial harness: `473 PASS / 0 FAIL / 1 NOT_APPLICABLE`.
- Runtime: `69 PASS / 1 WARNING`; UI: `11/11 PASS`; adversarial: `7/7 PASS`; brute-force: `30/30 PASS`; exact-Decimal: `40/40 PASS`; deadline/status: PASS.
- Article `cases/case_2.xlsx`: `optimal`, `334.53 Mt`, `EUR 20,910,915,000`; observed drift отсутствует.
- Обнаружен новый `CCS-COMB-003` HIGH: Stage 2 может принять более дешёвый schedule с capture на `2e-8 Mt` ниже доказанного Stage 1 optimum. Exact post-check возвращает `numerical_error`, но recovery отсутствует, хотя допустимый unique optimum существует.
- Минимальный case: 2 plants, horizon 1, flows `50000` и `50000.00000002 Mt/y`, costs `10/20 EUR/t`, limit `100000.00000001 Mt`. Oracle выбирает P2; production Stage 1 находит P2, Stage 2 принимает P1 и завершает весь solve без solution.
- Capacity и storage mirrors независимо воспроизведены по три раза: `3/3 numerical_error` каждый.
- Причина: `co2_constraint_scale=10`, поэтому Stage 1 difference становится `2e-7` solver units, ниже `primalTolerance=1e-6`; physical cover loop не применим к schedule, который физически допустим, но нарушает lexicographic target.
- Independent harness: `audit_evidence/ccs_comb_002_reaudit_checks.py`; SHA-256 `405492BFBF7442E070BE922C18055B0A7D30AFEE468EA792DC4F0C168B4A0D60`.
- Counterexample: `audit_evidence/counterexamples/CCS-COMB-003.json`; SHA-256 `BE388D2D95E0678DB5E9C3EB78B2F28E7447640E28364F1310F2E55631B17B88`.
- Report: `docs/audit/RE_AUDIT_REPORT_CCS_COMB_002.md`; SHA-256 `493595548423D67E65A06D178B1E2B7A4E767F2FD1A213888AA3BCAC836A8911`.
- Production SHA-256 после проверки совпадает с началом re-audit: `optimizer.py = B8520E17BA91FDBF234288E881FAA60E0C2964D8543519931022BDC40C2F7E91`; `models.py = 4C7224ADFD117F1BB734A5A3778540614702290D55647041B158E3199D06C00F`; `validation.py = 6DA5E5FDE3D46EF80BE6EA10929719B133E5C917215341E2B51B92E89AB73D84`.
- Verdict: `REJECTED — CCS-COMB-003 HIGH`; production-код не изменялся.
- Final compile: PASS; isolated environment и созданный audit-run root `__pycache__` удалены после проверки. Вне существующей workspace `.venv` кэшей не осталось.

## Independent re-audit CCS-COMB-003 — 2026-09-22

- Fresh isolated Python `3.12.14` environment создан из `requirements.txt`; `pip check` и `compileall`: PASS.
- Project suite: `55/55 PASS`.
- Неизменённый `CCS-COMB-003` capacity/storage harness: `2 PASS / 0 FAIL`; оба variants повторены трижды, `3/3 PASS`.
- Предыдущий `CCS-COMB-002` harness: `2 PASS / 0 FAIL`.
- Независимый lexicographic deadline probe: PASS; после deficient Stage 2 candidate возвращён проверенный Stage 1 schedule со статусом `feasible_not_proven_optimal`, `solver_calls=2`, `lexicographic_target_cuts=1`, deadline exhausted, ложного `optimal` нет.
- Неизменённый combinatorial harness: `473 PASS / 0 FAIL / 1 NOT_APPLICABLE`.
- Runtime: `69 PASS / 1 WARNING`; UI: `11/11 PASS`; adversarial: `7/7 PASS`; brute-force: `30/30 PASS`; exact-Decimal: `40/40 PASS`; overall deadline/status: PASS.
- Real `200×50` timeout integration: PASS; controlled `no_solution`, без ложного `optimal`.
- Article `cases/case_2.xlsx`: `optimal`, `334.53 Mt`, `EUR 20,910,915,000`; observed drift отсутствует.
- Обнаружен новый `CCS-COMB-004` HIGH: tolerance-based exact comparison разрешает Stage 2 уменьшить доказанный Stage 1 capture и всё равно вернуть `optimal`.
- Минимальный case: horizon 1; P1 `50000.000000004 Mt/y` at `20 EUR/t`; P2 `50000 Mt/y` at `10 EUR/t`; limit `100000.000000002 Mt` или Mt/y. Exact oracle выбирает P1; production Stage 1 diagnostics содержит `50000.000000004 Mt`, но final solution выбирает P2 с `50000 Mt`.
- Причина: shortfall `4e-9 Mt` меньше `_co2_tolerance_decimal ≈ 5e-9 Mt` на масштабе `50000 Mt`; `target_violated=False`, recovery cut не добавляется, final message сообщает, что все три стадии доказаны optimal.
- Capacity и storage mirrors независимо воспроизведены по три раза: каждый `3/3` стабильно возвращает mathematically suboptimal `optimal`.
- Independent harness: `audit_evidence/ccs_comb_003_reaudit_checks.py`; SHA-256 `41EFC5FC03E28511AE8EF15B24F6BD37B6CC4EC2BEE02A07F5C7B65995D4440E`.
- Counterexample: `audit_evidence/counterexamples/CCS-COMB-004.json`; SHA-256 `9F6922ACC61FD1934AD213E42955B00C5C44727111954819352841960D71C55A`.
- Report: `docs/audit/RE_AUDIT_REPORT_CCS_COMB_003.md`; SHA-256 `208BA02D6B6E29E3B4B470D2CE5B488E30DA27E5B11BC48C2A381618595D1297`.
- Сохранённые артефакты предыдущего re-audit не изменены: harness `405492BFBF7442E070BE922C18055B0A7D30AFEE468EA792DC4F0C168B4A0D60`; counterexample `BE388D2D95E0678DB5E9C3EB78B2F28E7447640E28364F1310F2E55631B17B88`; report `493595548423D67E65A06D178B1E2B7A4E767F2FD1A213888AA3BCAC836A8911`.
- Production SHA-256 после проверки совпадает с началом re-audit: `optimizer.py = D4FCB1C5E47C895D37FD5D136FDE8F770FB64983813D8BDBA25BE9DCDB49DB57`; `models.py = 4C7224ADFD117F1BB734A5A3778540614702290D55647041B158E3199D06C00F`; `validation.py = 6DA5E5FDE3D46EF80BE6EA10929719B133E5C917215341E2B51B92E89AB73D84`.
- Source task SHA-256 сохранён: `D12334478480D39D285FDEB8BD4EEE196906872D5B73DAB63A2C05B3A82B46F1`.
- Verdict: `REJECTED — CCS-COMB-004 HIGH`; production-код не изменялся.
- Isolated environment, article output и созданный audit-run root `__pycache__` удалены после проверки; вне существующей workspace `.venv` новых cache directories не осталось.

## Independent re-audit CCS-COMB-004 — 2026-09-22

- Fresh isolated Python `3.12.14` environment создан из `requirements.txt`; `pip check` и `compileall`: PASS.
- Project suite: `55/55 PASS`.
- Сохранённый `CCS-COMB-004` harness: `3 PASS / 0 FAIL`; capacity/storage variants повторены по три раза, `3/3 PASS` каждый; `co2_tolerance_mt=0.0`.
- Предыдущие `CCS-COMB-003` и `CCS-COMB-002` harnesses: `2/2 PASS` каждый.
- Неизменённый combinatorial harness: `473 PASS / 0 FAIL / 1 NOT_APPLICABLE`.
- Runtime: `69 PASS / 1 WARNING`; UI: `11/11 PASS`; adversarial: `7/7 PASS`; brute-force: `30/30 PASS`; предыдущий exact-cost Decimal oracle: `40/40 PASS`; deadline/status: PASS.
- Новый independent harness `audit_evidence/ccs_comb_004_reaudit_checks.py` добавил threshold transition matrix, seeded exhaustive Decimal oracle, targeted repeatability и digitwise Stage 1 deadline probe.
- Transition matrix: `30 PASS / 2 FAIL` из 32. При magnitude `50000`, advantage `4e-8 Mt`, Higher-first и capacity/storage mirrors production выбирает Lower и помечает suboptimal result `optimal`; обратный input order проходит.
- Обнаружен `CCS-COMB-005` HIGH: exact unit `4e-8 Mt` выше вычисленного trigger `~1e-8 Mt`, поэтому Stage 1 использует scaled float objective и теряет положительное CO₂ advantage до формирования exact target Stage 2/3.
- `CCS-COMB-005` repeatability: capacity `3/3 FAIL`, storage `3/3 FAIL`; full input сохранён в `audit_evidence/counterexamples/CCS-COMB-005.json`.
- Seeded mixed oracle: `18 PASS / 6 FAIL` из 24; четыре false `infeasible`, два suboptimal `optimal`.
- Минимизирован отдельный digitwise case до 2 plants / horizon 3. Long-only schedule: `3000.000000192 Mt`, annual margin `2000.000000136 Mt/y`, storage margin `1000.000000008 Mt`; null schedule также допустим. Production выбирает digitwise path (`unit=1e-9 Mt`) и на первом CBC-вызове возвращает `infeasible`.
- Обнаружен `CCS-COMB-006` HIGH: false infeasible на digitwise Stage 1; repeatability `3/3 FAIL` в обоих input orders. Counterexample: `audit_evidence/counterexamples/CCS-COMB-006.json`.
- Digitwise deadline probe: PASS; после первого solve budget exhausted, новых вызовов нет, возвращён verified incumbent со статусом `feasible_not_proven_optimal`.
- Article `cases/case_2.xlsx`: `optimal`, `334.53 Mt`, `EUR 20,910,915,000`; observed drift отсутствует.
- Production-код не изменялся. Hashes после re-audit совпадают с baseline: `optimizer.py = BE8AA098326495CE2E8E5E58E14418097F31048035F4162BBB8EFCB70FC3395A`; `models.py = 4C7224ADFD117F1BB734A5A3778540614702290D55647041B158E3199D06C00F`; `validation.py = 6DA5E5FDE3D46EF80BE6EA10929719B133E5C917215341E2B51B92E89AB73D84`.
- Source task SHA-256: `D12334478480D39D285FDEB8BD4EEE196906872D5B73DAB63A2C05B3A82B46F1`.
- Evidence SHA-256: harness `445751B315633BF59DDF163E836ED1B5A18DBC98B3C200F422041C75DA195F83`; CCS-COMB-005 counterexample `3831AF8BAD67B1C3EDE448BFB596995A33D41D8FB68BAF5EF0FDFA57D5000AAE`; CCS-COMB-006 counterexample `3B0AEC22F5D4005D42BC7901642128895EC5D2FC7570A0BD2C66FBF0A21F94BE`; report `5749561976D906F571D86F806D44B1D8E7F75D9BECBBC5425B54F07E0BF9B6BE`.
- Verdict: `REJECTED — critical issues: CCS-COMB-005 HIGH, CCS-COMB-006 HIGH`.
- Временное isolated environment, article JSON и созданные audit-run caches вне существующей workspace `.venv` удалены; `.venv` не изменялся.

## Independent re-audit CCS-COMB-005 / CCS-COMB-006 — 2026-09-22

- Fresh isolated Python `3.12.14` environment создан из `requirements.txt`; `pip check` и clean source compile: PASS.
- Production baseline SHA-256: `optimizer.py = 96CC44BEEC0C3C484D1186CB836C524F991510147F8C48665BFE8FEAE8F41E76`; `models.py = 4C7224ADFD117F1BB734A5A3778540614702290D55647041B158E3199D06C00F`; `validation.py = 6DA5E5FDE3D46EF80BE6EA10929719B133E5C917215341E2B51B92E89AB73D84`.
- Сохранённые audit artifacts не изменены: `ccs_comb_004_reaudit_checks.py = 445751B315633BF59DDF163E836ED1B5A18DBC98B3C200F422041C75DA195F83`; `CCS-COMB-005.json = 3831AF8BAD67B1C3EDE448BFB596995A33D41D8FB68BAF5EF0FDFA57D5000AAE`; `CCS-COMB-006.json = 3B0AEC22F5D4005D42BC7901642128895EC5D2FC7570A0BD2C66FBF0A21F94BE`; prior report `5749561976D906F571D86F806D44B1D8E7F75D9BECBBC5425B54F07E0BF9B6BE`.
- Project suite: `56/56 PASS`.
- Неизменённый `CCS-COMB-005/006` independent harness: три полных запуска, `3/3 PASS`; threshold `32/32`, seeded oracle `24/24`, оба targeted counterexamples correct.
- Создан новый independent harness `audit_evidence/ccs_comb_005_006_reaudit_checks.py`.
- Exact cutoff: ровно `10,000` schedules — PASS через `exact_decimal_enumeration`, full lexicographic objective совпал с oracle.
- First above cutoff: `14,641` schedules — PASS через `digitwise_exact`.
- Digitwise capacity/storage conflict: forward/reverse по `16,807` schedules — `2/2 PASS`.
- Дополнительный randomized digitwise oracle: `12/12 PASS`, каждый case содержит `16,807` schedules; capture/cost/start-sum совпали exact.
- Decimal presolve boundaries: equality и `-1e-9 Mt` для capacity/storage — `4/4 PASS`.
- Неизменённый combinatorial harness: `473 PASS / 0 FAIL / 1 NOT_APPLICABLE`.
- Runtime: `69 PASS / 1 WARNING`; UI: `11/11 PASS`; adversarial: `7/7 PASS`; brute-force: `30/30 PASS`; exact-cost Decimal: `40/40 PASS`.
- Existing deadline/status harness: PASS. Real CBC `200×50`, `9,200` decisions, budget `0.8 s`: controlled `no_solution`, false `optimal` отсутствует.
- Article `cases/case_2.xlsx`: `optimal`, `334.53 Mt`, `EUR 20,910,915,000`; observed drift отсутствует.
- `CCS-COMB-005` и `CCS-COMB-006`: independently VERIFIED / FIXED.
- Обнаружен `CCS-COMB-007` MEDIUM: `_enumerate_exact_stage1` проверяет deadline только после полного `itertools.product`, поэтому pure-Python exhaustive branch превышает общий budget.
- CCS-COMB-007 real reproduction `3/3`: budget `0.4 s`, elapsed `0.752/0.754/0.730 s`, status консервативный `feasible_not_proven_optimal`, false `optimal` нет.
- Controlled instant-CBC reproduction: budget `0.1 s`, elapsed `0.625 s`; direct enumerator: deadline `0.001 s`, elapsed `0.578 s`. Process startup не объясняет overrun.
- New evidence SHA-256: harness `A226F3CC07C758928EBEABD51C50855763E11A9FE6E3E0F7A2F099DE98953911`; counterexample `2AE76DEE4A6B7D9B923A404DF9C67C00368BB7A13761D00536818635581BF899`; report `5C49FF32F932CAB446E41E7131D41869035FF719933602454AB2E405F65506C2`.
- Verdict: `ACCEPTED WITH MAJOR REMARKS — CCS-COMB-007 MEDIUM`; mathematical fixes accepted, full acceptance awaits enumeration deadline correction.
- Временное clean-install environment, article JSON и созданные audit-run caches вне существующей workspace `.venv` удалены; `.venv` не изменялся.

## Independent re-audit CCS-COMB-007 — 2026-09-23

- Production-код проверялся read-only. Baseline `optimizer.py = 69C51AFF4F0C725349EED50911A1212F15EFF63A6E3C3295215D715E2D69E14F`; `models.py` и `validation.py` сохранили прежние hashes.
- Неизменённые evidence подтверждены: `ccs_comb_005_006_reaudit_checks.py = A226F3CC07C758928EBEABD51C50855763E11A9FE6E3E0F7A2F099DE98953911`; `CCS-COMB-007.json = 2AE76DEE4A6B7D9B923A404DF9C67C00368BB7A13761D00536818635581BF899`; prior report `5C49FF32F932CAB446E41E7131D41869035FF719933602454AB2E405F65506C2`.
- Создан independent harness `audit_evidence/ccs_comb_007_reaudit_checks.py`: границы `63/64/65`, storage `continue`, capacity `break`, live/expired clock и public no-false-optimal — `10/10 PASS`.
- Unchanged deadline harness, три полных запуска: direct `0.015–0.016 s`, controlled `0.109–0.110 s`, real CBC `0.406–0.407 s`; все PASS, interruption status `feasible_not_proven_optimal`.
- Project suite `57/57 PASS`; combinatorial oracle `473 PASS / 0 FAIL / 1 NOT_APPLICABLE`; runtime `69 PASS / 1 WARNING`; UI `11/11 PASS`; adversarial `7/7`; brute-force `30/30`; exact-Decimal cost oracle `40/40`.
- Shared deadline/status harness PASS; real CBC `200×50`, `9,200` decisions returned controlled `no_solution` without false `optimal`.
- Article: `334.53 Mt`, `EUR 20,910,915,000`, `optimal`; numerical drift absent.
- Fresh Python `3.12.14` install, `pip check`, clean compile and Streamlit HTTP `200`: PASS.
- `CCS-COMB-007 MEDIUM`: independently VERIFIED / FIXED. New defects: 0.
- Native Word: NOT TESTED; export code outside this change. Known warning: arbitrary identity among symmetric mathematical optima.
- Verdict: `ACCEPTED` for combinatorial mathematical-model validation.
- Full report: `docs/audit/RE_AUDIT_REPORT_CCS_COMB_007.md`.
