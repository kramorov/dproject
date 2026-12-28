# Handoff — 2026-12-28 (актуальный срез)

Канон данных — `db.sqlite3`. Документы: `AGENTS.md` (постоянные правила),
`derivation-rules.md`, `SESSION.md` (с 2026-12-03; ноябрьские сессии —
`SESSION_ARCHIVE.md`), `assy.md`, `configurator.md`. Хэндофф обновляется
по запросу «подготовь хэндофф».

- **State:** всё за сессию 2026-12-28 сделано, проверено локально и закоммичено:
  ветка `office-work`, коммит «калькуляция цены: ручные строки, комментарий,
  курсы, цена для КП» (16 файлов). Не коммитились (не наши/служебные): `db.sqlite3`,
  `tasks-2026-12-28.txt` и удалённые пользователем `tasks-2026-12-21..24.txt`,
  `session_202605*.json`. В коммит вошли:
  `assemblies/models/price_calculation.py`, `assemblies/services/price.py`,
  `assemblies/migrations/0011_price_calculation_document.py` (новый),
  `assemblies/migrations/0012_backfill_price_calculation_item_source.py` (новый),
  `configurator/api/views.py`, `configurator/urls.py`,
  `configurator/tests/test_compliance.py`, `core/permissions.py`,
  `project_customers/tests/test_access.py`,
  `frontend/src/apps/assemblies/api.js`,
  `frontend/src/apps/assemblies/components/PriceCalculationPanel.vue`,
  `price/services/complex_document.py`, документы (`SESSION.md`, `assy.md`,
  `configurator.md`, `.codewhale/handoff.md`).
- **Не коммитить:** `db.sqlite3`, `package.json`, `package-lock.json`,
  `tasks-2026-12-28.txt` (и удалённые `tasks-2026-12-21..24.txt`,
  `session_202605*.json` — это не наша правка).

## Сессия 2026-12-28 — «Калькуляция цены»

### Модель и миграция
- `assemblies.PriceCalculation` = «Калькуляция цены»: `document_date`, `comment`,
  `cb_rates` (исходный снимок ЦБ), `exchange_rates` (действующие курсы),
  `quote_price` («Цена для КП», `None` = равна итогу).
- `assemblies.PriceCalculationItem`: `kind` (`sku`/`text`), `is_manual`
  (удалять можно только ручные строки), `base_price`/`base_currency`
  (справочная цена из БД в валюте источника), `price_source`
  (`db`/`calculator`/`manual`).
- Миграция `assemblies/0011_price_calculation_document.py` применена к локальной БД.

### Сервис `assemblies/services/price.py`
- `apply_rate_change(rates, code, new_rate)` — пересчёт кросс-курсов остальных валют
  пропорционально изменённой (RUB = 1); `normalize_rates`, `rates_are_manual`,
  `lookup_prices`.
- `build_assembly_price`: `document_date`, `comment`, `rates`, `cb_rates`,
  `rates_manual`, `quote_price`, `quote_price_effective`; строки сохраняют
  `kind`/`is_manual`/`base_price`/`base_currency_*`/`price_source`.
- `save_price_calculation`:
  - строки сборки (`is_manual=False`) удалить нельзя → `ValueError`;
  - ручные строки и текст можно удалять; текстовая строка требует наименование;
  - дата калькуляции фиксирует снимок ЦБ (`rates_date`, `cb_rates`);
  - `rates`: полный набор валют — абсолютные значения, частичный — ручные через
    `apply_rate_change`;
  - по действующим курсам пересчитываются строки `db` (`base_price` → валюта КП) и
    `calculator` (`supplier_price` → наценка → валюта КП); ручные (`manual`) — нет;
  - сохраняются калькулятор, скидка, `quote_price`, `comment`.
- `_calculation_list`: дата, комментарий, итог, `quote_price`.

### API и документ установки цен
- `GET /api/configurator/assemblies/{id}/price/sku-search/?q=&currency_id=&price_variety_id=[&calculation_id=]`
  (`AssemblyPriceSkuSearchView`; права «любое из»: `configurator.rules:view` / `admin.prices:view`;
  с `calculation_id` справочная цена считается по курсам калькуляции, иначе — по курсам БД).
- Права цепочки: `price-calculations/` и `price-document/` — «любое из»
  (`configurator.rules:edit` / `admin.prices:edit`) через `SystemObjectPermission.required_objects`.
  POST `price-calculations/` возвращает `201` при создании и `200` при обновлении.
- `price/services/complex_document.py`: `build_document_from_assembly` с `calculation_id`
  строит документ из снимка калькуляции (цены, валюта, вид цены, курсы); текстовые
  строки пропускаются; пустой состав (нет SKU-строк с ценой) → `ValueError` (400).

### Фронт
- `PriceCalculationPanel.vue`: добавление SKU (поиск) и текстовых строк; удаление только
  ручных строк; «Цена из БД» в валюте источника + ₽; источник цены; редактируемые курсы
  с пропорциональным пересчётом и «Сбросить к ЦБ»; «Комментарий»; дата калькуляции;
  «Цена для КП»; «Итого расчётное»; при формировании документа калькуляция сохраняется.
- `assemblies/api.js`: `priceSkuSearch(id, params)`.

### Проверено (2026-12-28)
- `python manage.py check` — no issues; `makemigrations --check --dry-run` — No changes.
- `python configurator/tests/runtests.py` — 122 OK (skipped=1), EXIT=0.
- `python assemblies/tests/runtests.py` — 27 OK, EXIT=0.
- `SystemObjectPermissionTests` (project_customers) — 8 OK (на копии БД).
- `cd frontend; npm run build` — ✓ built, EXIT=0.
- Миграции `assemblies/0011_price_calculation_document` и
  `assemblies/0012_backfill_price_calculation_item_source` применены к локальной `db.sqlite3`
  (0012: 4 старые строки получили `base_price`/`base_currency`/`price_source='db'`).

### Ревью 2026-12-28 — исправлено
- `save_price_calculation`: защита строк сборки на первом сохранении (`is_new` вместо `calc is None`);
  `is_manual` вычисляется только сервером (клиентский флаг игнорируется).
- Валидация границ `DecimalField`: `quote_price` (`MAX_QUOTE_PRICE`), цены/суммы строк
  (`MAX_ROW_MONEY`), `base_price_rub` — `ValueError` → 400.
- `build_document_from_assembly`: пустой состав → `ValueError`.
- `core/permissions.py`: `SystemObjectPermission` поддерживает `required_objects` («любое из»).
- `sku-search`: `calculation_id` → курсы калькуляции; фронт передаёт `calculation_id`,
  если калькуляция сохранена; в `PriceCalculationPanel.vue` убран лишний тернарник
  `price_source`, у `quote_price` добавлен `max`.

## Открытые задачи
- **Отдельная задача:** форма КП с «Ценой для КП» (сейчас КП строится по
  `build_assembly_price`, 8 колонок).
- **`db.sqlite3`** — не коммитится (локальная БД с применёнными 0011/0012).
- **UI-смоук в браузере** (Playwright, `test100500/123456`, `/selector/complex/549`) — **выполнен**:
  вкладка «Расчет цены» открывается; добавление SKU-строки (поиск `GAS-15`, ручная метка,
  «Цена из БД» 5,50 USD → 450,47 ₽), текстовой строки (1 500 ₽), калькулятор
  (100 ₽ + 15% → 115 ₽); сохранение калькуляции (#4, комментарий, имя, дата),
  переоткрытие из «Сохранённой калькуляции» — всё восстановилось; ручной курс USD 100 →
  EUR 106.95 / CNY 14.94, строки `db` пересчитались (3 028 ₽, 550 ₽), `calculator` и
  текст не тронуты. Тестовая калькуляция #4 и её 6 строк после смоука удалены из
  локальной БД. Консоль браузера после перезагрузки — 0 ошибок.
- **Форма КП** с «Ценой для КП» (сейчас КП строится по `build_assembly_price`,
  8 колонок) — отдельная задача, согласовано.
- **Вкладка «Установка цен»** — создания документа «с нуля» нет (только из расчёта).
- **`dompurify`**: зависимость в корневом `package.json`, локально в
  `frontend/node_modules` отсутствует; `npm run build` проходит.
- **Глушители не подбираются** (данные каталога: G-резьбы, temp_min −40/−20 при −60).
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
- 2026-12-27: расчёт цены сборки, калькулятор, скидки/валюта; КП по расчёту;
  комплексный документ установки цен `ComplexPriceDocument` («Записать»/«Провести»/
  «Отменить проведение»/«Удалить»), срез `PriceHistory.is_current`, вкладка «Установка цен».
- 2026-12-24: `configurator/services/matching.py` (единая семантика сравнения, рейтинг
  кандидатов), `compliance.py`/`filter_engine.py` на matching, provenance `parent_code`,
  числовые фильтры в UI, бейджи статусов.
- 2026-12-23: удаление сборок, вкладки окна сборки, «Анализ соответствия», «Расчет цены»
  (база), дизайн «результаты подбора не в БД», «Каталог цен»/`price-catalog`.
- 2026-12-22: Derivation Rules `is_not_set`, exact/compatible split, `test100500`.
- 2026-12-21: Provenance требований, компактная карточка DerivationRule, план сценариев.
