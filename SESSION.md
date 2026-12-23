# SESSION — 2026-11-22 (итог)

Перенос данных AUTORUN (серии **BTS / NRT / BTL**) + шести- и четырёхточечный
подбор приводов. Основные артефакты: `mig.md` (состояние/план, актуально),
`pa_quote_ru/arun.md` (§1–11 описание источника, §12 состояние переноса),
`.codewhale/handoff.md` (детальная история).

## Сделано в этой сессии

- **Справочники**: пружины `PneumaticActuatorSpringsQty` +kind (count/block)
  +spring_count, коды 13–16, блоки S1–S5, модуль `S` (линейные SR);
  дублёр `clutch` (HandWheelInstalledOption id=8); variety **LN** (id=3);
  точки `valve_data.TorquePoint` (bto…etc) и набор rotary-6; long-формат
  `BodyThrustTorqueTable` (body×pressure×spring_qty×point×value).
- **Серии/данные** (команды идемпотентны; db.sqlite3):
  - `import_autorun_series`: NRT (id=14, RP, 18 тел/34 MLI, физика из T.NTR.26.1),
    BTS (id=15, SY, 42 тела/81 MLI, блоки S1–S4, НЗ/НО).
  - `import_autorun_torque`: 1739 строк моментов (сверено с каталогами).
  - `import_autorun_btl`: BTL (id=16, LN/LINEAR, 30 тел/60 MLI, прайс ходов в
    extra_params MLI). `import_autorun_btl_thrust`: 900 строк усилий.
  - `import_valve_coefficients`: 8 типов арматуры (rotary-6).
  - `generate_pa_cards`: **561 карточка BTL** по ходам таблицы Autorun
    (stroke в config_hash_fields, миграция 0079 пересчитала хэши всех карточек).
- **Подбор**: движок `pointwise_selector.py` (DA-огибающая, SR НЗ/НО, пропуск
  отсутствующих средних точек; у линейных точки пружины читаются из строк
  рабочего давления); `process_pointwise_selection`: mode four/six, ручная
  кривая (`required_points`), ход (`stroke_mm`×запас) с фильтром `stroke_max`,
  four→только LN, six→без LN, карточки фильтруются по ходу и safety (SR);
  ответ `unit` Нм/Н. Фронт `PaEngineerSelector.vue`: 3 режима (обычный/6 точек/
  4 точки-линейные), форма 4 усилий + ход + запас, i18n ru/en/cn.
- **Модель хода**: поле `stroke` на Constructor/Selected/CatalogItem (0078),
  реестр `{stroke}` (code_path `stroke_code`), from_constructor, описания
  («Ход: … мм» только при наличии). Ход — параметр запроса, не опция.

## Канон БД (актуально)

- Серии ПП: PA(4), AIR(5), AIR-SY(6), AIR-S(11), RT(12), HGP(13), NRT(14),
  BTS(15), BTL(16). Бренд AUTORUN id=40; оборудование id=3 «Пневмопривод».
- Давление 6 бар — id=13; пружины: DA id=1, S1–S5, 05–16, модуль S id=27.
- Карточки: 5999 (ротационные) + 561 BTL = 6560.
- Канон — `db.sqlite3`; тесты на `test_db.sqlite3` (устарела — 1 skip
  коэффициентов; по решению пользователя не пересоздавать) + `--keepdb`.
- Миграции pneumatic_actuators 0065–0079, valve_data 0071–0073.

## Проверено

- Тесты pneumatic_actuators 12/12 (skipped=1); manage.py check — чисто;
  makemigrations --check — чисто; py_compile OK; npm run build OK.
- Смоуки: pointwise 6 точек (RT/NRT/PA/AIR-S, кривая 130/117/130), 4 точки
  DA/SR НЗ/НО (BTL125D запас 3770; BTL125SR запас 200; фильтр хода; карточки
  по ходу), six без BTL, four отклоняет коэффициенты, запас хода ≤0 — ошибка.
- Сверка данных: DA-моменты NRT 18/18, SR 482 точки — 0 расхождений; хэши
  карточек после 0079 — 0 несовпадений; BTL 561 карточка без дублей кодов.
- Идемпотентность всех import-команд и generate_pa_cards — повторный запуск
  не дублирует.

## Не закоммичено

- Модели/сервисы: pa_item.py, pa_item_fields.py, pa_options.py, pa_params.py,
  pa_model_line.py, pa_body.py, pa_torque.py, pa_actuator_selected.py,
  pa_actuator_constructor.py, pointwise_selector.py,
  actuator_engineer_handler.py, valve_data/models/torque_characteristics.py.
- Команды: import_autorun_series.py, import_autorun_torque.py,
  import_autorun_btl.py, import_autorun_btl_thrust.py, generate_pa_cards.py,
  valve_data/management/commands/import_valve_coefficients.py.
- Миграции: pneumatic_actuators 0065–0079, valve_data 0071–0073.
- Фронт: PaEngineerSelector.vue, locales ru/en/cn.
- docs: mig.md, pa_quote_ru/arun.md, SESSION.md, .codewhale/handoff.md.
- db.sqlite3 (данные серий/карточек).

## Что дальше

1. **Чистка данных пользователем** в админке: физика BTS/BTL (массы, габариты,
   расход), spring_count блоков S1–S5, дефолтные пружины серий, штоки NRT032/040.
2. **Перегенерация описаний** всех серий (батчами) + **полный generate_pa_cards**
   (бэклог ~11 500: NRT/BTS + новые опции PA/AIR).
3. **Ценовой механизм ПП** (вариант Б — PneumaticActuatorPrice; решение за
   пользователем) + импорт цен/наценок/дублёров; цены BTL по ходам.
4. **valveTorqueLookup** — решение: переносить таблицы момента по DN/PN или нет.
5. **Сквозная сверка** подборов с desktop-приложением.
6. Закоммитить накопленное; проверить `configurator/services/filter_engine.py`
   (bto/rto/eto product-атрибуты) и сквозной UI точечного режима.

---

# SESSION — 2026-11-23 (локализация каталога + унификация шаблонов)

Правки локализации (ru/en/cn) и перенос шаблонов ЭП/КВ на EquipmentType.
Канон данных — `db.sqlite3`; тесты на `test_db.sqlite3` (пересоздана копированием).

## Сделано

- **ЭП**: плейсхолдер `{weight}` (`body__weight_body`) в реестре
  `EA_CATALOG_ITEM_TEMPLATE_FIELDS` + `NAME/VARS_FIELD_KEYS`.
- **`MountingPlateTypes.__str__`** — фолбэк `name or code or f'…#{pk}'`
  (пустое `name` → 500 в админке: `__str__` возвращал None, транзакция откатывалась).
- **`translate_reference_dicts`** + 11 переводов: `MountingPlateTypes(По заказу)`,
  `ActuatorGearBoxCombinationTypes` (8 фраз), `ValveTypes(Кран пробковый)`,
  `HandWheelInstalledOption(Дублер клатч)`.
- **`template_vars` локализуются**: `_get_template_vars(fields, locale)` + `to_dict(locale)`.
- **`locale` прокинут** в `to_dict/to_values_dict`: catalog_mixin, smart_catalog_mixin,
  question_graph_views, wizard_views, pa views_constructor.
- **EA-конструктор**: `get_description_data(locale)` → `localized_name(...)` для опций
  (площадка, шток, IP, покрытие, цвет, дублер и т.д.); `_fk_dict(fk_obj, locale)`.
- **ЭП каталог**: `_get_description_template_source`/`_get_template_i18n` → EquipmentType
  (описание из `description_template`, не `spec_template`); тест `test_catalog_item_template_contract`
  переведён на `description_template`.
- **КВ каталог**: полная унификация на EquipmentType:
  - `_get_name/description/title_template_source` → EquipmentType;
  - `_get_template_i18n` → EquipmentType (+ фолбэк spec_title/list_title → title);
  - резолверы `{cable_connection}` (d кабеля / внутр.+внеш. / + d МР) и `{metal_sleeve_note}`;
  - `CableGland._fill_template` (локальный): схлопывание «;;» и хвостовых «;»;
  - данные `EquipmentType('cable-gland')` name/description_template + i18n записаны в db.sqlite3.

## Проверено

- `core.tests.test_catalog_i18n` — 27/28 (1 предсуществующий, см. п.5 ниже).
- EA: Phase7LegacyRemovalSmokeTests + test_catalog_item_template_contract +
  test_model_line_placeholder_admin_mixin — 13/13.
- `py_compile` всех изменённых файлов — OK.

## Что дальше (осталось)

1. **КВ `title_template` — регрессия**: универсальный тайтл на EquipmentType даёт
   висячие «МР»/«/» для серий без металлорукава/внешнего диаметра. Привести тайтл
   к `{cable_connection}` или сделать отдельный чистый шаблон.
2. **Воспроизводимость данных EquipmentType**: универсальные шаблоны КВ (и ЭП)
   записаны скриптом в db.sqlite3 — оформить data-миграцией/management-командой.
3. **Мёртвые поля**: `CableGlandModelLine.name_template/description_template/title_template`
   больше не читаются — удалить миграцией.
4. **Тесты**: резолверы КВ (4 ветки) + унифицированный title + локализация `template_vars`
   и `_fk_dict` — без покрытия.
5. **Предсуществующий падающий тест** `test_safety_springs_str_have_suffix`
   (`PneumaticSpringsQtyOption(name='05')` без `code` → `'пружин (Опция)'` ≠ `'05 (Опция)'`) —
   не относится к локализации, починить отдельно.
6. **Закоммитить накопленное** (git status — ~16 изменённых файлов: core/models/*,
   cable_glands/*, electric_actuators/*, params/models.py, pneumatic_actuators/api/*, db.sqlite3).

---

# SESSION — 2026-11-23: таблица коэффициентов момента (6 точек) по производителю/серии

Канон данных — `db.sqlite3`; тесты на `test_db.sqlite3` (--keepdb).

## Сделано

- **Модель** `TorqueThrustCharacteristics` (+миграция valve_data 0074, применена):
  `scope` (common/producer/series, default=common) + `valve_producer` (Producer) +
  `valve_series` (ValveLine) + `resolve()` (серия → производитель → общая;
  с фильтром по motion_type__code). Существующий набор rotary-6 → common.
- **Подбор**: `process_pointwise_selection` — если `characteristics_id` не передан,
  таблица подтягивается автоматически по `valve_producer_id`/`valve_series_id`
  (motion_type_code='ROTARY'); явный выбор (общая таблица) работает как раньше.
- **Начальные данные**: `get_pointwise_initial_data` отдаёт `valve_producers`
  (Producer) и `valve_series` (ValveLine с valve_producer_id); в `characteristics`
  добавлены scope/valve_producer_id/valve_series_id.
- **Админка** `TorqueThrustCharacteristics`: scope/producer/series (display+filter+search).
- **Фронт** `PaEngineerSelector.vue` (режим 6 точек): селекторы «Производитель арматуры»
  и «Серия арматуры» (серии фильтруются по производителю), взаимоисключение с явной
  таблицей; i18n ru/en/cn (valveProducer/valveSeries; characteristics → «Таблица
  коэффициентов»).
- **Тесты** `tests_pointwise.py`: +CoefficientScopeTests (5 тестов resolve).

## Проверено

- py_compile OK; makemigrations --check — чисто; migrate valve_data OK.
- Тесты pneumatic_actuators.tests_pointwise — 12/12 (skipped=1); resolve на каноне —
  rotary-6 (scope=common). `npm run build` — OK.

## Осталось / заметки

- Индивидуальные таблицы заводятся в админке (Характеристики момента/усилия:
  scope=producer/series + FK). Общая таблица пока одна (rotary-6).
- UI не разделяет явный выбор общей/индивидуальной таблицы (селектор показывает
  все наборы); при желании — фильтровать на common.
- Незакоммичено: эта сессия + накопленное прошлых сессий (см. .codewhale/handoff.md).

---

# SESSION — 2026-11-23 (доп.): широкий формат таблицы коэффициентов

## Сделано

- **`ValveTorqueCoefficient` переведён из длинного (строка=точка, 48 строк) в
  широкий формат (строка = тип арматуры × опора × уплотнение, колонки bto…etc)**
  — миграция valve_data 0075 с data-pivot (48→8 строк, значения сохранены).
  Поля factor/min_factor/display/point удалены; unique_together без point.
- **Модель**: 6 колонок bto/rto/eto/btc/rtc/etc (Decimal, nullable) +
  `factors` (dict {code: float}) + `mirror_close_from_open()` (btc←eto, rtc←rto,
  etc←bto, только пустые) + `get_curve` читает одну строку.
- **Админка** `ValveTorqueCoefficient`: одна таблица с колонками BTO…ETC,
  `list_editable` по 6 колонкам + action «Заполнить закрытие зеркалом открытия».
- **Импорт** `import_valve_coefficients` — пишет широкий формат (idempotent).
- **Тесты**: +ValveTorqueCoefficientWideTests (2 теста зеркала).
- **Админка (доп.)**: у «Коэффициентов момента арматуры» добавлена кастомная страница
  `/admin/valve_data/valvetorquecoefficient/table/` — вся таблица одной формой
  (modelformset, 8 строк × 6 колонок, редактируемо), кнопка в шапке списка.
- **Упрощение набора (0076)**: из `TorqueThrustCharacteristics` убраны `motion_type`
  и `points` (признак «Ротационный 6 точек» — это артефакт Excel, выводится из
  valve_type). Добавлены `description` + `name_i18n`/`description_i18n`
  (LocalizedDictFieldsMixin) — теперь набор по канону справочника. `resolve()`
  без фильтра по motion_type. Существующий rotary-6 переименован в
  «Таблица коэффициентов (общая)».

---

# SESSION — 2026-11-23 (финал): одна модель-таблица коэффициентов

## Сделано (по согласованному плану)

- **Удалена `TorqueThrustCharacteristics`**; вместо двух моделей — **одна**
  `ValveTorqueCoefficient` = таблица = строка коэффициентов (миграция 0077 с data-переносом).
- `ValveTorqueCoefficient`: `name`, `code` (unique), `description`, `name_i18n`/`description_i18n`,
  `sorting_order`, `is_active` + `valve_type`/`support`/`seal_type` (описывают таблицу) +
  `bto…etc` (6 значений) + `source`; методы `factors`, `mirror_close_from_open()`.
  Уникальность только по `code`; несколько таблиц на один тип — разрешено.
- **`ValveLine.valve_torque_coefficient`** (FK, null) — серия ссылается на таблицу.
- **Подбор (6 точек)**: вход — таблица (`characteristics_id`) либо серия
  (`valve_series_id` → `серия.valve_torque_coefficient`); кривая = `record.factors`.
  `valve_type`/`support`/`seal_type` больше не поля расчёта (атрибуты таблицы).
- Админка: `ValveTorqueCoefficient` (name/code/description/i18n + 6 колонок,
  list_editable + кастомная страница `/...valvetorquecoefficient/table/`);
  в `ValveLineAdmin` — поле `valve_torque_coefficient`. `TorqueThrustCharacteristicsAdmin` удалён.
- `import_valve_coefficients`: 8 таблиц по кодам `ball-floating-soft`…`plug` (идемпотентно по code).
- Фронт: убраны дропдауны тип/опора/уплотнение; селектор таблиц + производитель/серия.
- Тесты: `ValveTorqueCoefficientTests` (factors/зеркало/FK серии).

## Проверено

- migrate 0077 OK; 8 строк с codes/names/значениями; таблица TorqueThrustCharacteristics удалена.
- `manage.py check` чисто; makemigrations --check чисто; py_compile OK; тесты 10/10 (skipped=1);
  `npm run build` OK; админка (changelist/table/valveline-add) рендерится 200.
- `import --dry-run` НЕ проверен в этот заход: файл-источник `E:\work\...\Данные системы
  расчёта.json` сейчас недоступен (был доступен ранее в сессии). Логика идемпотентна по code.

## Проверено

- migrate 0075 OK; данные сверены: 8 строк, значения идентичны прежним 48;
  симметрия bto=etc, rto=rtc, eto=btc сохранена.
- Тесты pneumatic_actuators.tests_pointwise — 14/14 (skipped=1, предсуществующий
  «набор rotary-6 не импортирован»). py_compile OK; makemigrations --check чисто;
  get_curve на каноне — {bto:1.0, rto:0.6, eto:0.9, btc:0.9, rtc:0.6, etc:1.0};
  import --dry-run — создано=0, обновлено=8 (идемпотентно).

## Ответ на вопрос пользователя

- «6 точек — наследие Excel?» — коэффициенты зеркально симметричны (3 позиции ×
  2 направления), это стандарт раскладки кривой; хранить 6 — избыточно, но
  асимметрия реальна (линейные, металло-уплотнённые, нагруженные давлением),
  поэтому оставили 6 явных колонок с зеркалом как дефолтом, а не схемой хранения.
- «НО/НЗ» — коэффициенты не про НО/НЗ; НО/НЗ решается на стороне привода
  (pointwise_selector: воздух/пружина).
- «Разные давления → несколько таблиц» — да: scope (common/producer/series) +
  именование позволяют заводить сколько угодно таблиц; явного поля «давление»
  в таблице нет — различаются по имени/scope.

---

# SESSION — 2026-11-24 (подбор ПП: сетка результатов, режимы, селектор арматуры, унификация типа)

Канон данных — `db.sqlite3`; тесты на `test_db.sqlite3` (--keepdb).

## Сделано

- **Давление в SR-подборе** (баг): `torque_selector.find_suitable_sr_actuators` фильтрует
  строки по `Q(pressure_id=work_pressure_id) | Q(pressure__code='spring')` — раньше кривая
  «pressure» перезаписывалась последней строкой (максимальное давление).
- **Сетка результатов `/selector/pa`**: `_enrich_pa_selection_results` обогащает позиции
  полями карточки списка по `EquipmentType` — `list_params` (набор/порядок из list_params),
  `list_title` (из локализованного `list_title_template`, пустые сегменты отбрасываются),
  `images` (первое превью серии, без N+1 через вложенный Prefetch preview-вариантов).
- **Данные `EquipmentType.list_params` ПП (id=3)**: 8 полей (Серия/Корпус/Тип привода/
  Количество пружин/IP/Взрывозащита/Покрытие/Положение безопасности) + ru/en/cn i18n.
- **Пружины в конфигуратор**: клик по позиции селектора передаёт `springs_qty` →
  `PaActuatorConfigurator.applyInitialOptions` предвыбирает пружины (не дефолт).
- **Инженерная страница `?mode=engineer`** (`PaEngineerSelector.vue`):
  - селектор вида подбора (обычный / 6 точек / 4 точки) + кнопка «?» с объяснением;
  - общий `PaFilterBar` теперь ВСЕГДА виден (фильтры не меняются от режима); точечные
    поля — отдельным блоком (`pw-extra`); `PaFilterBar` получил prop `hideActions`;
  - «Тип номенклатуры ↔ Таблица коэффициентов»: фильтр по типу; при выборе серии с
    привязанной таблицей — таблица блокируется, тип подставляется.
- **`ValveSelector.vue`** (новый переиспользуемый компонент): производитель (только те,
  у кого есть серии) → серия (неактивна без производителя, сброс при смене) → тип
  номенклатуры (подставляется из серии). Всегда виден, v-model `{producer_id, series_id, valve_type_id}`.
- **Унификация типа арматуры**: `ValveLine.valve_type` (FK → `params.ValveTypes`) — миграция
  valve_data 0078 + data-маппинг из `valve_variety` (ЗК/ЗШ/ЗД/КШ → wedge/knife/butterfly/ball);
  34/37 серий получили тип. Админка серий: «Тип» теперь = valve_type. `valve_variety`
  (ValveVariety) ОСТАВЛЕН для крупного выбора/каталога (решение пользователя).
- **Бэкенд `get_pointwise_initial_data`**: + `valve_types`, `valve_series.valve_type_id`,
  `safety_positions` с id (для маппинга id→code).
- **Локализация**: `variety_description/construction_name/springs_qty/equipment_type` в
  обогащении; i18n ru/en/cn для подписей/помощи.

## Проверено

- `manage.py test pneumatic_actuators` — 15 OK; py_compile OK; makemigrations --check чисто;
  npm run build OK.
- Смоуки: обогащение list_title/list_params/images (ru/en/cn); valve_series с valve_type_id.

## Осталось (осознанно)

- «DN/PN → момент» и «DN/PN/площадка/шток из серии» (идеальный поток) — не реализовано,
  требует разбора `valve_model_data_table`/`allowed_dn_table` и `valveTorqueLookup` (открытый вопрос).
- `valve_variety` пока в модели (для каталога/крупного выбора) — чистка отдельно.
- Незакоммичено: всё перечисленное выше.

---

# SESSION — 2026-12-03 (комплексный подбор оборудования)

Канон данных — `db.sqlite3`. Задача: подбор составного equipment_type
(основной вид + аксессуары) в конфигураторе. Логика зафиксирована в
`composite-selection.md` (живой документ — решения и TODO там).

## Сделано

### Фронт (Vue)
- Новый компонент `frontend/src/pages/ComplexSelectionPage.vue` — «Комплексный подбор
  оборудования», маршрут `/selector/complex`.
- Пункт меню «Конфигураторы» → «Комплексный подбор оборудования» (`TopMenu.vue`).
- i18n `menu.complexSelection` (ru/en/cn).
- Вход: селектор equipment_type → кит (корневой CompositionGroup) → walkthrough
  (дерево «основной вид + компоненты», фильтры, подбор, выбор, каскад).
- Компоненты активны сразу (убран гейт «родитель должен быть выбран»).
- Панель «📊 Сборка»: прогресс «выбрано X из Y», при завершении — BOM
  (`GET /configurator/assemblies/{id}/bom/`).

### Бэкенд (Django)
- `configurator/services/filter_engine.py`: переход на каталожный механизм.
  - `get_filter_definitions_for_model()` — FilterDefinition из класса или wizard-реестра.
  - `_build_filter_params()` — own + global (exd/temp → exd_id/work_temp_min/max) + cascade.
  - `filter_by_requirements()` → `apply_filters_and_split()` (отбор как в каталоге).
  - PA-путь (`_filter_pa_selector`) не тронут.
- `configurator/api/views.py`: `FilterSchemaView` строит поля из `FilterDefinition`
  (не EquipmentTypeParameter), исключает глобальные exd/climate/temp; `ComponentFilterView`
  — убран старый guard по effective_requirements.
- `configurator/models/equipment_type_parameter.py`: `get_options()` для
  field_values/unique_field_values резолвит FK-id → названия + дедуп. НЕ мёртвый —
  используется в ai_assistant (tree_processor, api/views).
- `solenoid_valves/models/dv_model_line_item.py` (DirectionValve): структура аксессуаров.
  - `get_cable_gland_holes()` — 1:N отверстия КВ из `CableGlandHolesSet.cg1..cg4`.
  - `get_ports(target_function)` — порты с ролью fitting/silencer/plug.
  - `PORT_LAYOUT`, `DOWNGRADE_PLUGS` (5/2→3/2 глушим 4,5), `PORT_PURPOSE`, `ROLE_LABEL`.
  - Каждый порт/отверстие возвращает `purpose`, `role`, `role_label`, `thread_*`.
- Тесты `configurator/tests/test_services.py`: 2 теста под новый контракт; 29 OK.

### Документ
- `composite-selection.md`: источник кандидатов (catalog/generator/catalog_or_generator
  + фолбэк в конфигуратор), принцип «FK + детерминированный вывод», B1/B2,
  target_function/plug, purpose/role_label. Супервизор отложен.

## Изменённые файлы

```
M composite-selection.md
M configurator/api/views.py
M configurator/models/equipment_type_parameter.py
M configurator/services/filter_engine.py
M configurator/tests/test_services.py
M db.sqlite3
M frontend/src/components/header/TopMenu.vue
M frontend/src/router/index.js
M frontend/src/shared/i18n/locales/{cn,en,ru}.js
M solenoid_valves/models/dv_model_line_item.py
?? frontend/src/pages/ComplexSelectionPage.vue
```

## Что дальше (по приоритету)

1. Подключить структуру к каскаду: после выбора распределителя разворачивать N требований
   из `get_ports()` + `get_cable_gland_holes()` (фитинг/глушитель/заглушка/КВ), вместо
   статичной раскладки CompositionGroup. Прецедент — `_apply_fitting_patterns` в
   `configurator/services/cascade.py`.
2. Супервизор стыкуемости (namur/thread/flange) — отложен до сборок.
3. TODO: подтвердить `PORT_LAYOUT`/`PORT_PURPOSE`/`DOWNGRADE_PLUGS` на доменных примерах
   (5/3, namur-2, формулировки портов).
4. TODO: в описании сборки показывать «5/2 укомплектован до 3/2».
5. Фронт: числовые фильтры (kv_min, temp) пока рендерятся как select — переиспользовать
   каталожные фильтр-компоненты по `filter_type`.

## Проверки

- `cd frontend; npm run build` — собирается (chunk ComplexSelectionPage-*.js).
- `python manage.py test configurator` — 29 OK.
- `db.sqlite3` изменён безвредно (ContentType auto-create через get_for_model).

---

# SESSION — 2026-12-07 (комплексный подбор: структура аксессуаров и walkthrough)

Канон данных — `db.sqlite3`. Логика и решения — в `composite-selection.md`
(раздел 2026-12-07). Фронт — `/selector/complex` (`ComplexSelectionPage.vue`).

## Сделано

### Модель/конфиг
- `configurator/models/accessory_slot.py` (`AccessorySlot`) + миграция `0016`:
  маппинг «роль → тип оборудования» + опциональность (`source_type`, `role`,
  `equipment_type`, `group_type`). Заменил хардкод `ROLE_EQUIPMENT_TYPE`.
- Seed `seed_accessory_slots`: для directional-valve `fitting → fitting-thread-pipe`,
  `silencer → fitting-silencer`, `plug → fitting-plug`, `cable_gland → cable-gland`,
  все `optional`. Команда идемпотентна.
- `assemblies/models/component.py` + миграция `0003`: поле `accessory_meta` (JSON) —
  метаданные слота/порта (`kind/slot_code/role/group_type/purpose/thread_*`).

### Каскад (backend)
- `configurator/services/cascade.py`: `_apply_accessory_structure` строит дерево
  «тип-слот → конкретные порты/отверстия»:
  - слот — `accessory_meta.kind='slot'` (галочка «нужно/не нужно»);
  - порт/отверстие — `kind='port'|'cable_gland'`, дети слота;
  - статичные слоты производных типов из CompositionGroup заменяются, а не дополняются.
- Резьба порта/отверстия — производная от модели распределителя → кладётся в
  `cascade_params.thread_id` (не `own_requirements`).

### API
- `configurator/api/serializers.py`: `ComponentRequirementSerializer` отдаёт
  `group_type` (из accessory_meta → composition_group_node.group_type → 'optional').
- `configurator/api/views.py`: `PATCH .../requirements/ {included}` маппит статус
  (`included=False → skipped`, `True → pending/requirements_filled`).

### Фронт `/selector/complex`
- Вкладки по компонентам (слоты исключены из вкладок — они группы).
- Галочка «нужно/не нужно» на слоте/фиксированном узле (для required зафиксирована),
  у конкретных портов — нет своей галочки.
- Производные поля (`cascade_params`) рендерятся read-only с бейджем «из модели»
  (напр. резьба `G 1/4"`), редактируются только `own_requirements`.
- Клик по слоту показывает «Это группа компонентов…», а не фильтры.

### Тесты/документация
- `configurator/tests/test_services.py`: 33/33 OK (слот→компонент, замена статичных
  слотов, резьба в cascade_params, идемпотентность).
- `composite-selection.md`: дописан раздел 2026-12-07 (AccessorySlot, слот→компонент,
  резьба как производная).

## Проверки
- `manage.py check` — чисто; `makemigrations --check --dry-run` — нет изменений.
- `python configurator/tests/runtests.py` — 33 OK.
- `cd frontend; npm run build` — собирается.
- Смоук дерева (rollback): распределитель → mk(static) + слоты(фитинг/глушитель) → порты.

## Что дальше

1. Правила/шаблоны — одним механизмом `condition + assignments`, источники значений
   ТОЛЬКО из БД (FK / функция / маппинг), без literal. Расширить DerivationRule:
   источник из global/own + полноценный condition (грамматика `when`).
   Пример: `global.ex_proof → fitting.body_material=нерж`, `tube_d = f(flow)` или маппинг.
2. LLM-extract унифицировать на `param_name` каталога + автовыбор
   (1 кандидат → select; N → скоринг+порог; 0 → релаксация/вопрос).
3. Супервизор стыкуемости (namur/thread/flange) — отложен до сборок.
4. Фронт: числовые фильтры (`kv_min`, temp) пока select — переиспользовать каталожные
   компоненты по `filter_type`.
5. Косметика: на слоте можно показать сводную резьбу, если она одна для всех портов.

---

# SESSION — 2026-12-10 (правила каскада, сохранение сборок, товары заявки, модули)

Канон данных — `db.sqlite3`. Фронт конструирования сборки — `/selector/complex`,
журнал сборок — `/admin/assemblies`, заявки — `/requests/list`.

## Сделано

- **Правила каскада (DerivationRule)** — единый механизм `condition + assignments`:
  - `condition` — полноценная грамматика `when` (exact/not_exact/icontains/gte/lte/
    in/not_in/is_set + композиция all/any); неймспейсы `product.*/global.*/own.*`;
  - `source_scope` (`product/global/own`) — источник значения из продукта / глобального
    требования сборки / собственного требования родителя;
  - `assignments` — мульти-назначение `{target_param: value_spec}`, value_spec =
    `{source: поле}` / `{map: {...}}` / `{function: имя}` (значения только из БД).
  - Новые файлы `configurator/services/condition.py`, `derivation_functions.py`;
    миграция `configurator.0017`. Старый одиночный `target_param`+`transform` совместим.
- **Фронт**: числовые фильтры (`gte/lte/temp_min/temp_max`) в `ComplexSelectionPage.vue`
  рендерятся `type=number` (не select).
- **Сохранение/редактирование сборки**:
  - `POST/PATCH /assemblies/` принимают `requirement_version_id` (привязка к позиции
    заявки; перепривязка только для draft);
  - `AssemblyRequirements.snapshot` (миграция `assemblies.0004`) — полный снимок дерева
    при `fixate()` (с инлайном вложенных модулей);
  - фронт `/selector/complex`: поле названия + «Сохранить» + «Закрепить».
- **Количество + модули**: `ComponentRequirement.quantity` и `assembly_ref`
  (миграция `assemblies.0005`) — вложенная сборка-модуль; рекурсия в fork/snapshot/mbom/
  goods (с `seen`-guard от циклов).
- **Мост «сборка → товары/КП»**: `assemblies/services/goods.py` —
  `assembly_lines` (разворачивает с умножением количества) + `assembly_to_cart` +
  `assembly_to_request_goods`; `commercial/services/assembly_quotation.py` — КП (.docx)
  по сборке. Эндпоинты: `POST .../to-cart/`, `POST .../to-request/`,
  `GET .../quotation/`, `POST .../add-module/`.
- **Товары заявки**: модель `client_requests.RequestGoodsItem` (миграция `client_requests.0015`)
  + ViewSet `client_requests/goods/` + админка + `price` в сериализаторе.
  Фронт заявок: таблица «Товары» + «Добавить сборку».
- **Журнал сборок**: `AssembliesPage` — кол-во (editable), «Распечатать КП», «В корзину»;
  пункт меню «Журнал сборок» (ru/en/cn).

## Рефакторинг по итогам ревью

- PATCH сборки больше не принимает `status` (переход в fixed — только `fixate`).
- `build_assembly_snapshot` инлайнит `assembly_ref` (был неполный снимок).
- `get_assembly_ref_name` переписан явно; `quantity` в add-module валидируется.

## Проверено

- `configurator/tests/runtests.py` — 40/40 OK; `assemblies/tests/runtests.py` — 24/24 OK
  (+6 новых: goods/snapshot/модули).
- `manage.py check` — чисто; `makemigrations --check` — нет изменений; py_compile OK;
  `npm run build` OK. Смоуки: to-cart/to-request/quotation, рекурсия модуля (3×2=6).

## Что дальше

1. (отложено пользователем) LLM-extract и супервизор стыкуемости — после отладки.
2. Фронт: в карточке заявки показать цену в «Товарах» (API уже отдаёт `price`).
3. `assembly_ref` — UI-выбор «вставить модуль» уже есть; при желании — вложить модуль
   под конкретный родительский узел (сейчас вставляется в корень).
4. Сквозной смоук полного цикла: собрать → модуль → товары → КП.
5. Закоммитить накопленное.

---

# SESSION — 2026-12-10 (ревью моделей сборок: целостность, фиксы)

Канон данных — `db.sqlite3`. Ревью `assemblies` (модели + сервисы + API + мосты
goods/MBOM/КП) как Chief Engineer. Исправлено 6 дефектов; 2.1/2.2 отложены.

## Исправлено

- **fork терял `accessory_meta`** (`assemblies/services/fork.py`): `_clone_components`
  теперь копирует `accessory_meta` (метаданные портов/КВ-отверстий не теряются при форке).
- **MBOM не умножал количество модуля** (`assemblies/services/mbom.py`): в `_walk`
  добавлен множитель (родитель × ребёнок) + `seen.discard` — один модуль, вставленный
  дважды, разворачивается каждый раз (DAG).
- **`replace=True` стирал чужие строки** (`assemblies/services/goods.py`):
  `assembly_to_request_goods` удаляет только `filter(assembly=...)`;
  `assembly_to_cart` — то же, для чего в `CartItem` добавлен FK `assembly`
  (миграция `cart/0005`, применена). Новые позиции пишутся с provenance.
- **PATCH компонента обходил каскад** (`configurator/api/serializers.py`): из
  `ComponentRequirementUpdateSerializer` убран `selected_sku` (выбор только через `/select/`).
- **fixate без закреплённых модулей** (`assemblies/services/fixate.py`): guard —
  все вложенные `assembly_ref` по цепочке должны быть `fixed` (иначе snapshot
  разойдётся с живым деревом). Хелпер `_collect_module_assemblies` (транзитивно, без циклов).
- **`/bom/` игнорировал модули и множитель** (`configurator/api/views.py`): переведён
  на общий генератор `iter_assembly_lines` (`assemblies/services/goods.py`) —
  рекурсия в модули + умножение количества; структурные узлы без SKU пропускаются.
  `assembly_lines` теперь обёртка над тем же генератором.

## Проверено

- py_compile OK; `makemigrations cart assemblies --check` — «No changes».
- `migrate cart` применено (0005) к db.sqlite3.
- Тесты: assemblies 27/27, configurator 40/40.

## Отложено (согласовано)

- **2.1** — инверсия приоритета в `filter_engine._build_filter_params` (cascade
  перетирает own; фильтр должен читать `effective_requirements`).
- **2.2** — две схемы валидации (`validate_requirements` по ETP vs отбор по
  FilterDefinition; валидатор не подключён к PATCH).
- (наблюдение) `ConfiguratorPaKitPage.toggleComponent` шлёт `status` вместо `included`.

## Фронт (проверено, не менялось)

- Меню «Конфигураторы»: «Журнал сборок» → `/admin/assemblies` (AssembliesPage) — есть;
  но маршрут `meta.section='admin_section'` (guard редиректит неадмина на /login),
  пункт при этом виден всем. «Комплексный подбор оборудования» → `/selector/complex`
  (ComplexSelectionPage) — конфигуратор сборок, без ограничений. Заглушки
  `/configurator/{ea,pa}-assemblies` — PlaceholderPage.

---

# SESSION — 2026-12-11 (строгие селекторы DerivationRule на фронте)

Канон данных — `db.sqlite3`. Фронт настройки правил — `/admin/pipeline-config`
(`PipelineConfigPage.vue`), вкладка «Derivation Rules».

## Сделано

- **Доступ к странице**: маршрут `/admin/pipeline-config` требует оба права
  `ai.pipelines` + `configurator.rules` (гард поддерживает `meta.objects`).
- **Бэкенд**:
  - `DerivationOptionsView` (`GET /configurator/derivation-options/`) — опции строгих
    селекторов: `source.product_fields` (поля из `FilterDefinition.model_field`, для PA —
    `_get_pa_filter_schema`), `source.own_params`, `source.global_params`
    (`exd/temp_min/temp_max/pressure`), `target_params`.
  - `FilterSchemaView` — поле-билдер вынесен в `_build_filter_schema_fields`.
  - `EquipmentTypeParameterViewSet` + `filterset_fields=['equipment_type','is_active']`.
  - `configurator/services/model_introspection.py` — интроспекция вынесена из корневого
    `_introspect_model.py` (скрипт переведён на импорт из сервиса).
- **Фронт** (вкладка Derivation Rules):
  - Field/Param — строгие `<select>` из каталога (Field зависит от `source_scope`);
    свободный ввод убран.
  - Структурный редактор `assignments` (список «param → source/map/function»);
    `transform` переносится в assignments при загрузке (не теряется).
  - Сброс выбранных полей при смене source_type/source_scope/target_type.
- **Решено**: 9 легаси-правил DerivationRule — мёртвые (не срабатывают ни в сборках,
  ни в AI-дереве; типы electric-actuator/ea-posi/ea-int отсутствуют в реестре).
  Удаление — за пользователем.

## Проверено

- `manage.py check` чисто; `py_compile` OK; `npm run build` OK.
- Смоуки: filter-schema 200; derivation-options 200 (directional-valve 14 полей,
  PA 10 полей, нерегистрированный тип — пустые списки без падения).

---

# SESSION — 2026-12-15 (комплексный подбор: редактирование, глобальные требования, CompositionGroupReference)

Канон данных — `db.sqlite3`.

## Сделано

### Редактирование сборок в `/selector/complex`
- Маршрут `/selector/complex/:assemblyId` → тот же компонент; `loadAssembly()` грузит существующую сборку.
- Из `/admin/assemblies` кнопка «✏️ Редактировать» (список + деталь).
- Защита `fixed`: баннер, блокировка мутаций (кнопки/чекбоксы/поля + guard в методах).
- `watch` на `$route.params.assemblyId`; экран «Сборка не найдена»; сброс состояния при загрузке.

### Глобальные требования
- Убран мёртвый `pressure`, добавлен **IP** (`GET /api/configurator/ip-options/`, справочник `params.IpOption`).
- Блок Exd/Климат/IP в одну строку (2.6fr/1.8fr/0.5fr), кнопка Свернуть/Развернуть.
- Сводка значений текстом (климат = обозначение+диапазон, IP = имя, Exd = описание).
- `ExdFilter` эмитит `update:description`.

### Унификация имён параметров — Вариант C
- `FilterDefinition.global_key` (канонический ключ глобального требования).
- `_build_filter_params` маппит global→local через `global_key`; хардкод exd/temp убран, добавлен ip.
- `global_key` проставлен в filter_defs (exd/ip/temp_min/temp_max) всех каталогов + pneumatic_fittings legacy.
- `ip_id` добавлен в `global_only` (не дублируется в per-component форме).

### CompositionGroup: optional/required и ссылки
- Структура `directional-valve-cable-glands` разобрана: корень переведён в `required`, пустой узел удалён.
- Добавлена through-модель `CompositionGroupReference` (per-reference `group_type` override); миграции `ai_assistant.0021` + `assemblies.0006` (`ComponentRequirement.group_type`).
- Expander/serializer/add_reference/админка/фронт (SkillConfigPage «Тип при вставке») поддержаны.
- `fork`/`snapshot` копируют `group_type`.

### Левая панель «Состав» (редизайн)
- Узлы в стиле слотовой системы: чекбокс + статус + бейдж обязательности; под узлом артикул (клик → `/sku/:id` в новой вкладке); активный узел подсвечен.
- Убран дубль чекбокса и лента вкладок компонентов в главной панели.

### Баги
- **Vue 3: `this.$set` отсутствует** — в `onFieldChange` заменён на прямое присваивание (иначе фильтры компонентов сбрасывались, поиск не работал).
- Дропдаун «вид оборудования» отфильтрован до валидных точек входа (`selectableEquipmentTypes`).

## Проверено
- `manage.py check` чисто; `py_compile` OK; `configurator/tests/runtests.py` — 45 OK; `npm run build` OK.
- Миграции применены; ссылки перенесены (6 строк); override для pa-kit XOR задан.

## Что дальше
- Вход `/selector/complex` перевести с EquipmentType на выбор CompositionGroup (согласовано, не сделано).
- N+1 в expander (малозначимо).

---

# SESSION — 2026-12-16 (Derivation Rules: визуальный редактор + трансформации + scope)

Канон данных — `db.sqlite3`. Живой документ — `derivation-rules.md` (§12–14),
концепция — `configurator.md`. Фронт правил — `/admin/pipeline-config` → «Derivation Rules».

## Сделано

- **Легаси-чистка**: удалены 9 мёртвых правил (electric-actuator/ea-posi/pa-posi),
  остались 5 thread-правил dv→fitting/cable-gland (ids 23–27).
- **transform_mode → 5 режимов** (миграции 0022–0024): `copy | map | function |
  constant | switch`.
  - `constant` — фиксированное значение (для дефолтов, в т.ч. «Тип кабеля» КВ).
  - `switch` — цепочка условий `[{condition, value}]`, первая сработавшая ветка,
    пустой condition = else (`cascade._apply_switch`).
- **scope на CompositionGroup**: `DerivationRule.composition_group` (nullable FK),
  каскад матчит группу И предков (`get_ancestors()`); миграция configurator `0021`.
- **Групповые глобальные требования**: `CompositionGroup.default_global_requirements`
  (JSON, exd/ip/temp_min/temp_max), сидится в сборку при expand (setdefault);
  миграция ai_assistant `0022`; UI в SkillConfigPage + админка.
- **Типизированные значения**: `GET /configurator/derivation-value-options/`
  (`source_options`/`target_options`/`condition_options`; резьба→ThreadSize,
  exd→ExdOption, ip→IpOption).
- **Визуальный редактор правила**: дерево Source→scope→Field (зелёная подсветка,
  сворачивание), справа Target (по названию), Transform (map — пары, constant —
  селектор, switch — ветки), Group-scope, Приоритет (сортировка по убыванию).
- **ConditionBuilder.vue**: неймспейс (Глобальное/Собственное/Продукт) + поле +
  оператор + типизированное значение (fallback текст); all/any — read-only JSON.
- **code** правила — автоген в `save()` (`source->target:param`), read-only.

## Проверено

- `manage.py check` — no issues; `py_compile` OK; `npm run build` OK.
- Миграции: ai_assistant 0022; configurator 0021–0024; применены.

## Незакоммичено (накопленное)

- configurator: models/derivation_rule.py, services/cascade.py, services/expander.py,
  api/views.py, api/serializers.py, urls.py, admin.py, migrations/0021–0024.
- ai_assistant: models/composition_group.py, api/serializers.py,
  admin/admin_composition_group.py, migrations/0022.
- frontend: PipelineConfigPage.vue, SkillConfigPage.vue, ConditionBuilder.vue (новый).
- docs: derivation-rules.md, configurator.md, SESSION.md. db.sqlite3.

## Что дальше (по приоритету)

1. Смоук на живой сборке: switch-правило «exd ≠ общепром → значение» (проверить,
   что exd в контексте — id).
2. Смоук constant-дефолта «Тип кабеля» для КВ.
3. Отложенное: `FilterDefinition.default_value` (не подключён) — альтернатива
   констант-правилам; вход `/selector/complex` на выбор CompositionGroup.

---

# SESSION — 2026-12-17 (Derivation Rules: смоук switch/constant + фикс условия exd)

Канон данных — `db.sqlite3`. Живой документ — `derivation-rules.md` (§15),
концепция — `configurator.md`.

## Сделано

- **Смоук switch-правила №29** («exd ≠ общепром → нерж»): правило срабатывало
  ВО ВСЕХ случаях (`pipe_material_id='4'`), т.к. `global_requirements.exd` — это
  **список** id (`[2,4,16,67,78]`) или `['_none_']`/`null`, а `_coerce(список)`
  давал строковый repr → `not_exact "1"` всегда True.
- **`configurator/services/condition.py`**: `is_set` теперь считает «пусто»
  sentinel'ы `_none_`/`_empty_` (скалярно и списком); `exact`/`not_exact`/`in`/
  `not_in` сравнивают списковое `actual` поэлементно.
- **Правило №29** (данные db.sqlite3): condition перенесён в ветку switch
  (`condition=null`, `switch=[{condition: {field:global.exd, operator:is_set},
  value:"4"}]`). Теперь switch срабатывает только при реальной ВЗ.
- **UI (PipelineConfigPage)**: строка «Condition» скрыта при
  `transform_mode === 'switch'` (условия — только в ветках); для остальных режимов
  подпись «применяется ко всему правилу; у switch — условия в ветках». При входе в
  switch `d.condition` сбрасывается, `buildDerivationPayload` шлёт `condition: null`
  для switch (убрана путаница switch↔constant: switch с одной веткой «Без условия»
  + гейт == constant + гейт).
- **UI (значение цели селектором)**: `watch(drSelectedRules)` подгружал
  `target_value_options` только для `map`; теперь и для `constant`/`switch` —
  финальное значение ветки/константы выбирается типизированным селектором
  (напр. `pipe_material_id` → «Сталь нержавеющая» вместо голого `4`).
- **Лейбл «общепром» в exd-селекторе**: `DerivationValueOptionsView._opt` для
  `ExdOption` id=1 (пустые name/code, название в `exd_full_code`) отдавал «1»;
  фолбэк заменён на `str(o)` → теперь «Общепромышленное».
- **Смоук constant-дефолта «Тип кабеля» для КВ**: механизм работает —
  `resolve_derivation_params` кладёт `cable_type_id` в `cascade_params` (ниже
  own/global, т.е. дефолт). Временное правило удалено; доменное значение
  «Тип кабеля» по умолчанию — решение за пользователем.
- **Тесты**: +2 в `configurator/tests/test_services.py` (is_set со списком/
  sentinel'ами; not_exact поэлементно).
- **Комплексный подбор: точное/совместимое раздельно**
  (`filter_engine.py` + `ComplexSelectionPage.vue`): `filter_by_requirements`
  переведён на `split_mode='auto'` + `show_compatible='true'`; в `filter_results`
  добавлены `compatible_candidates`/`exact_count`/`compatible_count`/`split_filter`/
  `split_value`. Фронт: блок «Точное соответствие» (если пусто — надпись «Нет точных
  соответствий»), ниже аккордеон «Совместимые» — развёрнут если точных нет, свернут
  если есть (toggle по клику).
- **Явные глобальные правила вместо global_key**: `DerivationRule.source_type` →
  nullable (миграция configurator 0025, `null` = «любой источник»);
  `resolve_derivation_params` матчит null-source; `_build_filter_params` переписан
  (приоритет `cascade < global < own`, глобал — через null-source правила на лету,
  убран баг «cascade перекрывал own»); команда `seed_global_derivation_rules` (21 правило
  `global-><тип>:<param>`); `global_only` сужен до `climate` (exd/ip/temp в форме
  компонента как опциональные). UI: Transform первым селектором; composition_group —
  «Для всех групп». Тесты +1 (null-source), переименован test_global_rules_apply.

## Проверено

- `configurator/tests/runtests.py` — 48/48 OK (exit 0).
- `manage.py check` — no issues.
- `cd frontend; npm run build` — собирается (PipelineConfigPage chunk).
- Смоук каскада: `exd=[ids]` → pipe_material_id; `null/[]/['_none_']/['_empty_']`
  → нет pipe_material_id (после переноса условия в ветку — поведение сохранено).
- Смоук split: `filter_by_requirements(thread_id=8 G1/4)` → total=38, exact=18 (G),
  compatible=20 (R), `split_filter=thread_id`.

## Осталось / заметки

- `ExdOption` id=1 (code='') — корень «без ограничений»; в живых global_requirements
  не встречается, но `exd=[1]` дал бы срабатывание — при необходимости нормализация.
- Значения `constant`/`switch` пишутся строкой (`'4'`), FK-таргетам лучше приводить
  к `int` (на SQLite работает, но хрупко).
- Незакоммичено (накопленное): configurator (condition.py, filter_engine.py, cascade.py,
  derivation_rule.py, views.py, tests, миграция 0025, seed-команда, db.sqlite3),
  frontend (PipelineConfigPage.vue, ComplexSelectionPage.vue), + предыдущие сессии.
- UI: null-source правила теперь видны/редактируются в дереве PipelineConfigPage
  (узел «Глобальные правила» → global-поля exd/ip/temp_min/temp_max).
- **Ревью-фиксы**: P1 гейт `_build_filter_params` теперь по `equipment_type`, а не по
  `global_requirements` (constant null-source работает при пустом глобале); P2
  `source_product_field` → blank (миграция 0026) + правило без поля в UI
  (+ constant/switch не требуют Field); P4 `icontains` со списком; P5 валидация
  сериализатора (null-source + product/own запрещён для copy/map/function).

## Что дальше

- Решить доменное значение «Тип кабеля» по умолчанию для КВ и завести
  constant-правило (или `FilterDefinition.default_value` — отложено).
- Вход `/selector/complex` перевести с EquipmentType на выбор CompositionGroup
  (согласовано ранее, не сделано).

---

# SESSION — 2026-12-18 (фикс: каскад аксессуаров падал, глушители не находились)

## Причина (2)

`cascade_after_select` падал с `TypeError: Object of type PneumaticConnection is
not JSON serializable` — легаси DerivationRule копировали **FK-объекты** (без
суффикса `_id`) в `cascade_params` (JSONField). Правила:
`pneumatic_connection` → `fitting-thread-pipe.thread_type_id` и
`pneumatic_connection_thread` → `fitting-{silencer,plug,thread-pipe}.thread_id`.
Каскад обрывался, поэтому подбор аксессуаров (глушители/фитинги/заглушки/КВ)
ломался — `/select/` возвращал 500, глушители не находились.

## Сделано

- `configurator/services/cascade.py`: `resolve_derivation_params` теперь
  отдаёт JSON-safe значения (`_json_safe`: модельный инстанс → `pk`). Защитная
  сетка от повторения ошибки.
- Новая команда `manage.py cleanup_legacy_derivation_rules` (идемпотентна):
  деактивирует 5 легаси copy-правил с полями-объектами (по сигнатуре, не по id).
  Выполнена на db.sqlite3 — «Deactivated: 5».
- Корректные правила остались: `*_thread_id` → `thread_id` (#23–26),
  `pneumatic_connection_thread_id` → `pipe_diameter` (function, #27).

## Проверено

- `python configurator/tests/runtests.py` — 48/48 OK (skipped=1).
- `manage.py check` — no issues.
- Смоук: распределитель G-1/4 → слоты + порты; каскад не падает; глушители
  находятся (`thread_id=8` → total=6, exact=3, compatible=3).

## Ответ (1) — глобальные требования

Отдельные правила писать **не нужно** — они уже сеются автоматически командой
`seed_global_derivation_rules` из `FilterDefinition.global_key` (21 null-source
правило `global-><тип>:<параметр>`). Проверено: exd/ip/temp_min/temp_max из
`global_requirements` доходят до фильтра компонента через
`resolve_derivation_params(source_type=None, ...)` в `_build_filter_params`.

Нюансы (не блокеры):
- `exd` в глобале — список id; фильтр даёт exact=0/compatible=N (нет «точного»).
  **Решено (2026-12-18):** сохраняется `exd_exact_id` + `exd_selection`, см. ниже.
- `exd=['_none_']` → фильтр игнорировался (= «общепром», всё показывалось).
  **Решено (2026-12-18):** сентинелы нормализованы в `build_filter_lookup`
  (`['_none_']` → `__isnull=True`, `['_empty_']` → `__in=[]` — как скалярные)
  и в PA-пути `_match_exd_for_model_lines`.
- Правила сеются только для фильтров с `global_key`; при новых каталогах —
  перезапустить `seed_global_derivation_rules`.

Прочее (2026-12-18, по итогам review):
- `saveGlobalReqs` — дебаунс 150 мс (Exd эмитит 3 события подряд → один PATCH).
- Данные: `ClimaticZoneCategory(code='o')` name `'0'` → `'О'` (designation «О4», не «04»).
- `exd_id_exact` не применяется, если компонент задал свой `exd_id` (guard в `_build_filter_params`).

## Рекомендации по выбору (2026-12-18)

Новая модель `configurator.SelectionRecommendation` (миграция 0027): текстовая
рекомендация (Markdown + i18n title/text) для пары `source_type → target_type`.

- Admin CRUD: `/api/configurator/admin/selection-recommendations/` (ViewSet +
  сериализатор + router + Django-admin).
- Публичный эндпоинт: `GET /api/configurator/recommendation/?source_type=&target_type=`
  (точное совпадение → глобальная source=null).
- Фронт CRUD: `/admin/selection-recommendations` (`SelectionRecommendationPage.vue`),
  пункт меню «Рекомендации по выбору» (ru/en/cn).
- Попап в сборке: кнопка «💡 Рекомендация» в панели фильтров приёмника
  (`ComplexSelectionPage`), Markdown рендерится `marked`. Источник ищется как
  ближайший предок-не-слот (слот — «группа», а не устройство).
- Сид `manage.py seed_selection_recommendations`: 5 рекомендаций
  (dv→cg, lsb→cg, dv→fitting, dv→silencer, dv→plug) + слот `lsb-cable-gland` +
  правило `lsb.cable_gland_thread_id → cable-gland.thread_id` + правило
  `global.temp_min ≤ -40 → fitting-thread-pipe.pipe_material_id = нерж` (switch).
- LSB: `LimitSwitchBox.get_cable_gland_holes()`/`cable_gland_thread_id` (M2M-набор
  отверстий корпуса), для разворота КВ-аксессуаров.

## Exd: точный id + сохранение каскада (2026-12-18)

Заказчик указывает Exd на разной глубине («Exd», «Exia», «Exd IIB», «Ex IIC T5»).
Теперь `global_requirements` несёт три поля (см. `derivation-rules.md` §17):

- `exd` — список совместимых `ExdOption.id` (фильтр, без изменений).
- `exd_exact_id` — точный id → пробрасывается в `_build_filter_params` как
  `exd_id_exact` (hint для разделения exact/compatible).
- `exd_selection` — `{method_id, method_code, type_id, type_code, group_id,
  group_code, temp_id, temp_code, description}` для отчёта и условий правил.

Фронт: `ExdFilter.vue` эмитит `update:selection` (+ `update:exactId` уже был);
`ComplexSelectionPage.vue` сохраняет `exd_exact_id`/`exd_selection` в globalReqs.

Условия правил — только «Общепром / Exd / Exia»:
- «есть ВЗ» → `global.exd_selection.method_code is_set`;
- «Exd» → `method_code exact 'd'`; «Exia» → `type_code exact 'ia'`.

## Климат: сохраняем обозначение заказчика (2026-12-18)

Аналог exd. `ClimateFilter` эмитит структуру в `update:temps`, а
`ComplexSelectionPage` кладёт в `global_requirements.climate_selection`:
`{zone_id, zone_code, zone_name, placement_id, placement_code, condition_id,
designation, manual}`. `temp_min`/`temp_max` остаются для фильтра;
`designation` («УХЛ4») — что указал заказчик. Ручной ввод → `manual: true`,
`designation: null`. См. `derivation-rules.md` §18.

## Заметки (оставлено как есть, на усмотрение пользователя)

- Дубль-правило #62 (`cable_gland_thread_id` → cable-gland.thread_id, дубль #23) —
  оставлено (безвредно).
- #61 (global.exd → dv.exd_id, source_type=dv — мёртвое) — **удалено** (2026-12-18).
- Константы #66–68 (`thread_inner_outer_id='2'` наружн.) для фитингов/глушителей/
  заглушек — бизнес-правило, JSON-safe; проверить, всегда ли «наружн.».
- #29 (exd → pipe_material нерж, switch) — **переведено** на `method_code is_set`
  (2026-12-18; было мёртвое `not_exact '1'`).

---

# SESSION — 2026-12-18 (доп.: XOR/лейблы/скролл + автоназвание и дедуп сборок)

Канон данных — `db.sqlite3`.

## Баги комплексного подбора (левая панель)

- **`expander.py`**: защита от циклов была через глобальный `seen` — повторные
  ссылки на один узел из разных веток (ромб, напр. «БКВ со скобой и КВ» дважды)
  отбрасывались как «цикл». Заменено на снапшот цепочки предков
  (`ancestors | {cg_node.id}`) — ромбы разворачиваются, истинный цикл режется.
- **«Группа» → название группы**: `ComponentRequirementSerializer` отдаёт
  `composition_group_name`; `nodeLabel` использует его (было голое «Группа»).
- **XOR как radio**: `isXorChild()` + `toggleIncluded()` — при включении варианта
  остальные братья/сёстры выключаются (статус берётся из ответа PATCH, не хардкод).
- **Скролл**: `.tree-panel` получила `max-height` + flex, `.tree` — `overflow-y:auto`.
- **`dv_model_line_item.py`**: `_get_exd_id_options()` — у DirectionValve поле
  `exd_id` в комплексном подборе имело 0 опций (CUSTOM data source без метода);
  теперь 27 опций.

## Автоназвание и дедупликация сборок (согласовано)

Решения пользователя: формат названия **B** `{model_code главного} · ASM-{номер}`;
префикс **ASM**; при закреплении **возвращать существующую** одинаковую сборку +
предупреждение; главный тип — **явно заданный** (`main_equipment_type`).

- **Модели**: `CompositionGroup.main_equipment_type` (ai_assistant 0023, + data-migr
  0024: pa-kit→pneumatic-actuator, directional-valve-cable-glands→directional-valve,
  positioner-kit→pa-posi, Ручной дублер→manual-override); `AssemblyRequirements.fingerprint`
  (assemblies 0007) + partial unique `UniqueConstraint(fields=[fingerprint],
  condition=Q(status="fixed"))` (assemblies 0008).
- **`assemblies/services/identity.py`** (новый): `compute_assembly_fingerprint`
  (SHA-256 канонического состава: composition_group + global_requirements +
  по компонентам equipment_type/included/quantity/own_requirements/selected_sku_id/
  group_type/accessory_meta, вложенные модули инлайн), `get_assembly_main_component`
  (main_equipment_type → фолбэк первый не-slot), `generate_assembly_name`
  (через `DocumentNumerator.get_next_code('ASM')`).
- **`fixate()`**: fingerprint → дедуп среди fixed (только «содержательные» сборки с
  выбранным SKU; у пустых fingerprint=None — не конфликтует с констрейнтом);
  на дубле возвращает существующую, текущий draft не фиксируется. Автоназвание
  присваивается при закреплении.
- **API**: `POST /fixate/` возвращает `reused:true/false`; при reused удаляет
  избыточный draft. Сериализатор: `fingerprint`, `main_equipment_type_code`.
- **Фронт**: `fixateAssembly` — при reused жёлтое предупреждение «…использована
  существующая #N» + подгрузка существующей; `draftNamePreview` — подсказка
  `{model_code главного} (черновик)` под полем названия (номер ASM не тратится
  до закрепления).

## Проверено

- `configurator/tests/runtests.py` — 48 OK; `assemblies/tests/runtests.py` — 27 OK.
- `manage.py check` чисто; `py_compile` OK; `npm run build` OK.
- Смоук: одинаковые составы → равный fingerprint; второй fixate вернул первую
  (reused=True, draft остался); пустые → fingerprint=None, обе фиксируются;
  `main_equipment_type_code=pneumatic-actuator` в сериализаторе.

## Открытые хвосты (на усмотрение)

- Киты #13 «БКВ со скобой и КВ» и #17 «ФР со скобой» не содержат устройств
  `lsb`/`fr` (только аксессуары) — main_equipment_type им не ставился; при желании
  добавить `lsb`/`fr` в equipment_types и проставить main.
- Нет китов для ЭП (`electric-actuator`/`ea-*`) и «арматура+привод».
- Ручное имя при закреплении пока перезаписывается автоназванием (пункт «сохранять
  ручное имя» не сделан).

---

# SESSION — 2026-12-21 (Derivation Rules: пагинация редактора + пересчёт каскада при смене глобалов)

Канон данных — `db.sqlite3`. Документ — `derivation-rules.md` (§19).

## Сделано

- **AGENTS.md** актуализирован под фактическую структуру (Django в корне,
  `frontend/` — Vue 3 + Vite SPA, `nuxt-app/` заморожен) + правило синхронизации
  между сессиями (`.codewhale/handoff.md`).
- **Пагинация:** `DerivationRuleViewSet.pagination_class = None`,
  `EquipmentTypeParameterViewSet.pagination_class = None`
  (`configurator/api/admin_views.py`) — редактор `PipelineConfigPage` получает все
  42 правила и все 82 параметра, а не первые 15.
- **global_requirements:** `AssemblyDetailView.patch` для draft-сборки вызывает
  `recompute_all_derivations`, затем `resolve_all_components`
  (`configurator/api/views.py`) — устаревшие `cascade_params` потомков больше не
  остаются после смены глобальных требований.
- `.codewhale/handoff.md` разблокирован в `.gitignore` (`.codewhale/*` +
  `!.codewhale/handoff.md`) для переноса через Git.

## Проверено

- API: `GET /api/configurator/admin/derivation-rules/` — 200, список 42;
  `equipment-type-parameters` — 200, список 82.
- Смоук на копии БД через HTTP API: после PATCH глобалов (temp_min -20, exd снят)
  `fitting-thread-pipe.cascade_params` без `pipe_material_id`, `effective` обновлён.
- `configurator/tests/runtests.py` — 48/48 OK (skipped=1); `manage.py check` — no issues.

## Открытые хвосты

- Правила 32/33 (self-target directional-valve) — мёртвые, нужно доменное решение.
- Правило 70 (пустой source_product_field) не видно в дереве редактора.
- Дубль 23/62; условия 29/70 на `global.exd_selection.*` вне селектора условий.
---

# SESSION — 2026-12-21 (Provenance требований: вычисляется на лету)

## Сделано

- `cascade.py`: `resolve_derivation_params_detailed` (params + sources),
  `component_source_context`; `resolve_derivation_params` — прежняя обёртка.
- `configurator/services/provenance.py`: `build_requirement_sources`
  (own / global / derivation, приоритет own > global > derivation, с кэшем).
- `ComponentRequirementSerializer` → `requirement_sources` (read-only).
- `filter_engine.filter_by_requirements` → `filter_results.param_sources`.
- `ComplexSelectionPage.vue`: бейдж «авто»/«глоб.» + тултип с источником
  (правило, scope, поле, тип-источник); `effectiveValue` видит глобальные.

## Проверено

- `runtests.py` — 55/55 OK (skipped=1), `ProvenanceTest` (7 тестов).
- `manage.py check` — no issues; `npm run build` — OK.
- Смоук на боевой БД: `requirement_sources` у fitting-silencer заполнен.

## Открытые хвосты

- Сценарная модель глобальных требований (обсуждение) — не реализована.
- Из прошлой сессии: правила 32/33, правило 70 в дереве, дубль 23/62,
  условия на `global.exd_selection.*`.
---

# SESSION — 2026-12-21 (Компактная карточка DerivationRule + sorting_order)

- `DerivationRule.sorting_order` + миграция `0028` (применена).
- `PipelineConfigPage.vue`: строка Source–Transform–Target–Target field с
  заголовками, вторая строка Группа–Приоритет–Порядок сортировки,
  сортировка списка «по приоритету» / «по порядку», `Condition` → «Если»,
  пояснение в попапе по «?», чекбокс Active оставлен.
- Проверено: `runtests.py` 55/55 OK, `manage.py check` OK, `npm run build` OK.
---

# SESSION — 2026-12-21 (Сценарная модель глобальных требований — ПЛАН)

Решения: хранение = JSON-поле на CompositionGroup; сценарий = показ + применение;
условие = статический CG + динамический состав. Реализация — позже, Режим 2.
Проверил client_requests: старые per-type модели требований удалены (0013),
дублирования нет; значения живут в AssemblyRequirements.global_requirements.
Полный план — derivation-rules.md §21 (контракт JSON, backend/frontend, этапы, риски).

---

# SESSION — 2026-12-22 (Derivation Rules: is_not_set, попап-хелпер, копирование)

- condition.py: оператор is_not_set («Не задано») = _is_blank (пусто/sentinel).
- ConditionBuilder.vue: пункт «Не задано», без поля значения; работает и для switch.
- PipelineConfigPage.vue: попап «?» — перенос строк (снят унаследованный nowrap),
  закрытие по клику вне .dr-help-wrap или через 3 с; кнопка ⧉ копирует правило
  в том же типе оборудования, code очищается → сервер даёт base-2, base-3.
- Тесты: test_is_not_set, test_duplicate_rule_code_gets_suffix.
- Проверено: runtests.py 57 OK (skipped=1), manage.py check OK, npm run build OK.


---

# SESSION — 2026-12-22 (selector/complex: проброс глобальных требований в форму компонента)

- **Диагноз:** сервер считает глобальные правила для «Соленоидный клапан» корректно
  (requirement_sources: exd_id=[2,4,16,67,78], ip_id=5, work_temp_min=-60; фильтр
  даёт 40 точных кандидатов). Ломается отображение: saveGlobalReqs в
  ComplexSelectionPage.vue делал PATCH и выбрасывал ответ; assembly оставался
  со старыми (пустыми после создания) requirement_sources, поэтому форма
  компонента не видела глобальные значения до «Обновить»/перезагрузки.
- **Фикс:** ответ PATCH применяется к assembly + _syncSelectedComponent()
  (own/cascade/requirement_sources/filterResults выбранного узла);
  refreshAssembly тоже синхронизирует выбранный компонент.
- **exd_id-список в форме:** fieldOptions показывает массив совместимых id
  одной опцией с описанием выбора (exd_selection.description), а не — 2,4,… —.
- Проверено: API-сценарий POST→PATCH на копии БД (до фикса requirement_sources
  пусты до PATCH, после — заполнены); 
runtests.py 57 OK, manage.py check OK,
  npm run build OK. Живой браузерный тест не выполнен: Playwright-контекст не
  пропускает sessionid-cookie (403 на /ai-assistant/*), логин пользователя неизвестен.


---

# SESSION — 2026-12-22 (тестовый аккаунт test100500)

- В локальной БД создан тестовый вход: login test100500, password 123456
  (ProjectCustomerUser id=9, customer «Архимед» id=1, роль system_admin,
  группа administrators; Django User cust_1_test100500, is_staff=True,
  is_superuser=False — is_staff нужен для IsAdminUser на /api/ai-assistant/*).
- Проверено на живом сервере localhost:8000: POST /api/auth/login/ -> 200,
  неверный пароль -> 400; /api/auth/me/ 200, /api/ai-assistant/equipment-types/ 200 (25),
  /api/ai-assistant/composition-groups/ 200 (13), /api/configurator/ip-options/ 200 (6),
  /api/configurator/assemblies/ 200, /api/configurator/admin/derivation-rules/ 200 (42).
- Информация о логине/пароле занесена в AGENTS.md §7 (пометка: только локально).

---

# SESSION — 2026-12-22 (exact/compatible split + гонка фильтра по резьбе)

- **Баг split** (`core/models/smart_catalog_mixin.py`): базис разделения
  exact/compatible — последний splittable-фильтр; `temp_min` перекрывал
  `thread_id`, из-за чего точный фитинг CLMA-8M-4G (G 1/4") уходил в «Совместимые».
  Теперь приоритет у `THREAD_COMPATIBLE`/`FUNCTION_COMPATIBLE`. Проверено: CR 5256
  → exact `[CLMA-8M-4G]`, compatible `[CMC-8M-4R, CLMA-8M-4R]`, split=thread_id.
- **Гонка фильтров** (`frontend/src/shared/composables/useCatalog.js`):
  `onFilterChange` батчит несколько change одного тика в один `fetchData()`;
  `fetchSeq` отбрасывает устаревшие ответы. Проверено в браузере (Playwright):
  фитинги G→G1/4 — один запрос, 38; кабельные вводы NPT 1/2"→67, NPT 3/4"→82.
- Тесты: `configurator/tests/runtests.py` 57 OK; `pneumatic_fittings.tests.test_fk_cascade`
  10 OK; `test_kind_catalogs` exit 0; `manage.py check` OK; `npm run build` OK.
