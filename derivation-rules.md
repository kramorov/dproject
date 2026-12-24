# Derivation rules & схема требований — находки

> Снапшот: 2026-12-14. Живой документ — дополняем по ходу обсуждения.
> Связано: `composite-selection.md`, `configurator.md`, `exd-option.md`.

Цель файла — зафиксировать, что из существующего кода «живое», что «легаси /
мёртвый код», и где именно лежит логика, чтобы не переоткрывать это заново.

---

## 1. Карта «живое / легаси»

### Живое (участвует в основном потоке подбора)

| Механизм | Где | Роль |
|---|---|---|
| `DerivationRule` (source_scope / condition / assignments) | `configurator/models/derivation_rule.py`; `configurator/services/cascade.py:40-191` | межтиповой каскад «родитель → ребёнок» |
| `FittingPattern` + `FittingPatternItem` | `configurator/services/cascade.py:194-251` | статичные наборы фитингов по паттерну |
| `AccessorySlot` | `configurator/models/accessory_slot.py`; `configurator/services/cascade.py:256-403` | маппинг «роль → тип оборудования» + разворачивание портов/отверстий |
| `EquipmentTypeParameter` | `configurator/models/equipment_type_parameter.py` | единый каталог параметров (AI + configurator schema) |
| `ParameterRule` (через `parameter_rule_code`) | `core/models/filter_definition.py:288-317`; `configurator/services/parameter_filter.py:106-163` | семантика сравнения в каталоге (directional/hierarchy/compatible/subset/exact) |
| `FilterDefinition` + `apply_filters_and_split` | `core/models/filter_definition.py`, `core/models/smart_catalog_mixin.py`; `configurator/services/filter_engine.py:76-140` | собственно отбор кандидатов |
| `resolver.resolve_effective_requirements` | `configurator/services/resolver.py:24-63` | итоговое значение требования (own > global > cascade) |
| `resolve_derivation_params` | `configurator/services/cascade.py:40-105` | чистое ядро каскада; переиспользуется и CR, и ai_assistant `TreeProcessor` |
| `configurator/services/matching.py` | `numeric_match` / `ip_match` / `material_match` / `evaluate_filter` / `score_candidate` / `rank_items` / `rank_model_items` / `exd_margin` | единая семантика «требование vs факт» (`MatchResult`: assessment, reason, margin, margin_kind, penalty, fit) + рейтинг кандидатов «ближайший к требованию»; используется `compliance.py` и `filter_engine.py:filter_by_requirements` |
| PA-рейтинг (перенесён) | `configurator/services/matching.py::torque_score_sr` / `torque_score_da`; `pneumatic_actuators/services/torque_selector.py::calculate_score_sr/da` — делегирует | формулы не менялись: DA — `bto - t`, SR — близость к центру пружины и давления |

### Легаси / мёртвый код

| Механизм | Где | Статус |
|---|---|---|
| `ParameterBinding` | `configurator/models/parameter_binding.py` | **легаси.** Не участвует в основном потоке `filter_by_requirements`. Используется только в `parameter_filter.apply_parameter_rules` (AI-путь LSB) |
| ~~`filter_engine._load_bindings` / `_relax_soft_params` / `_score_and_sort` / `_calculate_deviation`~~ | `configurator/services/filter_engine.py` | **удалено 2026-12-24** — не вызывалось из `filter_by_requirements` / `select_product`; скоринг вынесен в `configurator/services/matching.py` |
| `ParameterRule.hardness` / `relaxation_*` / `parent+combine` | `configurator/models/parameter_rule.py` | **декларация без эффекта** в walkthrough. Работает только `match_type` + `match_config` (через `_build_q_from_parameter_rule`) |
| `ParameterRule.priority` | `configurator/models/parameter_rule.py` | задел под вариант C: читается `matching.rule_weights(equipment_type)`, но в `filter_engine` по умолчанию НЕ подключён (веса единичные) |
| `PropagationRule` / `ParameterSource` | удалены из кода | подтверждено `configurator.md:198` |

---

## 2. Scope в `DerivationRule`

Поле `DerivationRule.source_scope` (`derivation_rule.py:30-60`). Значения:

- `product` — источник = характеристики **выбранного продукта** (`source_product_field` читается из `selected_product_specs`, fallback — строка БД продукта).
- `global` — источник = `AssemblyRequirements.global_requirements`.
- `own` — источник = `own_requirements` **родительского** компонента.

Scope — это **откуда правило читает значение**, а НЕ приоритет итогового требования.
Словарь источника выбирает `_scope_dict` (`cascade.py:454-460`). Контекст `condition`
использует те же неймспейсы `product/global/own` (`condition.py:18-23`).

Селекторы для этих значений строит `DerivationOptionsView`
(`configurator/api/views.py:544-631`): `source.product_fields` (product),
`source.own_params` (own), `source.global_params` (global).

**Путаница имён:** «own» в `DerivationRule` = own родителя; «own» в `resolver` =
own самого компонента. «global» (scope) ≠ «global_model» (`data_source_type`).
На фронте значения показываются сырыми: `PipelineConfigPage.vue:308`
(`SOURCE_SCOPES = ['product', 'global', 'own']`).

---

## 3. `global_requirements`

`AssemblyRequirements.global_requirements` (JSON) — `assemblies/models/assembly.py:48-52`.

Поддерживаемые ключи сегодня — **только 4**: `exd`, `temp_min`, `temp_max`,
`pressure` (`DerivationOptionsView._global_params`, `views.py:625-631`).

UI `/selector/complex` правит ещё меньше: только `ExdFilter` + `ClimateFilter`
(`ComplexSelectionPage.vue:108-118`); `pressure` прошит как `6`
(`ComplexSelectionPage.vue:258`) и не отображается как input.

Проброс global в каталог — **хардкод** в `filter_engine._build_filter_params`
(`filter_engine.py:53-60`): только `exd→exd_id`, `temp_min→work_temp_min`,
`temp_max→work_temp_max`. Других глобальных параметров в фильтр не попадает.

---

## 4. `ParameterBinding` — легаси

Модель = `rule → (equipment_type, param_name)` (`parameter_binding.py`). Была задумана
как «связать правило с полем, у которого другое имя» (напр. правило
`temperature_min` → поле `work_temp_min`).

Эту роль сейчас закрывают:

- `EquipmentTypeParameter.field_path` (`param_name → field_path`) — трансляция в
  `resolver.py:66-72`.
- `FilterDefinition.model_field` + `parameter_rule_code` (`filter_definition.py:288-317`).

`ParameterBinding` остался в админке (`configurator/admin.py:143-157`) и в
`parameter_filter.apply_parameter_rules` (используется AI-путём LSB:
`ai_assistant/services/filter_handlers.py:99-100`), но в основном потоке комплексного
подбора не используется.

---

## 5. `ParameterRule` — что реально влияет

`configurator/models/parameter_rule.py`. Живое влияние — только через
`FilterDefinition.parameter_rule_code`:

```
FilterDefinition.build_filter_lookup(value)
  └─ if self.parameter_rule_code: → ParameterRule → _build_q_from_parameter_rule
       (match_type: directional / hierarchy / compatible / subset / exact)
```

`_build_q_from_parameter_rule` — `configurator/services/parameter_filter.py:106-163`.
Здесь работает **только `match_type` + `match_config`**.

`hardness`, `relaxation_strategy`, `relaxation_config`, `priority`,
составные `parent/combine` — в walkthrough **не задействованы**.
Прежние `_relax_soft_params` / `_score_and_sort` удалены (2026-12-24);
скоринг кандидатов ± запас теперь в `configurator/services/matching.py`.
`priority` зарезервирован под вариант C (`matching.rule_weights`).

---

## 6. Резьба из клапана в фитинги/КВ

> Статус 2026-12-14: резьба **портов и КВ** переведена на `DerivationRule`
> (миграции `configurator/0018` и `0019`). Источник резьбы КВ — свойство
> `DirectionValve.cable_gland_thread_id` (первое непустое cg1..cg4).
> Позже правила переведены на плоскую форму (`0020`): одно правило = одно
> назначение, `transform_mode`/`transform_config` вместо `assignments`.
> Ниже — как это выглядело ДО перевода.

Исторически резьба НЕ пробрасывалась через `DerivationRule`, а бралась из
`get_ports()` / `get_cable_gland_holes()` модели и пишется напрямую в
`cascade_params['thread_id']` создаваемого аксессуара:

- `cascade.py:_apply_accessory_structure` (`cascade.py:256-403`);
- запись `cascade['thread_id'] = inst['thread_id']` — `cascade.py:375-379`;
- фронт показывает её read-only как «из модели» (`ComplexSelectionPage.vue:159-162`,
  `isDerived/derivedValue`).

Т.е. это отдельный механизм «структура аксессуаров», минуя общий каскад
`DerivationRule`.

### Природа «резьбы» — два разных факта

- **Порты (фитинг/глушитель/заглушка):** резьба — одно поле модели
  `DirectionValve.pneumatic_connection_thread` (FK → `ThreadSize`), одна на ВСЕ
  порты (`dv_model_line_item.py:263`; `get_ports` использует
  `ts = self.pneumatic_connection_thread`, строка 384). ⇒ выразимо одним
  `DerivationRule` (product scope, `pneumatic_connection_thread_id` → `thread_id`).
- **Отверстия КВ:** резьба — на каждое отверстие (`cable_glands_holes.cg1..cg4`,
  `get_cable_gland_holes`, строки 345-366). В данных резьба у отверстий одна и та
  же (разворачивается в N только ради количества), поэтому выражается одним
  правилом через `source_product_field='cable_gland_thread_id'` (свойство читает
  первое непустое cg1..cg4).

- `PneumaticFitting` имеет `thread` (FK `ThreadSize`) и `pipe_diameter`
  (IntegerField «Диаметр трубки, мм»); FilterDefinition: `fd_thread`
  (`thread_id`), `fd_pipe_diameter` (`pipe_diameter`) —
  `pneumatic_fittings/catalog/filter_defs.py:75-105`. Пример «резьба ≤ 1/4 →
  трубка 8 мм, > 1/4 → 10 мм» — это производное значение (`DerivationRule` +
  function/map), а НЕ копирование `thread_id`.

- Registry: `fitting-thread-pipe → pneumatic_fittings.PneumaticFitting`,
  `fitting-silencer → PneumaticSilencer`, `fitting-plug → PneumaticPlug`,
  `cable-gland → cable_glands.CableGland` (`configurator/services/registry.py:22-28`).

---

## 7. Два источника схемы требований

Есть **два** независимых генератора схемы:

1. `EquipmentTypeParameter.generate_json_schema(variant=...)`
   (`equipment_type_parameter.py:278-327`) — для AI / конфигуратора.
2. `FilterSchemaView` → `_build_filter_schema_fields`
   (`configurator/api/views.py:477-512`) — для формы walkthrough, строится из
   `FilterDefinition`, НЕ из `EquipmentTypeParameter`.

Для `/selector/complex` работает (2). `EquipmentTypeParameter` в этом потоке
участвует только косвенно (через `parameter_rule_code`).

---

## 8. Дефолты — отсутствуют

`FilterSchemaView` в докстринге обещает `{fields, defaults}`, но ключа `defaults`
в ответе нет (`views.py:522`, фактический ответ — только `equipment_type`,
`equipment_type_name`, `fields`). Поля формы всегда начинаются с
«— Не указано —».

Для «Управление = Моностабильный» поле — `actuation_id`
(`solenoid_valves/catalog/filter_defs.py:43-52`, `label='Управление'`), справочник —
`ValveActuationVariety` («Моностабильный»/«Бистабильный»,
`solenoid_valves/models/sv_options.py:59-60`).

---

## 9. Приоритет резолва (сейчас)

`resolver.py:40-53` — простой порядок слияния словарей, один на все параметры:

```
own_requirements  (высший)
global_requirements
cascade_params    (низший)
```

Трансляция ключей `param_name → field_path` — `resolver.py:66-72`.

**Несогласованность в пути фильтра.** Generic-подбор не читает
`effective_requirements`: `filter_engine._build_filter_params` (`filter_engine.py:45-64`)
пере-сливает сырые словари в другом порядке (`global` (хардкод exd/temp) → `own` →
`cascade`), т.е. **cascade перекрывает own**. При этом PA-путь
(`_filter_pa_selector`, `filter_engine.py:562-636`) использует
`effective_requirements` (own > global > cascade). Итог: два разных приоритета в
зависимости от ветки кода.

---

## 10. Открытые вопросы

- Точный порядок `default / cascade / global / own` (см. обсуждение).
- Формула наследования температуры из примера «−10 / −60 / −20».
- Где хранить `default_value` (рекомендация — `FilterDefinition`).
- Запись `source` по каждому параметру (для сводной таблицы «требование →
  источник → получено → оценка»).
- Доставать ли фактические значения выбранного продукта для всех сравниваемых
  параметров (сейчас generic-`select_product` сериализует с пустым `soft_params`,
  `filter_engine.py:195` — полагается на `to_dict()` модели).

---

## 11. План миграции DerivationRule → плоская форма (2026-12-14)

> Статус: **выполнено** (2026-12-14). Миграция `0020` применена; `assignments`/
> `transform` удалены; правила разбиты на отдельные назначения.

Цель: одно правило = одно назначение; убрать `assignments`-блоб и двухрежимный
UI. Мульти-назначение — несколько правил.

Целевая форма:

```
DerivationRule
├── code, source_type(FK), source_scope(product/global/own)
├── source_product_field      (строгий выбор из каталога полей модели)
├── target_type(FK), target_param (строгий выбор из каталога параметров)
├── transform_mode: copy|map|function (enum)
├── transform_config (JSON): map:{...} | function:"имя"
├── condition (JSON when), priority, is_active
```

Шаги:

1. Модель: `transform_mode`/`transform_config` вместо `assignments`/`transform`.
2. Data-миграция: разбор `assignments` на отдельные правила, конвертация `transform`.
3. `cascade.py`: убрать `_build_assignments`, упростить `resolve_derivation_params`/`_apply_value_spec`.
4. Сиды `0018`/`0019` не переписывались — их разобрала миграция `0020`; пересидить БД не потребовалось.
5. API: сериализатор `DerivationRuleSerializer` под новые поля.
6. Фронт `PipelineConfigPage`: одна строка = одно правило; `transform` — селектор copy/map/function + config.
7. Тесты обновлены (`test_map_transform`, `test_assignment_function`, `test_assignments_multi_target` → два правила); отдельный тест на data-миграцию не добавлялся.
8. Доки: `derivation-rules.md` + `configurator.md`.

---

## 12. Source/Field для global/own-правил (2026-12-16)

Правило вида «если global.exd → материал трубки фитинга = нерж» вскрывает
перегрузку двух полей (обсуждение 2026-12-16; согласовано «оставить как есть»,
код не менялся):

- `source_type` (Source) в global/own-скопе — НЕ источник значения, а фильтр
  «при каком родителе срабатывает» (`resolve_derivation_params` фильтрует по
  parent_type). Значение читается из `global_requirements`/`own_requirements`.
- `source_product_field` (Field) в global/own-скопе — ключ словаря (exd/ip/temp…),
  а не «путь к полю модели» (как в product-скопе).

Следствие: global-правило, не зависящее от продукта, приходится «прибивать» к
какому-то `source_type` и дублировать на каждый тип-родитель.

Кандидат на исправление (НЕ сейчас):
- `source_type` → nullable (`null` = «для любого родителя»);
- `source_product_field` → честные селекторы по скопу (global_params/own_params
  уже отдаёт `DerivationOptionsView`);
- индивидуальные глобальные фильтры + дефолты на уровне `CompositionGroup` —
  отдельный открытый вопрос (п.1/п.2 обсуждения 2026-12-16).

---

## 13. Групповые глобальные требования + scope на CompositionGroup (2026-12-16)

Разбор противоречия «DerivationRule оперирует equipment_type, а состав — из
CompositionGroup»: для **значений** это не конфликт (правило тип→тип — свойство
модели-источника, срабатывает только когда структура создала target). Реальный
пробел — **групповой контекст**. Решение по слоям:

- **№1 (сделано)**: `CompositionGroup.default_global_requirements` (JSON, ключи
  exd/ip/temp_min/temp_max). Миграция ai_assistant `0022`. Седится в
  `AssemblyRequirements.global_requirements` при `expand_composition_group`
  (setdefault — существующие не перетираются, `expander._seed_global_requirements`).
  UI: Django-admin fieldsets + SkillConfigPage (модалка группы → JSON-поле).
  Сериализатор `CompositionGroupSerializer` отдаёт поле.
- **№2 (сделано)**: `DerivationRule.composition_group` (FK nullable, SET_NULL,
  null = все группы). Миграция configurator `0021`. Каскад
  (`resolve_derivation_params(..., composition_group_id=...)`) фильтрует правила:
  group_id задан → null ИЛИ == группе ИЛИ её предкам (`get_ancestors()`); не задан
  (ai_assistant TreeProcessor) → только null. Вызовы из
  `cascade_after_select`/`recompute_all_derivations` передают
  `assembly.composition_group_id`. Админка (fieldset «Скоуп») +
  UI PipelineConfigPage (селектор «Группа» в карточке правила, null = во всех).

---

## 14. Трансформации и визуальный редактор правил (2026-12-16)

Итог большой доработки UI/механики DerivationRule:

- **transform_mode** расширен до 5: `copy | map | function | constant | switch`.
  - `constant` — фиксированное значение (`transform_config`), источник не нужен
    (для дефолтов: каскад кладёт значение в `cascade_params` — ниже `own`/`global`).
  - `switch` — цепочка условий `[{"condition": <when|null>, "value": ...}]`,
    первая сработавшая ветка; пустой `condition` = else (`cascade._apply_switch`).
- **code** автогенерится в `save()` (`source->target:param` + суффикс при коллизии),
  `blank=True`, read-only в UI (бейдж) и админке (`readonly_fields`).
- **Типизированные значения**: `GET /configurator/derivation-value-options/`
  отдаёт `source_options` (поле-источник, резьба → ThreadSize),
  `target_options` (параметр цели), `condition_options` (exd → ExdOption,
  ip → IpOption, product.X → FilterDefinition.get_options).
- **Визуальный редактор условия** (`ConditionBuilder.vue`): раздельные селекторы
  неймспейса (Глобальное/Собственное/Продукт) + поля + оператора + типизированное
  значение (fallback — текст/число/список); сложные all/any — read-only JSON.
- **UI вкладки Derivation Rules** (`PipelineConfigPage.vue`): дерево Source →
  (scope) → Field (зелёная подсветка полей с правилами, сворачивание), справа
  редактор правила (Target по названию, Transform визуально: map/constant/switch,
  «Группа»-scope, Приоритет — сортировка по убыванию). Легенда значений scope.
- **Легаси-чистка**: удалены 9 мёртвых правил (electric-actuator/ea-posi/pa-posi),
  остались 5 thread-правил dv→fitting/cable-gland.

---

## 15. `global.exd` — список, не id (2026-12-17)

Смоук switch-правила «exd ≠ общепром → нерж» (правило №29, manual) вскрыл,
что `global_requirements.exd` — **не одиночный id**, а:

- `[2, 4, 16, 67, 78]` — список совместимых `ExdOption.id` (выбрана ВЗ);
- `['_none_']` — общепром («без взрывозащиты», sentinel ExdFilter);
- `['_empty_']` — нет совместимых (sentinel ExdFilter);
- `null` / `[]` — не задано.

Поэтому условие `{"field": "global.exd", "operator": "not_exact", "value": "1"}`
было мёртвым: `_coerce(список)` даёт строковый repr `"[2, 4]"`, который никогда
не равен `1` → правило срабатывало всегда (и для общепром, и для «не задано»).

Исправлено (2026-12-17):

- **`condition.py`**: `is_set` теперь считает «пусто» sentinel'ы `_none_`/`_empty_`
  (скалярно и списком), а `exact`/`not_exact`/`in`/`not_in` сравнивают списковое
  `actual` поэлементно (не строковый repr).
- **Правило №29** — теперь идиоматично для switch: условие перенесено в ветку,
  гейта правила нет:
  `condition=null`, `switch=[{"condition": {"field":"global.exd","operator":"is_set"},
  "value":"4"}]`. Итог: switch срабатывает только при реальной ВЗ (`exd=[ids]`),
  не срабатывает для `null`/`[]`/`['_none_']`/`['_empty_']`.

### Разделение двух уровней условий (2026-12-17)

В правиле два разных «Condition», их роли путались:

- `DerivationRule.condition` (строка «Condition» в UI) — **гейт всего правила**,
  проверяется первым (`cascade.py:108-110`), для всех transform_mode.
- `transform_config[i].condition` (ветки switch) — **выбор ветки**
  (`cascade._apply_switch`): первая ветка с пустым/истинным условием отдаёт value.

`switch` с одной веткой «Без условия» + гейт `Condition` — это ровно `constant`+
гейт. Чтобы не было двух уровней условий у одного правила, в `PipelineConfigPage`:
строка «Condition» теперь **скрыта при `transform_mode === 'switch'`** (условия —
только в ветках), для остальных режимов — подпись «применяется ко всему правилу;
у switch — условия в ветках». При переходе в switch `d.condition` сбрасывается, а
`buildDerivationPayload` принудительно шлёт `condition: null` для switch.

Остаточный вопрос: `ExdOption` id=1 (code='', name='') — корень «без ограничений»
(`get_compatible_ids()` возвращает все). В живых `global_requirements` не встречается
(UI общепром использует sentinel `_none_`, а не id=1); если когда-нибудь появится
`exd=[1]`, `is_set` даст True и правило сработает — при необходимости добавить
нормализацию id=1 → «пусто».

Лейбл «общепром» в селекторе условий `global.exd` (и в source/target опциях через
`_opt`) раньше падал в `str(id)` = «1», т.к. у id=1 `name`/`code` пустые, а название
лежит в `exd_full_code`. Исправлено: `DerivationValueOptionsView._opt` фолбэком
теперь берёт `str(o)` (у ExdOption — `name → exd_full_code → 'Exd'`) → «Общепромышленное».

Также: значение `constant`/`switch` пишется в `cascade_params` строкой (как пришло
из типизированного селектора, напр. `'4'`), тогда как `copy`/`function` дают нативный
тип (`int`). На SQLite `filter(pipe_material='4')` совпадает с id=4, но это хрупко —
кандидат на приведение значений FK-таргетов к `int`.

---

## 16. Явные глобальные правила вместо global_key (2026-12-17)

Глобальные требования (exd/ip/temp) раньше пробрасывались в фильтр компонента
автоматически через `FilterDefinition.global_key` в `filter_engine._build_filter_params`.
Заменено на явные правила:

- **`DerivationRule.source_type` → nullable** (миграция configurator 0025):
  `null` = «любой источник» (глобальное/константное правило без родителя).
- **`resolve_derivation_params(source_type=None, target_type=...)`** — матчит только
  `source_type__isnull=True` (глобальный путь). Родительский каскад
  (`source_type=родитель`) null-source правила НЕ видит.
- **`_build_filter_params`** переписан: приоритет теперь `cascade < global < own`
  (глобал — через null-source правила, вычисляется на лету из актуальных
  global_requirements; own перекрывает). Заодно убран старый баг «cascade перекрывал own».
- **`seed_global_derivation_rules`** (management-команда): сидит null-source правила
  `global-><тип>:<param>` из `global_key` всех каталогов (21 правило).
- **Форма компонента**: `global_only` сужен до `{'climate'}` — exd/ip/temp теперь в форме
  как опциональные (пусто = «из глобальных»; своё значение = переопределение глобала).
- **UI правил**: Transform — первым селектором; `composition_group` — «Для всех групп» /
  конкретная группа.

UI правил: в дереве слева добавлен узел «Глобальные правила» (без источника) —
null-source правила видны и редактируются как обычные (сгруппированы по global-полям
 exd/ip/temp_min/temp_max).

Дополнения после ревью:

- `source_product_field` → blank (миграция 0026); constant/switch не требуют поля
  источника; в UI кнопка «+ Правило без поля (constant/switch)».
- `_build_filter_params` гейтится по `equipment_type`, а не по `global_requirements` —
  constant null-source работает при пустом глобале.
- `condition.icontains` — поэлементно для списков.
- `DerivationRuleSerializer.validate` — null-source + scope product/own запрещён для
  copy/map/function.
- Известное ограничение: `exact_count`/`compatible_count` в `apply_filters_and_split` —
  постраничные (в пределах `limit`), а не полные итоги.

---

## 17. Выбор Exd в глобальном фильтре: точный id + сохранение каскада (2026-12-18)

Заказчик может указать Exd на разной глубине: «Exd», «Exia», «Exd IIB»,
«Ex IIC T5». Поэтому глобальный фильтр — каскад (метод → тип → группа →
температура, `ExdFilter`), а не плоский селект.

Раньше в `global_requirements` сохранялся только **список совместимых id**
`exd = [2,4,16,...]`; точный id (`ExdFilter` эмитит `update:exactId`) и сам
выбор каскада терялись. Из-за этого разделение точное/совместимое всегда давало
exact=0, а для отчёта «что заказано по параметрам» нечего было сохранить.

Теперь (2026-12-18) `global_requirements` несёт три связанных поля:

- `exd` — список совместимых `ExdOption.id` (фильтр, без изменений).
- `exd_exact_id` — точный `ExdOption.id` (или null). Пробрасывается в
  `_build_filter_params` как hint `exd_id_exact` (читается в
  `apply_filters_and_split` как `{param_name}_exact`) → секция «Точное
  соответствие» заработает.
- `exd_selection` — структура каскада для отчёта и условий правил:
  `{method_id, method_code, type_id, type_code, group_id, group_code, temp_id,
  temp_code, description}`. `method_id=0` = «общепром», `null` = «не задано»;
  `method_code`/`type_code` — сигнал для условий правил.

### Условия правил: только «Общепром / Exd / Exia»

Глубже (IIB/IIC/T5) в условиях правил пока не нужно. Сигнал для условий —
`exd_selection` (грамматика `when` поддерживает вложенные пути через `__`/`.`):

- «есть взрывозащита» (Exd или Exia) →
  `{"field": "global.exd_selection.method_code", "operator": "is_set"}`;
- «Exd» → `{"field": "global.exd_selection.method_code", "operator": "exact",
  "value": "d"}`;
- «Exia» → `{"field": "global.exd_selection.type_code", "operator": "exact",
  "value": "ia"}`;
- «общепром» / «не задано» → `method_code` пуст (is_set=False).

Правило #29 (exd → материал фитинга нерж) переведено на `method_code is_set`
(было мёртвое `global.exd not_exact '1'` на списке).

---

## 18. Климат: сохраняем обозначение заказчика (2026-12-18)

Аналог exd: заказчик указывает климатическое исполнение («УХЛ4», «У2»), а мы
транслируем его в `temp_min`/`temp_max` для фильтров. Раньше в
`global_requirements` сохранялась только плоская строка `climate_designation`
(и то не стиралась при сбросе).

Теперь `ClimateFilter` эмитит структуру в `update:temps`, а
`ComplexSelectionPage` складывает её в `global_requirements.climate_selection`:

```json
{
  "zone_id": 3, "zone_code": "uhl", "zone_name": "УХЛ",
  "placement_id": 4, "placement_code": "4",
  "condition_id": 12,
  "designation": "УХЛ4",
  "manual": false
}
```

- `temp_min`/`temp_max` — по-прежнему транслированные значения (для фильтра).
- `climate_selection` — что именно указал заказчик (для отчёта «заказано vs
  предложено»).
- Ручной ввод мин/макс → `designation: null, manual: true` (ГОСТ-обозначения нет).
- `climate_selection = null` → не задано.

---

## 19. Пагинация редактора правил и пересчёт каскада при смене глобалов (2026-12-21)

### Почему в визуальном редакторе «исчезли» правила

Правила не удалялись и не «переезжали» в глобальные. Причина — пагинация DRF:

- в `djangoProject1/settings.py`: `PageNumberPagination`, `PAGE_SIZE = 15`;
- `DerivationRuleViewSet` (`configurator/api/admin_views.py`) наследовал пагинацию,
  а `EquipmentTypeViewSet` уже имел `pagination_class = None`;
- `GET /api/configurator/admin/derivation-rules/` отдавал `count=42`, `results=15`,
  `next=True`; сортировка `order_by('source_type__code', 'target_type__code')`
  ставила `source_type=null` первыми, поэтому в первую страницу попадали только
  23 глобальных правила (из них 15), а все правила с `source_type`
  (`directional-valve`, `lsb` — id 23–29, 32–33, 62, 66–69) лежали на страницах 2–3;
- `PipelineConfigPage.vue` в `safe()` разворачивал только `d.results`, следующие
  страницы не запрашивал.

Исправлено: `pagination_class = None` у `DerivationRuleViewSet` и
`EquipmentTypeParameterViewSet` (у последнего тоже было 82 → 15).

### Пересчёт каскада при изменении global_requirements

`AssemblyDetailView.patch` (`configurator/api/views.py`) при `PATCH` с
`global_requirements` ранее вызывал только `resolve_all_components` (effective),
а `cascade_params` потомков оставались устаревшими (например, `pipe_material_id`
от global-правила, которое уже не должно срабатывать). Теперь для draft-сборки
вызывается `recompute_all_derivations(assembly)`, затем `resolve_all_components`
(у fixed каскад не пересчитывается, чтобы не сбросить снимок).

Следствие: `recompute_all_derivations` при изменении `cascade_params` сбрасывает
выбор потомка (`selected_sku`/`selected_product_specs`) — после PATCH глобалов дочерние
компоненты подбираются заново (как по кнопке «Обновить автоподстановку»).

### Замеченное, не исправлено (на решение пользователя)

- Правила 32 и 33 (self-target `directional-valve → directional-valve`, constant
  `actuation_id='1'`, `pneumatic_connection_id='2'`): каскад обходит только
  потомков, сам компонент не обрабатывается — правила фактически мёртвые.
- Правило 70 (null-source switch `temp_min ≤ -40 → pipe_material_id=4`) не видно в
  дереве редактора: `source_product_field` пуст, выборка в UI идёт по точному
  совпадению поля из дерева; в фильтре правило работает.
- Дубль правил 23 и 62 (`directional-valve.cable_gland_thread_id → cable-gland.thread_id`).
- Условия правил 29/70 используют `global.exd_selection.*`, а селектор полей
  условий на фронте знает только exd/ip/temp_min/temp_max.
---

## 20. Происхождение требований (provenance) — вычисляется на лету (2026-12-21)

Решение пользователя: для каждого выставленного фильтра сохранять/показывать, откуда
появилось значение — явное требование, наследование (правило: из продукта / из
фильтра родителя / из глобальных), глобальное требование сборки. Снимок в БД не
пишется — вычисляется при чтении («вычислять на лету»).

### Что сделано

- **`configurator/services/cascade.py`**: выделен
  `resolve_derivation_params_detailed(...) -> (params, sources)`;
  `resolve_derivation_params` остался прежним (обёртка, API не менялся).
  `sources[target_param] = {rule_id, rule_code, source_type, source_scope,
  source_field, transform_mode}`. Добавлен `component_source_context(component)`.
- **`configurator/services/provenance.py`** (новый):
  `build_requirement_sources(component, cache)` → `{param: {value, source, detail}}`,
  приоритет `own > global > derivation` (как в фильтре/резолвере):
  - `derivation` — `cascade_params` + дескриптор правила (пересчитывается по
    предкам на лету; если активного правила нет — `detail.note` = «активное
    правило не найдено»);
  - `global` — сырые `global_requirements` сборки и результаты null-source
    правил (`source_scope=global`, `rule_code` правила, если есть);
  - `own` — `own_requirements` компонента.
  Внутри сериализации дерева кэшируется по узлам/типам (`cache`), чтобы не
  дёргать правила на каждый узел.
- **`configurator/api/serializers.py`**: `ComponentRequirementSerializer` отдаёт
  `requirement_sources` (read-only, передаётся в детей через `context`).
- **`configurator/services/filter_engine.py`**: в результат `filter_by_requirements` добавлен
  `param_sources` — provenance только применённых в подборе параметров
  (кандидаты теперь не хранятся в БД — живут в памяти фронта).
- **`frontend/src/pages/ComplexSelectionPage.vue`**: бейдж у поля вместо
  безусловного «авто»: «авто» (derivation), «глоб.» (global); у `own` бейджа
  нет. Тултип: «Проброшено из продукта: directional-valve.pneumatic_connection_thread_id
  (правило …)», «Глобальное требование сборки…», «Задано в фильтре».
  `effectiveValue` теперь видит и глобальные значения из `requirement_sources`.

### Проверено

- `python configurator/tests/runtests.py` — 55/55 OK (skipped=1), добавлен
  `ProvenanceTest` (7 тестов: own, global-правило, derivation с rule_code,
  приоритет own, живой пересчёт при отключении правила, `param_sources` фильтра,
  `requirement_sources` в сериализаторе).
- `python manage.py check` — no issues; `npm run build` — собрано.
- Смоук на боевой БД (чтение): у `fitting-silencer` CR#5113
  `requirement_sources` содержит derivation-записи с `rule_code`
  (`directional-valve->fitting-silencer:thread_inner_outer_id`, …) и global-записи
  (`temp_min` через правило `global->fitting-silencer:temp_min`).
---

## 21. Компактная карточка правила и порядок сортировки (2026-12-21)

- **`DerivationRule.sorting_order`** (`IntegerField(default=0)`) — поле порядка
  сортировки правил в списке; миграция `0028_derivationrule_sorting_order`
  (применена к `db.sqlite3`).
- **Редактор `PipelineConfigPage.vue` → Derivation Rules**:
  - карточка правила стала компактнее: первая строка — сетка
    `Source | Transform | Target | Target field` с подписями-заголовками над
    селекторами; в `Source` — селектор поля источника, сгруппированный по
    scope (`product`/`own`/`global`, для глобального узла + «без поля»);
    `Transform` при `constant`/`function` показывает доп. селектор значения;
  - вторая строка — `Группа | Приоритет | Порядок сортировки`;
  - блоки `map` и `switch` вынесены под строку (показываются только для своих
    режимов);
  - `Condition` переименован в «Если», пояснение
    «(применяется ко всему правилу; у switch — условия в ветках)» убрано в
    попап по кнопке «?» рядом с подписью;
  - в шапке списка правил — переключатель сортировки: «по приоритету»
    (по убыванию priority, по умолчанию) и «по порядку» (по возрастанию
    sorting_order, при равенстве — по priority);
  - чекбокс `Active` оставлен в шапке карточки (для изменений, как просили).
- `buildDerivationPayload` отправляет `sorting_order`; новые правила получают
  `sorting_order: 0`.

### Проверено

- `python configurator/tests/runtests.py` — 55/55 OK (skipped=1).
- `python manage.py check` — no issues; `npm run build` — собрано;
  Vite отдаёт `PipelineConfigPage.vue` (200).
---

## 21. Сценарная модель глобальных требований — ПЛАН (зафиксировано, реализация позже)

Решения пользователя (2026-12-21):
- **Хранение:** JSON-поле на `CompositionGroup` (каталог дескрипторов), без новой
  таблицы и без дублирования с `client_requests`.
- **Скоуп сценария:** показ + применение (единый источник истины). Неактивное по
  сценарию требование не показывается в форме И не применяется правилами — его
  значение не протекает в `effective_requirements`.
- **Условие применимости:** статический CG (CompositionGroup + предки) + динамический
  состав сборки (есть ли включённый компонент нужного equipment_type / непустая
  ветка CG).

### Проверка дублирования (client_requests)

Старые per-type модели требований `FilterRegulatorRequirement`, `GearboxRequirement`,
`LimitSwitchRequirement` были удалены в миграции `0013` (DeleteModel) и из
`models/__init__.py`; в текущем коде их нет. `RequestItemType` — только флаги «что
подбирать» (`need_fittings` и т.п.), это не значения параметров. Каноническое
хранилище значений глобальных требований на рантайме — `AssemblyRequirements.global_requirements`
(JSON) с дефолтами из `CompositionGroup.default_global_requirements`. Каталог
сценария садится на `CompositionGroup` (описание «какие параметры и когда»), а
значения остаются в `global_requirements` сборки — дублирования нет.

### Контракт (JSON)

1. **Каталог на CG** — новое поле `global_requirement_catalog` (JSONField, список
   дескрипторов):
   ```json
   [
     {"code": "pipe_diameter", "label": "Диаметр трубки", "value_type": "choice",
      "options_source": "param:pipe_diameter", "default": 8,
      "condition": {"field": "assembly.has_types", "operator": "in", "value": "fitting-thread-pipe"},
      "sorting_order": 10}
   ]
   ```
   `value_type`: choice/number/text/bool; `options_source`: ref на фильтр/параметр
   типа (переиспользовать `EquipmentTypeParameter`/`FilterDefinition` опции).
2. **Базовые требования** exd/ip/temp_min/temp_max попадают в каталог как записи
   «для всех CG» (condition=null), чтобы сохранить обратную совместимость.
   Вспомогательные `climate_selection`/`exd_selection`/`exd_exact_id` — вне каталога
   (метаданные, не требования для проброса).
3. **API схемы**: `GET /api/configurator/assemblies/{id}/global-requirements-schema/`
   → `{requirements: [{code,label,value_type,options,default,active,value,sorting_order}]}`,
   где `active` вычисляется по статическому CG + динамическому составу; `value` — из
   `global_requirements` сборки. Либо добавить `global_requirement_schema` в
   `AssemblyRequirementsSerializer`.
4. **`DerivationOptionsView._global_params`** возвращает коды активных требований
   (по CG), а не жёсткие 4 ключа.

### Backend

- `ai_assistant/models/composition_group.py`: + `global_requirement_catalog` JSONField, миграция.
- `configurator/services/condition.py`: расширить грамматику `when` namespace
  `assembly.*` — `has_types` / `group_types` / наличие включённого типа в составе.
- Новый сервис `configurator/services/global_requirements.py`:
  `resolve_active_global_requirements(assembly)` (статический CG + динамический состав,
  кэш в рамках запроса), `build_global_requirement_schema`.
- `resolver.resolve_effective_requirements` и `filter_engine._build_filter_params`:
  применять только активные глобальные ключи (неактивные не протекают).
- `expander._seed_global_requirements`: сеять дефолты только активных требований.

### Frontend

- `ComplexSelectionPage.vue`: рендер блока «Глобальные требования» динамически из
  `global_requirement_schema` (типизированные виджеты по `value_type`), вместо
  жёстких `ExdFilter`/`ClimateFilter`/IP.
- `PipelineConfigPage.vue` → Derivation Rules: левая панель по CG
  («Из выбранного продукта» / «Заданное в фильтре» / «Глобальные»), редактор
  сценария в разделе «Глобальные» (добавление/редактирование дескрипторов),
  селектор источника в карточке (уже добавлен).

### Этапы (Режим 2 — полный пайплайн)

1. scout (прочитаны composition_group.py, cascade.py, resolver.py, filter_engine.py,
   ComplexSelectionPage.vue, PipelineConfigPage.vue — перед стартом обновить).
2. Контракт (см. выше) — фиксируем до запуска implement.
3. implement: backend (модель+миграция+сервис+эндпоинт) и frontend (схема+форма+левая
   панель+редактор сценария) параллельно.
4. reviewer: сверка полей DRF ↔ Vue.

### Риски / открытые вопросы

- Обратная совместимость 4 базовых ключей и их отображение в форме сборки.
- `assembly.has_types` семантика: учитывать `included=True` и динамически созданные
  аксессуары (FittingPattern) или только статичные узлы CG.
- Условие `pipe_diameter` «для всех фитингов» — проверка по набору типов, а не по
  одному полю.

---

## 22. Условие «Не задано», попап-хелпер и копирование правила (2026-12-22)

- **Оператор is_not_set («Не задано»)** — обратный к is_set:
  configurator/services/condition.py (OPERATORS, compare → _is_blank).
  Пустым считается None, '', [], {} и sentinel'ы _none_/_empty_.
  В ConditionBuilder.vue добавлен пункт is_not_set / «Не задано» без поля
  значения (как is_set); работает и в «Если» правила, и в ветках switch.
- **Попап «?» у «Если»** (PipelineConfigPage.vue): текст не помещался, потому
  что наследовал white-space: nowrap от .dr-if-label; заданы
  white-space: normal, overflow-wrap: anywhere, width: max-content
  и max-width: min(320px, 60vw). Закрытие: клик по любому месту вне
  .dr-help-wrap (pointerdown на document) или автоматически через 3 с;
  таймер и слушатель снимаются при закрытии и onBeforeUnmount.
- **Копирование правила** — кнопка ⧉ в шапке карточки. Копия остаётся в том же
  (Source, scope, Field) — т.е. в выбранном типе оборудования; id и code
  очищаются, сервер DerivationRule.save() присваивает уникальный код
  base-2, base-3, … (source->target:param-N). Так копия отличима от
  оригинала по коду без ручного префикса «Копия».
- **Тесты:** test_is_not_set, test_duplicate_rule_code_gets_suffix.

### Проверено

- python configurator/tests/runtests.py — 57/57 OK (skipped=1).
- python manage.py check — no issues.
- npm run build в frontend/ — собрано.


---

## 23. selector/complex: глобальные правила в форме компонента (2026-12-22)

Симптом: на «Соленоидный клапан» глобальные требования (Exd/IP/температура)
не появлялись в форме даже у самого клапана.

Причина: бэкенд считает всё верно (global->directional-valve:exd_id/ip_id/
work_temp_min; фильтр возвращает 40 точных кандидатов), но фронт
ComplexSelectionPage.vue в saveGlobalReqs после PATCH не забирал ответ:
this.assembly оставался снимком, полученным при создании (глобалы пустые,
requirement_sources пуст), поэтому selectComponent копировал в форму старые
данные до нажатия «Обновить» или перезагрузки.

Исправлено:
- saveGlobalReqs: ответ PATCH присваивается assembly, затем
  _syncSelectedComponent() обновляет ownReqs/cascadeReqs/requirementSources/
  filterResults выбранного узла;
- refreshAssembly: тоже вызывает _syncSelectedComponent();
- fieldOptions: если effective-значение поля — массив (exd_id = список
  совместимых id из global.exd), он показывается одной опцией с описанием
  выбора (exd_selection.description), а не строкой — 2,4,… —;
  onFieldChange ищет опцию по fieldOptions(field).

---

## 24. Точное/совместимое разделение: базис — резьба, а не температура (2026-12-22)

Симптом: в комплексном подборе соленоидного клапана RPA10A122GF.24DC
фитинг CLMA-8M-4G (G 1/4", точное совпадение по резьбе) попадал в «Совместимые»,
а «Точное соответствие» было пустым (0).

Причина: `apply_filters_and_split` запоминал **последний** splittable-фильтр:
`temp_min` (order 10) шёл после `thread_id` (order 8) и перехватывал
классификацию. У фитинга `model_line.temp_min=-196` при запросе `-60`
`classify_match` давал `compatible` → все кандидаты уезжали в «Совместимые».

Исправлено (`core/models/smart_catalog_mixin.py`): резьбовые/функциональные
фильтры (`THREAD_COMPATIBLE`, `FUNCTION_COMPATIBLE`) имеют приоритет как базис
разделения; числовые (temp/pressure) не перекрывают их. Если таких нет —
прежнее «последний splittable».

Результат для CR 5256 (`fitting-thread-pipe`, запрос `thread_id=8` G 1/4):
точное — `CLMA-8M-4G`, совместимые — `CMC-8M-4R`, `CLMA-8M-4R`;
`split_filter=thread_id`.

---

## 25. Фильтр по резьбе в каталогах: гонка запросов (2026-12-22)

Симптом: в инженерном подборе фитингов/кабельных вводов фильтр по резьбе
срабатывал не с первого раза.

Причина: `ThreadFilter` при выборе размера эмитит два события в одном тике
(`thread_type_id` и `thread_id`), `EngineerFilterBar` отправлял два PATCH-подобных
`change` подряд, `useCatalog.onFilterChange` на каждый вызывал `fetchData()`
сразу — два параллельных запроса. Более старый (широкий) ответ мог прийти
последним и перетереть свежий результат (гонка).

Исправлено (`frontend/src/shared/composables/useCatalog.js`):
- `onFilterChange` сливает изменения одного тика в один `fetchData()`
  (microtask-батчинг);
- `fetchData` получил счётчик `fetchSeq`: устаревшие ответы игнорируются
  (последний запрос выигрывает), `loading` снимается только актуальным.

Проверено в браузере: выбор G → G 1/4" отправляет `thread_type_id=2&thread_id=8`
одним запросом, «Найдено: 38»; в кабельных вводах выбор резьбы NPT 1/2" → 67,
затем NPT 3/4" → 82.
