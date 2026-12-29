# ASSY — Сборки и заказы клиентов

> Снапшот: 2026-12-10
> Статус: каркас модели и сервисы реализованы (app `assemblies` + API `configurator`).
> Открытый вопрос — **механизм сохранения сборки** (см. раздел «Сохранение сборки»).
> Связано: [`configurator.md`](configurator.md), [`composite-selection.md`](composite-selection.md), [`ai-assistant.md`](ai-assistant.md)

## Назначение

Документ описывает, как в системе связаны три слоя:

1. **Требования клиента** — что нужно подобрать (вход).
2. **Сборка** — структура + требования + подобранное оборудование (рабочий результат).
3. **Заказ клиента** — позиции, версии, жизненный цикл (бизнес-процесс).

Оборудование бывает **базовым** (ФР, привод, БКВ, кабельный ввод, редуктор, соленоид, фитинг — продаётся как есть) и **составным** (пневмопривод-комплект, ФР+МК, привод+позиционер — собирается из базовых типов). На запрос клиента система отвечает **сборкой**: структурой из типов оборудования и конкретными позициями из БД, подходящими под требования.

---

## Текущее состояние (2026-12-10)

Модель и сервисы, описанные ниже, **уже реализованы**:

- Приложение **`assemblies`** с моделями `AssemblyRequirements` + `ComponentRequirement` (дерево, `selected_sku`, жизненный цикл `draft/fixed`).
- Сервисы: `fork_assembly()` (глубокое копирование), `fixate()` (закрепление с guard'ом), `materialize_mbom()`, `validate_requirements()`, `get_current_assembly()` / `get_assembly_chain()`.
- API в **`configurator/api/views.py`**:
  - сборки: `POST/GET /assemblies/`, `GET/PATCH/DELETE /assemblies/{id}/`, `POST .../expand/`, `POST .../fork/`, `POST .../fixate/`, `GET .../bom/`,
    `POST /assemblies/bulk-delete/`, `GET .../compliance/`, `GET .../price/`, `GET .../quotation/`,
    `GET .../quotation/preview/`, `GET .../quotation/certificates/`;
  - компоненты: `GET/PATCH /components/{id}/requirements/`, `POST .../filter/`, `POST .../select/`;
  - схема требований: `GET /equipment-types/{id}/filter-schema/`.
- **Каскад** (`configurator/services/cascade.py`): `DerivationRule` (теперь с полноценным условием `when`, источником `global/own` и мульти-назначениями `assignments`), `FittingPattern`, `AccessorySlot` (разворачивание аксессуаров из модели распределителя — порты/отверстия КВ).
- **`ComponentRequirement.accessory_meta`** — метаданные производных аксессуаров (`kind=slot|port|cable_gland`, `role`, `purpose`, `thread_*`).

Фронт комплексного подбора — `/selector/complex` (`ComplexSelectionPage.vue`): создаёт draft, разворачивает дерево, ведёт walkthrough, показывает BOM по завершении. В окне редактирования `/selector/complex/{id}` — вкладки «Сборка», «Анализ соответствия», «Расчет цены», «Формирование КП».

**Удаление сборок** (2026-12-23): `assemblies/services/delete.py::delete_assemblies(ids)` — транзакционно; компоненты каскадом, внешние ссылки (`CartItem`, `RequestGoodsItem`, `ComponentRequirement.assembly_ref`) — `SET_NULL`. Эндпоинты `DELETE /assemblies/{id}/` и `POST /assemblies/bulk-delete/` защищены `SystemObjectPermission` (`configurator.rules`, `edit`).

**Анализ соответствия** (2026-12-23): `configurator/services/compliance.py` — по каждому активному компоненту таблица «Требование / Откуда пришло / Значение в фильтре / Значение выбранного параметра / Оценка». Оценка: exact/compatible/mismatch по типам фильтров (`ip_rank`, `exd_compatible` с `*_exact`, `thread/function_compatible`, directional), материалы — по эвристической шкале `MATERIAL_RANKS` со справочником из `fd.source_model`. PA-ветка — отдельная схема параметров и `PneumaticActuatorCatalogItem`. С 2026-12-29 узлы-контейнеры — тип-слоты аксессуаров (`accessory_meta.kind='slot'`) и родительские узлы без собственного выбора (`selected_sku`/`selected_product_specs` пусты) — в выдачу не попадают: анализ ведётся по вложенным компонентам, без карточек-дублей «Компонент не выбран» (в т.ч. в предпросмотре КП).

**Калькуляция цены** (2026-12-28): `PriceCalculation` доработан в «Калькуляцию цены»
(миграция `assemblies/0011_price_calculation_document`): шапка — `document_date`, `comment`,
`cb_rates` (исходный снимок ЦБ), `exchange_rates` (действующие курсы), `quote_price`
(«Цена для КП», `None` = итог); строка — `kind` (`sku`/`text`), `is_manual` (удалять можно
только ручные строки), `base_price`/`base_currency` (справочно из БД), `price_source`
(`db`/`calculator`/`manual`). Ручные курсы меняют кросс-курсы пропорционально
(`apply_rate_change`); по действующим курсам пересчитываются строки `db` и `calculator`,
ручные — нет. Поиск SKU для ручного добавления — `GET .../price/sku-search/`.
`build_document_from_assembly` с `calculation_id` строит документ из снимка калькуляции
(текстовые строки не включаются; пустой состав — `ValueError`). Фронт — `PriceCalculationPanel.vue`.

**Ревью 2026-12-28 (исправлено):**
- защита строк сборки работает и при первом сохранении (`is_new`, а не `calc is None`);
- `is_manual` строки вычисляется только сервером по составу сборки / предыдущей записи
  (клиентский флаг игнорируется) — строку сборки нельзя выдать за ручную и удалить;
- `build_document_from_assembly` требует хотя бы одну SKU-строку с ценой;
- единые права цепочки «калькуляция → документ → sku-search»: `SystemObjectPermission`
  поддерживает `required_objects` («любое из») — `configurator.rules` ИЛИ `admin.prices`;
  POST калькуляции возвращает `201` при создании и `200` при обновлении;
- `sku-search` принимает `calculation_id` и считает справочную цену по курсам калькуляции
  (фронт передаёт её, если калькуляция сохранена);
- валидация границ `DecimalField` для `quote_price`, цен, сумм строк (`ValueError` → 400);
- миграция `assemblies/0012_backfill_price_calculation_item_source` — backfill
  `base_price`/`base_currency`/`price_source='db'` у старых строк по `base_price_rub`
  (применена к локальной БД: 4 строки).

**Расчет цены** (2026-12-27): `assemblies/services/price.py::build_assembly_price` —
все выбранные позиции сборки попадают в таблицу (даже без цены в БД — `missing_prices`
только считает), редактируемые «Кол-во», «Цена без скидки» (в валюте КП), «Скидка/наценка»
(2 целых + 3 дробных знака; «+» — скидка, «−» — наценка), расчётные «Цена» и «Сумма»,
итог; валюта КП и вид цены. Калькулятор поставщика: цена поставщика в валюте поставщика →
RUB по курсу ЦБ → наценка → валюта КП (`compute_price_no_discount`). Сохранение снимка
расчёта — `save_price_calculation` (`assemblies.PriceCalculation` + `PriceCalculationItem`,
миграция `assemblies/0010_price_calculation`).

**Документ установки цен** (2026-12-27): из вкладки «Расчет цены» кнопкой
«Сформировать документ установки цен» создаётся `ComplexPriceDocument`
(`price/models/complex_price_document.py`, `NUMERATOR_PREFIX='ЦЕНА-К'`; строки
`ComplexPriceDocumentItem`: `sku` × `price_variety` × `currency` × `price`, сортировка
SKU → тип цены → валюта; уникальность тройки в документе — constraint
`complex_price_item_uniq`, миграции `price/0015`, `price/0016`). Документ привязан
к сборке и расчёту (`SET_NULL` — при удалении сборки документ сохраняется, ссылка
очищается). «Записать» — сохранить черновик без проведения; «Провести» — строки
становятся записями `PriceHistory` с датой документа (актуальной — только если
дата не старше уже действующей цены той же тройки; иначе пишется в историю
с `is_current=False`); «Отменить проведение» — удалить записи документа и
восстановить прошлые актуальные цены; «Удалить» — мягкое удаление. Старый
`PriceDocument` исправлен аналогично: деактивация `is_current` по тройке
sku × вид цены × валюта, та же семантика дат. Сервис — `price/services/complex_document.py`,
API — `price/views/complex_document.py`; фронт — вкладка «Установка цен» в админке цен.

**Срок изготовления, скрытие артикула/бренда, предпросмотр КП** (2026-12-28, часть 2):
- `PriceCalculationItem` (миграция `assemblies/0013_...`): `lead_time_value`
  (0 → «в наличии», null → не указан), `lead_time_unit` (`calendar`/`working`).
  Рабочие дни считаются Пн–Пт (производственного календаря
  праздников в проекте нет); общий срок — max по строкам в календарных днях
  (`lead_time_total_days` / `lead_time_total_label`). Формат — `format_lead_time` /
  `format_calendar_days` (`assemblies/services/price.py`).
- **Флаги КП на строке калькуляции** (2026-12-29, миграция `assemblies/0014_...`):
  вместо `hide_article_brand` — три независимых флага: `hide_in_quotation`
  («Не выводить в КП»), `hide_article_in_quotation` («Не показывать в КП артикул»),
  `hide_brand_in_quotation` («Не показывать в КП бренд»). Калькуляция — внутренний
  документ, в ней все строки видны всегда; флаги читает только КП. Перенос старого
  флага: `hide_article_brand=True` → оба флага скрытия; в payload
  `save_price_calculation` legacy-ключ принимается, если не пришли новые. SKU
  исключается из секций КП (спецификации, описания, анализ, сертификаты), если все
  его строки «не выводить»; один SKU в двух строках — скрытие построчное (таблица).
  Фронт — под строкой расчёта компактная строка «Для КП:» с тремя чек-боксами.
- Предпросмотр КП (для отладки вместо .docx): `commercial/services/assembly_quotation_preview.py`
  — `build_assembly_quotation_preview(assembly, calculation=None, options=None)` собирает
  секции по опциям `OPTION_DEFS`: таблица состава (без цен комплектующих), срок
  изготовления, анализ соответствия, описание компонентов (порты/отверстия → purpose,
  role_label, thread_name + найденный SKU из `accessory_meta`), спецификация
  (`_extract_spec_rows`), пакет сертификатов. Скрытие артикула/бренда: три флага строки
  (`hide_in_quotation`/`hide_article_in_quotation`/`hide_brand_in_quotation`) +
  глобальная опция `hide_article`; `_strip_tokens(text, sku, hide_article, hide_brand)`
  и `sku_name`/`sku_description` скрывают артикул и бренд по отдельности и ловят
  бренд, вписанный в шаблон литералом (`Hy-Lock`), и бренд в значении «Серия»;
  `_sku_quotation_flags` агрегирует флаги по SKU; `_to_bool` — «false»/«0» ≠ True.
  `.docx` (`commercial/services/assembly_quotation.py`) читает те же флаги: строки «не выводить»
  пропускаются, артикул/бренд скрываются (sku_map по union assembly_lines и строк
  расчёта — ручные SKU тоже работают), спецификации — через `_build_specifications`.
- `build_quotation_certificates_zip`: уникальные SKU → активные `cert_docs` серии →
  email-вариант PDF → ZIP `certificates_assembly_{id}.zip`.
- API: `GET .../quotation/preview/` (JSON, `calculation_id` + опции) и
  `GET .../quotation/certificates/` (ZIP) — `SystemObjectPermission`
  (`configurator.rules:view` ИЛИ `admin.prices:view`), аноним → 403.
  Номер в предпросмотре — `peek_quotation_number()` (без инкремента, соответствует
  `generate_quotation_number(None, None)`).
- Фронт: `PriceCalculationPanel.vue` — колонка «Срок изготовления» и строка
  «Для КП:» под строкой расчёта с тремя чек-боксами (внутри
  `<template v-for>`); попап `QuotationPreviewModal.vue` (закрывается только по кнопкам,
  панель чек-боксов, кнопка скачивания ZIP сертификатов), кнопка «Предпросмотр КП» на
  вкладке «Формирование КП».
- Спецификации КП строятся по шаблону `EquipmentType.spec_template` (приоритет —
  `model_line.spec_template`).
- ⏳ Отдельная задача: включить «Цену для КП» / округлённую сумму в форму КП;
  производственный календарь праздников; размещение пакета сертификатов на медиа-
  сервере с ограниченным сроком.
- ⏳ Цепочка «подбор → калькуляция → КП»: один подбор → N калькуляций
  (`PriceCalculation.assembly`), КП пока не сохраняется как документ (генерируется
  по `calculation_id` на лету); привязка КП к `ClientRequest`/нескольким подборам —
  открытая развилка.

Что из прежнего плана **ещё не сделано** — см. раздел «Осталось».

---

## Базовые понятия

### Сборка (AssemblyRequirements)

Результат подбора: **структура + требования + выбор оборудования**. Живёт в двух состояниях:

- **`draft`** — рабочая версия. Mutable, **не версионируется**.
- **`fixed`** — закреплённая версия. Immutable. Момент закрепления = «сделали КП / счёт / пошло в работу».

### Компонент (ComponentRequirement)

Один узел дерева сборки = **один тип оборудования** + его требования + результат подбора (выбранный SKU). Компоненты образуют дерево (`parent`), которое повторяет структуру `CompositionGroup`. Производные аксессуары (порты/отверстия КВ распределителя) помечаются `accessory_meta` и не привязаны к `CompositionGroup` напрямую.

### Fork (клонирование)

**Полное глубокое копирование** сборки (дерево + требования + выбранные позиции) в новую запись. Это НЕ дельта — каждая версия самодостаточна. Используется:

- из **типовой сборки** (шаблон → новый draft);
- при **изменениях** (требований или состава).

Реализовано: `assemblies/services/fork.py::fork_assembly()`.

### Закрепление (fixate)

**Смена статуса `draft → fixed` той же записи** (без копирования). Присваивает `revision`, заполняет `fixed_at / fixed_by / fixation_comment`.

**Guard:** `fixate()` допустим только когда у **всех** узлов терминальный статус — `selected` или `skipped`. Остались `pending / requirements_filled / filtered` → отклоняется с сообщением.

Реализовано: `assemblies/services/fixate.py::fixate()`.

### Включение компонента (`included`)

CompositionGroup описывает **все возможные** компоненты, но не все нужны пользователю. `ComponentRequirement.included` фиксирует решение «нужен / не нужен»:

- `required`-группы → `included=True` принудительно;
- `optional` / `xor` → решение пользователя/AI;
- составной узел с `included=False` исключает всё своё поддерево.

`status` — следствие:

- `included=False` → `skipped` (терминальное «осознанно не нужен»);
- `included=True` → `pending → requirements_filled → filtered → selected`.

### Две линии версионирования

Требования и состав — **две разные линии**, форкаются **независимо**:

- **Требования** — таймлайн версий позиции (`ClientRequestItem.parent_version`).
- **Состав** — линия сборок **под каждой версией требований** (`AssemblyRequirements.parent_assembly`).

```
Требования (таймлайн):      R1 ──► R2 ──► R3        (parent_version)
                             │      │      │
Состав (под каждым R):      A1     A4     A5        (parent_assembly — только внутри одного R)
                             │             │
                             A2            A6
                             │
                             A3
```

Правила линии состава (реализованы в `fork_assembly`):

- **Изменились требования** → форк требований (`R2.parent_version = R1`) + копия сборки (`A4`), `requirement_version = R2`, **`parent_assembly = null`**.
- **Состав изменился, требования те же** → форк сборки (`A2.parent_assembly = A1`), `requirement_version = те же R1`.
- **Правки в драфте** → без форка, мутируем на месте.

### Связь «сборка → требования» (направление)

Основная связь — **`AssemblyRequirements.requirement_version` (сборка → позиция запроса)**, а не обратная. Отсюда честные отношения:

- **1 версия требований → N сборок** (история состава);
- **1 сборка → 1 версия требований** (неизменяемо).

Текущая сборка позиции выводится сервисом `get_current_assembly()`: draft для этой `requirement_version`, а если его нет — последний `fixed`.

### Кардинальность и шаблоны

- **Рабочая сборка** — привязана к одной версии требований (`requirement_version` не null).
- **Шаблон (типовая сборка)** — `requirement_version = null`, `is_template = true`.
- **Sharing** — позиция ссылается на шаблон до первого изменения; изменение → `fork()` → своя рабочая сборка.

---

## Связи (схема)

```
ClientRequest (запрос клиента)
 └─ 1:N ─► ClientRequestItem (позиция; версии требований: version / is_current / parent_version)

AssemblyRequirements (сборка)
 ├── requirement_version ─► ClientRequestItem   (какие требования; null у шаблона)
 ├── parent_assembly ─► AssemblyRequirements     (состав-линия, только внутри одного R)
 ├── composition_group ─► CompositionGroup (структура)
 ├── root_node          ─► CompositionGroup (точка входа)
 ├── global_requirements (валидируется по ETP)
 ├── status: draft | fixed
 ├── revision: int
 ├── is_template: bool
 └─ 1:N ─► ComponentRequirement (дерево)
               ├── equipment_type ─► EquipmentType
               ├── composition_group_node ─► CompositionGroup (null у производных аксессуаров)
               ├── included: bool
               ├── own_requirements / effective_requirements / cascade_params
               ├── selected_sku ─► SKU   (базовый тип; composite = null)
               ├── selected_product_specs (снапшот характеристик)
               ├── accessory_meta (kind=slot|port|cable_gland, role, purpose, thread_*)
               └── status: pending | requirements_filled | selected | skipped
               # filter_results удалён (миграция 0009): кандидаты — в памяти фронта
```

`ClientRequestItem.id` — `UUIDField`; `AssemblyRequirements.requirement_version` — FK на него.

---

## Сюжеты

### Сюжет 1. Новый запрос клиента → позиция → драфт-сборка

`ClientRequest → ClientRequestItem → AssemblyRequirements(draft) → дерево ComponentRequirement`.
Создание драфта уже реализовано: `POST /api/configurator/assemblies/` (composition_group_id + name + global_requirements) → `expand_composition_group()`.

### Сюжет 2. Подбор «с нуля» (движок конфигуратора)

`own/global → resolver → filter_engine → select → cascade (DerivationRule + FittingPattern + AccessorySlot)`. Реализовано; результат — draft.

### Сюжет 3. Использование типовой сборки (шаблон)

`fork(template)` → новый draft. Реализовано через `fork_assembly` + `POST .../fork/`.

### Сюжет 4–5. Составной/несколько позиций

Покрываются структурой CompositionGroup и кардинальностью «рабочая сборка = одна версия требований».

### Сюжет 6. Закрепление сборки

`POST /api/configurator/assemblies/{id}/fixate/` → `draft → fixed`, `revision`, `fixed_at/fixed_by/fixation_comment`.

### Сюжет 7. Уточнение клиента (изменения)

`fork_assembly(for_requirements_change=...)` + `new_requirement_version`.

### Сюжет 8. Публикация типовой сборки + MBOM

`is_template=True` + `materialize_mbom(fixed)` → `SKU` + `MBOMItem`. Сервис MBOM готов (`assemblies/services/mbom.py`), склейка с `SKU`-каталогом — частично.

---

## Сохранение сборки (design)

Сборка уже **персистируется сразу**: `POST /assemblies/` создаёт draft, каждый PATCH/POST мутирует его на месте. «Сохранить» в системе — это два явных действия плюс связка с заявкой:

### 1. Привязка к позиции запроса (новое)

Сейчас draft создаётся «анонимно» — `requirement_version` не выставляется через API. Предлагается:

- `POST /assemblies/` — принять опциональный `requirement_version_id` (UUID `ClientRequestItem`);
- `PATCH /assemblies/{id}/` — разрешить `requirement_version_id` и `name` (перепривязка драфта к позиции);
- сервис `get_current_assembly(requirement_version)` уже умеет находить «текущую» сборку позиции (draft → последний fixed).

Семантика: **рабочая сборка = одна версия требований**; перепривязка = смена позиции, а не форк (допустимо только для `draft`).

### 2. Закрепление (уже есть)

`POST /assemblies/{id}/fixate/` — snapshot результата как immutable. После `fixate` дальнейшие правки — только через `fork`.

### 3. Снимок результата (новое, для портируемости/истории)

Для КП/счёта и «отката» нужен **полный сериализованный снимок** дерева (а не только FK). Предлагается:

- при `fixate()` писать `AssemblyRequirements.snapshot` (JSON): глобальные требования + плоское дерево компонентов (path, equipment_type, включённость, effective_requirements, selected_sku/code, accessory_meta, status);
- альтернатива — достроить существующий `client_requests.RequestSnapshot.snapshot_data` (сейчас поля `requirements`/`selection` — заглушки `None`), связав его с `requirement_version`.

Правило источника истины: FK-модель (`ComponentRequirement`) — правда; snapshot — производная копия, не редактируется отдельно (как MBOM от fixed).

### 4. Возобновление черновика

`GET /assemblies/` уже отдаёт список (фильтры `status`, `is_template`). Фронту не хватает экрана «Мои сборки»: выбрать draft → продолжить, выбрать fixed → посмотреть/скопировать.

**Предлагаемый порядок реализации:** 1 (привязка к позиции) → 4 (список/возобновление во фронте) → 3 (снимок при fixate). Пункт 2 уже готов.

---

## Осталось

1. **Привязка к позиции**: `requirement_version_id` в create/patch API (см. «Сохранение сборки»).
2. **Снимок при fixate** (`AssemblyRequirements.snapshot` или достройка `RequestSnapshot`).
3. **Фронт «Мои сборки»**: список draft/fixed, возобновление, копирование из fixed.
4. **EBOM** — зонтик над несколькими сборками (не смоделирован; `materialize_mbom` покрывает MBOM от одной fixed).
5. **Зачистка deprecated** (если остались): старые `PropagationRule`/`ParameterSource` — проверить перед удалением.
6. **Сквозная сверка** комплексного подбора с desktop-приложением.
