# AGENTS.md — Инструкции для AI-команды (Django + DRF + Vue 3)

## 1. Фактическая структура проекта

Это не монорепозиторий с разделением на `backend/` и `frontend/`: Django-проект расположен в корне, а Vue-фронтенд — в `frontend/`.

```
.
├── manage.py
├── djangoProject1/              # настройки проекта: settings.py, urls.py, common_models/
├── <django-app>/                # 34 приложения из INSTALLED_APPS в корне
├── tenders/                     # код приложения есть, но оно не подключено в INSTALLED_APPS/urls.py
├── frontend/                    # Vue 3 + Vite SPA
│   ├── src/
│   │   ├── apps/                # 27 мини-приложений (каталоги, админки, конструкторы)
│   │   ├── components/
│   │   ├── pages/
│   │   ├── router/
│   │   ├── services/            # legacy-плагин axios
│   │   └── shared/              # api.js, stores/, components/, composables/, i18n/, utils/
│   ├── docs/migration-plan.md
│   └── package.json
├── nuxt-app/                    # пустой Nuxt-стартер, развитие заморожено
├── templates/, static/, media/, fixtures/
├── requirements.txt
└── run_tests.bat
```

Важно:
- Стек бэкенда: Django 5.1 + Django REST Framework 3.16. DRF настроен в `djangoProject1/settings.py`: пагинация `PageNumberPagination`, `PAGE_SIZE = 15`. `DEFAULT_PERMISSION_CLASSES` не задан, поэтому без явного `permission_classes` DRF использует `AllowAny`.
- Структура Django-приложений неоднородна: есть плоские (`cart/`, `clients/`, `ett/`, `producers/` — с `models.py`, `serializers.py`, `views.py`) и пакетные (`ai_assistant/`, `configurator/`, `cable_glands/`, `pneumatic_fittings/` — с `api/`, `models/`, `services/`, `views/`, `catalog/`, `admin/`, `tests/`). Перед правкой уточняй фактическую раскладку конкретного приложения.
- `frontend/` — SPA на Vue 3 + Vite + vue-router. Модули `src/apps/*` могут собираться и как standalone-приложения. Nuxt заморожен (см. `frontend/docs/migration-plan.md`), `nuxt-app/` не развивать.
- Сборка фронтенда запускается из `frontend/` через `frontend/package.json` (`npm run build`, `npm run dev`). Корневой `package.json` не содержит `scripts` и не является точкой сборки SPA.
- В `frontend/src` не используются Pinia/Vuex: состояние хранится в реактивных модулях `frontend/src/shared/stores/` (`auth.js`, `catalogMeta.js`). Корневой `package.json` содержит `pinia`/`vuex`, но фактический фронтенд их не импортирует.
- API-клиент фронтенда — `frontend/src/shared/api.js` (axios + CSRF + `withCredentials`) и `api.js` внутри мини-приложений. `frontend/src/services/axios.js` — legacy-плагин.
- `frontend/requirements.txt` содержит Python-зависимости и не относится к сборке фронтенда; не использовать его как источник npm- или Python-зависимостей фронтенда.
- В корне много служебных и временных файлов (`_*.py`, `*.md`, дампы, xlsx, sqlite3). Не удалять и не перемещать их без явной задачи.

---

## 2. Протокол работы Fleet (разделение ролей)

Перед запуском саб-агентов координатор определяет масштаб задачи и выбирает один из двух режимов работы, чтобы избежать лишних накладных расходов:

### Режим А: Быстрый (для мелких и средних задач в 1–3 файлах)
Применяется для багфиксов, точечных правок и понятных доработок:
1. **Без `scout`:** Координатор самостоятельно читает нужные файлы (учитывая плоскую или пакетную структуру конкретного Django-приложения и `frontend/src/shared/`).
2. **Точечный запуск:**
   * Если задача касается только одного стека — координатор запускает одного исполнителя (`backend-impl` или `frontend-impl`).
   * Если затрагивает оба стека — координатор фиксирует JSON-контракт API и запускает `backend-impl` и `frontend-impl` параллельно.
3. **Без `reviewer`:** Вместо вызова отдельного ревьюера координатор проверяет результат запуском сборки/проверок (`python manage.py check` и `cd frontend && npm run build`). review запускается по команде пользователя

### Режим Б: Полный пайплайн (для крупных фич и новых модулей)
Применяется, когда нужно исследовать сложные пакетные приложения (`configurator/`, `cable_glands/`, `pneumatic_fittings/`, `ai_assistant/`) или спроектировать новый функционал с нуля:
1. **Разведка (`scout`):**
   * Находит существующие модели, сериализаторы, эндпоинты в Django-приложениях в корне и аналогичные компоненты/запросы в `frontend/src`.
   * Возвращает координатору только список релевантных файлов и текущую структуру данных без лишних логов.
2. **Проектирование контракта (Координатор):**
   * **Обязательно** фиксирует JSON-контракт API до запуска исполнителей: точный URL, HTTP-метод, права доступа (`permissions`), структуру тела запроса и ответа (учитывая `PageNumberPagination`, `PAGE_SIZE = 15`, имена полей и форматы ошибок).
   * Делит задачу на две независимые подзадачи для параллельного выполнения.
3. **Параллельная реализация:**
   * **`backend-impl`:** работает в корне проекта — в `djangoProject1/` и директориях конкретных Django-приложений (`models.py`/`models/`, `serializers.py`, `views.py`/`views/`/`api/`, `urls.py`, `migrations/`, тесты). Не изменяет `frontend/`, `nuxt-app/` и несвязанные файлы корня.
   * **`frontend-impl`:** работает строго в `frontend/`. Реализует методы API-клиента (`frontend/src/shared/api.js` или локальные `api.js`), управление состоянием (`frontend/src/shared/stores/`) и Vue-компоненты строго по контракту от координатора.
4. **Проверка (`reviewer`):**
   * Сверяет имена полей в сериализаторах DRF с полями, которые отправляет и читает фронтенд на Vue.
5. Запуск полного пайплайна делается только с явного согласия пользователя, каждый раз перед запуском нужно получить подтверждение.

## Правила ревью и запуска тестов (Review & Testing)
1. **Только затронутый контекст:** При проверке изменений или ревью запускай тесты **исключительно** для изменённых приложений/модулей (определи их через `git diff --name-only` или `git status`).
2. **Запрет на полный прогон по умолчанию:** Не запускай полный набор тестов (`pytest` или `python manage.py test` без указания пути/приложения), если пользователь явно не попросил «запустить все тесты».
3. **Точечные команды:**
   - Для бэкенда (Django/DRF): запускай конкретный файл или модуль, например `pytest <app>/tests/test_<module>.py` (или `python manage.py test <app>`).
   - Для фронтенда (Vue): проверяй только изменённые компоненты через линтер/сборку конкретного участка, не пересобирая весь проект без необходимости.


### Общее правило синхронизации между сессиями
* При работе над многоэтапной задачей координатор сохраняет утверждённый JSON-контракт API в `/fleet context`, а по запросу «подготовь хэндофф» — сбрасывает статус в `.codewhale/handoff.md` для переноса через Git.


---

## 3. Правила разработки: Backend (Django + DRF)

* **Архитектура:** бизнес-логику выносить в сервисный слой (`services.py` / `services/`) или методы моделей, не перегружать `views.py` и `serializers.py`.
* **DRF:**
  * Явно указывать `fields` в `Meta` сериализаторов — `fields = '__all__'` запрещено для новых и изменяемых сериализаторов.
  * Обязательно задавать `permission_classes` для каждого эндпоинта: глобального `DEFAULT_PERMISSION_CLASSES` в проекте нет, поэтому отсутствие атрибута означает `AllowAny`.
  * Для списковых эндпоинтов учитывать пагинацию проекта (`PageNumberPagination`, `PAGE_SIZE = 15`).
* **База данных:** при изменении моделей обязательно генерировать миграцию (`python manage.py makemigrations`), но не применять её к прод-базе без подтверждения. Избегать N+1 запросов (`select_related` / `prefetch_related`).
* **Нейминг API:** использовать стиль именования полей (`snake_case` или `camelCase`), уже принятый в существующих сериализаторах проекта.
* **Тесты:** тесты Django-приложений запускать через `python manage.py test <app>`. Для `ea_control` в проекте есть `run_tests.bat`: он копирует `db.sqlite3` в `test_db.sqlite3` и запускает `python manage.py test ea_control -v 1 --keepdb --noinput`.

---

## 4. Правила разработки: Frontend (Vue 3)

* **Стиль кода:** использовать `<script setup>` и Composition API; ориентироваться на существующие компоненты в `frontend/src`.
* **Работа с API:** не делать прямые вызовы `fetch`/`axios` внутри UI-компонентов — выносить запросы в `frontend/src/shared/api.js`, `api.js` мини-приложения или отдельный API-модуль.
* **Состояние:** использовать реактивные модули из `frontend/src/shared/stores/`; не добавлять Pinia/Vuex без явного решения пользователя.
* **Состояния UI:** любой компонент, загружающий данные из DRF, обязан обрабатывать три состояния: загрузка (`loading`), пустой список/данные (`empty`) и ошибка сервера (`error`).
* **Шаблоны:** не оставлять громоздкие JS-выражения и длинные JSON-строки внутри атрибутов шаблона — выносить их в `computed` или константы в `<script setup>`.
* **Сборка и проверка:** после правок фронтенда запускать `npm run build` из `frontend/` (зависимости установлены в `frontend/node_modules`). Отдельной конфигурации ESLint/Prettier в репозитории нет.

---

## 5. Текущие отклонения от правил (технический долг)

Зафиксировано на 2026-12-21. Это не эталон, а фактическое состояние; при изменении затронутого кода приводить его к правилам выше, но не делать массовый рефакторинг без отдельной задачи.

* **`fields = '__all__'` в DRF-сериализаторах:** встречается в `ai_assistant/api/serializers.py`, `client_requests/api/serializers.py`, `configurator/api/admin_serializers.py`, `ea_control/api.py`, `clients/serializers.py`, `sku/api/serializers.py`, `tenders/serializers.py`. Также `__all__` используется по умолчанию в `djangoProject1/common_models/abstract_serializers.py` и `serializer_generator.py`. Аналогичные `__all__` в `ModelAdmin`/формах — отдельная история, но при изменении этих классов лучше переходить на явные поля.
* **Эндпоинты без явного `permission_classes`:** например `clients/views.py`, `producers/views.py`, `data_processor/views.py`, `price/views/ea_configurator.py`; `ThreadFilterOptionsView` в `params/views.py` явно задаёт `permission_classes = []`. При работе с этими эндпоинтами проверять права и не оставлять новые эндпоинты без `permission_classes`.
* **Прямые `axios`/`fetch` в UI-компонентах:** `frontend/src/apps/ea-wiring-admin/App.vue`, `frontend/src/apps/media-library/components/MediaEdit.vue`, `frontend/src/apps/media-library/components/SchematicUploadModal.vue`, `frontend/src/apps/price-catalog/components/DocumentCard.vue`, `frontend/src/apps/price-catalog/components/EaPriceJournal.vue`, `frontend/src/apps/sku-admin/App.vue`, `frontend/src/pages/ImageProcessorTest.vue`, `frontend/src/pages/PdfToDocxTest.vue`, `frontend/src/pages/SvgConverterTest.vue`, `frontend/src/pages/TableOcrTool.vue`, `frontend/src/shared/components/ImageCropper.vue`. Новые прямые вызовы не добавлять.
* **Vue-компоненты без `<script setup>`:** 18 из 221 `.vue`-файлов (например, `frontend/src/components/TreeNodeDisplay.vue`, `frontend/src/components/header/Auth.vue`, `frontend/src/pages/AiAssistantPage.vue`, `frontend/src/shared/components/ImageCropper.vue`). Новые компоненты писать на `<script setup>`.
* **Линтеры:** ESLint/Prettier/ruff/flake8/pytest.ini в репозитории не настроены; проверка сводится к `python manage.py check`/`test` и `npm run build`.
* **`tenders/`:** содержит `models.py`, `serializers.py`, `urls.py`, `views.py`, но не подключён в `INSTALLED_APPS` и `djangoProject1/urls.py`; миграций у него нет.

---

## 6. Общие ограничения безопасности и качества

* Не удалять существующие миграции и не менять `.env` файлы без явного запроса пользователя.
* Не устанавливать новые npm- или pip-пакеты, если задача решается уже установленными в проекте библиотеками.
* После внесения правок проверять синтаксис и запускать релевантные проверки: `python manage.py check`, тесты затронутого Django-приложения и `npm run build` в `frontend/` для изменений фронтенда.
* Не трогать `nuxt-app/` и не переводить SPA на Nuxt: это решение зафиксировано в `frontend/docs/migration-plan.md`.

---

## 7. Тестовые учётные записи (локальная БД `db.sqlite3`)

Создано 2026-12-22 для проверки UI (`/selector/complex`, админ-страницы) на локальной базе.
**Только для локальной разработки/тестов; в прод не переносить.**

| Параметр | Значение |
|---|---|
| Логин | `test100500` |
| Пароль | `123456` |
| Вход | `POST /api/auth/login/` (`{login, password}`) или форма `/login` |
| Профиль `ProjectCustomerUser` | id=9, customer «Архимед» (id=1), активен |
| Роль | `system_admin` (раздел `admin_section` не входит) |
| Системная группа | `administrators` (управление `configurator.*`, `ai.*` и т.д.) |
| Django User | `cust_1_test100500` (`is_staff=True`, `is_superuser=False`) |

Особенности:
- `is_staff=True` у Django User нужен для `IsAdminUser`-эндпоинтов `/api/ai-assistant/*`
  (equipment-types, composition-groups), без которых не открывается `/selector/complex`.
- Пароль задан и в `ProjectCustomerUser`, и в Django User (как в `CustomerUserAdminView`).
- Проверено на живом сервере `localhost:8000`: вход `200`, `/api/auth/me/` — 200
  (`system_groups=['administrators']`), `/api/ai-assistant/equipment-types/` — 200 (25),
  `/api/ai-assistant/composition-groups/` — 200 (13), `/api/configurator/assemblies/?status=draft` — 200.
  `/api/admin/customers/...` — 403 (нет секции `admin_section`).
- Пароль простой: использовать только локально.
