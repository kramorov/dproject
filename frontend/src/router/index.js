import { createRouter, createWebHistory } from 'vue-router'
import HomePage from '../pages/HomePage.vue'
import PlaceholderPage from '../pages/PlaceholderPage.vue'
import { ensurePerms, usePerms } from '@/shared/composables/usePerms'
import { setLocale } from '@/shared/i18n'

const Placeholder = (title) => ({ template: '<PlaceholderPage :title="title" />', components: { PlaceholderPage }, data: () => ({ title }) })

// Редирект с сохранением локали (ru — без префикса, en/cn — с префиксом) и query.
function locRedirect(target) {
  return (to) => {
    const m = (to && to.path || '').match(/^\/(en|cn)\//)
    return { path: (m ? `/${m[1]}` : '') + target, query: to.query, hash: to.hash }
  }
}

// Локаль в URL: /en/... и /cn/... (ru — без префикса). Каждый маршрут получает
// локализованные клоны с meta.locale; имена остаются только у ru-маршрутов.
function expandRoutes(baseRoutes) {
  const out = []
  for (const r of baseRoutes) {
    out.push({ ...r, meta: { ...r.meta, locale: 'ru' } })
    for (const loc of ['en', 'cn']) {
      out.push({
        ...r,
        name: undefined,
        path: r.path === '/' ? `/${loc}` : `/${loc}${r.path}`,
        meta: { ...r.meta, locale: loc },
      })
    }
  }
  return out
}

const routes = [
  { path: '/', name: 'home', component: HomePage, meta: { title: 'Главная' } },
  { path: '/login', component: () => import('../pages/auth/LoginMainPage.vue'), meta: { title: 'Вход' } },
  { path: '/register', component: () => import('../pages/auth/RegisterMainPage.vue'), meta: { title: 'Регистрация' } },

  // Каталоги оборудования
  // Корзина и избранное
  { path: '/cart', component: () => import('../pages/CartListPage.vue'), meta: { title: 'Корзины' } },
  { path: '/cart/:id', component: () => import('../pages/CartDetailPage.vue'), meta: { title: 'Корзина' } },
  { path: '/favorites', component: () => import('../pages/FavoritesPage.vue'), meta: { title: 'Избранное' } },
  { path: '/product/:id', component: () => import('../pages/ProductPage.vue'), meta: { title: 'Товар' } },
  { path: '/sku/:id', component: () => import('../pages/SkuProductPage.vue'), meta: { title: 'Карточка модели' } },

  // Каталоги — индексные страницы
  { path: '/catalogs/equipment', name: 'catalogs-equipment', component: () => import('../pages/catalog/CatalogEquipmentIndex.vue'), meta: { title: 'Каталоги оборудования' } },
  { path: '/catalogs/fittings-plugs', name: 'catalogs-fittings-plugs', component: () => import('../pages/catalog/CatalogFittingsPlugsIndex.vue'), meta: { title: 'Фитинги, заглушки' } },
  { path: '/catalogs/valves', name: 'catalogs-valves', component: () => import('../pages/catalog/CatalogValvesIndex.vue'), meta: { title: 'Каталоги арматуры' } },
  { path: '/catalogs/solutions', name: 'catalogs-solutions', component: () => import('../pages/catalog/CatalogSolutionsIndex.vue'), meta: { title: 'Каталог готовых решений' } },

  { path: '/catalogs/fittings-plugs/pneumatic-fittings', component: () => import('../pages/catalog/PneumaticFittingsPage.vue'), meta: { title: 'Фитинги резьба-трубка', section: 'catalog_pf' } },
  { path: '/catalogs/fittings-plugs/pneumatic-silencers', component: () => import('../pages/catalog/PneumaticSilencersPage.vue'), meta: { title: 'Глушители пневматические', section: 'catalog_sil' } },
  { path: '/catalogs/fittings-plugs/pneumatic-plugs', component: () => import('../pages/catalog/PneumaticPlugsPage.vue'), meta: { title: 'Заглушки пневматические', section: 'catalog_plug' } },
  { path: '/catalog/pneumatic-fittings', redirect: locRedirect('/catalogs/fittings-plugs/pneumatic-fittings') },
  { path: '/catalog/pneumatic-silencers', redirect: locRedirect('/catalogs/fittings-plugs/pneumatic-silencers') },
  { path: '/catalog/pneumatic-plugs', redirect: locRedirect('/catalogs/fittings-plugs/pneumatic-plugs') },
  { path: '/catalog/cable-glands', component: () => import('../pages/catalog/CableGlandPage.vue'), meta: { title: 'Кабельные вводы', section: 'catalog_cg' } },
  { path: '/catalog/pa-actuators', component: () => import('../pages/catalog/PaActuatorPage.vue'), meta: { title: 'Пневмоприводы', section: 'catalog_pa' } },
  { path: '/catalog/pa-actuators-browse', component: () => import('../pages/catalog/PaActuatorBrowsePage.vue'), meta: { title: 'Пневмоприводы — каталог артикулов', section: 'catalog_pa' } },
  { path: '/catalog/gearbox', component: () => import('../pages/catalog/GearboxPage.vue'), meta: { title: 'Ручные дублёры', section: 'catalog_gearbox' } },
  { path: '/catalog/ea-reducers', component: PlaceholderPage, props: { title: 'Редукторы к ЭП' }, meta: { title: 'Редукторы к ЭП' } },
  { path: '/catalog/solenoid-valves', component: () => import('../pages/catalog/SolenoidValvesPage.vue'), meta: { title: 'Соленоидные клапаны', section: 'catalog_sv' } },
  { path: '/catalog/positioners', component: () => import('../pages/catalog/PositionersPage.vue'), meta: { title: 'Позиционеры', section: 'catalog_positioners' } },
  { path: '/catalog/limit-switch', component: () => import('../pages/catalog/LimitSwitchPage.vue'), meta: { title: 'БКВ', section: 'catalog_lsb' } },
  { path: '/catalog/ea-actuators', component: PlaceholderPage, props: { title: 'Электроприводы' }, meta: { title: 'Электроприводы', section: 'catalog_ea' } },
  { path: '/catalog/ea-cabinets', component: PlaceholderPage, props: { title: 'Шкафы управления ЭП' }, meta: { title: 'Шкафы управления ЭП' } },
  { path: '/catalog/mounting-kits', component: PlaceholderPage, props: { title: 'Монтажные комплекты и адаптации' }, meta: { title: 'Монтажные комплекты' } },
  { path: '/catalog/filter-regulator', component: () => import('../pages/catalog/FilterRegulatorPage.vue'), meta: { title: 'Фильтр-регуляторы', section: 'catalog_fr' } },

  // Арматура
  { path: '/catalog/butterfly-valves', component: PlaceholderPage, props: { title: 'Дисковые затворы' }, meta: { title: 'Дисковые затворы' } },
  { path: '/catalog/ball-valves', component: PlaceholderPage, props: { title: 'Шаровые краны' }, meta: { title: 'Шаровые краны' } },
  { path: '/catalog/gate-valves', component: PlaceholderPage, props: { title: 'Клиновые задвижки' }, meta: { title: 'Клиновые задвижки' } },
  { path: '/catalog/knife-gate-valves', component: PlaceholderPage, props: { title: 'Шиберные задвижки' }, meta: { title: 'Шиберные задвижки' } },

  // Готовые решения
  { path: '/solutions/butterfly-pa', component: PlaceholderPage, props: { title: 'Сборки Затворов дисковых с Пневмоприводами' }, meta: { title: 'ДЗ+ПП' } },
  { path: '/solutions/ball-pa', component: PlaceholderPage, props: { title: 'Сборки Кранов шаровых с Пневмоприводами' }, meta: { title: 'ШК+ПП' } },
  { path: '/solutions/gate-pa', component: PlaceholderPage, props: { title: 'Сборки Клиновых задвижек с Пневмоприводами' }, meta: { title: 'КЗ+ПП' } },
  { path: '/solutions/knife-pa', component: PlaceholderPage, props: { title: 'Сборки Шиберных задвижек с Пневмоприводами' }, meta: { title: 'ШЗ+ПП' } },
  { path: '/solutions/butterfly-ea', component: PlaceholderPage, props: { title: 'Сборки Затворов дисковых с Электроприводами' }, meta: { title: 'ДЗ+ЭП' } },
  { path: '/solutions/ball-ea', component: PlaceholderPage, props: { title: 'Сборки Кранов шаровых с Электроприводами' }, meta: { title: 'ШК+ЭП' } },
  { path: '/solutions/gate-ea', component: PlaceholderPage, props: { title: 'Сборки Клиновых задвижек с Электроприводами' }, meta: { title: 'КЗ+ЭП' } },
  { path: '/solutions/knife-ea', component: PlaceholderPage, props: { title: 'Сборки Шиберных задвижек с Электроприводами' }, meta: { title: 'ШЗ+ЭП' } },

  // Конфигураторы (проф)
  { path: '/configurator/cabinets', component: PlaceholderPage, props: { title: 'Конфигуратор Шкафов управления ЭП' }, meta: { title: 'Шкафы ЭП' } },
  { path: '/configurator/ea-reducers', component: PlaceholderPage, props: { title: 'Конфигуратор Редукторов к ЭП' }, meta: { title: 'Редукторы к ЭП' } },
  { path: '/configurator/ea-assemblies', component: PlaceholderPage, props: { title: 'Конфигуратор Сборок арматуры с ЭП' }, meta: { title: 'Сборки с ЭП' } },
  { path: '/configurator/pa-assemblies', component: PlaceholderPage, props: { title: 'Конфигуратор Сборок арматуры с ПП' }, meta: { title: 'Сборки с ПП' } },

  // Заявки (проф)
  { path: '/requests/list', component: () => import('../pages/RequestsPage.vue'), meta: { title: 'Заявки' } },
  { path: '/requests/contractors', component: PlaceholderPage, props: { title: 'Контрагенты' }, meta: { title: 'Контрагенты' } },

  // О проекте
  { path: '/about', name: 'about', component: () => import('../pages/about/AboutIndex.vue'), meta: { title: 'О проекте' } },
  { path: '/about/capabilities', name: 'about-capabilities', component: () => import('../pages/about/AboutSection.vue'), meta: { title: 'Возможности системы' } },
  { path: '/about/benefits-users', name: 'about-benefits-users', component: () => import('../pages/about/AboutSection.vue'), meta: { title: 'Преимущества для пользователей' } },
  { path: '/about/benefits-types', name: 'about-benefits-types', component: () => import('../pages/about/AboutSection.vue'), meta: { title: 'Преимущества по типам потребителей' } },
  { path: '/about/architecture', name: 'about-architecture', component: () => import('../pages/about/AboutSection.vue'), meta: { title: 'Архитектура системы' } },
  { path: '/about/contacts', component: PlaceholderPage, props: { title: 'Контакты' }, meta: { title: 'Контакты' } },

  // Администрирование — разделы каталога (catalog)
  { path: '/admin/media', component: () => import('../pages/admin/MediaPage.vue'), meta: { title: 'Медиабиблиотека', section: 'admin_section' } },
  { path: '/admin/cert-docs', component: () => import('../pages/admin/CertDocsPage.vue'), meta: { title: 'Сертификаты', section: 'certificates' } },
  { path: '/admin/price', component: () => import('../pages/admin/PriceCatalogPage.vue'), meta: { title: 'Цены', section: 'admin_section' } },
  { path: '/admin/sku', component: () => import('../pages/admin/SkuAdminPage.vue'), meta: { title: 'SKU', section: 'admin_section' } },
  { path: '/admin/storage-backup', component: () => import('../pages/admin/StorageBackupPage.vue'), meta: { title: 'Бэкап хранилища', section: 'admin_section' } },
{ path: '/admin/assemblies', component: () => import('../pages/AssembliesPage.vue'), meta: { title: 'Сборки', section: 'admin_section' } },
  { path: '/admin/limit-switch', component: () => import('../pages/admin/LimitSwitchAdminPage.vue'), meta: { title: 'БКВ', section: 'admin_section' } },
  { path: '/widgets', component: () => import('../pages/admin/WidgetsPage.vue'), meta: { title: 'Виджеты', section: 'admin_section' } },

  // Администрирование — конфигураторы (configurator)
  { path: '/configurator/pa', component: () => import('../pages/admin/PaConstructorPage.vue'), meta: { title: 'Конфигуратор ПП', section: 'configurator_pa' } },
  { path: '/admin/posi-constructor', component: () => import('../pages/admin/PosiConstructorPage.vue'), meta: { title: 'Конструктор Позиционеров', section: 'configurator_pa' } },
  { path: '/admin/ea-constructor', component: () => import('../pages/admin/EaConstructorPage.vue'), meta: { title: 'Конструктор ЭП', section: 'configurator_ea' } },
  { path: '/admin/cg-constructor', component: () => import('../pages/admin/CgConstructorPage.vue'), meta: { title: 'Конструктор Кабельных вводов', section: 'configurator_cg' } },
  { path: '/admin/ea-power-supply', component: () => import('../pages/admin/EaAdminPage.vue'), meta: { title: 'Напряжения ЭП', section: 'configurator_ea' } },
  { path: '/admin/ea-switches', component: () => import('../pages/admin/EaSwitchesAdminPage.vue'), meta: { title: 'Выключатели ЭП', section: 'configurator_ea' } },
  { path: '/admin/ea-models', component: () => import('../pages/admin/EaModelAdminPage.vue'), meta: { title: 'Модели ЭП', section: 'configurator_ea' } },
  { path: '/admin/ea-wirings', component: () => import('../pages/admin/EaWiringAdminPage.vue'), meta: { title: 'Схемы БУ', section: 'configurator_ea' } },
  { path: '/admin/ea-control', component: () => import('../pages/admin/EaControlAdminPage.vue'), meta: { title: 'БУ ЭП — настройка', section: 'configurator_ea' } },

  // Администрирование — Настройка системы
  { path: '/admin/configurator-rules', component: () => import('../pages/admin/ConfiguratorRulesPage.vue'), meta: { title: 'Правила конфигуратора', object: 'configurator.rules', action: 'edit' } },
  { path: '/admin/selection-recommendations', component: () => import('../pages/admin/SelectionRecommendationPage.vue'), meta: { title: 'Рекомендации по выбору', object: 'configurator.rules', action: 'edit' } },

  // Администрирование — только для admin/staff
  { path: '/admin/customers', component: () => import('../pages/admin/CustomerAdminPage.vue'), meta: { title: 'Клиенты', object: 'admin.customers', action: 'edit' } },
  { path: '/admin/pipeline-config', component: () => import('../pages/admin/PipelineConfigPage.vue'), meta: { title: 'Pipeline Config', objects: ['ai.pipelines', 'configurator.rules'], action: 'edit' } },
  { path: '/admin/skill-config', component: () => import('../pages/admin/SkillConfigPage.vue'), meta: { title: 'Skill Config', object: 'ai.skills', action: 'edit' } },
  { path: '/admin/wizard-config', component: () => import('../pages/admin/QuestionGraphAdmin.vue'), meta: { title: 'Мастер подбора', object: 'ai.wizard', action: 'edit' } },
  { path: '/admin/question-graph', component: () => import('../pages/admin/QuestionGraphAdmin.vue'), meta: { title: 'Граф вопросов-ответов', object: 'ai.question_graph', action: 'edit' } },
  { path: '/admin/permissions', component: () => import('../pages/admin/PermissionsPage.vue'), meta: { title: 'Права доступа', object: 'admin.permissions', action: 'edit' } },

  // Инструменты
  { path: '/tools/image-processor', component: () => import('../pages/ImageProcessorTest.vue'), meta: { title: 'Обрезка изображений' } },
  { path: '/tools/svg-converter', component: () => import('../pages/SvgConverterTest.vue'), meta: { title: 'SVG Конвертер' } },
  { path: '/tools/table-ocr', component: () => import('../pages/TableOcrTool.vue'), meta: { title: 'Распознавание (OCR)' } },
  { path: '/tools/pdf-to-docx', component: () => import('../pages/PdfToDocxTest.vue'), meta: { title: 'PDF → DOCX' } },
  { path: '/tools/requirements', component: () => import('../pages/RequirementsTest.vue'), meta: { title: 'Тест требований' } },
  { path: '/selector/pa', component: () => import('../pages/PaSelectionPage.vue'), meta: { title: 'Подбор ПП', section: 'selector_pa' } },
  { path: '/configurator/pa-kit', component: () => import('../pages/ConfiguratorPaKitPage.vue'), meta: { title: 'Конфигуратор ПП' } },
  { path: '/selector/complex', component: () => import('../pages/ComplexSelectionPage.vue'), meta: { title: 'Комплексный подбор оборудования' } },
  { path: '/selector/complex/:assemblyId', component: () => import('../pages/ComplexSelectionPage.vue'), meta: { title: 'Редактирование сборки' } },
  { path: '/ai-assistant', component: () => import('../pages/AiAssistantPage.vue'), meta: { title: 'AI Ассистент' } },
  { path: '/ai-debug', component: () => import('../pages/AiDebugPage.vue'), meta: { title: 'AI Отладка', object: 'ai.debug', action: 'view' } },
  { path: '/demo/question-graph', component: () => import('../pages/QuestionGraphDemo.vue'), meta: { title: 'Граф вопросов-ответов' } },
  { path: '/ett', name: 'ett', component: () => import('../pages/EttDecodePage.vue'), meta: { title: 'ЕТТ' } },
]

const router = createRouter({ history: createWebHistory(), routes: expandRoutes(routes) })

// Старые /zh/ URL (локаль переименована в cn) — редирект с сохранением query.
router.addRoute({
  path: '/zh/:pathMatch(.*)*',
  redirect: (to) => ({ path: to.params.pathMatch ? `/cn/${to.params.pathMatch}` : '/cn', query: to.query }),
})

// Локаль из meta.locale (ru по умолчанию) — до проверки прав.
router.beforeEach((to) => {
  setLocale(to.meta.locale || 'ru')
  return true
})

router.beforeEach(async (to, from, next) => {
  const requiredObjects = to.meta.objects || (to.meta.object ? [to.meta.object] : [])
  const requiredAction = to.meta.action || 'view'
  const requiredSection = to.meta.section
  if (!requiredObjects.length && !requiredSection) return next()

  // Single permission load — shared with usePerms(), no double request
  try {
    await ensurePerms()
    const { objectPerms, sectionPerms, systemGroups } = usePerms()

    if (systemGroups.value.includes('administrators')) return next()
    for (const requiredObject of requiredObjects) {
      const allowed = objectPerms.value[requiredObject] || []
      if (!allowed.includes(requiredAction) && !allowed.includes('manage')) return next({ path: '/login', query: { next: to.fullPath } })
    }
    if (requiredSection && !sectionPerms.value.includes(requiredSection)) return next({ path: '/login', query: { next: to.fullPath } })
    next()
  } catch (e) {
    next({ path: '/login', query: { next: to.fullPath } })
  }
})

export default router
