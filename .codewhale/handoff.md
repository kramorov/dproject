# Handoff — 2026-12-23 (актуальный срез)

Канон данных — `db.sqlite3`. Документы: `AGENTS.md` (постоянные правила),
`derivation-rules.md`, `SESSION.md` (с 2026-12-03; ноябрьские сессии —
`SESSION_ARCHIVE.md`). Хэндофф обновляется по запросу «подготовь хэндофф».

## Последняя сессия — 2026-12-23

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
- **`ai/ai`** — не нашего производства, не трогать.
