<!-- ComplexSelectionPage.vue — Комплексный подбор оборудования (/selector/complex).
     Вход: селектор equipment_type → кит (CompositionGroup) → walkthrough
     «основной вид + компоненты» через configurator API. -->
<template>
  <div class="complex-select">
    <h1>🔧 Комплексный подбор оборудования</h1>

    <!-- ── Точка входа: выбор вида оборудования ── -->
    <div v-if="!assembly" class="section start-screen">
      <h2>Выберите вид оборудования</h2>
      <select v-model="selectedEquipmentTypeId" class="type-select" @change="onEquipmentTypeChange">
        <option :value="null">— Выберите тип —</option>
        <option v-for="et in equipmentTypes" :key="et.id" :value="et.id">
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
      <div v-if="error" class="error-msg">{{ error }}</div>
    </div>

    <!-- ── Основной интерфейс: дерево + детали ── -->
    <div class="layout" v-else>
      <aside class="tree-panel">
        <h3>Состав</h3>
        <ul class="tree">
          <li v-for="node in flatTree" :key="node.id"
              :class="{
                active: selectedComponentId === node.id,
                virtual: !node.equipment_type_code,
                disabled: isNodeDisabled(node),
                skipped: node.status === 'skipped'
              }"
              :style="{ paddingLeft: (node.level * 14) + 'px' }"
              @click="selectComponent(node)">
            <input v-if="!isInstance(node)" type="checkbox"
                   :checked="node.included !== false"
                   :disabled="isNodeDisabled(node) || isRequired(node)"
                   @click.stop
                   @change="toggleIncluded(node, $event)" />
            <span class="status-dot" :class="node.status"></span>
            <span class="node-label">{{ nodeLabel(node) }}</span>
            <span v-if="isSelected(node)" class="selected-badge">✓</span>
          </li>
        </ul>
        <div class="actions">
          <button class="btn-secondary btn-small" @click="reset">← Сменить тип</button>
          <button class="btn-primary btn-small" @click="refreshAssembly">🔄 Обновить</button>
        </div>
      </aside>

      <main class="detail-panel">
        <section class="section summary-section">
          <h2>📊 Сборка</h2>
          <div class="progress-line">
            Выбрано {{ selectionSelected }} из {{ selectionTotal }} компонентов
            <span v-if="selectionSkipped"> · {{ selectionSkipped }} пропущено</span>
          </div>
          <div class="save-row">
            <input v-model="assemblyName" class="name-input" placeholder="Название сборки" />
            <button class="btn-secondary btn-small" @click="saveAssemblyName" :disabled="saving">
              {{ saving ? 'Сохранение…' : '💾 Сохранить' }}
            </button>
            <button class="btn-secondary btn-small" @click="fixateAssembly" :disabled="fixating">
              {{ fixating ? 'Закрепление…' : '🔒 Закрепить' }}
            </button>
            <span class="assembly-id">#{{ assembly.id }}</span>
          </div>
          <div class="save-row">
            <button class="btn-secondary btn-small" @click="openModulePicker">📦 Вставить модуль</button>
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
        </section>

        <section class="section">
          <h2>🌍 Глобальные требования</h2>
          <div class="global-grid">
            <div class="global-col">
              <ExdFilter :all-options="[]" @update:modelValue="onExdChange" />
            </div>
            <div class="global-col">
              <ClimateFilter @update:temps="onClimateChange" />
            </div>
          </div>
        </section>

        <div class="component-tabs" v-if="selectionNodes.length">
          <button v-for="node in selectionNodes" :key="node.id"
                  class="component-tab"
                  :class="{ active: selectedComponentId === node.id, skipped: node.status === 'skipped' }"
                  @click="selectComponent(node)">
            <span class="status-dot" :class="node.status"></span>
            <span>{{ nodeLabel(node) }}</span>
          </button>
        </div>

        <section class="section" v-if="selectedComponent && selectedComponent.status !== 'skipped'">
          <h2>
            📋 {{ nodeLabel(selectedComponent) }}
            <span class="badge" v-if="selectedComponent.status === 'selected'">выбран</span>
            <span class="badge badge-filtered" v-if="selectedComponent.status === 'filtered'">кандидаты</span>
          </h2>

          <div class="include-row" v-if="selectedComponent.equipment_type_code && !isInstance(selectedComponent)">
            <label>
              <input type="checkbox"
                     :checked="selectedComponent.included !== false"
                     :disabled="isRequired(selectedComponent)"
                     @change="toggleIncluded(selectedComponent, $event)" />
              Нужно в сборке
            </label>
            <span class="badge" v-if="isRequired(selectedComponent)">обязательный</span>
            <span class="badge badge-optional" v-else-if="selectedComponent.group_type === 'optional'">опциональный</span>
          </div>

          <div v-if="!selectedComponent.equipment_type_code || isSlot(selectedComponent)" class="hint">
            Это группа компонентов. Отметьте «Нужно в сборке» и подберите вложенные позиции.
          </div>

          <div v-else>
            <div v-if="loadingSchema" class="hint">Загрузка полей...</div>
            <div v-else-if="filterSchema && filterSchema.fields && filterSchema.fields.length">
              <div class="grid-3">
                <div class="field" v-for="field in filterSchema.fields" :key="field.param_name">
                  <label>{{ field.label }}</label>
                  <div v-if="isDerived(field)" class="derived-field">
                    <span class="derived-value">{{ derivedValue(field) }}</span>
                    <span class="derived-badge">из модели</span>
                  </div>
                  <select v-else-if="field.options && field.options.length"
                          v-model="ownReqs[field.param_name]"
                          @change="saveOwnReqs">
                    <option :value="null">— Не указано —</option>
                    <option v-for="opt in field.options" :key="opt.id" :value="opt.id">{{ opt.name }}</option>
                  </select>
                  <input v-else-if="isNumeric(field)" type="number"
                         v-model.number="ownReqs[field.param_name]"
                         @change="saveOwnReqs" />
                  <input v-else type="text" v-model="ownReqs[field.param_name]"
                         @change="saveOwnReqs" />
                </div>
              </div>

              <div class="actions">
                <button class="btn-primary" @click="runFilter" :disabled="filtering">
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
              <div v-if="filterResults.candidates && filterResults.candidates.length" class="candidates">
                <div v-for="c in filterResults.candidates" :key="c.id"
                     class="candidate-card"
                     :class="{ selected: isCandidateSelected(c) }">
                  <div>
                    <strong>{{ c.name || c.code }}</strong>
                    <code>{{ c.code }}</code>
                    <div v-if="c.score != null" class="candidate-meta">
                      ⭐ Score: {{ Number(c.score).toFixed(1) }}
                      <span v-if="c.spring_margin != null">| 📊 Запас: {{ Number(c.spring_margin).toFixed(0) }} Нм</span>
                    </div>
                  </div>
                  <button class="btn-select" @click="selectProduct(c.id)"
                          :disabled="selecting === c.id">
                    {{ isCandidateSelected(c) ? '✓ Выбран' : 'Выбрать' }}
                  </button>
                </div>
              </div>
              <p v-else class="hint">Нет подходящих вариантов</p>
            </div>
          </div>
        </section>

        <section class="section hint" v-else>
          <span v-if="selectedComponent && selectedComponent.status === 'skipped'">
            Компонент пропущен. Отметьте «Нужно в сборке», чтобы подобрать.
          </span>
          <span v-else>Выберите компонент во вкладке выше.</span>
        </section>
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
  </div>
</template>

<script>
import api from '@/shared/api'
import ClimateFilter from '@/shared/components/ClimateFilter.vue'
import ExdFilter from '@/shared/components/ExdFilter.vue'

export default {
  name: 'ComplexSelectionPage',
  components: { ClimateFilter, ExdFilter },
  data() {
    return {
      equipmentTypes: [],
      compositionGroups: [],
      selectedEquipmentTypeId: null,
      assembly: null,
      selectedComponentId: null,
      globalReqs: { temp_min: null, temp_max: null, exd: null, pressure: 6 },
      assemblyName: 'Комплексный подбор',
      saving: false,
      fixating: false,
      modules: [],
      showModulePicker: false,
      selectedModuleId: null,
      ownReqs: {},
      cascadeReqs: {},
      filterSchema: null,
      filterResults: null,
      loadingSchema: false,
      creating: false,
      filtering: false,
      selecting: null,
      error: '',
      bom: null,
      bomLoading: false,
    }
  },
  computed: {
    // Киты = корневые CompositionGroup (без parent), у которых выбранный
    // equipment_type входит в собственный equipment_types (основной вид).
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
  },
  watch: {
    isComplete(val) {
      if (val) this.loadBom()
      else this.bom = null
    },
  },
  async mounted() {
    await Promise.all([this._loadEquipmentTypes(), this._loadCompositionGroups()])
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

    async refreshAssembly() {
      if (!this.assembly) return
      try {
        const { data } = await api.get(`/configurator/assemblies/${this.assembly.id}/`)
        this.assembly = data
      } catch (e) { console.warn('Refresh failed', e) }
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
      if (!this.assembly) return
      this.saving = true
      try {
        await api.patch(`/configurator/assemblies/${this.assembly.id}/`, { name: this.assemblyName })
      } catch (e) { console.warn('Save name failed', e) }
      finally { this.saving = false }
    },

    async fixateAssembly() {
      if (!this.assembly) return
      this.fixating = true
      try {
        await api.post(`/configurator/assemblies/${this.assembly.id}/fixate/`, {})
        this.bom = null
        this.refreshAssembly()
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
      if (!this.assembly || !this.selectedModuleId) return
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
      this.filterSchema = null
      this.filterResults = null
      this.error = ''
      this.bom = null
    },

    nodeLabel(node) {
      let label = node.equipment_type_name || node.label || 'Группа'
      if (node.assembly_ref_name) {
        label = `📦 ${node.assembly_ref_name}`
      }
      const meta = node.accessory_meta
      if (meta && meta.purpose) {
        label = `${label} — ${meta.purpose}`
      }
      return label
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
      const sid = this.selectedComponent ? this.selectedProductId(this.selectedComponent) : null
      return sid != null && sid === c.id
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
        this.globalReqs.climate_designation = temps.designation || null
      } else {
        this.globalReqs.temp_min = null
        this.globalReqs.temp_max = null
      }
      this.saveGlobalReqs()
    },
    onExdChange(exdIds) {
      this.globalReqs.exd = exdIds && exdIds.length ? exdIds : null
      this.saveGlobalReqs()
    },
    async saveGlobalReqs() {
      if (!this.assembly) return
      try {
        await api.patch(`/configurator/assemblies/${this.assembly.id}/`, {
          global_requirements: this.globalReqs,
        })
      } catch (e) { console.warn('Save global', e) }
    },

    // ── Компонент ──
    selectComponent(node) {
      this.selectedComponentId = node.id
      this.ownReqs = { ...(node.own_requirements || {}) }
      this.cascadeReqs = { ...(node.cascade_params || {}) }
      this.filterResults = node.filter_results || null
      this.filterSchema = null
      if (node.equipment_type && node.status !== 'skipped' && !this.isSlot(node)) {
        this._loadFilterSchema(node.equipment_type)
      }
    },

    async toggleIncluded(node, event) {
      const included = event.target.checked
      try {
        const { data } = await api.patch(`/configurator/components/${node.id}/requirements/`, { included })
        this._updateNode(this.assembly.components, {
          id: node.id,
          included: data.included,
          status: data.status,
          group_type: data.group_type,
        })
        if (!included && this.selectedComponentId === node.id) {
          this.filterResults = null
          this.filterSchema = null
        }
      } catch (e) { console.warn('Toggle included failed', e) }
    },

    isRequired(node) {
      return node.group_type === 'required'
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

    isNumeric(field) {
      // Числовые фильтры (kv_min/kv_max, temp_min/temp_max, gte/lte) — number-input,
      // а не select со значениями каталога.
      return ['gte', 'lte', 'min', 'max', 'temp_min', 'temp_max'].includes(field.filter_type)
    },

    derivedValue(field) {
      const v = this.cascadeReqs[field.param_name]
      if (v === undefined || v === null || v === '') return '—'
      const opt = (field.options || []).find(o => o.id === v)
      return opt ? opt.name : String(v)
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
      if (!this.selectedComponentId) return
      const clean = {}
      for (const [k, v] of Object.entries(this.ownReqs)) {
        if (v !== null && v !== '' && v !== undefined) clean[k] = v
      }
      try {
        const { data } = await api.patch(
          `/configurator/components/${this.selectedComponentId}/requirements/`,
          { own_requirements: clean }
        )
        this._updateNode(this.assembly.components, data)
      } catch (e) { console.warn('Save reqs', e) }
    },

    async runFilter() {
      if (!this.selectedComponentId) return
      this.filtering = true; this.error = ''
      try {
        const { data } = await api.post(`/configurator/components/${this.selectedComponentId}/filter/`)
        this.filterResults = data
      } catch (e) {
        this.error = e.response?.data?.error || e.displayMessage || 'Ошибка'
      } finally { this.filtering = false }
    },

    async selectProduct(productId) {
      if (!this.selectedComponentId) return
      this.selecting = productId; this.error = ''
      try {
        const { data } = await api.post(`/configurator/components/${this.selectedComponentId}/select/`, {
          product_id: productId,
        })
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
.complex-select { max-width: 1200px; margin: 0 auto; padding: 16px; font-family: system-ui, sans-serif; }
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

.layout { display: flex; gap: 16px; min-height: 70vh; }
.tree-panel {
  width: 280px; min-width: 220px; background: #f8f8f8; border: 1px solid #e0e0e0;
  border-radius: 8px; padding: 12px; overflow-y: auto;
}
.detail-panel { flex: 1; min-width: 0; }

.tree { list-style: none; padding: 0; margin: 0; }
.tree li {
  padding: 5px 6px; cursor: pointer; border-radius: 4px; font-size: 0.82rem;
  display: flex; align-items: center; gap: 5px;
}
.tree li:hover { background: #e8e8ff; }
.tree li.active { background: #d0d0ff; font-weight: 600; }
.tree li.virtual { font-style: italic; color: #888; }
.tree li.disabled { opacity: 0.5; pointer-events: none; }
.tree li.skipped { opacity: 0.4; }
.tree li.skipped input[type=checkbox] { pointer-events: auto; }
.tree li input[type=checkbox] { margin: 0; flex-shrink: 0; }

.status-dot {
  width: 7px; height: 7px; border-radius: 50%; background: #ccc; flex-shrink: 0;
}
.status-dot.pending { background: #ccc; }
.status-dot.requirements_filled { background: #f0ad4e; }
.status-dot.filtered { background: #5bc0de; }
.status-dot.selected { background: #5cb85c; }
.status-dot.skipped { background: #e0e0e0; }

.selected-badge { color: #5cb85c; font-weight: bold; margin-left: auto; }
.badge { font-size: 0.7rem; padding: 1px 6px; border-radius: 8px; background: #5cb85c; color: #fff; }
.badge-filtered { background: #5bc0de; }
.badge-optional { background: #f0ad4e; }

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
.global-grid { display: grid; grid-template-columns: 1fr 1fr auto; gap: 16px; align-items: start; }
.global-col { min-width: 0; }
.grid-3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; }
.field { display: flex; flex-direction: column; }
.field label { font-size: 0.75rem; color: #666; margin-bottom: 3px; }
.field select, .field input { padding: 6px 8px; border: 1px solid #ccc; border-radius: 4px; font-size: 0.85rem; }
.derived-field { display: flex; align-items: center; gap: 6px; min-height: 30px; }
.derived-value { font-size: 0.85rem; font-weight: 500; }
.derived-badge { font-size: 0.7rem; padding: 1px 6px; border-radius: 8px; background: #e8e8e8; color: #666; }

.actions { margin: 12px 0; display: flex; gap: 8px; }
.btn-primary { padding: 8px 20px; background: #2563eb; color: #fff; border: none; border-radius: 5px; cursor: pointer; font-size: 0.9rem; }
.btn-primary:disabled { opacity: 0.6; cursor: not-allowed; }
.btn-secondary { padding: 8px 16px; background: #eee; color: #333; border: 1px solid #ccc; border-radius: 5px; cursor: pointer; font-size: 0.85rem; }
.btn-small { padding: 5px 12px; font-size: 0.8rem; }
.btn-select { padding: 4px 12px; background: #eee; border: 1px solid #ccc; border-radius: 4px; cursor: pointer; font-size: 0.8rem; }
.btn-select:hover { background: #d0ffd0; }

.candidates { display: flex; flex-direction: column; gap: 8px; margin-top: 8px; }
.candidate-card {
  border: 1px solid #e0e0e0; border-radius: 6px; padding: 10px;
  display: flex; justify-content: space-between; align-items: center; background: #fff;
}
.candidate-card.selected { border-color: #5cb85c; background: #f0fff0; }
.candidate-meta { font-size: 0.78rem; color: #666; margin-top: 4px; }

.hint { color: #888; font-size: 0.85rem; padding: 12px 0; }
.relaxed-note { background: #fff3cd; padding: 8px 12px; border-radius: 4px; font-size: 0.85rem; margin: 8px 0; }
.error-msg { background: #fee; color: #c00; padding: 10px 16px; border-radius: 6px; margin: 12px 0; }
.progress-line { font-size: 0.9rem; color: #333; margin: 4px 0 8px; }
.save-row { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; }
.name-input { padding: 5px 8px; border: 1px solid #ccc; border-radius: 4px; font-size: 0.85rem; flex: 1; min-width: 0; }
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
</style>
