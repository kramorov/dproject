# Handoff — 2026-12-27 (актуальный срез)

Канон данных — `db.sqlite3`. Документы: `AGENTS.md` (постоянные правила),
`derivation-rules.md`, `SESSION.md` (с 2026-12-03; ноябрьские сессии —
`SESSION_ARCHIVE.md`), `assy.md`, `configurator.md`. Хэндофф обновляется
по запросу «подготовь хэндофф».

- **State:** всё за сессию 2026-12-27 сделано и проверено локально, НЕ закоммичено
  (коммит — пользователь): 24 modified + 9 untracked (33), ветка `office-work`, HEAD `5f6968e`.
  В число modified входят документы: `.codewhale/handoff.md`, `SESSION.md`, `assy.md`,
  `configurator.md`.
- **Не коммитить:** `db.sqlite3`, `package.json`, `package-lock.json`, `tasks-2026-12-24.txt`.

## Сессия 2026-12-27 — расчёт цены, документы установки цен

### «Расчет цены» сборки (вкладка `/selector/complex/{id}`)
- Модели `assemblies.PriceCalculation` / `PriceCalculationItem`
  (`assemblies/models/price_calculation.py`, миграция `assemblies/0010_price_calculation.py`).
- `assemblies/services/price.py`:
  - `build_assembly_price` — все выбранные позиции в таблице (даже без цены в БД,
    `missing_prices` только считает); «цена из БД» → валюта КП по курсу ЦБ;
  - редактируемые кол-во / «Цена без скидки» / «Скидка/наценка» (2 целых + 3 дробных
    знака, макс ±99.999; «+» скидка, «−» наценка); «Цена» = без скидки × (1 − скидка/100);
  - `save_price_calculation`, `compute_price_no_discount` (калькулятор: валюта
    поставщика → RUB → наценка → валюта КП), `apply_prices_to_db` (розница `rrp-with-vat`
    в валюте КП + RUB, себестоимость `sc-with-vat` в валюте поставщика);
  - `get_latest_rates(date=None)` — свежая дата каждой валюты отдельно, `nominal` учтён.
- API `configurator`: `GET /assemblies/{id}/price/`, `POST/DELETE .../price-calculations/`,
  `POST .../price/apply/` (`admin.prices/edit`), `GET .../quotation/?calculation_id=`.
- КП: `commercial/services/assembly_quotation.py` — 8 колонок, скидка, валюта.
- Фронт: `frontend/src/apps/assemblies/components/PriceCalculationPanel.vue`
  (`<script setup>`), `ComplexSelectionPage.vue`, `apps/assemblies/api.js`.

### Документ установки цен (2026-12-27, часть 2–3)
- `ComplexPriceDocument` + `ComplexPriceDocumentItem`
  (`price/models/complex_price_document.py`, `NUMERATOR_PREFIX='ЦЕНА-К'`, миграции
  `price/0015_complex_price_document.py`, `price/0016_complex_price_item_unique.py`).
  Строки: SKU × тип цены × валюта × цена, сортировка SKU → тип цены → валюта;
  `UniqueConstraint(document, sku, price_variety, currency, condition=is_active=True)`.
  Привязка к сборке и расчёту — `SET_NULL` (документ переживает удаление сборки).
- `price/services/complex_document.py`: `build_document_from_assembly` (розница в валюте
  КП + RUB-дубль; себестоимость в валюте поставщика; снимок курсов ЦБ),
  `save_document` («Записать», без PriceHistory), `post_document` («Провести»),
  `unpost_document`, `serialize_document`, `document_list` (поиск по имени и коду),
  валидации (дубликат тройки, пустое имя, дата, существование SKU/вида/валюты).
- `ComplexPriceDocument.register_changes/unregister_changes` + старый
  `PriceDocument` (учёт валюты и семантика дат): деактивация `is_current` по тройке
  sku × вид цены × валюта; документ задним числом не перекрывает более свежую цену
  (пишется в историю `is_current=False`); отмена восстанавливает последнюю активную
  цену, только если нет другой актуальной.
- `PriceHistory`: FK `source_complex_document` (SET_NULL), комментарии — одна актуальная
  цена на товар × вид цены × валюта. `PriceSnapshotView._latest`: свежесть даты выше
  приоритета RUB (`-price_date`, `_rub_priority`, `-id`).
- API: `POST /api/configurator/assemblies/{id}/price-document/` (сформировать),
  `GET/PUT/DELETE /api/admin/prices/complex-documents/{id}/`, `POST .../post/`,
  `POST .../unpost/`, `GET .../complex-documents/?assembly_id=&status=&search=`,
  `GET .../complex-documents/sku-search/?q=`; права `admin.prices` view/edit
  (`price/views/complex_document.py`, `price/urls.py`).
- Фронт: `apps/assemblies/components/ComplexPriceDocumentEditor.vue` (шапка, строки,
  добавление/удаление, dirty-подтверждение закрытия, «Записать»/«Провести»/«Отменить
  проведение»/«Удалить»); `PriceCalculationPanel.vue` — кнопка «Сформировать документ
  установки цен», чипы документов по сборке, перезагрузка расчёта после проведения.
- Админка цен (`frontend/src/apps/price-catalog`): табы «Каталог цен», «Документы цен»
  (старый PriceDocument), «Установка цен» (новый `ComplexDocumentJournal.vue` +
  `ComplexPriceDocumentEditor`), «Конфигуратор цен ЭП»; методы
  `complexDocuments/complexDocument/saveComplexDocument/postComplexDocument/
  unpostComplexDocument/deleteComplexDocument/complexSkuSearch` в `api.js`.

## Проверено (2026-12-27)
- `python manage.py check` — no issues; `makemigrations --check --dry-run` — No changes.
- `python configurator/tests/runtests.py` — 110 OK (skipped=1), EXIT=0.
- `python assemblies/tests/runtests.py` — 27 OK, EXIT=0.
- `cd frontend; npm run build` — ✓ built, EXIT=0.
- Миграции `assemblies/0010`, `price/0015`, `price/0016` применены к локальной `db.sqlite3`.

## Открытые задачи
- **Коммит** всей сессии 2026-12-27 (файлы перечислены в `git status`); не коммитить
  `db.sqlite3`, `package*.json`, `tasks-2026-12-24.txt`.
- **Миграции при выкладке:** `price/0015` зависит от `assemblies/0010` (обе
  некоммичены) — применять вместе.
- **Вкладка «Установка цен»** — только журнал + редактирование; создания документа
  «с нуля» нет (документы формируются из расчёта сборки).
- **UI-смоук в браузере** (Playwright, `test100500/123456`) по калькулятору цены,
  документу установки цен и вкладке «Установка цен» — не выполнен.
- **`dompurify`**: в корневом `package.json` добавлена зависимость `^3.5.2`;
  `frontend/node_modules/dompurify` отсутствует локально, но `npm run build`
  проходит (проверить при чистой установке).
- **Глушители не подбираются** (данные каталога: G-резьбы, temp_min −40/−20 при −60) —
  пользователь расширит данные.
- **Сценарная модель глобальных требований** — план `derivation-rules.md` §21.
- **Правила 29/70** (оба ставят `pipe_material_id="4"`), 62 и 32/33 деактивированы,
  70 не видно в дереве редактора — доменное решение.
- **Шкала материалов** (`MATERIAL_RANKS` в `configurator/services/matching.py`) — эвристика.
- **`match_penalty`/`match_fit`** в карточках кандидатов не отображаются;
  `ParameterRule.priority` (`rule_weights`) — задел, не подключён.
- **Старые бандлы в `staticfiles/assets`** (tracked, 08.10.2026) — пересобрать
  `collectstatic` при необходимости.
- **`ai/ai`** — не нашего производства, не трогать.

## Предыдущие сессии (кратко)
- 2026-12-24: `configurator/services/matching.py` (единая семантика сравнения, рейтинг
  кандидатов), `compliance.py`/`filter_engine.py` на matching, provenance `parent_code`,
  числовые фильтры в UI, бейджи статусов.
- 2026-12-23: удаление сборок, вкладки окна сборки, «Анализ соответствия», «Расчет цены»
  (база), дизайн «результаты подбора не в БД», «Каталог цен»/`price-catalog`.
- 2026-12-22: Derivation Rules `is_not_set`, exact/compatible split, `test100500`.
- 2026-12-21: Provenance требований, компактная карточка DerivationRule, план сценариев.
