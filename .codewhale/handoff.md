# Handoff — 2026-12-24 (актуальный срез)

Канон данных — `db.sqlite3`. Документы: `AGENTS.md` (постоянные правила),
`derivation-rules.md`, `SESSION.md` (с 2026-12-03; ноябрьские сессии —
`SESSION_ARCHIVE.md`). Хэндофф обновляется по запросу «подготовь хэндофф».

## Последняя сессия — 2026-12-24

### Единая семантика сравнения и рейтинг (`configurator/services/matching.py`)

- Новый сервис `configurator/services/matching.py` — единая семантика «требование vs факт»
  и рейтинг кандидатов:
  - `MatchResult(assessment, reason, margin, margin_kind, penalty, fit)`;
  - `numeric_match` (температура/числа, `margin=запас`, `°C`), `ip_match` (`ip_rank`, `IP-ранг`),
    `material_match` (`MATERIAL_RANKS`/алиасы, `шкала материалов`), `evaluate_filter`
    (EXACT/THREAD/FUNCTION/EXD/BOOLEAN/CONTAINS + `parameter_rule_code` ip/exd/temp для
    каталогов вроде cable_glands), `exd_margin` (рейтинг группы + температурного класса);
  - рейтинг: `score_candidate`, `rank_items`, `rank_model_items` — «минимальное отклонение»
    (как DA-привод), ties сохраняют исходный порядок; `_ranking_queryset`/`_path_kind` —
    select_related/prefetch_related по `_meta`, кэши `exd_cache`/`ip_cache` (N+1 убран);
  - задел под вариант C: `weights` в `score_candidate`/`rank_items` + `rule_weights(et)`
    (читает `ParameterRule.priority`); по умолчанию веса единичные.
  - `torque_score_sr`/`torque_score_da` — логика `TorqueSelectorService` перенесена
    дословно; `pneumatic_actuators/services/torque_selector.py::calculate_score_sr/da`
    делегируют в matching. Формулы и словари ответа не менялись.
- `configurator/services/compliance.py`: локальные копии `MATERIAL_RANKS`/`_eval_*`
  заменены обёртками над `matching`; generic- и PA-строки отдают `margin`/`margin_kind`;
  PA-оценка переведена на `MatchResult` (`_pa_match`/`_pa_match_exd`/`_pa_match_torque`);
  удалены мёртвые `_evaluate`/`_eval_ip`/`_to_bool` и лишние импорты. Exd-compatible
  штраф не ниже 0.25 (`fit < 1.0`, не путается с exact).
- `configurator/services/filter_engine.py`: удалён мёртвый блок
  `_load_bindings/_relax_soft_params/_get_relaxed_values/_score_and_sort/_
  score_torque_proximity/_calculate_deviation`; после `apply_filters_and_split`
  кандидаты и `compatible_candidates` ранжируются `rank_model_items` (`match_penalty`,
  `match_fit` в карточке кандидата); ошибка ранжирования логируется с `exc_info=True`.
- Тесты: `configurator/tests/test_matching.py` (16 тестов: numeric/IP/материал,
  паритет `TorqueSelectorService` с matching, сортировка, веса, missing object → в конец,
  Exd-compatible penalty>0, fit_score) — подключён в `runtests.py`.
- Проверено: `python manage.py check` — no issues; `python configurator/tests/runtests.py` —
  84 OK; смоук сборки 549: строки compliance с `margin`/`margin_kind` (generic и PA),
  кандидаты 5273 — `match_penalty`/`match_fit`. Не закоммичено (коммит — пользователь).
- Решения: вариант B с оглядкой на C; пневмоприводы — только перенос в matching без
  изменения логики; для всех остальных «чем ближе к требованию, тем выше».

### Переопределение требований + «Из параметров {артикул}» + карточка анализа

- `frontend/src/pages/ComplexSelectionPage.vue`: числовые фильтры (`isNumeric`:
  `temp_min/temp_max/work_temp_*`, `gte/lte/min/max`) рендерятся `<input type="number">`
  раньше ветки `<select>` — можно ввести любое значение поверх глобального;
  `onFieldChange` для числовых пишет `Number(raw)` в `own_requirements`.
- Бейдж карточки анализа: `complianceStatusLabel(comp)` через `t()`
  (`selected` → «Выбран {code}», `pending` → «Не выбрано»,
  `requirements_filled` → «Требования заданы», `skipped` → «Пропущено»).
  Ключи `compliance.status.*` добавлены в ru/en/cn.
- `ComplexSelectionPage.vue::onFieldChange`: возврат к авто-значению
  (глобальное/каскад) сбрасывает own — при уже заданном own берётся
  значение по `field.global_key` (раньше own=-50 оставался own).
- `configurator/services/provenance.py`: в descriptor derivation добавлен
  `parent_code` (`_parent_product_code(parent)` — `selected_sku.code` или
  `selected_product_specs.code`).
- `configurator/services/compliance.py`: `_source_label(source, detail)` —
  для `derivation` с `parent_code` → «Из параметров {артикул}»; fallback
  `SOURCE_LABELS['derivation']` = «Из параметров родителя».
- `configurator/api/views.py::ComponentRequirementsView.patch`: сброс
  `own_requirements` возвращает `status='pending'` (если был `requirements_filled`).
- Тесты: `SourceLabelTest` (3) в `test_compliance.py`, подключён в `runtests.py`.
- Проверено: `python manage.py check` — OK; `SourceLabelTest` — 3 OK;
  полный `configurator/tests/runtests.py` до включения нового класса — 65 OK
  (skipped=1), после включения класса отдельным прогоном — 3 OK;
  `cd frontend && npm run build` — собрано; браузерный смоук 549:
  числовые поля `<input type=number>`, override `-35`/`-45` сохранён в own,
  в таблице «Из параметров SV-A-P521-FG12P2-T53-C3H-24VDC-Exia»,
  бейджи «Выбран …» / «Не выбрано». Тестовые компоненты 5280/5281/5283
  возвращены в `pending`/`own={}`.
- Не менялось: `ClimateFilter.vue` — блокировка ручных температур в глобальных
  требований при выбранных зоне+размещении признана правильной (решение пользователя
  2026-12-24): вниз пробрасываются только числовые значения (явно или из климата),
  а в фильтрах компонентов температура — числовой ввод.

## Предыдущая сессия — 2026-12-23

### Сборки: удаление, вкладки, «Анализ соответствия», «Расчет цены», «Формирование КП»

- `/admin/assemblies`: чекбокс «Удалить», «Выбрать все», «Удалить выбранные»
  (`frontend/src/apps/assemblies/App.vue`, `api.js`).
- Бэкенд: `assemblies/services/delete.py::delete_assemblies(ids)`;
  `DELETE /api/configurator/assemblies/{id}/` и `POST /api/configurator/assemblies/bulk-delete/`
  — оба с `SystemObjectPermission` (`configurator.rules`/`edit`), аноним → 403.
- `ComplexSelectionPage.vue`: вкладки «Сборка» / «Анализ соответствия» / «Расчет цены» /«Формирование КП»
  (`activeTab`), дерево слева остаётся.
- `GET /api/configurator/assemblies/{id}/compliance/` (`configurator/services/compliance.py`):
  таблица «Требование / Откуда пришло / Значение в фильтре / Значение выбранного
  параметра / Оценка» по каждому активному компоненту. Источник — provenance
  (`own`/`global`/`derivation`), пустые фильтры отброшены. Оценка — по типам
  `FilterDefinition`; материалы — шкала `MATERIAL_RANKS` (справочник по
  `fd.source_model`, алиасы `BR/NI/SS`); PA — отдельная ветка `_pa_rows`
  (torque из `BodyThrustTorqueTable`, Exd по списку id + `exd_exact_id`).
  Кэш provenance/options на сборку; публичные helper'ы `build_filter_params`,
  `is_empty_filter_param`, `FilterDefinition.get_nested_attr/get_m2m_ids`.
- `GET /api/configurator/assemblies/{id}/price/` (`assemblies/services/price.py`):
  строки/цены/суммы/итог/`missing_prices`.
- Тесты: `configurator/tests/test_compliance.py` (8 тестов), подключён в `runtests.py`.
- Исправления после ревью: материал КВ по `source_model`; PA-ветка; права на удаление;
  fallback `THREAD/FUNCTION` через lookup; `*_exact` для Exd; кэш; single-вызов
  `_get_selected_object`; `unknown`-источник и несравнимые типы; перезагрузка цены при
  переключении вкладки; убраны приватные вызовы.
- Проверено: `python configurator/tests/runtests.py` — 65 OK (skipped=1);
  `python manage.py check` — OK; SFC-компиляция Vue — без ошибок.
- Не проверено/не сделано: `npm run build` падает из-за отсутствующего
  `frontend/node_modules/dompurify`; шкала материалов — эвристика (доменное решение
  «лучше» зависит от условий).

### Дизайн: результаты подбора не храним в БД

- `ComponentRequirement.filter_results` удалён (модель, сериализатор, админка,
  cascade, fork) + миграция `assemblies/0009_remove_componentrequirement_filter_results`
  (сброс `status='filtered'` → `pending`/`requirements_filled`, затем RemoveField).
- `filter_engine.filter_by_requirements` возвращает dict, статус и БД не меняет.
- Фронт: `filterResults` — только в памяти страницы (`ComplexSelectionPage.vue`,
  `ConfiguratorPaKitPage.vue`); кандидаты заполняются кнопкой «Подобрать».
- Убран мёртвый статус `filtered` в UI (бейдж «кандидаты», CSS `.badge-filtered`,
  `.status-dot.filtered`). `STATUS_CHOICES` в модели оставлен как легаси.

### Ревью-заметки 1–6 и исправления после ревью

- `select_product` для PA: подсказки `model_line_id`/`actuator_variety` (у одного
  body несколько активных MLI: 120 из 172) — раньше `.first()` был недетерминирован.
  `ComponentSelectView` принимает подсказки опционально; фронт передаёт их из
  карточки; `isCandidateSelected` сравнивает ещё variety/model_line.
- `ConfiguratorPaKitPage.vue`: отметка «Выбран» теперь по `selected_product_specs`
  (поля `selected_product_id` в модели нет, после refresh терялось).
- Контракт `/filter/` у PA выровнен с generic-веткой (exact_count, compatible_count,
  split_filter, split_value, filters_applied, param_sources).
- Миграция 0009: обратная операция намеренно lossy — зафиксировано комментарием.
- Документация синхронизирована: `SESSION.md`, `derivation-rules.md`, `assy.md`,
  `configurator.md`, `exd-option.md`.
- Ранее в сессии: `globalSyncSeq` (гонка PATCH глобалов), `fieldOptions` массив
  exd_id → сброс own-переопределения, `is_not_set` в help_text, комментарии
  THREAD/FUNCTION и legacy `filter_by_params`, +2 теста split-приоритета.
- Карточки кандидатов: `EngineerProductCard` режим `selectable` («Выбрать»/«Выбрано»),
  ширина контейнера комплексного подбора 1514px / `.main` 1600px.

### Проверено в сессии

- `python configurator/tests/runtests.py` — 57 OK (skipped=1).
- `FilterEngineTest` — 9 OK (skipped=1).
- `python manage.py check` — no issues.
- `cd frontend && npm run build` — собрано.
- Smoke на копии БД: PA-кандидаты с `model_line_id`/`variety`, выбор по подсказке
  дал `DA`/`AIR DA/SR` (body 8, 4 активных MLI).
- НЕ выполнено: браузерный UI-смоук (Playwright).

## Предыдущие сессии (кратко)

### 2026-12-22

- Derivation Rules: оператор `is_not_set`, попап-хелпер, копирование правил.
- `/selector/complex`: проброс глобальных требований в форму компонента
  (ответ PATCH применяется к assembly + `_syncSelectedComponent`).
- Тестовый аккаунт `test100500/123456` (локально; см. `AGENTS.md` §7).
- exact/compatible split: приоритет THREAD/FUNCTION над числовыми фильтрами
  (`smart_catalog_mixin.py`); батчинг/fetchSeq в `useCatalog.js`.

### 2026-12-21

- Пагинация отключена для редактора DerivationRule/ETP; пересчёт каскада при
  PATCH `global_requirements`.
- Provenance требований (`requirement_sources`) — на лету, `ProvenanceTest`.
- Компактная карточка DerivationRule + `sorting_order` (миграция 0028).
- План сценарной модели глобальных требований — `derivation-rules.md` §21.

## Открытые задачи

- **Глушители не подбираются** — данные каталога: все резьбы G (под NPT 1/4"
  нет), `temp_min` только -40/-20 при глобальном -60. Пользователь добавит
  NPT-глушители / расширит температуру.
- **UI-смоук в браузере** (Playwright, `test100500/123456`) по карточкам,
  выбору кандидата и взрывозащите — не выполнен.
- **Сценарная модель глобальных требований** — план `derivation-rules.md` §21,
  обсудить отдельно.
- **Правила 29/70** (оба ставят `pipe_material_id="4"`): пересечение — доменное
  решение. 62 и 32/33 деактивированы. 70 не видно в дереве редактора
  (пустой `source_product_field`).
- **`recompute_all_derivations`** сбрасывает выбор потомка при изменении
  `cascade_params` — поведение намеренное, покрыто `RecomputeDerivationsTest`.
- **Старые бандлы в `staticfiles/assets`** (tracked, от 08.10.2026) всё ещё
  содержат удалённый бейдж `badge-filtered`; пересобрать `collectstatic` при
  необходимости (в `frontend/dist` актуальные).
- **`db.sqlite3` не коммитить** (локальный тестовый аккаунт и правки данных).
- **`dompurify` не установлен** в `frontend/node_modules` — `npm run build` падает
  на `ComplexSelectionPage.vue`; установить пакет и пересобрать.
- **Шкала материалов** (`MATERIAL_RANKS` в `configurator/services/matching.py`) — эвристика;
  вынести в правила сравнения, если потребуется учитывать условия эксплуатации.
- **Рейтинг кандидатов**: `match_penalty`/`match_fit` и `margin`/`margin_kind` отдаются API;
  `margin`/`margin_kind` выведены в таблице «Анализ соответствия» отдельной колонкой
  «Запас» (`complianceMargin(row)`); `match_penalty`/`match_fit` в карточках кандидатов
  пока не отображаются; `ParameterRule.priority` (`rule_weights`) — задел C,
  не подключён по умолчанию.
- **`ai/ai`** — не нашего производства, не трогать.
