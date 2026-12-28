<!-- ComplexSelectionPage.vue — Комплексный подбор оборудования (/selector/complex).
     Вход: селектор equipment_type → кит (CompositionGroup) → walkthrough
     «основной вид + компоненты» через configurator API. -->
<template>
  <div class="complex-select">
    <h1>🔧 Комплексный подбор оборудования</h1>

    <!-- ── Точка входа: выбор вида оборудования ── -->
    <div v-if="!assembly" class="section start-screen">
      <template v-if="isEditing && loadFailed">
        <h2>Сборка не найдена</h2>
        <p class="error-msg">{{ error }}</p>
        <button class="btn-secondary" @click="$router.push('/admin/assemblies')">← К списку сборок</button>
      </template>
      <template v-else>
        <h2>Выберите вид оборудования</h2>
        <select v-model="selectedEquipmentTypeId" class="type-select" @change="onEquipmentTypeChange">
          <option :value="null">— Выберите тип —</option>
          <option v-for="et in selectableEquipmentTypes" :key="et.id" :value="et.id">
            {{ et.name }}{{ et.code ? ` (${et.code})` : '' }}
          </option>
        </select>

        <!-- Несколько составов под один тип → выбор кита -->
        <div v-if="selectedEquipmentTypeId && matchingKits.length > 1" class="kit-picker">
          <p class="hint">Для этого вида найдено несколько составов. Выберите нужный:</p>
          <div class="cg-list">
            <button v-for="kit in matchingKits" :key="kit.id"
                    class="cg-card" @click="createAssembly(kit.id)">
              <strong>{{ kit.name || kit.code }}</strong>
              <small>{{ kit.code }}</small>
            </button>
          </div>
        </div>

        <!-- Нет состава -->
        <div v-if="selectedEquipmentTypeId && matchingKits.length === 0 && !creating" class="hint">
          Для этого вида оборудования нет состава (CompositionGroup).
          Настройте его в «Skill Config» → «Дерево».
        </div>

        <div v-if="creating" class="hint">Создание сборки...</div>
        <div v-if="warning" class="warning-msg">{{ warning }}</div>
        <div v-if="error" class="error-msg">{{ error }}</div>
      </template>
    </div>

    <!-- ── Основной интерфейс: дерево + детали ── -->
    <div class="layout" v-else>
      <div v-if="isFixed" class="fixed-banner">🔒 Сборка закреплена — просмотр доступен, редактирование заблокировано.</div>
      <aside class="tree-panel">
        <h3>Состав</h3>
        <ul class="tree">
          <li v-for="node in flatTree" :key="node.id"
              :class="[
                'tree-node',
                'cg-type-' + (node.group_type || 'required'),
                {
                  active: selectedComponentId === node.id,
                  virtual: !node.equipment_type_code,
                  disabled: isNodeDisabled(node),
                  skipped: node.status === 'skipped',
                },
              ]"
              :style="{ paddingLeft: (node.level * 14) + 'px' }"
              @click="selectComponent(node)">
            <div class="node-row">
              <input v-if="!isInstance(node)" type="checkbox"
                     :checked="node.included !== false"
                     :disabled="isNodeDisabled(node) || isRequired(node) || isFixed"
                     @click.stop
                     @change="toggleIncluded(node, $event)" />
              <span v-else class="toggle-spacer"></span>
              <span class="status-dot" :class="node.status"></span>
              <span class="node-label">{{ nodeLabel(node) }}</span>
              <span v-if="groupTypeLabel(node.group_type)" class="node-group-badge" :class="node.group_type">{{ groupTypeLabel(node.group_type) }}</span>
              <span v-if="isSelected(node)" class="selected-badge">✓</span>
            </div>
            <a v-if="node.selected_sku && skuCode(node)"
               :href="'/sku/' + node.selected_sku"
               target="_blank" rel="noopener"
               class="node-sku"
               :class="{ inactive: node.included === false }"
               @click.stop>{{ skuCode(node) }}</a>
          </li>
        </ul>
        <div class="actions">
          <button class="btn-secondary btn-small" @click="exitEditor">{{ isEditing ? '← К списку' : '← Сменить тип' }}</button>
          <button class="btn-primary btn-small" @click="refreshAssembly">🔄 Обновить</button>
          <button class="btn-secondary btn-small" @click="recomputeDerivations" :disabled="recomputingDerivations || isFixed">
            {{ recomputingDerivations ? 'Обновление…' : '🧪 Обновить автоподстановку' }}
          </button>
        </div>
      </aside>

      <main class="detail-panel">
        <section class="section summary-section">
          <div class="detail-tabs">
            <button class="detail-tab" :class="{ active: activeTab === 'assembly' }" @click="switchTab('assembly')">📊 Сборка</button>
            <button class="detail-tab" :class="{ active: activeTab === 'compliance' }" @click="switchTab('compliance')">✅ Анализ соответствия</button>
            <button class="detail-tab" :class="{ active: activeTab === 'price' }" @click="switchTab('price')">💰 Расчет цены</button>
            <button class="detail-tab" :class="{ active: activeTab === 'quotation' }" @click="switchTab('quotation')">📄 Формирование КП</button>
          </div>
          <template v-if="activeTab === 'assembly'">
          <h2>📊 Сборка</h2>
          <div class="progress-line">
            Выбрано {{ selectionSelected }} из {{ selectionTotal }} компонентов
            <span v-if="selectionSkipped"> · {{ selectionSkipped }} пропущено</span>
          </div>
          <div class="save-row">
            <input v-model="assemblyName" class="name-input" placeholder="Название сборки" />
            <button class="btn-secondary btn-small" @click="saveAssemblyName" :disabled="saving || isFixed">
              {{ saving ? 'Сохранение…' : '💾 Сохранить' }}
            </button>
            <button class="btn-secondary btn-small" @click="fixateAssembly" :disabled="fixating || isFixed">
              {{ fixating ? 'Закрепление…' : '🔒 Закрепить' }}
            </button>
            <span class="assembly-id">#{{ assembly.id }}</span>
          </div>
          <div v-if="draftNamePreview && !isFixed" class="name-preview">Превью названия: {{ draftNamePreview }}</div>
          <div class="save-row">
            <button class="btn-secondary btn-small" @click="openModulePicker" :disabled="isFixed">📦 Вставить модуль</button>
          </div>
          <div v-if="isComplete" class="bom-block">
            <div class="bom-ready">✅ Сборка укомплектована</div>
            <button class="btn-primary btn-small" @click="loadBom" :disabled="bomLoading">
              {{ bomLoading ? 'Загрузка…' : 'Показать спецификацию' }}
            </button>
            <div v-if="bom" class="bom-list">
              <div class="bom-item" v-for="item in bom.bom" :key="item.component_id">
                <div class="bom-item-name">
                  <strong>{{ item.product_name || item.sku_code || item.product_code }}</strong>
                  <span class="bom-item-type">{{ item.equipment_name }}</span>
                </div>
                <code>{{ item.sku_code }}</code>
              </div>
              <div class="bom-total">Позиций: {{ bom.total_selected }}</div>
            </div>
          </div>
          </template>
        </section>

        <template v-if="activeTab !== 'assembly'">
          <section v-if="activeTab === 'compliance'" class="section">
            <h2>✅ Анализ соответствия</h2>
            <div v-if="complianceLoading" class="hint">Загрузка...</div>
            <div v-else-if="complianceError" class="error-msg">
              {{ complianceError }}
              <button class="btn-secondary btn-small" @click="loadCompliance">Повторить</button>
            </div>
            <div v-else-if="!complianceComponents.length" class="hint">Нет компонентов для анализа.</div>
            <div v-else>
              <div v-for="comp in complianceComponents" :key="comp.component_id" class="compliance-card">
                <div class="compliance-card-head">
                  <h3>{{ comp.equipment_type_name || comp.equipment_type_code }}</h3>
                  <span class="badge" :class="comp.status">{{ complianceStatusLabel(comp) }}</span>
                  <span v-if="comp.summary" class="compliance-summary">
                    ✓ {{ comp.summary.exact }} · ≈ {{ comp.summary.compatible }} · ✕ {{ comp.summary.mismatch }}
                  </span>
                </div>
                <p v-if="!comp.has_selection" class="hint">Компонент не выбран — сравнение с фактическими значениями невозможно.</p>
                <table v-if="comp.rows && comp.rows.length" class="compliance-table">
                  <thead>
                    <tr>
                      <th>Требование</th>
                      <th>Откуда пришло</th>
                      <th>Значение в фильтре</th>
                      <th>Значение выбранного параметра</th>
                      <th>Запас</th>
                      <th>Оценка</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in comp.rows" :key="row.param_name">
                      <td>{{ row.label }}</td>
                      <td :title="row.source_detail">{{ row.source_label }}</td>
                      <td>{{ row.filter_value }}</td>
                      <td>{{ row.actual_value }}</td>
                      <td class="compliance-margin">{{ complianceMargin(row) }}</td>
                      <td><span class="assess" :class="'assess-' + row.assessment" :title="row.reason">{{ row.assessment_label }}</span></td>
                    </tr>
                  </tbody>
                </table>
                <p v-else class="hint">Нет заполненных требований фильтра.</p>
              </div>
            </div>
          </section>

          <section v-else-if="activeTab === 'price'" class="section">
            <h2>💰 Расчет цены</h2>
            <PriceCalculationPanel
              v-if="assembly"
              ref="pricePanel"
              :assembly-id="assembly.id"
              @calculation-change="onPriceCalculationChange"
            />
          </section>

          <section v-else-if="activeTab === 'quotation'" class="section">
            <h2>📄 Формирование КП</h2>
            <p class="hint">КП формируется в формате .docx по строкам сборки с выбранными SKU.</p>
            <div v-if="priceLoading" class="hint">Загрузка...</div>
            <div v-else-if="priceError" class="error-msg">{{ priceError }}</div>
            <div v-else-if="price">
              <p class="quotation-summary">
                Позиций: <strong>{{ price.lines_count }}</strong>
                <span v-if="price.lines_count"> · Сумма: <strong>{{ formatMoney(price.total) }} {{ price.currency_symbol || '₽' }}</strong></span>
                <span v-if="price.missing_prices" class="missing"> · без цены: {{ price.missing_prices }}</span>
              </p>
              <p v-if="priceCalculationId" class="hint">
                КП будет сформировано по сохранённому расчёту #{{ priceCalculationId }}.
                <button class="btn-secondary btn-small" @click="priceCalculationId = null">Сбросить</button>
              </p>
              <div class="quotation-actions">
                <button class="btn-primary" :disabled="quotationLoading" @click="openQuotationPreview">
                  👁 Предпросмотр КП
                </button>
                <button class="btn-secondary btn-small" :disabled="quotationLoading" @click="downloadQuotation">
                  {{ quotationLoading ? 'Формирование...' : '📄 Сформировать КП (.docx)' }}
                </button>
              </div>
              <div v-if="quotationError" class="error-msg">{{ quotationError }}</div>
              <div v-if="quotationDone" class="hint">Файл КП сформирован и скачан.</div>
            </div>
            <QuotationPreviewModal
              v-if="quotationPreviewOpen && assembly"
              :assembly-id="assembly.id"
              :calculation-id="priceCalculationId"
              @close="quotationPreviewOpen = false"
            />
          </section>
        </template>

        <template v-if="activeTab === 'assembly'">
        <section class="section global-section">
          <h2>
            🌍 Глобальные требования
            <button class="btn-secondary btn-small global-toggle" @click="globalExpanded = !globalExpanded">
              {{ globalExpanded ? 'Свернуть' : 'Развернуть' }}
            </button>
          </h2>
          <fieldset v-show="globalExpanded" :disabled="isFixed" class="global-fieldset">
            <div class="global-grid global-grid-3">
              <div class="global-col">
                <ExdFilter :all-options="[]" @update:modelValue="onExdChange" @update:exactId="onExdExact" @update:selection="onExdSelection" @update:description="onExdDescription" />
              </div>
              <div class="global-col">
                <ClimateFilter @update:temps="onClimateChange" />
              </div>
              <div class="global-col global-ip">
                <label>IP защита</label>
                <select :value="globalReqs.ip" @change="onIpChange">
                  <option :value="null">— Не указано —</option>
                  <option v-for="ip in ipOptions" :key="ip.id" :value="ip.id">{{ ip.name }}</option>
                </select>
              </div>
            </div>
          </fieldset>
          <div v-show="!globalExpanded" class="global-summary-line">
            <template v-if="globalSummary.length">
              <span v-for="(row, i) in globalSummary" :key="row.label">
                <span class="global-summary-label">{{ row.label }}:</span>
                <span class="global-summary-value">{{ row.value }}</span><template v-if="i < globalSummary.length - 1"> · </template>
              </span>
            </template>
            <span v-else class="hint">Не заданы</span>
          </div>
        </section>

        <section class="section" v-if="selectedComponent && selectedComponent.status !== 'skipped'">
          <h2>
            📋 {{ nodeLabel(selectedComponent) }}
            <span class="badge" v-if="selectedComponent.status === 'selected'">выбран</span>
            <span class="badge badge-required" v-if="isRequired(selectedComponent)">обязательный</span>
            <span class="badge badge-optional" v-else-if="selectedComponent.group_type === 'optional'">опциональный</span>
          </h2>

          <div v-if="!selectedComponent.equipment_type_code || isSlot(selectedComponent)" class="hint">
            Это группа компонентов. Отметьте «Нужно в сборке» и подберите вложенные позиции.
          </div>

          <div v-else>
            <div v-if="loadingSchema" class="hint">Загрузка полей...</div>
            <div v-else-if="filterSchema && filterSchema.fields && filterSchema.fields.length">
              <div class="grid-3">
                <div class="field" v-for="field in filterSchema.fields" :key="field.param_name">
                  <label>
                    {{ field.label }}
                    <span v-if="fieldSourceBadge(field)" class="derived-badge" :title="fieldSourceTitle(field)">{{ fieldSourceBadge(field) }}</span>
                  </label>
                  <input v-if="isNumeric(field)" type="number"
                         :value="effectiveValue(field)"
                         :disabled="isFixed"
                         @change="onFieldChange(field, $event)" />
                  <select v-else-if="field.options && field.options.length"
                          :value="effectiveValue(field)"
                          :disabled="isFixed"
                          @change="onFieldChange(field, $event)">
                    <option :value="null">— Не указано —</option>
                    <option v-for="opt in fieldOptions(field)" :key="opt._key" :value="opt.id">{{ opt.name }}</option>
                  </select>
                  <input v-else type="text"
                         :value="effectiveValue(field)"
                         :disabled="isFixed"
                         @change="onFieldChange(field, $event)" />
                </div>
              </div>

              <div class="actions">
                <button v-if="recommendationContext" class="btn-ghost" @click="openRecommendation">💡 Рекомендация</button>
                <button class="btn-primary" @click="runFilter" :disabled="filtering || isFixed">
                  {{ filtering ? 'Подбор...' : '🔍 Подобрать' }}
                </button>
              </div>
            </div>
            <div v-else class="hint">Нет полей требований для этого типа.</div>

            <div v-if="filterResults" class="results">
              <p v-if="filterResults.relaxed" class="relaxed-note">
                ⚠️ Точных совпадений нет. {{ filterResults.relaxation_detail }}
              </p>
              <div v-if="filterResults.relaxation_detail && !filterResults.relaxed" class="hint">
                {{ filterResults.relaxation_detail }}
              </div>

              <div class="result-group">
                <h4 class="result-group-title">
                  Точное соответствие
                  <span class="count-badge">{{ exactCandidates.length }}</span>
                </h4>
                <div v-if="exactCandidates.length" class="candidates">
                  <EngineerProductCard
                    v-for="c in exactCandidates" :key="c.id"
                    :item="c"
                    :selected="isCandidateSelected(c)"
                    selectable
                    :busy="selecting === c.id || isFixed"
                    @select="pickCandidate(c)"
                  />
                </div>
                <p v-else class="hint">Нет точных соответствий</p>
              </div>

              <div v-if="compatibleCandidates.length" class="result-group">
                <button type="button" class="accordion-header" @click="toggleCompat">
                  <span class="accordion-arrow">{{ compatExpanded ? '▾' : '▸' }}</span>
                  Совместимые
                  <span class="count-badge">{{ compatibleCandidates.length }}</span>
                </button>
                <div v-if="compatExpanded" class="candidates">
                  <EngineerProductCard
                    v-for="c in compatibleCandidates" :key="c.id"
                    :item="c"
                    :selected="isCandidateSelected(c)"
                    selectable
                    :busy="selecting === c.id || isFixed"
                    @select="pickCandidate(c)"
                  />
                </div>
              </div>

              <p v-if="!exactCandidates.length && !compatibleCandidates.length" class="hint">Нет подходящих вариантов</p>
            </div>
          </div>
        </section>

        <section class="section hint" v-else>
          <span v-if="selectedComponent && selectedComponent.status === 'skipped'">
            Компонент пропущен. Отметьте «Нужно в сборке», чтобы подобрать.
          </span>
          <span v-else>Выберите компонент во вкладке выше.</span>
        </section>
        </template>
      </main>
    </div>

    <!-- Модалка вставки модуля (вложенной сборки) -->
    <div v-if="showModulePicker" class="modal-backdrop" @click.self="showModulePicker=false">
      <div class="module-modal">
        <h3>Вставить сборку-модуль</h3>
        <select v-model="selectedModuleId" class="type-select">
          <option :value="null">— Выберите сборку —</option>
          <option v-for="m in modules" :key="m.id" :value="m.id">
            {{ m.name || ('#' + m.id) }} <small v-if="m.composition_group_code">({{ m.composition_group_code }})</small>
          </option>
        </select>
        <div class="actions">
          <button class="btn-primary btn-small" @click="addModule" :disabled="!selectedModuleId">Вставить</button>
          <button class="btn-secondary btn-small" @click="showModulePicker=false">Отмена</button>
        </div>
      </div>
    </div>

    <!-- Модалка рекомендации по выбору -->
    <div v-if="recModal.open" class="modal-backdrop" @click.self="closeRecommendation">
      <div class="rec-modal">
        <div class="rec-modal-head">
          <h3>{{ recModal.title || 'Рекомендация' }}</h3>
          <button class="modal-x" @click="closeRecommendation">✕</button>
        </div>
        <div class="rec-modal-body markdown-body" v-html="recModal.html"></div>
      </div>
    </div>
  </div>
</template>

<script>
import api from '@/shared/api'
import { t } from '@/shared/i18n'
import assembliesApi from '@/apps/assemblies/api'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import ClimateFilter from '@/shared/components/ClimateFilter.vue'
import ExdFilter from '@/shared/components/ExdFilter.vue'
import EngineerProductCard from '@/shared/components/catalog/EngineerProductCard.vue'
import PriceCalculationPanel from '@/apps/assemblies/components/PriceCalculationPanel.vue'
import QuotationPreviewModal from '@/apps/assemblies/components/QuotationPreviewModal.vue'

export default {
  name: 'ComplexSelectionPage',
  components: { ClimateFilter, ExdFilter, EngineerProductCard, PriceCalculationPanel, QuotationPreviewModal },
  data() {
    return {
      equipmentTypes: [],
      compositionGroups: [],
      selectedEquipmentTypeId: null,
      assembly: null,
      selectedComponentId: null,
      globalReqs: { temp_min: null, temp_max: null, climate_selection: null, exd: null, exd_exact_id: null, exd_selection: null, ip: null },
      globalSaveTimer: null,
      globalSyncSeq: 0,
      ipOptions: [],
      globalExpanded: true,
      exdDescription: '',
      assemblyName: 'Комплексный подбор',
      saving: false,
      fixating: false,
      modules: [],
      showModulePicker: false,
      selectedModuleId: null,
      recModal: { open: false, title: '', html: '' },
      ownReqs: {},
      cascadeReqs: {},
      requirementSources: {},
      filterSchema: null,
      filterResults: null,
      compatExpanded: false,
      loadingSchema: false,
      creating: false,
      filtering: false,
      selecting: null,
      error: '',
      warning: '',
      bom: null,
      bomLoading: false,
      recomputingDerivations: false,
      loadFailed: false,
      activeTab: 'assembly',
      compliance: null,
      complianceLoading: false,
      complianceError: '',
      price: null,
      priceLoading: false,
      priceError: '',
      priceCalculationId: null,
      quotationLoading: false,
      quotationError: '',
      quotationDone: false,
      quotationPreviewOpen: false,
    }
  },
  computed: {
    // Киты = корневые CompositionGroup (без parent), у которых выбранный
    // equipment_type входит в собственный equipment_types (основной вид).
    isEditing() {
      return this.$route.params.assemblyId != null
    },
    isFixed() {
      return this.assembly?.status === 'fixed'
    },
    // Типы оборудования, которые реально являются «входом» в сборку:
    // присутствуют в equipment_types хотя бы одной корневой CompositionGroup.
    entryTypeIds() {
      const ids = new Set()
      for (const cg of this.compositionGroups) {
        if (cg.parent !== null && cg.parent !== undefined) continue
        for (const id of (cg.equipment_types || [])) ids.add(id)
      }
      return ids
    },
    selectableEquipmentTypes() {
      return this.equipmentTypes.filter(et => this.entryTypeIds.has(et.id))
    },
    exactCandidates() {
      return (this.filterResults && this.filterResults.candidates) || []
    },
    compatibleCandidates() {
      return (this.filterResults && this.filterResults.compatible_candidates) || []
    },
    globalSummary() {
      const g = this.globalReqs || {}
      const out = []
      const temp = []
      const cs = g.climate_selection || {}
      if (cs.designation || g.climate_designation) temp.push(cs.designation || g.climate_designation)
      if (g.temp_min != null || g.temp_max != null) {
        temp.push(`${g.temp_min ?? '…'}…${g.temp_max ?? '…'} °C`)
      }
      if (temp.length) out.push({ label: 'Климат', value: temp.join(' · ') })
      if (g.exd != null) {
        const sel = g.exd_selection || {}
        const v = sel.description || this.exdDescription || (Array.isArray(g.exd) ? `задано (${g.exd.length})` : 'задано')
        out.push({ label: 'Взрывозащита', value: v })
      }
      if (g.ip != null) {
        const ip = this.ipOptions.find(o => o.id === g.ip)
        out.push({ label: 'IP', value: ip ? (ip.name || ip.code) : String(g.ip) })
      }
      return out
    },
    matchingKits() {
      if (!this.selectedEquipmentTypeId) return []
      return this.compositionGroups.filter(cg => {
        if (cg.parent !== null && cg.parent !== undefined) return false
        const ids = Array.isArray(cg.equipment_types) ? cg.equipment_types : []
        return ids.includes(this.selectedEquipmentTypeId)
      })
    },
    flatTree() {
      if (!this.assembly || !this.assembly.components) return []
      return this._flatten(this.assembly.components, 1)
    },
    selectedComponent() {
      if (!this.flatTree.length || !this.selectedComponentId) return null
      return this.flatTree.find(n => n.id === this.selectedComponentId) || null
    },
    recommendationContext() {
      const c = this.selectedComponent
      if (!c || !c.equipment_type_code) return null
      // Источник — ближайший предок, не являющийся слотом (слоты — промежуточные
      // «группы компонентов», а не устройство-источник).
      let source = null
      let cur = c
      while (cur.parent != null) {
        const p = this.flatTree.find(n => n.id === cur.parent)
        if (!p) break
        if (!this.isSlot(p)) { source = p; break }
        cur = p
      }
      return {
        source_type: source ? (source.equipment_type_code || null) : null,
        target_type: c.equipment_type_code,
      }
    },
    // Превью будущего имени черновика: «{model_code главного} (черновик)».
    // Номер ASM-… не тратится до закрепления.
    draftNamePreview() {
      if (!this.assembly) return ''
      const code = this.assembly.main_equipment_type_code
      let main = null
      if (code) {
        main = this.flatTree.find(n => n.equipment_type_code === code && n.included !== false)
      }
      if (!main) {
        main = this.flatTree.find(n => n.equipment_type_code && !this.isSlot(n) && n.included !== false)
      }
      if (!main) return ''
      const mc = this.skuCode(main)
      return mc ? `${mc} (черновик)` : ''
    },
    selectionNodes() {
      return this.flatTree.filter(n => !!n.equipment_type_code && !this.isSlot(n))
    },
    selectionTotal() {
      return this.selectionNodes.length
    },
    selectionSelected() {
      return this.selectionNodes.filter(n => n.status === 'selected').length
    },
    selectionSkipped() {
      return this.selectionNodes.filter(n => n.status === 'skipped').length
    },
    isComplete() {
      return this.selectionTotal > 0
        && (this.selectionSelected + this.selectionSkipped) === this.selectionTotal
    },
    complianceComponents() {
      return (this.compliance && this.compliance.components) || []
    },
  },
  watch: {
    isComplete(val) {
      if (val) this.loadBom()
      else this.bom = null
    },
    '$route.params.assemblyId'(newId) {
      if (newId) this.loadAssembly(Number(newId))
      else this.reset()
    },
  },
  async mounted() {
    await Promise.all([this._loadEquipmentTypes(), this._loadCompositionGroups(), this._loadIpOptions()])
    const id = this.$route.params.assemblyId
    if (id) await this.loadAssembly(Number(id))
  },
  methods: {
    async _loadEquipmentTypes() {
      try {
        const { data } = await api.get('/ai-assistant/equipment-types/')
        this.equipmentTypes = Array.isArray(data) ? data : (data.results || [])
      } catch (e) { console.warn('Failed to load equipment types', e) }
    },
    async _loadCompositionGroups() {
      try {
        const { data } = await api.get('/ai-assistant/composition-groups/')
        this.compositionGroups = Array.isArray(data) ? data : (data.results || [])
      } catch (e) { console.warn('Failed to load composition groups', e) }
    },
    async _loadIpOptions() {
      try {
        const { data } = await api.get('/configurator/ip-options/')
        this.ipOptions = Array.isArray(data) ? data : []
      } catch (e) { console.warn('Failed to load IP options', e) }
    },

    async onEquipmentTypeChange() {
      this.assembly = null
      this.error = ''
      if (!this.selectedEquipmentTypeId) return
      // Ровно один кит — сразу разворачиваем. Несколько — ждём выбора кита.
      if (this.matchingKits.length === 1) {
        await this.createAssembly(this.matchingKits[0].id)
      }
    },

    // ── Сборка ──
    async createAssembly(cgId) {
      this.creating = true; this.error = ''
      try {
        const { data } = await api.post('/configurator/assemblies/', {
          composition_group_id: cgId,
          name: this.assemblyName,
          global_requirements: this.globalReqs,
        })
        this.assembly = data
        this.selectedComponentId = null
      } catch (e) {
        this.error = e.response?.data?.error || e.displayMessage || 'Ошибка'
      } finally { this.creating = false }
    },

    // Загрузка существующей сборки для редактирования (/selector/complex/:id).
    async loadAssembly(id) {
      this.error = ''
      this.loadFailed = false
      this.ownReqs = {}
      this.cascadeReqs = {}
      this.filterSchema = null
      this.filterResults = null
      this.bom = null
      this.exdDescription = ''
      this.activeTab = 'assembly'
      this.compliance = null
      this.complianceError = ''
      this.price = null
      this.priceError = ''
      this.priceCalculationId = null
      this.quotationError = ''
      this.quotationDone = false
      try {
        const { data } = await api.get(`/configurator/assemblies/${id}/`)
        this.assembly = data
        this.assemblyName = data.name || this.assemblyName
        this.globalReqs = {
          temp_min: null, temp_max: null, climate_selection: null,
          exd: null, exd_exact_id: null,
          exd_selection: null, ip: null,
          ...(data.global_requirements || {}),
        }
        this.selectedComponentId = null
      } catch (e) {
        this.loadFailed = true
        this.assembly = null
        this.error = e.response?.data?.error || e.displayMessage || 'Ошибка загрузки сборки'
      }
    },

    async refreshAssembly() {
      if (!this.assembly) return
      try {
        const { data } = await api.get(`/configurator/assemblies/${this.assembly.id}/`)
        this.assembly = data
        this._syncSelectedComponent()
        if (this.activeTab === 'compliance') this.loadCompliance()
        else if (this.activeTab === 'quotation') this.loadPrice()
        else if (this.activeTab === 'price' && this.$refs.pricePanel) this.$refs.pricePanel.reload()
      } catch (e) { console.warn('Refresh failed', e) }
    },

    // Отладочная перечитывалка DerivationRule: применяем правила к текущему
    // состоянию сборки заново без перезагрузки страницы.
    async recomputeDerivations() {
      if (!this.assembly || this.isFixed) return
      this.recomputingDerivations = true
      try {
        const { data } = await api.post(
          `/configurator/assemblies/${this.assembly.id}/recompute-derivations/`,
          {}
        )
        const sid = this.selectedComponentId
        this.assembly = data.assembly || data
        if (sid) {
          const node = this.flatTree.find(n => n.id === sid)
          if (node) this.selectComponent(node)
          else {
            this.selectedComponentId = null
            this.ownReqs = {}
            this.cascadeReqs = {}
            this.filterSchema = null
            this.filterResults = null
          }
        }
      } catch (e) {
        this.error = e.response?.data?.error || e.displayMessage || 'Ошибка обновления автоподстановки'
      } finally {
        this.recomputingDerivations = false
      }
    },

    async loadBom() {
      if (!this.assembly) return
      this.bomLoading = true
      try {
        const { data } = await api.get(`/configurator/assemblies/${this.assembly.id}/bom/`)
        this.bom = data
      } catch (e) { console.warn('BOM load failed', e) }
      finally { this.bomLoading = false }
    },

    async saveAssemblyName() {
      if (!this.assembly || this.isFixed) return
      this.saving = true
      try {
        await api.patch(`/configurator/assemblies/${this.assembly.id}/`, { name: this.assemblyName })
      } catch (e) { console.warn('Save name failed', e) }
      finally { this.saving = false }
    },

    async fixateAssembly() {
      if (!this.assembly || this.isFixed) return
      this.fixating = true
      this.warning = ''
      try {
        const { data } = await api.post(`/configurator/assemblies/${this.assembly.id}/fixate/`, {})
        this.bom = null
        if (data.reused) {
          // Такая сборка уже закреплена — переиспользуем существующую.
          this.warning = `Такая сборка уже существует — использована существующая #${data.id} («${data.name}»).`
          await this.loadAssembly(data.id)
          if (this.isEditing) this.$router.replace(`/selector/complex/${data.id}`)
        } else {
          this.assemblyName = data.name || this.assemblyName
          await this.refreshAssembly()
        }
      } catch (e) {
        this.error = e.response?.data?.error || e.displayMessage || 'Ошибка закрепления'
      } finally { this.fixating = false }
    },

    async openModulePicker() {
      if (!this.modules.length) {
        try {
          const { data } = await api.get('/configurator/assemblies/')
          // Нельзя вкладывать сборку саму в себя.
          this.modules = (Array.isArray(data) ? data : []).filter(a => a.id !== this.assembly.id)
        } catch (e) { console.warn('Load modules failed', e) }
      }
      this.selectedModuleId = this.modules[0]?.id || null
      this.showModulePicker = true
    },

    async addModule() {
      if (!this.assembly || !this.selectedModuleId || this.isFixed) return
      try {
        await api.post(`/configurator/assemblies/${this.assembly.id}/add-module/`, {
          assembly_ref_id: this.selectedModuleId,
        })
        this.showModulePicker = false
        await this.refreshAssembly()
      } catch (e) {
        this.error = e.response?.data?.error || e.displayMessage || 'Ошибка вставки модуля'
      }
    },

    reset() {
      this.assembly = null
      this.selectedComponentId = null
      this.ownReqs = {}
      this.cascadeReqs = {}
      this.requirementSources = {}
      this.filterSchema = null
      this.filterResults = null
      this.error = ''
      this.bom = null
      this.loadFailed = false
      this.exdDescription = ''
      this.activeTab = 'assembly'
      this.compliance = null
      this.complianceError = ''
      this.price = null
      this.priceError = ''
      this.priceCalculationId = null
      this.quotationError = ''
      this.quotationDone = false
    },

    // В режиме редактирования — назад к списку сборок; в режиме создания —
    // сброс к выбору вида оборудования.
    exitEditor() {
      if (this.isEditing) {
        this.$router.push('/admin/assemblies')
      } else {
        this.reset()
      }
    },

    nodeLabel(node) {
      let label = node.equipment_type_name || node.composition_group_name || node.label || 'Группа'
      if (node.assembly_ref_name) {
        label = `📦 ${node.assembly_ref_name}`
      }
      const meta = node.accessory_meta
      if (meta && meta.purpose) {
        label = `${label} — ${meta.purpose}`
      }
      return label
    },

    groupTypeLabel(gt) {
      if (gt === 'required') return 'обязателен'
      if (gt === 'xor') return 'xor'
      return ''
    },

    skuCode(node) {
      const s = node.selected_product_specs || {}
      return s.code || s.body_code || s.sku_code || ''
    },

    isModule(node) {
      return !!node.assembly_ref
    },

    selectedProductId(node) {
      const specs = (node && node.selected_product_specs) || null
      if (!specs) return null
      return specs.id ?? specs.body_id ?? null
    },

    isSelected(node) {
      return this.selectedProductId(node) != null
    },

    isCandidateSelected(c) {
      const node = this.selectedComponent
      const sid = node ? this.selectedProductId(node) : null
      if (sid == null || sid !== c.id) return false
      // У PA один body может дать несколько карточек (DA/SR, разные серии):
      // сравниваем ещё и вид привода/серию, иначе подсветятся все сразу.
      const specs = node.selected_product_specs || {}
      if (c.variety && specs.variety && c.variety !== specs.variety) return false
      if (c.model_line && specs.model_line && c.model_line !== specs.model_line) return false
      return true
    },

    pickCandidate(c) {
      if (this.isFixed || this.selecting === c.id) return
      this.selectProduct(c.id, c)
    },

    isNodeDisabled(node) {
      // Компоненты активны сразу: подбор идёт по глобальным + собственным
      // требованиям, выбор родителя лишь уточняет (каскад). Блокируем только
      // ветки, у которых предок помечен как skipped.
      if (node.status === 'skipped') return false
      let parent = node.parent ? this.flatTree.find(n => n.id === node.parent) : null
      while (parent) {
        if (parent.status === 'skipped') return true
        parent = parent.parent ? this.flatTree.find(n => n.id === parent.parent) : null
      }
      return false
    },

    _flatten(nodes, level) {
      let result = []
      for (const n of nodes) {
        result.push({ ...n, level })
        if (n.children && n.children.length) {
          result = result.concat(this._flatten(n.children, level + 1))
        }
      }
      return result
    },

    // ── Глобальные требования ──
    onClimateChange(temps) {
      if (temps) {
        this.globalReqs.temp_min = temps.min_temp ?? null
        this.globalReqs.temp_max = temps.max_temp ?? null
        this.globalReqs.climate_selection = {
          zone_id: temps.zone_id ?? null,
          zone_code: temps.zone_code ?? null,
          zone_name: temps.zone_name ?? null,
          placement_id: temps.placement_id ?? null,
          placement_code: temps.placement_code ?? null,
          condition_id: temps.condition_id ?? null,
          designation: temps.designation ?? null,
          min_temp_extremal: temps.min_temp_extremal ?? null,
          max_temp_extremal: temps.max_temp_extremal ?? null,
          manual: !!temps.manual,
        }
      } else {
        this.globalReqs.temp_min = null
        this.globalReqs.temp_max = null
        this.globalReqs.climate_selection = null
      }
      this.saveGlobalReqs()
    },
    onExdChange(exdIds) {
      this.globalReqs.exd = exdIds && exdIds.length ? exdIds : null
      this.saveGlobalReqs()
    },
    onExdExact(exactId) {
      this.globalReqs.exd_exact_id = exactId ?? null
      this.saveGlobalReqs()
    },
    onExdSelection(selection) {
      this.globalReqs.exd_selection = selection ?? null
      this.saveGlobalReqs()
    },
    onExdDescription(v) {
      this.exdDescription = v || ''
    },
    onIpChange(event) {
      const raw = event.target.value
      this.globalReqs.ip = this.isBlankRaw(raw) ? null : Number(raw)
      this.saveGlobalReqs()
    },
    isBlankRaw(raw) {
      // Vue <option :value="null"> отдаёт в event.target.value текст опции
      // («— Не указано —») или строку 'null' — трактуем как «не задано».
      return raw === '' || raw == null || raw === 'null' || raw === '— Не указано —'
    },
    isBlankValue(value) {
      if (value === null || value === undefined || value === '') return true
      if (Array.isArray(value)) return value.length === 0
      if (typeof value === 'string') return this.isBlankRaw(value.trim())
      return false
    },
    saveGlobalReqs() {
      if (!this.assembly || this.isFixed) return
      const assemblyId = this.assembly.id
      // Дебаунс: onExdChange/onExdExact/onExdSelection (и другие глобальные
      // поля) срабатывают подряд — сливаем в один PATCH.
      clearTimeout(this.globalSaveTimer)
      const seqAtSend = this.globalSyncSeq
      this.globalSaveTimer = setTimeout(async () => {
        try {
          const { data } = await api.patch(`/configurator/assemblies/${assemblyId}/`, {
            global_requirements: this.globalReqs,
          })
          // Если за время полёта PATCH пользователь успел нажать «Подобрать»
          // (runFilter → filter_results) или изменить поле (saveOwnReqs → ownReqs),
          // локальное состояние новее ответа — не перетираем его данными из БД.
          if (seqAtSend !== this.globalSyncSeq) return
          // Ответ PATCH несёт пересчитанные requirement_sources (глобальные
          // правила) и cascade_params потомков — иначе до перезагрузки форма
          // компонента показывала бы старые (пустые) данные.
          if (data && data.components) {
            this.assembly = data
            this._syncSelectedComponent()
          }
        } catch (e) { console.warn('Save global', e) }
      }, 150)
    },
    _syncSelectedComponent() {
      if (!this.selectedComponentId) return
      const node = this.flatTree.find(n => n.id === this.selectedComponentId)
      if (!node) return
      this.ownReqs = { ...(node.own_requirements || {}) }
      this.cascadeReqs = { ...(node.cascade_params || {}) }
      this.requirementSources = { ...(node.requirement_sources || {}) }
      // filterResults — только в памяти фронта (не хранится в БД); синхронизация
      // не должна его сбрасывать/подменять после выбора или смены глобальных.
    },

    // ── Компонент ──
    selectComponent(node) {
      this.selectedComponentId = node.id
      this.ownReqs = { ...(node.own_requirements || {}) }
      this.cascadeReqs = { ...(node.cascade_params || {}) }
      this.requirementSources = { ...(node.requirement_sources || {}) }
      // Списки кандидатов в БД не храним: при переключении компонента
      // очищаем локальные результаты (они заполняются по кнопке «Подобрать»).
      this.filterResults = null
      this._syncCompatExpanded()
      this.filterSchema = null
      if (node.equipment_type && node.status !== 'skipped' && !this.isSlot(node)) {
        this._loadFilterSchema(node.equipment_type)
      }
    },

    async toggleIncluded(node, event) {
      if (this.isFixed) return
      const included = event.target.checked
      try {
        const { data } = await api.patch(`/configurator/components/${node.id}/requirements/`, { included })
        this._updateNode(this.assembly.components, {
          id: node.id,
          included: data.included,
          status: data.status,
          group_type: data.group_type,
        })

        // XOR: при включении варианта выключаем остальных братьев/сестёр.
        if (included && this.isXorChild(node)) {
          const siblings = this.flatTree.filter(n => n.parent === node.parent && n.id !== node.id)
          for (const sib of siblings) {
            if (sib.included !== false) {
              const sibResp = await api.patch(`/configurator/components/${sib.id}/requirements/`, { included: false })
              this._updateNode(this.assembly.components, {
                id: sib.id,
                included: sibResp.data.included,
                status: sibResp.data.status,
                group_type: sibResp.data.group_type,
              })
            }
          }
        }

        if (!included && this.selectedComponentId === node.id) {
          this.filterResults = null
          this.filterSchema = null
        }
      } catch (e) { console.warn('Toggle included failed', e) }
    },

    isRequired(node) {
      return node.group_type === 'required'
    },

    // Узел — вариант XOR-группы (родитель имеет group_type='xor'): включение
    // одного варианта выключает остальные.
    isXorChild(node) {
      if (node.parent == null) return false
      const parent = this.flatTree.find(n => n.id === node.parent)
      return !!(parent && parent.group_type === 'xor')
    },

    isSlot(node) {
      return !!(node.accessory_meta && node.accessory_meta.kind === 'slot')
    },

    isInstance(node) {
      return !!(node.accessory_meta && (node.accessory_meta.kind === 'port' || node.accessory_meta.kind === 'cable_gland'))
    },

    isDerived(field) {
      const k = field.param_name
      const hasCascade = this.cascadeReqs[k] !== undefined && this.cascadeReqs[k] !== null && this.cascadeReqs[k] !== ''
      const hasOwn = this.ownReqs[k] !== undefined && this.ownReqs[k] !== null && this.ownReqs[k] !== ''
      return hasCascade && !hasOwn
    },

    // Бейдж источника значения: «авто» (правило каскада) или «глоб.»
    // (глобальное требование сборки). Явное own-требование без бейджа.
    fieldSourceBadge(field) {
      const k = field.param_name
      const src = this.requirementSources && this.requirementSources[k]
      if (src) {
        if (src.source === 'own') return ''
        if (src.source === 'global') return 'глоб.'
        if (src.source === 'derivation') return 'авто'
      }
      return this.isDerived(field) ? 'авто' : ''
    },

    fieldSourceTitle(field) {
      const k = field.param_name
      const src = this.requirementSources && this.requirementSources[k]
      if (!src) {
        return 'Подставлено автоматически — можно изменить'
      }
      const d = src.detail || {}
      if (src.source === 'own') return 'Задано в фильтре'
      const rule = d.rule_code ? ` (правило ${d.rule_code})` : ''
      if (src.source === 'global') {
        if (d.rule_code) {
          return `Глобальное требование сборки через правило ${d.rule_code}: ${d.source_field || ''}`.trim()
        }
        return `Глобальное требование сборки: ${d.source_field || k}`
      }
      if (src.source === 'derivation') {
        const scopeLabel = { product: 'из продукта', own: 'из фильтра родителя', global: 'из глобальных' }[d.source_scope] || d.source_scope || ''
        const origin = d.source_type ? `${d.source_type}.${d.source_field || ''}` : (d.source_field || '')
        return `Проброшено${scopeLabel ? ' ' + scopeLabel : ''}${origin ? ': ' + origin : ''}${rule}`
      }
      return 'Подставлено автоматически — можно изменить'
    },

    complianceStatusLabel(comp) {
      const code = comp?.selected?.code || ''
      const status = comp?.status || 'pending'
      if (status === 'selected') return t('compliance.status.selected', { code })
      if (status === 'pending') return t('compliance.status.pending')
      if (status === 'requirements_filled') return t('compliance.status.requirements_filled')
      if (status === 'skipped') return t('compliance.status.skipped')
      return status
    },

    // Числовой запас строки анализа соответствия: +3 °C, -16 IP-ранг, 0 — точно.
    complianceMargin(row) {
      const m = row && row.margin
      if (m === null || m === undefined || m === '') return '—'
      const num = Number(m)
      if (!Number.isFinite(num)) return String(m)
      const sign = num > 0 ? '+' : ''
      const value = sign + (Math.abs(num) >= 0.01 ? num.toFixed(2).replace(/\.?0+$/, '') : String(num))
      return row.margin_kind ? `${value} ${row.margin_kind}` : value
    },

    isNumeric(field) {
      // Числовые фильтры (kv_min/kv_max, temp_min/temp_max, gte/lte) — number-input,
      // а не select со значениями каталога.
      return ['gte', 'lte', 'min', 'max', 'temp_min', 'temp_max'].includes(field.filter_type)
    },

    // Показывает собственное значение, а если его нет — подставленное из каскада
    // (автоподстановка). Редактируется: изменение пишется в own_requirements и
    // перекрывает каскад.
    effectiveValue(field) {
      const k = field.param_name
      if (!this.isBlankValue(this.ownReqs[k])) return this.ownReqs[k]
      const src = this.requirementSources && this.requirementSources[k]
      if (src && src.source !== 'own' && !this.isBlankValue(src.value)) return src.value
      if (!this.isBlankValue(this.cascadeReqs[k])) return this.cascadeReqs[k]
      return null
    },

    // Опции селекта + текущее значение, если его нет в каталоге (иначе
    // подставленное значение молча покажется «не указано»).
    fieldOptions(field) {
      const opts = (field.options || []).map(o => ({ ...o, _key: `opt-${o.id}` }))
      const current = this.effectiveValue(field)
      if (this.isBlankValue(current)) return opts
      if (opts.some(o => String(o.id) === String(current))) return opts
      // exd_id приходит из глобального требования списком совместимых id
      // (ExdFilter) — показываем его как один вариант с описанием выбора.
      if (Array.isArray(current)) {
        const desc = this.globalReqs?.exd_selection?.description
          || this.exdDescription
          || `совместимые (${current.length})`
        return [...opts, { _key: 'current-array', id: current, name: desc }]
      }
      return [...opts, { _key: 'current', id: current, name: `— ${current} —` }]
    },

    onFieldChange(field, event) {
      const k = field.param_name
      const raw = event.target.value
      let value
      if (this.isBlankRaw(raw)) {
        value = null
      } else if (this.isNumeric(field)) {
        value = Number(raw)
      } else if (field.options && field.options.length) {
        const opts = this.fieldOptions(field)
        const opt = opts.find(o => String(o.id) === String(raw))
        if (opt && (opt._key === 'current' || opt._key === 'current-array')) {
          // Синтетическая опция «текущее (авто) значение»: выбор = сброс
          // собственного переопределения, а не запись массива/строки в own
          // (для exd_id это был массив [2,4,16,67,78], перекрывавший global).
          value = null
        } else {
          value = opt ? opt.id : raw
        }
      } else {
        value = raw
      }
      // Если выбрано то же значение, что уже пришло из каскада/глобальных
      // требований, не создаём own-переопределение — источник остаётся авто.
      // Если own уже был задан, requirementSources[k] показывает own, поэтому
      // для сравнения берём значение из глобальных по field.global_key.
      const src = this.requirementSources && this.requirementSources[k]
      let autoValue = (src && src.source !== 'own' && !this.isBlankValue(src.value)) ? src.value : null
      if (this.isBlankValue(autoValue) && !this.isBlankValue(this.cascadeReqs[k])) {
        autoValue = this.cascadeReqs[k]
      }
      if (this.isBlankValue(autoValue) && field.global_key && this.globalReqs) {
        const gv = this.globalReqs[field.global_key]
        if (!this.isBlankValue(gv)) autoValue = gv
      }
      const sameAsAuto = !this.isBlankValue(value) && !this.isBlankValue(autoValue)
        && String(value) === String(autoValue)
      if (this.isBlankValue(value) || sameAsAuto) {
        this.ownReqs[k] = null
      } else {
        this.ownReqs[k] = value
      }
      this.saveOwnReqs()
    },

    async _loadFilterSchema(etId) {
      this.loadingSchema = true
      try {
        const { data } = await api.get(`/configurator/equipment-types/${etId}/filter-schema/`)
        this.filterSchema = data
      } catch (e) { console.warn('Schema', e) }
      finally { this.loadingSchema = false }
    },

    async saveOwnReqs() {
      if (!this.selectedComponentId || this.isFixed) return
      this.globalSyncSeq++
      const clean = {}
      for (const [k, v] of Object.entries(this.ownReqs)) {
        if (!this.isBlankValue(v)) clean[k] = v
      }
      try {
        const { data } = await api.patch(
          `/configurator/components/${this.selectedComponentId}/requirements/`,
          { own_requirements: clean }
        )
        this._updateNode(this.assembly.components, data)
        this.requirementSources = { ...(data.requirement_sources || {}) }
      } catch (e) { console.warn('Save reqs', e) }
    },

    async runFilter() {
      if (!this.selectedComponentId || this.isFixed) return
      this.filtering = true; this.error = ''
      try {
        const { data } = await api.post(`/configurator/components/${this.selectedComponentId}/filter/`)
        this.filterResults = data
        this.globalSyncSeq++
        this._syncCompatExpanded()
      } catch (e) {
        this.error = e.response?.data?.error || e.displayMessage || 'Ошибка'
      } finally { this.filtering = false }
    },

    async openRecommendation() {
      const ctx = this.recommendationContext
      if (!ctx) return
      const params = new URLSearchParams({ target_type: ctx.target_type })
      if (ctx.source_type) params.set('source_type', ctx.source_type)
      try {
        const { data } = await api.get(`/configurator/recommendation/?${params.toString()}`)
        this.recModal = {
          open: true,
          title: data.title || '',
          html: DOMPurify.sanitize(marked.parse(data.text || '') || ''),
        }
      } catch (e) {
        this.error = 'Рекомендация не найдена'
      }
    },

    closeRecommendation() {
      this.recModal.open = false
    },

    toggleCompat() {
      this.compatExpanded = !this.compatExpanded
    },

    switchTab(tab) {
      this.activeTab = tab
      if (!this.assembly) return
      if (tab === 'compliance') this.loadCompliance()
      else if (tab === 'quotation') this.loadPrice()
    },

    async loadCompliance() {
      if (!this.assembly) return
      this.complianceLoading = true
      this.complianceError = ''
      try {
        const { data } = await assembliesApi.compliance(this.assembly.id)
        this.compliance = data
      } catch (e) {
        this.complianceError = e.displayMessage || e.response?.data?.error || 'Ошибка загрузки анализа соответствия'
      } finally {
        this.complianceLoading = false
      }
    },

    onPriceCalculationChange(calcId) {
      this.priceCalculationId = calcId
    },

    async loadPrice() {
      if (!this.assembly) return
      this.priceLoading = true
      this.priceError = ''
      try {
        const params = {}
        if (this.priceCalculationId) params.calculation_id = this.priceCalculationId
        const { data } = await assembliesApi.price(this.assembly.id, params)
        this.price = data
      } catch (e) {
        this.priceError = e.displayMessage || e.response?.data?.error || 'Ошибка расчёта цены'
      } finally {
        this.priceLoading = false
      }
    },

    openQuotationPreview() {
      if (!this.assembly) return
      this.quotationError = ''
      this.quotationPreviewOpen = true
    },

    async downloadQuotation() {
      if (!this.assembly || this.quotationLoading) return
      this.quotationLoading = true
      this.quotationError = ''
      this.quotationDone = false
      try {
        const params = {}
        if (this.priceCalculationId) params.calculation_id = this.priceCalculationId
        const r = await assembliesApi.quotation(this.assembly.id, params)
        const url = URL.createObjectURL(r.data)
        const a = document.createElement('a')
        a.href = url
        a.download = `assembly_${this.assembly.id}.docx`
        a.click()
        URL.revokeObjectURL(url)
        this.quotationDone = true
      } catch (e) {
        this.quotationError = e.displayMessage || e.response?.data?.error || 'Ошибка формирования КП'
      } finally {
        this.quotationLoading = false
      }
    },

    formatMoney(value) {
      const n = Number(value || 0)
      return n.toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    },

    // Сворачиваем аккордеон «Совместимые», если есть точные совпадения;
    // иначе разворачиваем (точных нет — смотреть совместимые есть смысл).
    _syncCompatExpanded() {
      this.compatExpanded = !(this.filterResults && this.filterResults.candidates && this.filterResults.candidates.length)
    },

    async selectProduct(productId, candidate = null) {
      if (!this.selectedComponentId || this.isFixed) return
      this.selecting = productId; this.error = ''
      try {
        const payload = { product_id: productId }
        // PA: подсказка, какую именно карточку (body+variant/серия) выбрали.
        if (candidate) {
          if (candidate.model_line_id) payload.model_line_id = candidate.model_line_id
          if (candidate.variety) payload.actuator_variety = candidate.variety
        }
        const { data } = await api.post(`/configurator/components/${this.selectedComponentId}/select/`, payload)
        this._updateNode(this.assembly.components, {
          id: this.selectedComponentId,
          selected_product_specs: data.selected_product,
          status: 'selected',
        })
        await this.refreshAssembly()
      } catch (e) {
        this.error = e.response?.data?.error || e.displayMessage || 'Ошибка'
      } finally { this.selecting = null }
    },

    _updateNode(nodes, update) {
      for (let i = 0; i < nodes.length; i++) {
        if (nodes[i].id === update.id) { Object.assign(nodes[i], update); return true }
        if (nodes[i].children && nodes[i].children.length) {
          if (this._updateNode(nodes[i].children, update)) return true
        }
      }
      return false
    },
  },
}
</script>

<style scoped>
.complex-select { max-width: 1514px; margin: 0 auto; padding: 16px; font-family: system-ui, sans-serif; }
h1 { font-size: 1.4rem; margin-bottom: 16px; }
h2 { font-size: 1.1rem; color: #555; margin: 12px 0 8px; display: flex; align-items: center; gap: 8px; }
h3 { margin: 0 0 8px; font-size: 1rem; }

.start-screen { text-align: center; padding: 40px; }
.type-select { padding: 10px 14px; font-size: 1rem; border: 1px solid #ccc; border-radius: 6px; min-width: 320px; }
.kit-picker { margin-top: 20px; }
.cg-list { display: flex; gap: 12px; flex-wrap: wrap; justify-content: center; margin: 16px 0; }
.cg-card {
  padding: 16px 24px; border: 1px solid #d0d0d0; border-radius: 8px;
  background: #fff; cursor: pointer; text-align: left; min-width: 180px;
}
.cg-card:hover { border-color: #2563eb; background: #f0f4ff; }
.cg-card strong { display: block; }
.cg-card small { color: #888; }

.layout { display: flex; gap: 16px; min-height: 70vh; flex-wrap: wrap; }
.fixed-banner {
  flex: 1 0 100%; padding: 8px 12px; border: 1px solid #f0c36d; border-radius: 6px;
  background: #fff8e1; color: #8a6d3b; font-size: 0.85rem; font-weight: 600;
}
.tree-panel {
  width: 280px; min-width: 220px; background: #f8f8f8; border: 1px solid #e0e0e0;
  border-radius: 8px; padding: 12px; overflow-y: auto;
  display: flex; flex-direction: column; max-height: calc(100vh - 140px);
}
.tree-panel .actions { flex-wrap: wrap; }
.detail-panel { flex: 1; min-width: 0; }

.tree { list-style: none; padding: 0; margin: 0; overflow-y: auto; min-height: 0; flex: 1 1 auto; }
.tree-node {
  padding: 4px 6px; cursor: pointer; border-radius: 4px; font-size: 0.82rem;
  border-left: 3px solid #3b82f6; margin: 4px 0; background: #fff;
}
.tree-node.cg-type-optional { border-left-color: #f59e0b; }
.tree-node.cg-type-xor { border-left-color: #ef4444; }
.tree-node:hover { background: #e8e8ff; }
.tree-node.active { background: #d0d0ff; font-weight: 600; }
.tree-node.virtual { font-style: italic; color: #888; }
.tree-node.disabled { opacity: 0.5; pointer-events: none; }
.tree-node.skipped { opacity: 0.5; }
.tree-node.skipped input[type=checkbox] { pointer-events: auto; }
.node-row { display: flex; align-items: center; gap: 5px; }
.node-row input[type=checkbox] { margin: 0; flex-shrink: 0; }
.toggle-spacer { width: 13px; flex-shrink: 0; }
.node-label { flex: 1; min-width: 0; }
.node-group-badge { font-size: 0.65rem; padding: 0 5px; border-radius: 8px; background: #e0e0e0; color: #666; white-space: nowrap; }
.node-group-badge.required { background: #fee2e2; color: #b91c1c; }
.node-group-badge.xor { background: #fee2e2; color: #b91c1c; }
.node-sku {
  display: block; margin: 3px 0 0 18px; font-size: 0.75rem; color: #2563eb;
  font-family: monospace; text-decoration: none;
}
.node-sku:hover { text-decoration: underline; }
.node-sku.inactive { opacity: 0.45; text-decoration: line-through; }

.status-dot {
  width: 7px; height: 7px; border-radius: 50%; background: #ccc; flex-shrink: 0;
}
.status-dot.pending { background: #ccc; }
.status-dot.requirements_filled { background: #f0ad4e; }
.status-dot.selected { background: #5cb85c; }
.status-dot.skipped { background: #e0e0e0; }

.selected-badge { color: #5cb85c; font-weight: bold; margin-left: auto; }
.badge { font-size: 0.7rem; padding: 1px 6px; border-radius: 8px; background: #5cb85c; color: #fff; }
.badge-optional { background: #f0ad4e; }
.badge-required { background: #e53935; }

.detail-tabs { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 12px; border-bottom: 1px solid #e0e0e0; padding-bottom: 8px; }
.detail-tab { padding: 6px 14px; border: 1px solid #d0d0d0; border-radius: 6px; background: #fff; cursor: pointer; font-size: 0.85rem; }
.detail-tab:hover { border-color: #2563eb; }
.detail-tab.active { border-color: #2563eb; background: #eef2ff; font-weight: 600; }
.compliance-card { border: 1px solid #e5e7eb; border-radius: 8px; padding: 10px 12px; margin-bottom: 12px; background: #fff; }
.compliance-card-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 6px; }
.compliance-card-head h3 { margin: 0; font-size: 0.95rem; }
.compliance-summary { margin-left: auto; font-size: 0.75rem; color: #6b7280; white-space: nowrap; }
.compliance-table { width: 100%; border-collapse: collapse; font-size: 0.8rem; background: #fff; }
.compliance-table th, .compliance-table td { border: 1px solid #e5e7eb; padding: 5px 8px; text-align: left; vertical-align: top; }
.compliance-table th { background: #f9fafb; font-weight: 600; }
.assess { display: inline-block; padding: 1px 8px; border-radius: 10px; font-size: 0.72rem; font-weight: 600; white-space: nowrap; }
.assess-exact { background: #dcfce7; color: #166534; }
.assess-compatible { background: #e0f2fe; color: #075985; }
.assess-mismatch { background: #fee2e2; color: #b91c1c; }
.assess-no_selection, .assess-no_data { background: #f3f4f6; color: #6b7280; }
.compliance-margin { white-space: nowrap; font-variant-numeric: tabular-nums; color: #374151; }
.price-total { margin-top: 10px; text-align: right; font-size: 0.95rem; }
.quotation-summary { font-size: 0.9rem; margin: 8px 0 12px; }
.quotation-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.quotation-summary .missing { color: #b45309; }
.component-tabs { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 12px; }
.component-tab {
  display: inline-flex; align-items: center; gap: 5px;
  padding: 6px 10px; border: 1px solid #d0d0d0; border-radius: 6px;
  background: #fff; cursor: pointer; font-size: 0.8rem;
}
.component-tab:hover { border-color: #2563eb; }
.component-tab.active { border-color: #2563eb; background: #eef2ff; font-weight: 600; }
.component-tab.skipped { opacity: 0.5; }

.include-row { display: flex; align-items: center; gap: 10px; margin: 8px 0 4px; font-size: 0.85rem; }
.include-row label { display: inline-flex; align-items: center; gap: 6px; cursor: pointer; }
.include-row input[type=checkbox] { margin: 0; }

.section { background: #fafafa; border: 1px solid #e0e0e0; border-radius: 8px; padding: 12px; margin-bottom: 12px; }
.global-fieldset { border: none; margin: 0; padding: 0; }
.global-toggle { margin-left: auto; }
.global-summary-line { font-size: 0.85rem; padding: 8px 0; }
.global-summary-label { color: #888; margin-right: 6px; }
.global-summary-value { color: #333; font-weight: 500; }
.global-grid { display: grid; gap: 16px; align-items: start; }
.global-grid-3 { grid-template-columns: 2.6fr 1.8fr 0.5fr; }
.global-col { min-width: 0; }
.global-ip label { display: block; font-size: 0.75rem; color: #666; margin-bottom: 3px; }
.global-ip select { width: 100%; padding: 6px 8px; border: 1px solid #ccc; border-radius: 4px; font-size: 0.85rem; }
.grid-3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; }
.field { display: flex; flex-direction: column; }
.field label { font-size: 0.75rem; color: #666; margin-bottom: 3px; }
.field select, .field input { padding: 6px 8px; border: 1px solid #ccc; border-radius: 4px; font-size: 0.85rem; }
.derived-badge { font-size: 0.7rem; padding: 1px 6px; border-radius: 8px; background: #e3edff; color: #2563eb; margin-left: 4px; font-weight: 600; }

.actions { margin: 12px 0; display: flex; gap: 8px; }
.btn-primary { padding: 8px 20px; background: #2563eb; color: #fff; border: none; border-radius: 5px; cursor: pointer; font-size: 0.9rem; }
.btn-primary:disabled { opacity: 0.6; cursor: not-allowed; }
.btn-secondary { padding: 8px 16px; background: #eee; color: #333; border: 1px solid #ccc; border-radius: 5px; cursor: pointer; font-size: 0.85rem; }
.btn-small { padding: 5px 12px; font-size: 0.8rem; }
.btn-select { padding: 4px 12px; background: #eee; border: 1px solid #ccc; border-radius: 4px; cursor: pointer; font-size: 0.8rem; }
.btn-select:hover { background: #d0ffd0; }

.candidates { display: flex; flex-direction: column; gap: 8px; margin-top: 8px; }
.result-group { margin-top: 12px; }
.result-group-title {
  margin: 0 0 4px; font-size: 0.9rem; color: #333;
  display: flex; align-items: center; gap: 6px;
}
.count-badge {
  background: #e5e7eb; color: #374151; font-size: 0.72rem;
  padding: 1px 7px; border-radius: 10px; font-weight: 600;
}
.accordion-header {
  width: 100%; text-align: left; padding: 8px 10px;
  background: #f3f4f6; border: 1px solid #e0e0e0; border-radius: 6px;
  cursor: pointer; font-size: 0.9rem; color: #333;
  display: flex; align-items: center; gap: 6px;
}
.accordion-header:hover { background: #eef2ff; }
.accordion-arrow { width: 14px; display: inline-block; color: #666; }
.candidate-card {
  border: 1px solid #e0e0e0; border-radius: 6px; padding: 10px;
  display: flex; justify-content: space-between; align-items: center; background: #fff;
}
.candidate-card.selected { border-color: #5cb85c; background: #f0fff0; }
.candidate-meta { font-size: 0.78rem; color: #666; margin-top: 4px; }

.hint { color: #888; font-size: 0.85rem; padding: 12px 0; }
.relaxed-note { background: #fff3cd; padding: 8px 12px; border-radius: 4px; font-size: 0.85rem; margin: 8px 0; }
.error-msg { background: #fee; color: #c00; padding: 10px 16px; border-radius: 6px; margin: 12px 0; }
.warning-msg { background: #fff8e1; color: #8a6d3b; padding: 10px 16px; border-radius: 6px; margin: 12px 0; border: 1px solid #f0c36d; }
.progress-line { font-size: 0.9rem; color: #333; margin: 4px 0 8px; }
.save-row { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; }
.name-input { padding: 5px 8px; border: 1px solid #ccc; border-radius: 4px; font-size: 0.85rem; flex: 1; min-width: 0; }
.name-preview { font-size: 0.78rem; color: #888; margin: 2px 0 6px; }
.assembly-id { font-size: 0.75rem; color: #999; }
.modal-backdrop { position: fixed; inset: 0; background: rgba(0,0,0,.35); display: flex; align-items: center; justify-content: center; z-index: 50; }
.module-modal { background: #fff; padding: 20px; border-radius: 8px; min-width: 360px; display: flex; flex-direction: column; gap: 12px; }
.module-modal h3 { margin: 0; }
.module-modal .type-select { width: 100%; }
.bom-block { margin-top: 8px; }
.bom-ready { color: #2e7d32; font-weight: 600; margin-bottom: 8px; }
.bom-list { display: flex; flex-direction: column; gap: 6px; margin-top: 10px; }
.bom-item { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px dashed #e0e0e0; padding: 6px 0; }
.bom-item-name { display: flex; flex-direction: column; gap: 2px; }
.bom-item-type { font-size: 0.75rem; color: #888; }
.bom-total { margin-top: 8px; font-size: 0.85rem; color: #555; }

.btn-ghost { padding: 6px 12px; border: 1px solid #cbd5e1; border-radius: 5px; background: #f8fafc; color: #334155; cursor: pointer; font-size: 0.85rem; }
.btn-ghost:hover { background: #eef2ff; border-color: #93c5fd; }
.rec-modal { background: #fff; border-radius: 10px; width: min(760px, 94vw); max-height: 86vh; display: flex; flex-direction: column; overflow: hidden; }
.rec-modal-head { display: flex; align-items: center; justify-content: space-between; padding: 14px 18px; border-bottom: 1px solid #eee; }
.rec-modal-head h3 { margin: 0; font-size: 1.05rem; }
.modal-x { border: none; background: transparent; font-size: 1.1rem; cursor: pointer; color: #888; }
.rec-modal-body { padding: 16px 20px; overflow-y: auto; font-size: 0.88rem; line-height: 1.55; color: #333; }
.markdown-body h1, .markdown-body h2, .markdown-body h3 { margin: 14px 0 6px; }
.markdown-body h1 { font-size: 1.2rem; }
.markdown-body h2 { font-size: 1.05rem; }
.markdown-body h3 { font-size: 0.95rem; }
.markdown-body ul, .markdown-body ol { margin: 6px 0; padding-left: 22px; }
.markdown-body p { margin: 6px 0; }
.markdown-body table { border-collapse: collapse; margin: 8px 0; font-size: 0.8rem; }
.markdown-body th, .markdown-body td { border: 1px solid #e0e0e0; padding: 4px 8px; text-align: left; }
.markdown-body code { background: #f1f5f9; padding: 1px 5px; border-radius: 3px; font-size: 0.82em; }
</style>
