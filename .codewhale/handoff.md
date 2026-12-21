# Handoff — 2026-12-21 (Derivation Rules: пропажа правил в редакторе + пересчёт каскада)

Канон данных — `db.sqlite3`. Документы: `derivation-rules.md` (§19), `SESSION.md`,
`AGENTS.md` (актуализирован под фактическую структуру проекта).

## Сделано в этой сессии

1. **AGENTS.md актуализирован** под реальную структуру: Django-проект в корне
   (`manage.py`, `djangoProject1/`, приложения в корне), фронт — `frontend/`
   (Vue 3 + Vite SPA), `nuxt-app/` заморожен; зафиксированы технические долги
   (пагинация админ-эндпоинтов, `fields='__all__'`, прямые axios и т.п.);
   добавлено правило синхронизации между сессиями (п. 5 протокола Fleet).
2. **Найдена причина «исчезнувших» правил в `/admin/pipeline-config` → Derivation Rules.**
   Правила не удалялись: `GET /api/configurator/admin/derivation-rules/`
   пагинировался (`PAGE_SIZE = 15`) и сортировкой `source_type__code` первыми
   отдавал null-source (глобальные) правила. Фронт разворачивал только `results`
   первой страницы → в дереве были только глобальные (15 из 23), все правила с
   `source_type` (directional-valve, lsb) — на страницах 2–3.
3. **Фикс пагинации** (`configurator/api/admin_views.py`):
   - `DerivationRuleViewSet.pagination_class = None` (редактор получает все 42 правила);
   - `EquipmentTypeParameterViewSet.pagination_class = None` (82 параметра, а не 15).
4. **Фикс проброса при смене глобальных требований** (`configurator/api/views.py`,
   `AssemblyDetailView.patch`): при `PATCH` с `global_requirements` для draft-сборки
   вызывается `recompute_all_derivations(assembly)`, затем `resolve_all_components`.
   Раньше пересчитывались только `effective_requirements`, а `cascade_params`
   потомков оставались устаревшими (например, `pipe_material_id` от глобального
   правила, которое уже не должно срабатывать). Для `fixed` каскад не трогаем.

## Проверено

- `GET /api/configurator/admin/derivation-rules/` → 200, плоский список 42;
  `equipment-type-parameters` → 200, список 82.
- Смоук через HTTP API на копии БД: сборка (Exd, temp_min=-60) → подбор/выбор
  клапана → у `fitting-thread-pipe` в `cascade_params` `pipe_material_id="4"`;
  после `PATCH` глобалов (temp_min=-20, exd=['_none_']) в том же ответе
  `cascade_params` без `pipe_material_id`, `effective_requirements.pipe_material_id=None`.
- `python configurator/tests/runtests.py` — 48/48 OK (skipped=1).
- `python manage.py check` — no issues.

## Открытые хвосты

- **Правила 32 и 33 (self-target directional-valve → directional-valve, constant
  `actuation_id='1'`, `pneumatic_connection_id='2'`)** — каскад обходит только
  потомков, сам компонент не обрабатывается; правила фактически мёртвые.
  Нужно доменное решение: применять rules к self или заменить механизмом дефолтов.
- **Правило 70** (null-source switch `temp_min ≤ -40 → pipe_material_id=4`) не видно
  в дереве редактора: пустой `source_product_field`, а выборка в UI идёт по
  точному совпадению поля из дерева (в фильтре правило работает).
- Дубль правил 23 и 62 (`directional-valve.cable_gland_thread_id → cable-gland.thread_id`).
- Условия правил 29/70 ссылаются на `global.exd_selection.*`, а селектор полей
  условий на фронте знает только exd/ip/temp_min/temp_max.
- `recompute_all_derivations` при изменении `cascade_params` сбрасывает выбор
  потомка (`selected_sku`/`filter_results`) — после PATCH глобалов дочерние
  компоненты нужно подобрать заново. Если это слишком агрессивно — переделать на
  точечное обновление только затронутых ключей.
- **Вопрос пользователя «куда делась верхняя часть окна — здесь и в браузере?»**
  (шапка сайта/верх окна) остался неисследованным: правки фронта в этой сессии
  не вносились (`git status` — только backend + db.sqlite3); dev-серверы 5173/8000
  отвечали 200, Vite отдавал App.vue/Header.vue/TopMenu.vue/PipelineConfigPage.vue 200.
  Нужно воспроизвести в браузере (шапка в App.vue → Header.vue, класс `.site-header`).

## Git

- Изменены: `configurator/api/admin_views.py`, `configurator/api/views.py`,
  `.gitignore` (`.codewhale/*` + `!.codewhale/handoff.md`), `db.sqlite3`.
- Новые: `AGENTS.md`, `tasks-2026-12-21.txt`, `.codewhale/handoff.md`.
- `.codewhale/handoff.md` разблокирован в `.gitignore` и добавлен в git (`git add`).
- `db.sqlite3` modified — изменения данных не делались (только чтение/копии);
  файл был изменён до сессии.
