# Handoff — 2026-12-28 (актуальный срез)

Канон данных — `db.sqlite3`. Документы: `AGENTS.md` (постоянные правила),
`derivation-rules.md`, `SESSION.md` (с 2026-12-03; ноябрьские сессии —
`SESSION_ARCHIVE.md`), `assy.md`, `configurator.md`. Хэндофф обновляется
по запросу «подготовь хэндофф».

- **State:** за сессию 2026-12-28 сделано и проверено локально:
  - часть 1 «Калькуляция цены» — закоммичена ранее (коммит `1a9d1e26`, 16 файлов);
  - часть 2 «Срок изготовления, скрытие артикула/бренда, предпросмотр КП» + правки
    по ревью — **НЕ закоммичено** (коммит — по команде пользователя),
    ветка `office-work`. Изменены: `assemblies/models/price_calculation.py`,
    `assemblies/services/price.py`, `commercial/services/numbering.py`,
    `configurator/api/views.py`, `configurator/urls.py`,
    `configurator/tests/test_compliance.py`, `frontend/src/apps/assemblies/api.js`,
    `frontend/src/apps/assemblies/components/PriceCalculationPanel.vue`,
    `frontend/src/pages/ComplexSelectionPage.vue`, документы (`SESSION.md`,
    `assy.md`, `configurator.md`, `.codewhale/handoff.md`).
    Новые файлы: `assemblies/migrations/0013_pricecalculationitem_hide_article_brand_and_more.py`
    (применена к локальной БД), `commercial/services/assembly_quotation_preview.py`,
    `frontend/src/apps/assemblies/components/QuotationPreviewModal.vue`.
- **Сессия 2026-12-29 (не закоммичено):** «Анализ соответствия» — убраны узлы-контейнеры
  (`accessory_meta.kind='slot'` и родители без собственного выбора) из
  `build_assembly_compliance` (`configurator/services/compliance.py`); это же убирает
  дубли в предпросмотре КП. + тест `test_container_nodes_skipped_in_compliance`;
  `configurator/tests/runtests.py` — 133 OK (skipped=1).
- **Сессия 2026-12-29 (часть 2, не закоммичено):** флаги КП на строке калькуляции —
  `hide_in_quotation`, `hide_article_in_quotation`, `hide_brand_in_quotation`
  (миграция `assemblies/0014`, применена к локальной БД); чек-боксы строкой «Для КП:»
  в `PriceCalculationPanel.vue`; КП (preview + .docx) учитывает флаги.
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
- **Отдельная задача:** форма КП с «Ценой для КП» / округлённой суммой (сейчас КП
  строится по `build_assembly_price`, 8 колонок); в предпросмотр «Цена для КП»
  выводится как итог.
- **Отдельная задача:** производственный календарь праздников для рабочих дней
  срока изготовления (сейчас Пн–Пт без праздников).
- **Отдельная задача:** размещение пакета сертификатов на медиа-сервере с
  ограниченным сроком скачивания (сейчас ZIP формируется на лету).
- **Коммит части 2** (сроки, скрытие артикула/бренда, предпросмотр КП, правки по
  ревью) — не закоммичено, ждёт команды пользователя.
- **`db.sqlite3`** — не коммитится (локальная БД с применёнными 0011/0012/0013).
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

## Сессия 2026-12-28 (часть 2) — срок изготовления, скрытие артикула/бренда, предпросмотр КП

### Модель и миграция
- `PriceCalculationItem`: `lead_time_value` (0 → «в наличии», null → не указан),
  `lead_time_unit` (`calendar`/`working`), `hide_article_brand`.
- `assemblies/migrations/0013_pricecalculationitem_hide_article_brand_and_more.py`
  применена к локальной БД.

### Сервис
- `assemblies/services/price.py`: `lead_time_to_calendar_days` (рабочие = Пн–Пт,
  без праздников), `format_lead_time`/`format_calendar_days` (согласование:
  «1 календарный день», «5 рабочих дней»), строки отдают `lead_time_*` и
  `hide_article_brand`; `build_assembly_price` — `lead_time_total_days` (max) и
  `lead_time_total_label`; `save_price_calculation` — валидация срока 0..9999.
- `commercial/services/numbering.py`: `peek_quotation_number()` (без инкремента).
- НОВЫЙ `commercial/services/assembly_quotation_preview.py`:
  `OPTION_DEFS` (7 чек-боксов), `build_assembly_quotation_preview` (секции:
  таблица состава без цен комплектующих, сроки, анализ соответствия, описания
  компонентов с портами/аксессуарами, спецификации `_extract_spec_rows`,
  сертификаты), `build_quotation_certificates_zip` (уникальные SKU → `cert_docs`
  серии → email-вариант PDF → ZIP `certificates_assembly_{id}.zip`).
- API (`configurator`): `GET .../quotation/preview/` (JSON, `calculation_id` +
  опции), `GET .../quotation/certificates/` (ZIP, 404 если пусто) — `AllowAny`
  (исправлено по ревью: `SystemObjectPermission`, `configurator.rules:view` ИЛИ
  `admin.prices:view`, аноним → 403).

### Фронт
- `PriceCalculationPanel.vue`: колонки «Срок изготовления» (число + селектор
  календ./раб. дн.) и «Скрыть арт./бренд»; поля в `normalizeItem` / `addSkuRow` /
  `addTextRow` / `buildItemsPayload`.
- НОВЫЙ `QuotationPreviewModal.vue` (`<script setup>`): попап КП, закрывается
  только по кнопкам; панель настроек (чек-боксы); секции; скачивание ZIP.
- `ComplexSelectionPage.vue`: вкладка «Формирование КП» — кнопка «Предпросмотр КП»
  (попап) + прежняя .docx; `assemblies/api.js` — `quotationPreview`,
  `quotationCertificates`.

### Проверено
- `python manage.py check` — no issues; `makemigrations --check --dry-run` — No changes.
- `python configurator/tests/runtests.py` — 132 OK (skipped=1), 0 FAIL/ERROR.
- `cd frontend; npm run build` — ✓ built.
- Живая проверка сборки 549: предпросмотр отдаёт 4 спецификации (28 строк
  распределитель, 9 фитинг), описания с 3 портами/аксессуарами, 1 сертификат;
  ZIP сертификатов 481 742 байта (`ТР ТС 012 SMARTA-SV.pdf`).
- UI-смоук `/selector/complex/549` под `test100500`: попап открывается, чек-боксы
  работают, ошибок доступа нет (после перевода на `SystemObjectPermission`).

### Вопросы пользователя (ответы)
- Спецификации КП: да, по шаблону `EquipmentType.spec_template` (приоритет —
  `model_line.spec_template`, если задан; у SKU 9124/408/303/306 он пуст).
- Рабочие дни: производственного календаря в проекте нет → Пн–Пт без праздников.
- «Не выводить артикул» работает только с флагами строк сохранённой калькуляции.

## Правки по ревью (2026-12-28, часть 2)

- **Скрытие артикула/бренда (High):** `sku_description`/`sku_name` теперь всегда прогоняют
  результат через `_strip_tokens` при `hide_article=True` — ловит бренд, вписанный в шаблон
  литералом (напр. `Hy-Lock` у SKU 408), и чистит пунктуацию/пробелы. Проверено сканом
  первых 120 активных SKU: утечек 0.
- **Спецификации (High):** при скрытии удаляются строки «Бренд»/«Brand»/«Артикул»/«Код»/«Модель»,
  а из значений остальных строк вырезаются артикул/бренд (ловит «Серия = RD - Artorq»).
- **Построчное скрытие (Medium):** таблица использует `_hidden_row_indexes` (по индексу строки),
  секции по SKU — `_hidden_sku_ids`. Один SKU в двух строках: скрывается только отмеченная.
- **Анализ соответствия / сертификаты (Medium):** скрытие распространено и на них;
  в compliance сопоставление идёт через `ComponentRequirement.selected_sku_id`
  (т.к. `selected.id` — pk объекта-источника, а не SKU).
- **Права (Medium):** `quotation/preview/` и `quotation/certificates/` — `SystemObjectPermission`
  `required_objects=[('configurator.rules','view'),('admin.prices','view')]` (аноним → 403).
- **Номер КП (Medium):** `peek_quotation_number` документирован (соответствует
  `generate_quotation_number(None, None)` — путь docx), в шапке попапа пометка
  «предварительный номер».
- **bool (Low):** `_to_bool` в `price.py` — строка «false»/«0» не становится True.
- **N+1 / O(n²) (Low):** `_build_component_descriptions` грузит SKU/EquipmentType картами,
  аксессуары раскладываются по пути предка (без вложенного цикла).
- **Логирование (Low):** ошибки чтения сертификата — `logger.warning`.
- **Blob-ошибки (Low):** `blobErrorText` в модалке читает JSON из Blob.
- Тесты: 132 OK (skipped=1), +5 регрессионных тестов; `npm run build` — ok.
