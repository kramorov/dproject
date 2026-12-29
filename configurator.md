# Configurator — концепция

> Снапшот: 2026-08-11

## Архитектура

Три уровня:

```
УРОВЕНЬ 1: Композиция (CompositionGroup)
    ├── Описывает, из каких EquipmentType состоит сборка
    └── pa-kit: pneumatic-actuator (req) + solenoid-valve (opt) + ...

УРОВЕНЬ 2: Параметры (EquipmentTypeParameter) — единый источник правды
    ├── Для каждого EquipmentType → полный список параметров
    ├── Три секции: Каталог, AI, UI (см. ниже)
    └── Единый источник для схем, фильтров и форм

УРОВЕНЬ 3: Связи (DerivationRule + ParameterRule)
    ├── DerivationRule: межтиповой fallback (actuator.port → solenoid.connection)
    ├── ParameterRule: семантика сравнения (exact, directional, hierarchy, subset)
    └── ParameterBinding: привязка ParameterRule к EquipmentType.param_name

УРОВЕНЬ 4: Сборка (AssemblyRequirements) — результат подбора
    ├── Структура (CompositionGroup) + требования (по ETP) + выбранные SKU
    ├── Жизненный цикл: draft → fixed; изменения — fork
    └── Связь с требованиями: requirement_version (сборка → требования)
```

## Сборка (AssemblyRequirements) — результат подбора

`AssemblyRequirements` + `ComponentRequirement` — **результат** конфигурации:
структура из типов, требования (по ETP) и выбранные позиции (`selected_sku`).

- `draft` — рабочая версия (mutable, не версионируется).
- `fixed` — закреплённая версия («сделали КП / счёт / в работу»), immutable.
- Изменения — `fork()`: полное копирование в новый draft (не дельта).
- Связь с требованиями: `AssemblyRequirements.requirement_version` (сборка → требования; у шаблона null).
- `fixate()` допустим только когда все узлы в терминальном статусе (`selected`/`skipped`); `included` помечает «нужен/не нужен».
- Хранится в отдельном приложении **`assemblies`** (не в `configurator`).

Подробно о связке «сборки ↔ заказы клиентов»: [`assy.md`](assy.md). Пошаговый план: [`EXECUTION_PLAN.md`](EXECUTION_PLAN.md).

## EquipmentTypeParameter — три секции

```
EquipmentTypeParameter
├── КАТАЛОГ (FilterDefinition-совместимость)
│   ├── filter_type        ← IP_RANK, EXD_COMPATIBLE, TEMP_MIN, exact...
│   ├── data_source_type   ← field_values, global_model, foreign_key, choices, custom
│   └── options_config     ← {model: "params.IpOption", field: "coating"}
│
├── AI
│   ├── param_type, unit, description, enum_values, ai_extraction_hint
│   └── → generate_json_schema(variant='ai'|'configurator')
│
└── UI (Configurator)
    ├── label, field_type, is_required
    └── → filter-schema API (filter_type, data_source_type, options)
```

### get_options() — 6 стратегий

| data_source_type | Откуда берёт опции |
|---|---|
| `global_model` | `options_config['model']` — все записи справочника |
| `foreign_key` | Related model поля через `field_path` |
| `field_values` | `SELECT DISTINCT field FROM products` |
| `choices` | Django `field.choices` |
| `custom` | `options_config['method']` — кастомный метод |
| (none/default) | `global_model` |

## Резолвинг требований (простой приоритет)

```
effective = {}
effective.update(cascade_params)        # 3. DerivationRule fallback
effective.update(global_requirements)   # 2. global (контекст сборки)
effective.update(own_requirements)      # 1. own (пользователь, высший приоритет)
translated = translate_keys(effective)  # field_path (унифицированные имена → поля БД)
```

## Унификация имён параметров

Все типы используют одинаковые `param_name`. `field_path` указывает, куда маппить:

```
temp_min → LimitSwitchBox.work_temp_min, GearBox.work_temp_min, ...
exd     → LimitSwitchBox.exd_id, DirectionValve.exd, CableGland.exd_id
ip      → LimitSwitchBox.ip_id, DirectionValve.ip, CableGland.ip_id
```

## Модели

### EquipmentTypeParameter
```
EquipmentTypeParameter
├── equipment_type → FK
├── param_name, label, field_type
├── field_path: str
├── is_required: bool
├── filter_type: str          ← ex: ip_rank, exd_compatible, temp_min
├── data_source_type: str     ← ex: global_model, field_values, foreign_key
├── parameter_rule → FK
├── param_type, unit, description, enum_values
├── options_config: JSON
└── sorting_order, is_active
```

### DerivationRule
```
DerivationRule  (плоская форма: одно правило = одно назначение)
├── source_type → EquipmentType
├── source_scope: product | global | own   # где читается source_product_field
├── source_product_field: str              # путь к полю модели (строгий выбор)
├── target_type → EquipmentType
├── target_param: str                      # имя параметра каталога (строгий выбор)
├── transform_mode: copy | map | function | constant | switch  # enum
├── transform_config: JSON | null          # map:{...} | function:"имя" | constant:значение | switch:[{condition,value}]
├── composition_group: FK (null = все группы)  # scope правила (+ предки)
├── condition: JSON | null                 # грамматика when (exact/gte/... + all/any)
├── priority: int
└── is_active: bool
```

### ParameterRule + ParameterBinding
```
ParameterRule: code, match_type, hardness, relaxation_strategy
ParameterBinding: rule → ParameterRule, equipment_type → EquipmentType, param_name: str
```

### AssemblyRequirements (сборка)
```
AssemblyRequirements
├── requirement_version → FK(ClientRequestItem)   # какие требования; null у шаблона
├── composition_group → FK (шаблон структуры)
├── root_node → FK (точка входа)
├── global_requirements: JSON (валидируется по ETP)
├── status: draft | fixed
├── revision: int (итерация состава внутри одного requirement_version)
├── parent_assembly → self-FK (состав-линия: только внутри одних требований)
├── is_template: bool
└── components → ComponentRequirement (дерево)
```

### ComponentRequirement (узел сборки)
```
ComponentRequirement
├── assembly → FK
├── equipment_type → FK
├── parent → self-FK, path, level, order
├── included: bool (нужен/не нужен; False → skipped)
├── own/effective/cascade_params (по ETP)
└── selected_sku → FK(SKU)   (базовый тип; composite = null)
```

## API endpoints

```
POST   /api/configurator/assemblies/
GET    /api/configurator/assemblies/{id}/
PATCH  /api/configurator/assemblies/{id}/
DELETE /api/configurator/assemblies/{id}/          # удалить сборку (право configurator.rules)
POST   /api/configurator/assemblies/bulk-delete/   # {ids:[...]} (право configurator.rules)
POST   /api/configurator/assemblies/{id}/expand/
GET    /api/configurator/assemblies/{id}/bom/
GET    /api/configurator/assemblies/{id}/compliance/  # анализ соответствия
GET    /api/configurator/assemblies/{id}/price/       # расчёт цены (query: calculation_id, currency_id, price_variety_id)
POST   /api/configurator/assemblies/{id}/price-calculations/  # сохранить калькуляцию цены (права: configurator.rules ИЛИ admin.prices, edit)
DELETE /api/configurator/assemblies/{id}/price-calculations/  # удалить сохранённую калькуляцию
GET    /api/configurator/assemblies/{id}/price/sku-search/?q=&currency_id=&price_variety_id=[&calculation_id=]  # поиск SKU для ручных строк (курсы калькуляции, если задан calculation_id)
POST   /api/configurator/assemblies/{id}/price/apply/  # записать цены в PriceHistory (право admin.prices)
POST   /api/configurator/assemblies/{id}/price-document/  # сформировать ComplexPriceDocument из расчёта (configurator.rules ИЛИ admin.prices, edit)
GET    /api/configurator/assemblies/{id}/quotation/   # КП (.docx; query: calculation_id)
GET    /api/configurator/assemblies/{id}/quotation/preview/       # КП (JSON для попапа; calculation_id + опции; configurator.rules:view ИЛИ admin.prices:view)
GET    /api/configurator/assemblies/{id}/quotation/certificates/  # ZIP сертификатов уникальных SKU (email-вариант PDF; те же права)

# Админка цен (price): комплексные документы установки цен
GET    /api/admin/prices/complex-documents/            # список (assembly_id, status, search, limit, offset)
GET    /api/admin/prices/complex-documents/{id}/       # детали (шапка + строки + справочники)
PUT    /api/admin/prices/complex-documents/{id}/       # «Записать» (только черновик)
DELETE /api/admin/prices/complex-documents/{id}/       # мягкое удаление
POST   /api/admin/prices/complex-documents/{id}/post/   # «Провести» (сохранить и провести)
POST   /api/admin/prices/complex-documents/{id}/unpost/ # отменить проведение
GET    /api/admin/prices/complex-documents/sku-search/?q=  # поиск SKU для строк

GET    /api/configurator/components/{id}/
PATCH  /api/configurator/components/{id}/requirements/
POST   /api/configurator/components/{id}/filter/
POST   /api/configurator/components/{id}/select/

GET    /api/configurator/equipment-types/{id}/filter-schema/
GET    /api/configurator/derivation-options/?source_type=ID&target_type=ID
GET    /api/configurator/admin/equipment-type-parameters/schema/?equipment_type=ID&variant=ai|configurator

# Admin CRUD
/api/configurator/admin/equipment-type-parameters/
/api/configurator/admin/parameter-rules/
/api/configurator/admin/parameter-bindings/
/api/configurator/admin/derivation-rules/
```

## Статус

- ✅ `EquipmentTypeParameter` — 34 записи, три секции (каталог, AI, UI)
- ✅ `DerivationRule` — модель готова; на фронте `/admin/pipeline-config` строгие селекторы Field/Param + структурный редактор assignments
- ✅ `/api/configurator/derivation-options/` — опции селекторов (product_fields = поля из FilterDefinition, own/global/target)
- ✅ `ParameterRule` + `ParameterBinding` — модель готова
- ✅ `resolver.py` — own > global > cascade
- ✅ `filter_engine.py` — ParameterRule + PA selector delegation
- ✅ `cascade.py` — DerivationRule после выбора
- ✅ `expander.py` — CompositionGroup → дерево CR
- ✅ `get_options()` — 6 стратегий (global_model, foreign_key, field_values, choices, custom)
- ✅ `generate_json_schema()` — два варианта (ai, configurator)
- ✅ Frontend: `/configurator/pa-kit` + `/admin/pipeline-config`
- ✅ Тесты: 29/29 pass
- ✅ `field_path` — установлен из FilterDefinition
- ✅ `filter_type` + `data_source_type` — мигрированы из FilterDefinition (5 записей)
- ✅ `PropagationRule` + `ParameterSource` — deprecated, удалены из resolver/админки/фронта
- ✅ `AssemblyRequirements` + `ComponentRequirement` — модели готовы, связь `requirement_version` (сборка → требования)
- ⏳ Перенос `AssemblyRequirements` + `ComponentRequirement` в приложение `assemblies`
- ⏳ Жизненный цикл сборки (`draft → fixed`, fork), `included`, терминальные статусы — в [`EXECUTION_PLAN.md`](EXECUTION_PLAN.md)
- ⏳ `ComponentRequirement.selected_*` → `selected_sku = FK(SKU)`; требования типизируются по ETP
- ✅ удаление сборок: `DELETE /assemblies/{id}/` и `POST /assemblies/bulk-delete/`
  (`assemblies/services/delete.py`), права `configurator.rules`
- ✅ «Анализ соответствия»: `GET /assemblies/{id}/compliance/`
  (`configurator/services/compliance.py`) — таблица требование/источник/фильтр/факт/оценка
  по каждому компоненту, ветка PA и шкала материалов; строки отдают `margin`/`margin_kind`;
  узлы-контейнеры (тип-слоты `accessory_meta.kind='slot'` и родители без собственного
  выбора) в выдачу не попадают — без дублей «Компонент не выбран» (2026-12-29)
- ✅ `configurator/services/matching.py` — единая семантика сравнения
  (`MatchResult`: assessment/reason/margin/margin_kind/penalty/fit; `numeric_match`,
  `ip_match`, `material_match`, `evaluate_filter`, `exd_margin`) и рейтинг кандидатов
  (`score_candidate`, `rank_items`, `rank_model_items` — «минимальное отклонение»;
  `filter_by_requirements` добавляет `match_penalty`/`match_fit`); PA-рейтинг
  `torque_score_sr`/`torque_score_da` перенесён сюда, `TorqueSelectorService` делегирует
- ✅ Предпросмотр КП: `GET /assemblies/{id}/quotation/preview/`
  (`commercial/services/assembly_quotation_preview.py`) — секции по опциям
  (таблица состава, срок изготовления, анализ соответствия, описания компонентов,
  спецификация, пакет сертификатов), UI — `QuotationPreviewModal.vue`
  (закрывается только по кнопкам); права `configurator.rules:view` ИЛИ `admin.prices:view`
- ✅ Пакет сертификатов: `GET /assemblies/{id}/quotation/certificates/` (ZIP)
- ✅ Срок изготовления строк калькуляции (`lead_time_value` + `lead_time_unit`,
  0 → «в наличии», рабочие дни = Пн–Пт) и три флага КП на строке (`hide_in_quotation`
  «Не выводить в КП», `hide_article_in_quotation` «Не показывать в КП артикул»,
  `hide_brand_in_quotation` «Не показывать в КП бренд»; миграция `assemblies/0014`,
  legacy `hide_article_brand` → оба флага скрытия); таблица/описание/спецификация/анализ/
  сертификаты/.docx учитывают флаги; в калькуляции строки видны всегда
- ✅ «Расчет цены»: `GET /assemblies/{id}/price/` (`assemblies/services/price.py`) —
  все выбранные позиции, редактируемые кол-во / цена без скидки / скидка-наценка
  (2+3 знака), валюта КП и вид цены, калькулятор поставщика, сохранение расчётов
  (`PriceCalculation`, `POST/DELETE .../price-calculations/`), запись цен в БД
  (`POST .../price/apply/`)
- ✅ Документ установки цен: `ComplexPriceDocument` (SKU × тип цены × валюта,
  «Записать»/«Провести»/«Отменить проведение»/«Удалить», привязка к сборке SET_NULL),
  API `/api/admin/prices/complex-documents/`, вкладка «Установка цен» в админке цен;
  `PriceHistory.is_current` — одна актуальная цена на товар × вид цены × валюта
- ✅ вкладки окна `/selector/complex/{id}`: «Сборка», «Анализ соответствия»,
  «Расчет цены», «Формирование КП»
