# Handoff — 2026-12-21 (Derivation Rules: пагинация, каскад, provenance)

Канон данных — `db.sqlite3`. Документы: `derivation-rules.md` (§19, §20),
`SESSION.md`, `AGENTS.md`.

## Сделано в этой сессии

1. **Пагинация редактора правил** (`configurator/api/admin_views.py`):
   `DerivationRuleViewSet.pagination_class = None` (42 правила вместо 15),
   `EquipmentTypeParameterViewSet.pagination_class = None` (82 параметра).
   Причина «исчезнувших» правил: DRF `PAGE_SIZE = 15`, фронт читал только
   `results` первой страницы.
2. **Пересчёт каскада при смене global_requirements** (`configurator/api/views.py`,
   `AssemblyDetailView.patch`): для draft-сборки `recompute_all_derivations` +
   `resolve_all_components` (у fixed каскад не трогаем).
3. **Происхождение требований (provenance), вычисляется на лету** (§20):
   - `configurator/services/cascade.py`: `resolve_derivation_params_detailed`
     (params + sources), `component_source_context`;
     `resolve_derivation_params` — прежняя обёртка.
   - `configurator/services/provenance.py` (новый): `build_requirement_sources`
     (приоритет own > global > derivation, с кэшем в рамках запроса).
   - `ComponentRequirementSerializer` → `requirement_sources` (read-only).
   - `filter_engine.filter_by_requirements` → `filter_results.param_sources`.
   - `frontend/src/pages/ComplexSelectionPage.vue`: бейдж «авто»/«глоб.» и
     тултип с источником (правило, scope, поле, тип-источник); `effectiveValue`
     видит глобальные значения.
4. **AGENTS.md** актуализирован и закоммичен; `.codewhale/handoff.md` разблокирован
   в `.gitignore` (`.codewhale/*` + `!.codewhale/handoff.md`).

## Проверено

- `python configurator/tests/runtests.py` — 55/55 OK (skipped=1), добавлен
  `ProvenanceTest` (7 тестов).
- `python manage.py check` — no issues.
- `npm run build` в `frontend/` — собрано.
- Смоук на боевой БД (чтение): у `fitting-silencer` CR#5113
  `requirement_sources` содержит derivation-записи с `rule_code` и global-записи
  (`temp_min` через правило `global->fitting-silencer:temp_min`).

## Открытые хвосты

- **Сценарная модель глобальных требований** — план ЗАФИКСИРОВАН в
  `derivation-rules.md` §21 (реализация позже, Режим 2). Решения: хранение =
  JSON-поле на `CompositionGroup` (`global_requirement_catalog`); сценарий =
  показ + применение (неактивное не протекает в effective); условие =
  статический CG + динамический состав (`assembly.has_types`). Дублирования с
  `client_requests` нет (старые per-type модели удалены в 0013).
- Правила 32/33 (self-target directional-valve) — мёртвые, нужно доменное решение.
- Правило 70 (пустой `source_product_field`) не видно в дереве редактора.
- Дубль правил 23/62; условия 29/70 на `global.exd_selection.*` вне селектора условий.
- `recompute_all_derivations` сбрасывает выбор потомка при изменении `cascade_params`.

## Git

- Изменены: `configurator/api/serializers.py`, `configurator/services/cascade.py`,
  `configurator/services/filter_engine.py`, `configurator/tests/runtests.py`,
  `configurator/tests/test_services.py`, `frontend/src/pages/ComplexSelectionPage.vue`,
  `frontend/src/pages/admin/PipelineConfigPage.vue`, `SESSION.md`,
  `derivation-rules.md`, `.codewhale/handoff.md`.
- Новый: `configurator/services/provenance.py`,
  `configurator/migrations/0028_derivationrule_sorting_order.py`.
- Ранее в этой сессии закоммичены `AGENTS.md`, фиксы пагинации/каскада,
  документация (§19) и `.codewhale/handoff.md`.
