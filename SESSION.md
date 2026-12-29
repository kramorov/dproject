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
  переведён на `split_mode='auto'` + `show_compatible='true'`; в результат
  `filter_by_requirements` добавлены `compatible_candidates`/`exact_count`/`compatible_count`/`split_filter`/
  `split_value` (кандидаты в БД не сохраняются — только в памяти фронта). Фронт: блок «Точное соответствие» (если пусто — надпись «Нет точных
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
- `filter_engine.filter_by_requirements` → `param_sources` в возвращаемом dict
  (в БД не сохраняется).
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
---

# SESSION ? 2026-12-23 (??????: ????????, ??????? ?????????????, ??????? ?????, ????????????? ???)

## ???????

### ???????? ?????? (`/admin/assemblies`)
- `assemblies/services/delete.py::delete_assemblies(ids)` ? ????????? ????????
  ? ??????????; ?????????? ???????? (`ComponentRequirement.assembly ? CASCADE`),
  ??????? ?????? (`CartItem`, `RequestGoodsItem`, `ComponentRequirement.assembly_ref`) ? `SET_NULL`.
- `configurator/api/views.py`: `DELETE /api/configurator/assemblies/{id}/`
  (`AssemblyDetailView.delete`) ? `POST /api/configurator/assemblies/bulk-delete/`
  (`AssemblyBulkDeleteView`, ????????? ????????? `ids`).
- ?????: ??? ????????? ????????? ??????? `SystemObjectPermission`
  (`required_object='configurator.rules'`, `required_action='edit'`) ? ?????? ? 403.
- ????? `frontend/src/apps/assemblies/App.vue`: ??????? ????????? ? ??????,
  ?????? ???????? ??? / ????? ??????????, ??? ??????? ????????? (N)? ? confirm,
  ????????? ????????? ?????; `api.js` ? `remove(id)`, `bulkDelete(ids)`.

### ??????? ? ???? ?????????????? `/selector/complex/{id}`
- `frontend/src/pages/ComplexSelectionPage.vue`: ??????? ??? ???????,
  ?? ?????? ?????????????, ??? ?????? ?????, ??? ???????????? ???
  (`activeTab`); ?????? ????? ???????? ???????; ??? ????? ?????? ????????? ????????????.
- `GET /api/configurator/assemblies/{id}/compliance/` ? `configurator/services/compliance.py`
  (`build_assembly_compliance`, `build_component_compliance`):
  - ?? ??????? ????????? (?? `skipped`) ?????????? ? ???? ???????:
    ????????????, ??????? ???????, ????????? ? ????????, ????????? ??????????
    ??????????, ????????;
  - ?????? ? ?? `build_filter_params` (own/global/cascade), ?????? ?????????????;
    ???????? ? ?? `build_requirement_sources` (`own/global/derivation`);
  - ?????? ? ?? ????????? `FilterDefinition`: exact/compatible/mismatch,
    `ip_rank` (?? `ip_rank`), `exd_compatible` (`classify_match` c `*_exact`),
    `thread_compatible`/`function_compatible` (`classify_match` + fallback lookup),
    `temp_min/max`/`min/max` (directional), `contains`, `boolean`;
    ??????????? ???? (`fk_cascade`, `compatible_cascade`, `climate_cascade`) ? ???? ???????;
  - ????????? ? ????????????? ????? `MATERIAL_RANKS` (??????? < ???????? < ????? <
    ?????? < ??????/NI < ????? < ????. ?????); ?????????? ??????? ?? `fd.source_model`
    (????????, `CableGlandBodyMaterial` ? ??), ?????? ????? `BR/NI/SS`;
  - PA-????? (`_pa_rows`) ? ??? `pneumatic-actuator` ???? ????? ?????????? ?????
    (`_PA_FIELD_SPECS`), ????? `PneumaticActuatorCatalogItem` ?? `sku_id`/`body_id+variety`,
    ?????? ? ?? `BodyThrustTorqueTable` ?? ????????, Exd ? ?? ?????? id + `exd_exact_id`;
  - ??? provenance ? option-???? ? ?? ??? ?????? (??? N+1).
  - ????????? helper'?: `filter_engine.build_filter_params`/`is_empty_filter_param`,
    `FilterDefinition.get_nested_attr`/`get_m2m_ids` ? compliance ?? ???????? ?????????.
- `GET /api/configurator/assemblies/{id}/price/` ? `assemblies/services/price.py::build_assembly_price`:
  ?????? `assembly_lines` + `_resolve_sku_price` (sku_id, code, name, quantity, price, sum,
  path), ????, `missing_prices`.
- ??????? ????????????? ??? ? ?????????? ????????????
  `GET /api/configurator/assemblies/{id}/quotation/` (.docx) + ?????? ???????/?????.

## ?????????

- `python manage.py check` ? no issues.
- `python configurator/tests/runtests.py` ? 65 OK (skipped=1), ??????? ?????
  `configurator/tests/test_compliance.py` (8 ??????: directional, ????? ??????????,
  generic/PA-?????, ????????, ????).
- ?????? ????? `APIClient`: compliance/price ?? ?????? 548 ? 200; bulk-delete ?
  `{deleted: N}`, ?????? ids ? 400; DELETE ? 204/404; ?????? ? 403, `test100500` ? 204.
- SFC `ComplexSelectionPage.vue` ? `assemblies/App.vue` ????????????? `@vue/compiler-sfc` ??? ??????.
- `npm run build` ? `frontend/` ?? ???????? ? ??????????? `node_modules/dompurify`
  (???????????????? ????????; ????? ?????? ? `frontend/package.json`).

## ???????? / ?????

- ?????????? `dompurify` (npm install) ? ??????????? ?????.
- ????? ?????????? ? ?????????; ???????? ??????? ???? ?????? ??????? ?? ???????
  (????????/?????????). ???????? ?? ????? ? ??????? ?????????.
- `db.sqlite3` ? ??????? ?????? ??????? (????????? ??????, ?? ?????????).


---

# SESSION — 2026-12-24 (единая семантика сравнения и рейтинг кандидатов)

## Сделано

- `configurator/services/matching.py` — новый сервис единой семантики «требование vs факт»
  и рейтинга кандидатов:
  - `MatchResult(assessment, reason, margin, margin_kind, penalty, fit)`;
  - `numeric_match` (температура/числа; `margin` — запас в `°C`/единицах),
    `ip_match` (`ip_rank`, `margin_kind='IP-ранг'`), `material_match` (шкала
    `MATERIAL_RANKS`/алиасы `BR/NI/SS`, `margin_kind='шкала материалов'`),
    `evaluate_filter` (EXACT/THREAD/FUNCTION/EXD/BOOLEAN/CONTAINS +
    `parameter_rule_code` ip/exd/temp для каталогов вроде cable_glands),
    `exd_margin` (рейтинг группы + температурного класса, с кэшем);
  - рейтинг: `score_candidate`, `rank_items`, `rank_model_items` — «ближайший к
    требованию» (как DA-привод), ties сохраняют исходный порядок;
    `_ranking_queryset`/`_path_kind` — select_related/prefetch_related по `_meta`,
    кэши `exd_cache`/`ip_cache` (устранён N+1);
  - задел под вариант C: `weights` в `score_candidate`/`rank_items` и
    `rule_weights(equipment_type)` (читает `ParameterRule.priority`);
    по умолчанию веса единичные;
  - `torque_score_sr`/`torque_score_da` — формулы `TorqueSelectorService`
    перенесены дословно; `pneumatic_actuators/services/torque_selector.py`
    делегирует в matching (логика не менялась).
- `configurator/services/compliance.py`:
  - локальные копии `MATERIAL_RANKS`/`_eval_*` заменены обёртками над `matching`;
  - generic- и PA-строки отдают `margin`/`margin_kind`;
  - PA-оценка переведена на `MatchResult` (`_pa_match`/`_pa_match_exd`/`_pa_match_torque`);
  - Exd-compatible штраф не ниже 0.25 (`fit < 1.0`, не путается с exact);
  - удалены мёртвые `_evaluate`/`_eval_ip`/`_to_bool` и лишние импорты.
- `configurator/services/filter_engine.py`:
  - удалён мёртвый блок `_load_bindings/_relax_soft_params/_get_relaxed_values/_
    score_and_sort/_score_torque_proximity/_calculate_deviation`;
  - после `apply_filters_and_split` кандидаты и `compatible_candidates`
    ранжируются `rank_model_items` (`match_penalty`, `match_fit` в карточке);
  - ошибка ранжирования логируется с `exc_info=True`.
- `configurator/tests/test_matching.py` (16 тестов) подключён в `runtests.py`.

## Проверено

- `python manage.py check` — no issues.
- `python configurator/tests/runtests.py` — 84 OK (FAIL 0, ERROR 0).
- Смоук сборки 549: compliance отдаёт `margin`/`margin_kind` (generic и PA);
  кандидаты компонента 5273 — `match_penalty`/`match_fit`; `rank_items`
  делает 2 запроса (кэши Exd/IP), суммарно 315 против 300 без ранжирования.

## Решения

- Вариант B с оглядкой на C; пневмоприводы — только перенос в `matching` без
  изменения логики; для остальных «чем ближе к требованию, тем выше».
- `db.sqlite3` и `.playwright-mcp/*` не коммитились; коммит — пользователь.

---

# SESSION — 2026-12-27 (расчёт цены сборки: скидки, валюта, калькулятор, сохранение)

Страница `/selector/complex/549`, вкладка «💰 Расчет цены».

## Сделано

### Модели и миграция
- `assemblies/models/price_calculation.py`: `PriceCalculation` (сборка, имя, валюта КП,
  вид цены, `rates_date`, снимок курсов `exchange_rates` JSON, автор, даты) и
  `PriceCalculationItem` (строка: sku, code, name, path, quantity, base_price_rub,
  price_no_discount, discount_pct Decimal(5,3), price, sum, supplier_price,
  supplier_currency, markup_pct Decimal(6,3)).
- `assemblies/migrations/0010_price_calculation.py` — применена к локальной `db.sqlite3`.
- `assemblies/models/__init__.py` — экспорт новых моделей.

### Сервис `assemblies/services/price.py`
- `build_assembly_price(assembly, calculation=None, currency=None, price_variety=None)`:
  все выбранные позиции сборки попадают в таблицу (даже без цены в БД; `missing_prices`
  только считает такие строки, но не исключает их);
  `price_no_discount` — цена из `PriceHistory` выбранного вида цены, приведённая к валюте КП
  по `ExchangeRate` (`convert_amount`, курс за 1 единицу к RUB); `discount_pct` 2+3 знака
  (макс 99.999, положительное — скидка, отрицательное — наценка);
  `price = price_no_discount × (1 − discount_pct/100)`; `sum = price × quantity`.
- `save_price_calculation(assembly, data, user)` — создать/обновить снимок расчёта
  (items пересоздаются); валидация валюты/вида/SKU/валюты поставщика.
- `compute_price_no_discount(supplier_price, supplier_currency, target_currency, markup, rates)`
  — цепочка калькулятора: валюта поставщика → RUB → наценка → валюта КП.
- `apply_prices_to_db(assembly, data)` — запись в `PriceHistory`: себестоимость
  (вид «Закупочная с НДС» по умолчанию, `sc-with-vat`) в валюте поставщика; розничная
  («Розничная с НДС», `rrp-with-vat`) в валюте КП и (если валюта ≠ RUB) в рублях по курсу.
  Запись — `write_current_price` с деактивацией `is_current` по (sku, вид цены, валюта).

### API `configurator`
- `GET /api/configurator/assemblies/{id}/price/` — query `calculation_id`,
  `currency_id`, `price_variety_id`; `AllowAny`.
- `POST/DELETE /api/configurator/assemblies/{id}/price-calculations/` — сохранить/удалить
  расчёт; `SystemObjectPermission` (`configurator.rules`, `edit`).
- `POST /api/configurator/assemblies/{id}/price/apply/` — записать цены в БД;
  `SystemObjectPermission` (`admin.prices`, `edit`; у `administrators` право `manage`).
- `GET /api/configurator/assemblies/{id}/quotation/` — `calculation_id` в query;
  исправлена отдача `.docx` (`HttpResponse` вместо DRF `Response`, ранее падало 500
  на JSON-сериализации байтов); нечисловой `calculation_id` → 400, чужой/несуществующий
  расчёт → 404.

### КП
- `commercial/services/assembly_quotation.py::build_assembly_quotation(assembly, calculation=None)`
  — строится по `build_assembly_price` (все позиции, скидка, валюта), 8 колонок:
  № / Артикул / Описание / Кол-во / Цена без скидки / Скидка/наценка, % / Цена / Сумма.
- `commercial/services/quotation.py`: `_fmt_pct`, `_append_table` поддерживает
  `table_headers`/`extended_table` (для корзины — прежние 6 колонок и «Итого»).

### Фронт
- `frontend/src/apps/assemblies/components/PriceCalculationPanel.vue` (новый, `<script setup>`):
  селекторы «Валюта КП» и «Вид цены», список сохранённых расчётов, имя расчёта,
  редактируемые колонки Кол-во / Цена без скидки / Скидка-наценка / Поставщик,
  расчётные «Цена» и «Сумма», итог, «Сохранить расчёт», «Удалить», «Записать цены в БД»,
  модалка-калькулятор (цена поставщика, валюта, наценка → цена без скидки в валюте КП).
- `ComplexSelectionPage.vue`: вкладка «Расчет цены» рендерит панель; выбранный расчёт
  (`priceCalculationId`) передаётся в формирование КП; убраны старые таблица/предупреждение.
- `frontend/src/apps/assemblies/api.js`: `price(id, params)`, `savePriceCalculation`,
  `deletePriceCalculation`, `applyPrices`, `quotation(id, params)`.

## Проверено

- `python manage.py check` — no issues.
- `python configurator/tests/runtests.py` — 93 OK (добавлено 9 тестов расчёта цены).
- `python assemblies/tests/runtests.py` — 27 OK.
- `cd frontend; npm run build` — ✓ built.
- Смоук API на копии БД (сборка 549): GET price 200 (4 позиции, missing 4),
  POST расчёт 201 (total 7000), GET сохранённый 200, GET quotation 200 (.docx 38 КБ),
  POST apply 200 (count 4), DELETE 200.

## Правки по ревью 2026-12-27

- `price/models/price_history.py`: `_priority_current_queryset` — детерминированный
  выбор актуальной цены без валюты: сначала RUB, затем `-price_date`, `-id`.
  `get_current_price`/`get_current_price_by_sku` используют его (раньше при двух
  актуальных валютах результат зависел от порядка записей).
- `assemblies/services/price.py`:
  - `get_latest_rates` берёт самую свежую дату каждой валюты отдельно (валюта без
    курса на общую max-дату больше не выпадает); `nominal` учитывается.
  - `save_price_calculation`: нечисловой/несуществующий `calculation_id` → `ValueError`.
  - `apply_prices_to_db`: валюта КП обязательна и валидна; переданные, но несуществующие
    `retail_variety_id`/`cost_variety_id` → `ValueError`; SKU вне сборки пропускаются.
- `configurator/api/views.py`: `_int_param` — нечисловые `calculation_id`/`currency_id`/
  `price_variety_id` → 400 (было 500); apply — право `admin.prices/edit`;
  quotation — 404 на чужой расчёт.
- `PriceCalculationPanel.vue`: `roundHalfUp` (как Python ROUND_HALF_UP),
  подтверждение потери несохранённых правок при смене валюты/вида цены и
  сохранённого расчёта, `reload()`/`load()` через `defineExpose`,
  обновление панели после `refreshAssembly` в `ComplexSelectionPage.vue`.
- Тесты (`configurator/tests/test_compliance.py`, `PriceServiceTest`): приоритет RUB
  при мультивалютной записи, валидация валюты/видов/SKU в `apply_prices_to_db`,
  нечисловые id в `save_price_calculation` и API (400), курсы по каждой валюте,
  `build_assembly_quotation` по сохранённому расчёту (8 колонок, скидка).

## Проверено (после правок по ревью)

- `python manage.py check` — no issues.
- `python configurator/tests/runtests.py` — 99 OK (skipped=1), EXIT=0.
- `python assemblies/tests/runtests.py` — 27 OK, EXIT=0.
- `cd frontend; npm run build` — ✓ built, EXIT=0.

---

# SESSION — 2026-12-27 (часть 2: документ установки цен, комплексный документ)

## Старый PriceDocument: учёт валюты
- `price/models/price_document.py`:
  - `register_changes()` деактивирует `is_current` по тройке (sku, вид цены,
    **валюта**) — раньше без валюты, что гасило цены других валют;
  - `unregister_changes()` восстанавливает `is_current` отдельно по каждой
    валюте (группировка `affected` с `currency_id`).

## Комплексный документ установки цен (новый)
- `price/models/complex_price_document.py`: `ComplexPriceDocument(AbstractDocument)`
  (`NUMERATOR_PREFIX='ЦЕНА-К'`; `assembly` SET_NULL related_name `price_documents`,
  `calculation` SET_NULL, `default_price_variety/default_currency`,
  `cost_price_variety/cost_currency`, `rates_date`, `exchange_rates` JSON) и
  `ComplexPriceDocumentItem` (`document` items, `sku` PROTECT, `price_variety`,
  `currency`, `price`, `comment`, `sorting_order`).
- `price/models/price_history.py`: новый FK `source_complex_document` SET_NULL
  (related_name `history_records`) — аудит и откат для нового документа.
- Миграция `price/migrations/0015_complex_price_document.py` — **применена** к `db.sqlite3`.
- `price/services/complex_document.py`:
  - `build_document_from_assembly(assembly, data, user)` — из расчёта цены сборки:
    розничная (вид цены + валюта КП) и RUB-дубль по курсу ЦБ для не-RUB валюты;
    себестоимость (вид `sc-with-vat` по умолчанию) в валюте поставщика; дубли
    схлопываются; сортировка SKU → тип цены → валюта; черновик с курсами;
  - `save_document` («Записать», без PriceHistory), `post_document` («Провести»),
    `unpost_document` (отмена, восстановление прошлых цен по валютам);
  - `serialize_document` / `document_list`.
- Проведение/отмена — методы `ComplexPriceDocument.register_changes/unregister_changes`
  с учётом валюты (по тройке sku × вид × валюта).
- API:
  - `POST /api/configurator/assemblies/{id}/price-document/` — сформировать черновик
    (`admin.prices/edit`);
  - `GET/PUT/DELETE /api/admin/prices/complex-documents/<pk>/` — детали / «Записать» /
    мягкое удаление; `POST .../post/`, `POST .../unpost/`; `GET .../complex-documents/?assembly_id=`;
    `GET .../complex-documents/sku-search/?q=` — поиск SKU для добавления строк.
- `price/views/price_snapshot.py`: `_latest()` использует
  `PriceHistory._priority_current_queryset` (RUB в приоритете при двух валютах).
- Фронт:
  - новый `frontend/src/apps/assemblies/components/ComplexPriceDocumentEditor.vue`
    (модалка: шапка, таблица SKU × тип цены × валюта, добавление/удаление строк,
    «Записать», «Провести», «Отменить проведение»);
  - `PriceCalculationPanel.vue`: кнопка «📄 Сформировать документ установки цен»
    (вместо «Записать цены в БД»), список документов по сборке (чипы) и открытие
    редактора; `api.js`: `priceDocument`, `complexDocuments`, `complexDocument`,
    `saveComplexDocument`, `postComplexDocument`, `unpostComplexDocument`, `complexSkuSearch`.

## Проверено (часть 2)
- `python manage.py check` — no issues; `makemigrations --check --dry-run` — No changes detected.
- `python configurator/tests/runtests.py` — **105 OK** (skipped=1), EXIT=0
  (новые тесты: PriceDocument с валютой, build/save/post/unpost, удаление сборки,
  API-флоу, срез RUB).
- `python assemblies/tests/runtests.py` — 27 OK, EXIT=0.
- `cd frontend; npm run build` — ✓ built, EXIT=0.

## Заметки
- Сборка 549: у 4 SKU (9124, 408, 303, 306) нет `PriceHistory` — теперь они в таблице
  с пустой ценой и участвуют в расчёте после ручного ввода/калькулятора.
- `PriceCalculation.currency` — PROTECT, `price_variety` — SET_NULL.
- `PriceDocument.register_changes()` теперь тоже учитывает валюту (деактивация
  `is_current` по тройке sku × вид цены × валюта, см. часть 3 ниже) — отдельная
  функция с учётом валюты для документа больше не нужна.
- `db.sqlite3`, package*.json, tasks-2026-12-24.txt — не коммитились.

---

# SESSION — 2026-12-27 (часть 3: правки по ревью, вкладка «Установка цен»)

## Правки по ревью комплексного документа
- `price/models/complex_price_document.py`:
  - `register_changes()`: строка документа задним числом не перекрывает более свежую
    цену той же тройки (sku × вид × валюта): при `price_date > document_date` запись
    пишется в историю с `is_current=False`; деактивация текущей — только если
    документ не старше; фильтр `is_active=True` при деактивации;
  - `unregister_changes()`: восстанавливает последнюю активную запись только если
    у тройки нет другой действующей актуальной цены;
  - `_items_count()` использует аннотацию `items_active_count` (без N+1);
  - `UniqueConstraint(document, sku, price_variety, currency, condition=is_active=True)`
    → миграция `price/migrations/0016_complex_price_item_unique.py` (применена).
- `price/models/price_document.py` (старый документ): та же семантика дат и
  `is_active=True` в деактивации; восстановление при отмене — только без текущей.
- `price/services/complex_document.py`: `_parse_document_date` ловит ValueError из
  `parse_date` (раньше `2026-13-99` давал «month must be in 1..12»); `serialize_compact`
  отдаёт `assembly_name` и `items_count` через `_items_count`.
- `price/views/price_snapshot.py`: `_latest` сортирует `-price_date`, `_rub_priority`,
  `-id` — свежесть даты важнее приоритета RUB (раньше старая RUB перебивала свежую USD).
- `price/views/complex_document.py`: `sku-search` только активные SKU.
- `price/services/complex_document.py`: `document_list` ищет и по коду.
- `frontend/.../ComplexPriceDocumentEditor.vue`: dirty-трекинг и подтверждение
  закрытия, кнопка «Удалить» (DELETE API), `roundHalfUp`, API перенесены в
  `price-catalog/api.js`.
- `PriceCalculationPanel.vue`: после `changed` (проведение/отмена/удаление)
  перезагружает расчёт, если нет несохранённых правок.
- Тесты: `test_price_snapshot_freshness_beats_currency`,
  `test_complex_document_stale_date_keeps_fresh_price_current`,
  `test_complex_document_validation_errors`, `test_complex_document_put_and_delete_api`,
  `test_complex_document_search_by_code_and_sort_after_save`.

## Вкладка «Установка цен» в админке цен
- `frontend/src/apps/price-catalog/App.vue`: таб `complex` «Установка цен»;
  старый таб `docs` переименован в «Документы цен».
- Новый `frontend/src/apps/price-catalog/components/ComplexDocumentJournal.vue` —
  журнал комплексных документов (поиск, статус, пагинация, loading/empty/error),
  открытие — `ComplexPriceDocumentEditor` из `assemblies/components`.
- `frontend/src/apps/price-catalog/api.js`: методы `complexDocuments`,
  `complexDocument`, `saveComplexDocument`, `postComplexDocument`,
  `unpostComplexDocument`, `deleteComplexDocument`, `complexSkuSearch`.

## Проверено (часть 3)
- `python manage.py check` — no issues; `makemigrations --check --dry-run` — No changes.
- `python configurator/tests/runtests.py` — 110 OK (skipped=1), EXIT=0.
- `python assemblies/tests/runtests.py` — 27 OK, EXIT=0.
- `cd frontend; npm run build` — ✓ built, EXIT=0.

## Итог сессии 2026-12-27 (что появилось в системе)
- Вкладка «Расчет цены» сборки: все выбранные позиции в таблице (даже без цены в БД),
  редактируемые количество / «Цена без скидки» / «Скидка-наценка» (2 целых + 3 дробных),
  «Цена» = «Цена без скидки» × (1 − скидка/100), «Сумма», итог; валюта КП и вид цены;
  калькулятор поставщика (себестоимость в валюте поставщика → RUB → наценка → валюта КП);
  сохранение/загрузка/удаление расчётов (`PriceCalculation`).
- КП строится по сохранённому расчёту: 8 колонок, скидка/наценка, валюта.
- Документ установки цен: новый комплексный `ComplexPriceDocument` (строки
  SKU × тип цены × валюта; «Записать» / «Провести» / «Отменить проведение» / «Удалить»;
  привязка к сборке SET_NULL — документ переживает удаление сборки).
  Старый `PriceDocument` исправлен: учёт валюты и дат при проведении/отмене.
- Срез последних (`PriceHistory.is_current`): одна актуальная цена на
  товар × вид цены × валюта; проведение документа задним числом не перекрывает
  более свежую цену (пишется в историю `is_current=False`).
- Админка цен (`price-catalog`): табы «Каталог цен», «Документы цен» (старый
  `PriceDocument`), «Установка цен» (журнал + редактор `ComplexPriceDocument`),
  «Конфигуратор цен ЭП».
- Миграции: `assemblies/0010_price_calculation`, `price/0015_complex_price_document`,
  `price/0016_complex_price_item_unique` (применены к локальной `db.sqlite3`).
- Документация: `assy.md` (разделы «Расчет цены», «Документ установки цен»),
  `configurator.md` (API и статус), `SESSION.md` (части 1–3), `.codewhale/handoff.md`.

---

# SESSION — 2026-12-28 («Калькуляция цены»: ручные строки, комментарий, курсы, цена для КП)

## Что сделано
- **`PriceCalculation` превращена в «Калькуляцию цены»** (`assemblies/models/price_calculation.py`,
  миграция `assemblies/0011_price_calculation_document.py`, применена к локальной БД):
  - шапка: `document_date`, `comment`, `cb_rates` (исходный снимок ЦБ), `exchange_rates`
    (действующие курсы с ручными правками), `quote_price` («Цена для КП», `None` = равна итогу);
  - строка: `kind` (`sku`/`text`), `is_manual` (добавлена вручную — её можно удалить),
    `base_price` + `base_currency` (справочная цена из БД в валюте источника),
    `price_source` (`db`/`calculator`/`manual`).
- **`assemblies/services/price.py`**:
  - `apply_rate_change(rates, code, new_rate)` — при изменении курса валюты остальные
    кросс-курсы пересчитываются пропорционально (RUB всегда 1);
    `normalize_rates`, `rates_are_manual`, `lookup_prices`;
  - `build_assembly_price`: `_saved_items` отдаёт `kind`, `is_manual`, `base_price`,
    `base_currency_*`, `price_source`; в ответе — `document_date`, `comment`, `rates`,
    `cb_rates`, `rates_manual`, `quote_price`, `quote_price_effective`;
  - `save_price_calculation`: строки сборки (`is_manual=False`) удалить нельзя (ValueError),
    ручные строки и текст — можно; текстовая строка требует наименование; дата калькуляции
    фиксирует снимок ЦБ (`rates_date`, `cb_rates`); `rates` — ручные курсы (полный набор —
    абсолютные, частичный — через `apply_rate_change`); по действующим курсам пересчитываются
    строки `db` (`base_price` → валюта КП) и `calculator` (поставщик → наценка → валюта КП),
    ручные (`manual`) не трогаются; `quote_price`, `comment`, калькулятор сохраняются;
  - `_calculation_list`: дата, комментарий, итог, цена для КП.
- **API**: `GET /api/configurator/assemblies/{id}/price/sku-search/?q=&currency_id=&price_variety_id=[&calculation_id=]`
  (`AssemblyPriceSkuSearchView`, права «любое из»: `configurator.rules:view` / `admin.prices:view`) —
  поиск активных SKU; с `calculation_id` справочная цена считается по курсам калькуляции, иначе по ЦБ.
- **`price/services/complex_document.py`**: `build_document_from_assembly` при наличии
  `calculation_id` строит документ из снимка калькуляции (цены, валюта, вид цены, курсы
  калькуляции), текстовые строки пропускаются; без `calculation_id` — из переданных `items`;
  пустой состав (нет SKU-строк с ценой) → `ValueError` (400).
- **Ревью 2026-12-28, исправлено**:
  - `save_price_calculation`: защита строк сборки на первом сохранении (`is_new` вместо `calc is None`);
    `is_manual` вычисляется только сервером (клиентский флаг игнорируется — строку сборки
    нельзя выдать за ручную и удалить);
  - валидация границ `DecimalField`: `quote_price` (`MAX_QUOTE_PRICE`), цены/суммы строк
    (`MAX_ROW_MONEY`), `base_price_rub` — `ValueError` → 400;
  - `core/permissions.py`: `SystemObjectPermission` поддерживает `required_objects` («любое из»);
    `price-calculations/` и `price-document/` — `configurator.rules:edit` ИЛИ `admin.prices:edit`,
    `sku-search` — view любого из двух; POST `price-calculations/` — `201` создание / `200` обновление;
  - `sku-search` принимает `calculation_id` → курсы калькуляции; фронт передаёт его, если
    калькуляция сохранена; в `PriceCalculationPanel.vue` убран лишний тернарник `price_source`,
    у `quote_price` добавлен `max`;
  - миграция `assemblies/0012_backfill_price_calculation_item_source`: у старых строк по
    `base_price_rub` заполнены `base_price`, `base_currency` и `price_source='db'`
    (применена к локальной БД: 4 строки);
  - тесты `configurator/tests/test_compliance.py` (`+6`): первый POST без строки сборки,
    подмена `is_manual`, слишком большая `quote_price`, текстовая калькуляция → пустой
    документ, курсы в `sku-search`, права цепочки `admin.prices`; `project_customers/tests/test_access.py`:
    3 теста `required_objects`.
- **Фронт** (`PriceCalculationPanel.vue`): таблица с добавлением SKU (поиск) и текстовых строк
  (артикул/наименование/кол-во/цена), удаление только ручных строк, колонка «Цена из БД»
  в валюте источника + ₽, источник цены под полем, скидка/наценка, калькулятор,
  поле «Комментарий», дата калькуляции, редактируемые курсы с пересчётом кросс-курсов
  и кнопкой «Сбросить к ЦБ», «Цена для КП» (по умолчанию = итог), «Итого расчётное»;
  при формировании документа калькуляция сначала сохраняется.
- **Тесты** (`configurator/tests/test_compliance.py`): ручные строки и защита строк сборки,
  сохранённая калькуляция не перезаписывается новыми ценами БД, ручные курсы и пересчёт
  `db`/`calculator` строк, документ из калькуляции без текстовых строк, sku-search API,
  `apply_rate_change`.

## Проверено (2026-12-28)
- `python manage.py check` — no issues; `makemigrations --check --dry-run` — No changes.
- `python configurator/tests/runtests.py` — 122 OK (skipped=1), EXIT=0.
- `python assemblies/tests/runtests.py` — 27 OK, EXIT=0.
- `SystemObjectPermissionTests` (project_customers) — 8 OK (на копии БД).
- `cd frontend; npm run build` — ✓ built, EXIT=0.
- Миграции `assemblies/0011_price_calculation_document` и
  `assemblies/0012_backfill_price_calculation_item_source` применены к локальной `db.sqlite3`.

## Заметки
- После проведения документа установки цен панель перечитывает только **сохранённую**
  калькуляцию (снимок не перезаписывается ценами из БД); свежий расчёт — только явным
  выбором «Новая калькуляция» / сменой валюты-вида цены.
- КП пока строится по `build_assembly_price` (8 колонок); включение «Цены для КП» в форму КП —
  отдельная задача (согласовано).
- UI-смоук в браузере (Playwright, `test100500/123456`) по новой калькуляции — **выполнен**
  (2026-12-28): добавление SKU/текста, калькулятор, сохранение и переоткрытие калькуляции,
  ручной курс USD 100 → пересчёт `db`-строк; тестовая калькуляция #4 удалена из локальной БД.

# SESSION — 2026-12-28 (часть 2: срок изготовления, скрытие артикула, предпросмотр КП)

## Что сделано

### Модель и миграция
- `assemblies.PriceCalculationItem`: `lead_time_value` (PositiveSmallIntegerField,
  null/blank; 0 — «в наличии»), `lead_time_unit` (`calendar`/`working`, default
  `calendar`), `hide_article_brand` (Bool, default False).
- Миграция `assemblies/0013_pricecalculationitem_hide_article_brand_and_more.py`
  (применена к локальной БД).

### Сервис `assemblies/services/price.py`
- `lead_time_to_calendar_days(value, unit, start_date)` — рабочие дни Пн–Пт
  (производственного календаря праздников в проекте нет), 0 → 0.
- `format_lead_time(value, unit)` — «в наличии» / «5 рабочих дней» /
  «1 календарный день» (согласование прилагательного); `format_calendar_days(days)`.
- `build_assembly_price`: у строк `lead_time_value`, `lead_time_unit`,
  `lead_time_label`, `lead_time_calendar_days`, `hide_article_brand`; общий
  `lead_time_total_days` (max) и `lead_time_total_label` (календарные дни).
- `save_price_calculation`: валидация `lead_time_value` (0..9999 → ValueError),
  нормализация `lead_time_unit`, сохранение `hide_article_brand`.
- `commercial/services/numbering.py`: `peek_quotation_number()` — следующий номер КП
  без инкремента (для попапа).

### Предпросмотр КП (JSON) и пакет сертификатов
- `commercial/services/assembly_quotation_preview.py`:
  - `OPTION_DEFS` / `DEFAULT_OPTIONS` / `parse_options` — чек-боксы окна настроек:
    `table_composition`, `lead_time`, `compliance`, `descriptions`, `hide_article`,
    `specification`, `certificates`;
  - `build_assembly_quotation_preview(assembly, calculation=None, options=None)`:
    таблица состава (без цен комплектующих), сроки строк и общий, анализ
    соответствия (`build_assembly_compliance`), описания компонентов с аксессуарами
    (`accessory_meta`: purpose/role_label/thread_name + найденный SKU),
    спецификации (`_extract_spec_rows`, как в docx-КП), группы сертификатов;
    опция `hide_article` + `hide_article_brand` строк → артикул/бренд не выводятся
    в таблице, описании и спецификации (строка «Бренд» убирается);
  - `build_quotation_certificates_zip` — уникальные SKU → `model_line.cert_docs`
    (is_active) → `MediaVariant(role='email')` → ZIP; имя файла
    `certificates_assembly_{id}.zip`.
- API `configurator`:
  - `GET /api/configurator/assemblies/{id}/quotation/preview/` —
    `AssemblyQuotationPreviewView` (`SystemObjectPermission`: `configurator.rules:view` ИЛИ `admin.prices:view`), query: `calculation_id` + опции;
  - `GET /api/configurator/assemblies/{id}/quotation/certificates/` —
    `AssemblyQuotationCertificatesView` (те же права), 404 если сертификатов нет.
- Старый `GET .../quotation/` (.docx) оставлен.

### Фронт
- `PriceCalculationPanel.vue`: колонки «Срок изготовления» (число + селектор
  календ./раб. дн.) и «Скрыть арт./бренд»; поля в `normalizeItem`, `addSkuRow`,
  `addTextRow`, `buildItemsPayload`; `normalizeLeadTime`.
- `QuotationPreviewModal.vue` (новый, `<script setup>`): попап предпросмотра КП,
  закрывается только по кнопкам (не по клику вне области); панель чек-боксов
  настроек вида КП; секции таблицы/сроков/анализа/описаний/спецификаций/сертификатов;
  кнопка скачивания ZIP сертификатов.
- `ComplexSelectionPage.vue`: вкладка «Формирование КП» — кнопка «Предпросмотр КП»
  (открывает попап) + прежняя .docx-кнопка.
- `assemblies/api.js`: `quotationPreview`, `quotationCertificates`.

### Проверено (2026-12-28, часть 2)
- `python manage.py check` — no issues; `makemigrations --check --dry-run` — No changes.
- `python configurator/tests/runtests.py` — 127 OK (skipped=1), FAIL/ERROR 0.
- Новые тесты: сроки (0 → «в наличии», рабочие дни → календарные, общий max),
  валидация срока, предпросмотр (секции, скрытие артикула/бренда), API предпросмотра,
  ZIP сертификатов.
- `cd frontend; npm run build` — ✓ built.
- Живая проверка: предпросмотр сборки 549 (сроки, 4 спецификации — распределитель
  28 строк, фитинг 9 строк; описания — 3 порта с фитингами; 1 группа сертификатов),
  ZIP сертификатов — 481 742 байта, `ТР ТС 012 SMARTA-SV.pdf`.

## Заметки
- Спецификации КП строятся по шаблону `EquipmentType.spec_template` (приоритет —
  `model_line.spec_template`, если задан); у SKU 9124/408/303/306 `model_line.spec_template`
  пуст → работает шаблон `EquipmentType`.
- Рабочие дни считаются Пн–Пт без праздников — производственного календаря в проекте нет.
- Пакет сертификатов пока формируется на лету и отдаётся на скачивание; размещение
  на медиа-сервере с ограниченным сроком — отдельная задача.
- `hide_article` в предпросмотре использует `hide_article_brand` строк калькуляции;
  если калькуляция не сохранена — флаги берутся из свежего расчёта (false).

## Правки по ревью (2026-12-28, часть 2)

- **Скрытие артикула/бренда (High):** `sku_description`/`sku_name` при `hide_article=True`
  всегда прогоняют результат через `_strip_tokens` — ловит бренд, вписанный в шаблон
  литералом (напр. `Hy-Lock` у SKU 408), и чистит пунктуацию/пробелы. Скан первых 120
  активных SKU: утечек 0.
- **Спецификации (High):** при скрытии удаляются строки «Бренд»/«Brand»/«Артикул»/«Код»/«Модель»,
  а из значений остальных строк вырезаются артикул и бренд (ловит «Серия = RD - Artorq»).
- **Построчное скрытие (Medium):** таблица использует `_hidden_row_indexes` (по индексу
  строки), секции по SKU — `_hidden_sku_ids`. Один SKU в двух строках: скрывается только
  отмеченная.
- **Анализ соответствия / сертификаты (Medium):** скрытие распространено и на них;
  в compliance сопоставление идёт через `ComponentRequirement.selected_sku_id`
  (`selected.id` там — pk объекта-источника, а не SKU).
- **Права (Medium):** `quotation/preview/` и `quotation/certificates/` —
  `SystemObjectPermission`, `required_objects=[('configurator.rules','view'),
  ('admin.prices','view')]`, аноним → 403.
- **Номер КП (Medium):** `peek_quotation_number` документирован (соответствует
  `generate_quotation_number(None, None)` — путь docx), в шапке попапа пометка
  «предварительный номер».
- **bool (Low):** `_to_bool` в `price.py` — строка «false»/«0» не становится True.
- **N+1 / O(n²) (Low):** `_build_component_descriptions` грузит SKU/EquipmentType картами,
  аксессуары раскладываются по пути предка (без вложенного цикла).
- **Логирование (Low):** ошибки чтения сертификата — `logger.warning`.
- **Blob-ошибки (Low):** `blobErrorText` в модалке читает JSON из Blob.
- Проверено: `python configurator/tests/runtests.py` — 132 OK (skipped=1),
  `python manage.py check` — no issues, `npm run build` — ✓ built.
- UI-смоук `/selector/complex/549` под `test100500`: попап открывается, настройки/секции
  работают, ошибок доступа нет.

# SESSION — 2026-12-29 (анализ соответствия: дублирование узлов-слотов)

## Что сделано
- `configurator/services/compliance.py` (`build_assembly_compliance`): узлы-контейнеры
  больше не попадают в «Анализ соответствия»:
  - тип-слоты аксессуаров (`accessory_meta.kind == 'slot'`);
  - любые узлы с дочерними компонентами, у которых нет собственного выбора
    (`selected_sku`/`selected_product_specs` пусты).
  Карточка-дубль с «Компонент не выбран» уходила в том числе в предпросмотр КП
  (`_build_compliance` в `commercial/services/assembly_quotation_preview.py`
  использует тот же `build_assembly_compliance`).
- Тест `ComplianceBranchTest.test_container_nodes_skipped_in_compliance`.

## Проверено (2026-12-29)
- Сборка 549 (до/после): карточки-слоты `5277 fitting-thread-pipe`,
  `5279 fitting-silencer`, `5282 cable-gland` убраны, остались реальные
  компоненты 5273/5278/5280/5281/5283.
- `GET /api/configurator/assemblies/549/compliance/` (живой сервер) — без слотов.
- `build_assembly_quotation_preview(549, compliance=True)` — 5 компонентов (без слотов).
- `python configurator/tests/runtests.py` — 133 OK (skipped=1), EXIT=0.
- `python manage.py check` — no issues.

## Сессия 2026-12-29 (часть 2) — флаги КП на строке калькуляции

- `PriceCalculationItem`: вместо `hide_article_brand` три флага — `hide_in_quotation`
  («Не выводить в КП»), `hide_article_in_quotation` («Не показывать в КП артикул»),
  `hide_brand_in_quotation` («Не показывать в КП бренд»).
  Миграция `assemblies/0014_quotation_flags_position_quotation.py` (переносит старый
  флаг в два новых; применена к локальной БД).
- `assemblies/services/price.py`: `_make_item`/`_calc_items`/`save_price_calculation`
  отдают и сохраняют три флага; `hide_article_brand` в payload принимается как legacy.
- `commercial/services/assembly_quotation_preview.py`: `_strip_tokens`/`sku_name`/
  `sku_description` умеют скрывать артикул и бренд по отдельности; `_sku_quotation_flags`
  агрегирует флаги по SKU (SKU исключается из секций, если все его строки «не выводить»);
  таблица, анализ, описания, спецификации, сертификаты и ZIP учитывают флаги.
- `commercial/services/assembly_quotation.py` (.docx): строки «не выводить» пропускаются,
  артикул/бренд скрываются, спецификации строятся через `_build_specifications`.
- `PriceCalculationPanel.vue`: колонка «Скрыть арт./бренд» убрана; под каждой строкой —
  строка «Для КП:» с тремя чек-боксами (компактно). В таблице калькуляции всё видно.
- `QuotationPreviewModal.vue`: бренд в описании скрывается по `hide_brand`.
- Тесты: 136 OK (skipped=1), `manage.py check` — no issues, `npm run build` — ✓ built.
  Смоук по сборке 549: 4 строки, 4 спецификации, 1 описание, 5 карточек анализа; .docx 38 954 байт.

### Правки по ревью (2026-12-29, часть 2)
- **High — строка «Для КП» вне `v-for`**: обе строки (`<tr>` расчёта и `<tr class="quotation-flags-row">`) обёрнуты в `<template v-for="(item, idx) in items" :key="item._key">` — `item` снова в области видимости.
- **Legacy-флаг**: при наличии `hide_article_brand` и отсутствии новых ключей оба флага принимают его значение (и `true`, и `false`); явные новые флаги (в т.ч. `False`) перекрывают legacy. Тест `test_legacy_hide_article_brand_maps_to_both_flags`.
- **.docx и ручные SKU**: `sku_map` строится по объединению SKU из `assembly_lines` и строк расчёта — бренд/артикул скрываются и для ручных строк.
- Убран неиспользуемый импорт в тесте.
- Проверено: 137 OK (skipped=1), `npm run build` — ✓ built, смоук 549: .docx 38 954 байт, скрытие бренда работает.
