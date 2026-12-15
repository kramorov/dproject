<template>
  <div class="pipeline-config">
    <h1>Pipeline Configurator</h1>
    <nav class="tabs">
      <button v-for="t in tabs" :key="t.id" :class="{ active: activeTab === t.id }" @click="activeTab = t.id">{{ t.label }}</button>
    </nav>

    <!-- Pipeline Skills -->
    <section v-show="activeTab === 'skills'" class="section">
      <h2>Pipeline Skills <button class="btn-add" @click="addSkill">+ Add</button></h2>
      <table>
        <thead><tr><th>Code</th><th>Step</th><th>Equipment</th><th>Prompt</th><th>Schema</th><th>Model</th><th>Avg Latency</th><th></th></tr></thead>
        <tbody>
          <tr v-for="(s, i) in skills" :key="i">
            <td><input v-model="s.code" class="cell-input" /></td>
            <td><select v-model="s.step"><option v-for="sc in STEP_CHOICES" :key="sc[0]" :value="sc[0]">{{ sc[1] }}</option></select></td>
            <td><select v-model="s.equipment_type"><option :value="null">* (общий)</option><option v-for="et in equipmentTypes" :key="et.id" :value="et.id">{{ et.name }}</option></select></td>
            <td><select v-model="s.prompt_template"><option :value="null">—</option><option v-for="pt in promptTemplates" :key="pt.id" :value="pt.id">{{ pt.code || pt.name }} v{{ pt.version }}</option></select></td>
            <td><select v-model="s.output_schema"><option :value="null">—</option><option v-for="sc in schemas" :key="sc.id" :value="sc.id">{{ sc.name }} v{{ sc.version }}</option></select></td>
            <td><select v-model="s.model_role"><option v-for="r in modelRoles" :key="r" :value="r">{{ r }}</option></select></td>
            <td>{{ s.avg_latency_ms ? s.avg_latency_ms + ' ms' : '—' }}</td>
            <td><button class="btn-save-sm" @click="saveSkill(s)">💾</button><button class="btn-del" @click="deleteSkill(s.id)">✕</button></td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- Skill Overrides -->
    <section v-show="activeTab === 'overrides'" class="section">
      <h2>Skill Overrides <button class="btn-add" @click="addOverride">+ Add</button></h2>
      <table>
        <thead><tr><th>Customer</th><th>Skill</th><th>Model Role</th><th>Suffix</th><th></th></tr></thead>
        <tbody>
          <tr v-for="(o, i) in overrides" :key="i">
            <td><select v-model="o.customer"><option v-for="c in customers" :key="c.id" :value="c.id">{{ c.name }}</option></select></td>
            <td><select v-model="o.step_config"><option v-for="s in skills" :key="s.id" :value="s.id">{{ s.code || (s.step + ' / ' + (s.equipment_type_name || '*')) }}</option></select></td>
            <td><input v-model="o.model_role" class="cell-input" placeholder="default" /></td>
            <td><input v-model="o.prompt_suffix" class="cell-input" /></td>
            <td><button class="btn-save-sm" @click="saveOverride(o)">💾</button><button class="btn-del" @click="deleteOverride(o.id)">✕</button></td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- Prompt Templates -->
    <section v-show="activeTab === 'prompts'" class="section">
      <h2>Prompt Templates <button class="btn-add" @click="addPrompt">+ Add</button></h2>
      <table>
        <thead><tr><th>#</th><th>Code</th><th>Name</th><th>Version</th><th>Active</th><th></th></tr></thead>
        <tbody>
          <tr v-for="(p, i) in promptTemplates" :key="i">
            <td><input v-model="p.sorting_order" class="cell-input" size="3" /></td>
            <td><input v-model="p.code" class="cell-input" /></td>
            <td><input v-model="p.name" class="cell-input" /></td>
            <td><input v-model="p.version" class="cell-input" size="6" /></td>
            <td><input type="checkbox" v-model="p.is_active" /></td>
            <td>
              <button class="btn-edit" @click="editingPrompt = p">Edit text</button>
              <button class="btn-save-sm" @click="savePrompt(p)">💾</button>
              <button class="btn-del" @click="deletePrompt(p.id)">✕</button>
            </td>
          </tr>
        </tbody>
      </table>
      <div v-if="editingPrompt" class="modal-overlay" @click.self="editingPrompt = null">
        <div class="modal">
          <h3>{{ editingPrompt.code || editingPrompt.name }} v{{ editingPrompt.version }}</h3>
          <textarea v-model="editingPrompt.template_text" rows="20" class="prompt-editor"></textarea>
          <div class="modal-actions"><button class="btn-save" @click="savePrompt(editingPrompt); editingPrompt = null">Save</button><button @click="editingPrompt = null">Cancel</button></div>
        </div>
      </div>
    </section>

    <!-- Generated JSON Schemas (from EquipmentTypeParameter) -->
    <section v-show="activeTab === 'schemas'" class="section">
      <h2>Generated JSON Schemas</h2>
      <p class="hint" style="margin-bottom:12px">
        Схемы генерируются автоматически из
        <a href="#" @click.prevent="activeTab='equipment'">Equipment Parameters</a>.
        Выберите тип оборудования:
      </p>
      <div class="schema-gen-row">
        <select v-model="schemaEtId" style="width:220px">
          <option :value="null">— Выберите тип —</option>
          <option v-for="et in equipmentTypes" :key="et.id" :value="et.id">{{ et.name }} ({{ et.code }})</option>
        </select>
        <select v-model="schemaVariant" style="width:140px">
          <option value="ai">AI (LLM)</option>
          <option value="configurator">Configurator</option>
        </select>
        <button class="btn-add" @click="generateSchema()" :disabled="!schemaEtId">Generate</button>
      </div>

      <div v-if="generatedSchema" style="margin-top:16px">
        <div class="json-tree-view">
          <vue-json-pretty :data="generatedSchema" :deep="3" showLineNumber />
        </div>
        <div style="margin-top:8px;display:flex;gap:8px">
          <button class="btn-edit" @click="copySchema()">Copy JSON</button>
          <span class="hint">{{ generatedSchemaName }}</span>
        </div>
      </div>
      <div v-else-if="schemaEtId" class="empty" style="margin-top:12px">Нажмите Generate</div>
      <div v-else class="empty" style="margin-top:12px">Выберите тип оборудования и нажмите Generate</div>


    </section>

    <!-- Equipment Types -->
    <section v-show="activeTab === 'equipment'" class="section">
      <h2>Equipment Types <button class="btn-add" @click="rebuildSpecTemplate">Перегенерировать .docx шаблон</button></h2>
      <EquipmentTypeEditor :equipment-types="equipmentTypes" @saved="onEquipmentSaved" />
    </section>

    <!-- EquipmentType classifier CRUD -->
    <section v-show="activeTab === 'classifier'" class="section">
      <h2>Классификатор (EquipmentType) <button class="btn-add" @click="addEquipmentType">+ Add</button></h2>
      <table>
        <thead><tr><th>Code</th><th>Name</th><th>Level</th><th>Parent</th><th>Active</th><th></th></tr></thead>
        <tbody>
          <tr v-for="(et, i) in classifierTypes" :key="et.id || i">
            <td><input v-model="et.code" class="cell-input" /></td>
            <td><input v-model="et.name" class="cell-input" /></td>
            <td><input v-model="et.level" class="cell-input" size="4" /></td>
            <td><select v-model="et.parent"><option :value="null">—</option><option v-for="p in classifierTypes" :key="p.id" :value="p.id">{{ p.code }}</option></select></td>
            <td><input type="checkbox" v-model="et.is_active" /></td>
            <td><button class="btn-save-sm" @click="saveEquipmentType(et)">💾</button><button class="btn-del" @click="deleteEquipmentType(et.id)">✕</button></td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- Fitting Patterns CRUD -->
    <section v-show="activeTab === 'fitting'" class="section">
      <h2>Fitting Patterns <button class="btn-add" @click="addFittingPattern">+ Add</button></h2>
      <table>
        <thead><tr><th>Code</th><th>Name</th><th>Applies to</th><th>Condition (JSON)</th><th>Active</th><th></th></tr></thead>
        <tbody>
          <tr v-for="(f, i) in fittingPatterns" :key="f.id || i">
            <td><input v-model="f.code" class="cell-input" /></td>
            <td><input v-model="f.name" class="cell-input" /></td>
            <td><select v-model="f.applies_to"><option :value="null">—</option><option v-for="et in classifierTypes" :key="et.id" :value="et.id">{{ et.code }}</option></select></td>
            <td><input v-model="f.condition_text" class="cell-input" placeholder='{"mounting":"namur"}' /></td>
            <td><input type="checkbox" v-model="f.is_active" /></td>
            <td><button class="btn-save-sm" @click="saveFittingPattern(f)">💾</button><button class="btn-del" @click="deleteFittingPattern(f.id)">✕</button></td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- ParameterRule CRUD -->
    <section v-show="activeTab === 'param-rules'" class="section">
      <h2>Parameter Rules <button class="btn-add" @click="addParameterRule">+ Add</button></h2>
      <table>
        <thead><tr><th>Code</th><th>Name</th><th>Match</th><th>Hardness</th><th>Relax</th><th>Priority</th><th>Active</th><th></th></tr></thead>
        <tbody>
          <tr v-for="(r, i) in parameterRules" :key="r.id || i">
            <td><input v-model="r.code" class="cell-input" /></td>
            <td><input v-model="r.name" class="cell-input" /></td>
            <td><select v-model="r.match_type"><option v-for="m in MATCH_TYPES" :key="m" :value="m">{{ m }}</option></select></td>
            <td><select v-model="r.hardness"><option value="hard">hard</option><option value="soft">soft</option></select></td>
            <td><select v-model="r.relaxation_strategy"><option v-for="x in RELAX" :key="x" :value="x">{{ x }}</option></select></td>
            <td><input v-model="r.priority" class="cell-input" size="4" /></td>
            <td><input type="checkbox" v-model="r.is_active" /></td>
            <td><button class="btn-save-sm" @click="saveParameterRule(r)">💾</button><button class="btn-del" @click="deleteParameterRule(r.id)">✕</button></td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- ParameterBinding CRUD -->
    <section v-show="activeTab === 'bindings'" class="section">
      <h2>Parameter Bindings <button class="btn-add" @click="addParameterBinding">+ Add</button></h2>
      <table>
        <thead><tr><th>Rule</th><th>Type</th><th>Param</th><th>Active</th><th></th></tr></thead>
        <tbody>
          <tr v-for="(b, i) in parameterBindings" :key="b.id || i">
            <td><select v-model="b.rule"><option :value="null">—</option><option v-for="r in parameterRules" :key="r.id" :value="r.id">{{ r.code }}</option></select></td>
            <td><select v-model="b.equipment_type"><option :value="null">—</option><option v-for="et in classifierTypes" :key="et.id" :value="et.id">{{ et.code }}</option></select></td>
            <td><input v-model="b.param_name" class="cell-input" /></td>
            <td><input type="checkbox" v-model="b.is_active" /></td>
            <td><button class="btn-save-sm" @click="saveParameterBinding(b)">💾</button><button class="btn-del" @click="deleteParameterBinding(b.id)">✕</button></td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- DerivationRule CRUD -->
    <section v-show="activeTab === 'derivation'" class="section">
      <h2>Derivation Rules <button class="btn-add" @click="addDerivationRule">+ Add</button></h2>
      <table>
        <thead><tr><th>Code</th><th>Source</th><th>Scope</th><th>Field</th><th>Target</th><th>Param</th><th>Transform</th><th>Config</th><th>Priority</th><th>Active</th><th></th></tr></thead>
        <tbody>
          <tr v-for="(d, i) in derivationRules" :key="d.id || i" :class="{ 'row-unsaved': !d.id }">
            <td><input v-model="d.code" class="cell-input" /></td>
            <td><select v-model="d.source_type" @change="onSourceTypeChange(d)"><option :value="null">—</option><option v-for="et in classifierTypes" :key="et.id" :value="et.id">{{ et.code }}</option></select></td>
            <td><select v-model="d.source_scope" @change="onScopeChange(d)"><option v-for="sc in SOURCE_SCOPES" :key="sc.value" :value="sc.value">{{ sc.label }}</option></select></td>
            <td><select v-model="d.source_product_field" :disabled="!d.source_type"><option :value="null">—</option><option v-for="f in sourceFieldOptions(d)" :key="f.value" :value="f.value">{{ f.label || f.value }} ({{ f.value }})</option></select></td>
            <td><select v-model="d.target_type" @change="onTargetTypeChange(d)"><option :value="null">—</option><option v-for="et in classifierTypes" :key="et.id" :value="et.id">{{ et.code }}</option></select></td>
            <td><select v-model="d.target_param" :disabled="!d.target_type"><option :value="null">—</option><option v-for="p in targetParamOptions(d)" :key="p.value" :value="p.value">{{ p.label || p.value }} ({{ p.value }})</option></select></td>
            <td><select v-model="d.transform_mode" @change="onTransformModeChange(d)"><option v-for="tm in TRANSFORM_MODES" :key="tm.value" :value="tm.value">{{ tm.label }}</option></select></td>
            <td>
              <select v-if="d.transform_mode === 'function'" v-model="d.transform_config_text" class="cell-input"><option :value="null">— function —</option><option v-for="fn in DERIVATION_FUNCTIONS" :key="fn" :value="fn">{{ fn }}</option></select>
              <input v-else-if="d.transform_mode === 'map'" v-model="d.transform_config_text" class="cell-input" placeholder='{"G1/4":"1/4"}' />
              <span v-else class="hint">—</span>
            </td>
            <td><input v-model="d.priority" class="cell-input" size="4" /></td>
            <td><input type="checkbox" v-model="d.is_active" /></td>
            <td>
              <span v-if="!d.id" class="unsaved-badge" title="Правило ещё не сохранено">не сохранено</span>
              <button class="btn-edit" @click="openDerivationRule(d)" title="condition">⚙</button>
              <button class="btn-save-sm" @click="saveDerivationRule(d)">💾</button>
              <button class="btn-del" @click="deleteDerivationRule(d.id)">✕</button>
            </td>
          </tr>
        </tbody>
      </table>
      <p class="hint">Одно правило = одно назначение. Transform: copy (прямое), map (словарь), function (имя). condition — в «⚙».</p>
    </section>

    <!-- DerivationRule condition editor -->
    <div v-if="editingDerivation" class="modal-overlay" @click.self="editingDerivation = null">
      <div class="modal modal-wide">
        <h3>{{ editingDerivation.code || 'Derivation Rule' }}</h3>
        <div class="et-form">
          <div class="et-form-block">
            <div class="et-form-block-label">condition — грамматика when (null = всегда)</div>
            <textarea v-model="editingDerivation.condition_text" rows="6" class="prompt-editor" placeholder='{"field": "actuator_variety", "operator": "exact", "value": "SR"}'></textarea>
          </div>
          <div class="modal-actions">
            <button class="btn-save" @click="closeDerivationRule()">Сохранить</button>
            <button @click="editingDerivation = null">Cancel</button>
          </div>
        </div>
      </div>
    </div>

    <!-- Estimated Latency -->
    <section v-show="activeTab === 'skills'" class="section latency-section">
      <h3>Estimated Response Times</h3>
      <div v-for="s in skills.filter(x => x.avg_latency_ms)" :key="'lat-' + s.id" class="latency-row">
        <strong>{{ s.step }}{{ s.equipment_type_name ? ' / ' + s.equipment_type_name : '' }}:</strong> {{ s.avg_latency_ms }} ms ({{ s.latency_sample_count }} samples)
      </div>
      <div v-if="!skills.some(s => s.avg_latency_ms)" class="empty">No data yet.</div>
    </section>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import api from '@/shared/api'
import JsonTableViewer from '@/components/JsonTableViewer.vue'
import VueJsonPretty from 'vue-json-pretty'
import 'vue-json-pretty/lib/styles.css'
import EquipmentTypeEditor from '@/components/admin/EquipmentTypeEditor.vue'

const activeTab = ref('skills')
const tabs = [
  { id: 'skills', label: 'Pipeline Skills' }, { id: 'overrides', label: 'Overrides' },
  { id: 'prompts', label: 'Prompt Templates' }, { id: 'schemas', label: 'JSON Schemas' },
  { id: 'equipment', label: 'Equipment Types' },
  { id: 'classifier', label: 'Классификатор' },
  { id: 'fitting', label: 'Fitting Patterns' },
  { id: 'param-rules', label: 'Parameter Rules' },
  { id: 'bindings', label: 'Bindings' },
  { id: 'derivation', label: 'Derivation Rules' },
]

const STEP_CHOICES = [['decompose','Decompose'],['extract','Extract'],['filter','Filter'],['select','Select'],['compare','Compare'],['format','Format']]

const skills = ref([]); const overrides = ref([]); const promptTemplates = ref([])
const schemas = ref([]); const equipmentTypes = ref([]); const modelRoles = ref([]); const customers = ref([])
const schemaEtId = ref(null); const schemaVariant = ref('ai')
const generatedSchema = ref(null); const generatedSchemaName = ref('')
const editingPrompt = ref(null); const editingSchema = ref(null)
const classifierTypes = ref([]); const fittingPatterns = ref([])
const parameterRules = ref([]); const parameterBindings = ref([]); const derivationRules = ref([]); const editingDerivation = ref(null)
const derivationFieldOptions = ref({}); const derivationParamOptions = ref({}); const derivationGlobalParams = ref([])
const SOURCE_SCOPES = [
  { value: 'product', label: 'Поле продукта-источника' },
  { value: 'global', label: 'Глобальное требование сборки' },
  { value: 'own', label: 'Собственное требование родителя' },
]
const DERIVATION_FUNCTIONS = ['lower', 'upper', 'strip', 'none_if_empty', 'thread_to_pipe_diameter']
const TRANSFORM_MODES = [
  { value: 'copy', label: 'copy (прямое)' },
  { value: 'map', label: 'map (словарь)' },
  { value: 'function', label: 'function (имя)' },
]
const MATCH_TYPES = ['exact','directional','hierarchy','compatible','subset','composite']
const RELAX = ['none','step','percentage','compatible','any']

onMounted(async () => {
  const safe = p => p.then(r => {
  const d = r.data
  if (Array.isArray(d)) return d
  if (d && Array.isArray(d.results)) return d.results
  return []
}).catch(() => [])
  const [skillsRaw, overridesRaw, promptsRaw, schemasRaw, equipmentRaw, customersRaw, rolesResp] = await Promise.all([
    safe(api.get('/ai-assistant/skills/')), safe(api.get('/ai-assistant/overrides/')),
    safe(api.get('/ai-assistant/prompts/')), safe(api.get('/ai-assistant/schemas/')),
    safe(api.get('/ai-assistant/equipment-types/')), safe(api.get('/ai-assistant/customers/')),
    safe(api.get('/ai-assistant/model-roles/')),
  ])
  skills.value = skillsRaw.map(sk => ({ ...sk, equipment_type: sk.equipment_type || null, equipment_type_name: sk.equipment_type_detail?.name || null, prompt_template: sk.prompt_template || null }))
  overrides.value = overridesRaw
  promptTemplates.value = promptsRaw
  schemas.value = schemasRaw.map(s => ({ ...s, schema_json_text: JSON.stringify(s.schema_json, null, 2) }))
  equipmentTypes.value = equipmentRaw
  modelRoles.value = rolesResp; customers.value = customersRaw
  const classifierResp = await safe(api.get('/configurator/admin/equipment-types/'))
  classifierTypes.value = Array.isArray(classifierResp) ? classifierResp : (classifierResp.results || [])
  const fittingResp = await safe(api.get('/configurator/admin/fitting-patterns/'))
  fittingPatterns.value = (Array.isArray(fittingResp) ? fittingResp : (fittingResp.results || [])).map(f => ({ ...f, condition_text: JSON.stringify(f.condition || {}) }))
  const prResp = await safe(api.get('/configurator/admin/parameter-rules/'))
  parameterRules.value = Array.isArray(prResp) ? prResp : (prResp.results || [])
  const pbResp = await safe(api.get('/configurator/admin/parameter-bindings/'))
  parameterBindings.value = Array.isArray(pbResp) ? pbResp : (pbResp.results || [])
  const drResp = await safe(api.get('/configurator/admin/derivation-rules/'))
  derivationRules.value = (Array.isArray(drResp) ? drResp : (drResp.results || [])).map(withDerivationUI)
  derivationRules.value.forEach(d => {
    if (d.source_type) loadDerivationFields(d.source_type)
    if (d.target_type) loadDerivationParams(d.target_type)
  })
})

async function saveSkill(s) {
  const p = { ...s, equipment_type: s.equipment_type || null, prompt_template: s.prompt_template || null, output_schema: s.output_schema || null }
  s.id ? await api.patch(`/ai-assistant/skills/${s.id}/`, p) : (await api.post('/ai-assistant/skills/', p)).data.id && (s.id = (await api.post('/ai-assistant/skills/', p)).data.id)
}
async function addSkill() { skills.value.push({ step: 'decompose', equipment_type: null, model_role: 'debug', priority: 10, is_active: true }) }
async function deleteSkill(id) { if (confirm('Delete?')) { await api.delete(`/ai-assistant/skills/${id}/`); skills.value = skills.value.filter(s => s.id !== id) } }

async function saveOverride(o) { o.id ? await api.patch(`/ai-assistant/overrides/${o.id}/`, o) : (await api.post('/ai-assistant/overrides/', o)).data.id && (o.id = (await api.post('/ai-assistant/overrides/', o)).data.id) }
async function addOverride() { overrides.value.push({ step_config: null, customer: null, is_active: true }) }
async function deleteOverride(id) { if (confirm('Delete?')) { await api.delete(`/ai-assistant/overrides/${id}/`); overrides.value = overrides.value.filter(o => o.id !== id) } }

async function savePrompt(p) { p.id ? await api.patch(`/ai-assistant/prompts/${p.id}/`, p) : (await api.post('/ai-assistant/prompts/', p)).data.id && (p.id = (await api.post('/ai-assistant/prompts/', p)).data.id) }
async function addPrompt() { promptTemplates.value.push({ name: 'new', version: '1', code: '', template_text: '', is_active: true }) }
async function deletePrompt(id) { if (confirm('Delete?')) { await api.delete(`/ai-assistant/prompts/${id}/`); promptTemplates.value = promptTemplates.value.filter(p => p.id !== id) } }

async function saveSchema(s) {
  try { s.schema_json = JSON.parse(s.schema_json_text) } catch (e) { alert('Invalid JSON'); return }
  const p = { name: s.name, version: s.version, schema_json: s.schema_json, is_active: s.is_active, sorting_order: s.sorting_order }
  s.id ? await api.patch(`/ai-assistant/schemas/${s.id}/`, p) : (await api.post('/ai-assistant/schemas/', p)).data.id && (s.id = (await api.post('/ai-assistant/schemas/', p)).data.id)
}
async function addSchema() { schemas.value.push({ name: 'new', version: '1', schema_json_text: '{}', schema_json: {}, is_active: true }) }
async function deleteSchema(id) { if (confirm('Delete?')) { await api.delete(`/ai-assistant/schemas/${id}/`); schemas.value = schemas.value.filter(s => s.id !== id) } }

async function saveEquipmentType(et) {
  const p = { code: et.code, name: et.name, level: et.level || 0, parent: et.parent || null, is_active: et.is_active }
  if (et.id) { await api.patch(`/configurator/admin/equipment-types/${et.id}/`, p) }
  else { const { data } = await api.post('/configurator/admin/equipment-types/', p); et.id = data.id }
}
async function addEquipmentType() { classifierTypes.value.push({ code: 'new', name: 'new', level: 0, parent: null, is_active: true }) }
async function deleteEquipmentType(id) { if (confirm('Delete?')) { await api.delete(`/configurator/admin/equipment-types/${id}/`); classifierTypes.value = classifierTypes.value.filter(e => e.id !== id) } }

function onEquipmentSaved(updated) {
  const idx = equipmentTypes.value.findIndex(x => x.id === updated.id)
  if (idx !== -1) equipmentTypes.value[idx] = updated
}

async function rebuildSpecTemplate() {
  try {
    const r = await api.post('/core/catalog/spec-docx/rebuild-template/')
    alert(r.data && r.data.ok ? 'Шаблон .docx перегенерирован' : ('Ошибка: ' + ((r.data && r.data.error) || 'неизвестно')))
  } catch (e) {
    alert('Ошибка: ' + (e?.message || e))
  }
}

async function saveFittingPattern(f) {
  if (!f.applies_to) { alert('Выберите тип оборудования (Applies to)'); return }
  try { f.condition = f.condition_text ? JSON.parse(f.condition_text) : {} } catch (e) { alert('Invalid JSON in condition'); return }
  const p = { code: f.code, name: f.name, applies_to: f.applies_to || null, condition: f.condition, is_active: f.is_active }
  if (f.id) { await api.patch(`/configurator/admin/fitting-patterns/${f.id}/`, p) }
  else { const { data } = await api.post('/configurator/admin/fitting-patterns/', p); f.id = data.id }
}
async function addFittingPattern() { fittingPatterns.value.push({ code: 'new', name: 'new', applies_to: classifierTypes.value[0]?.id || null, condition_text: '{}', condition: {}, is_active: true }) }
async function deleteFittingPattern(id) { if (confirm('Delete?')) { await api.delete(`/configurator/admin/fitting-patterns/${id}/`); fittingPatterns.value = fittingPatterns.value.filter(f => f.id !== id) } }

async function saveParameterRule(r) { if (r.id) await api.patch(`/configurator/admin/parameter-rules/${r.id}/`, r); else { const { data } = await api.post('/configurator/admin/parameter-rules/', r); r.id = data.id } }
async function addParameterRule() { parameterRules.value.push({ code: 'new', name: 'new', match_type: 'exact', hardness: 'soft', relaxation_strategy: 'none', priority: 0, is_active: true }) }
async function deleteParameterRule(id) { if (confirm('Delete?')) { await api.delete(`/configurator/admin/parameter-rules/${id}/`); parameterRules.value = parameterRules.value.filter(x => x.id !== id) } }

async function saveParameterBinding(b) {
  if (!b.rule || !b.equipment_type) { alert('Выберите Rule и Type'); return }
  const p = { rule: b.rule, equipment_type: b.equipment_type, param_name: b.param_name, is_active: b.is_active }
  if (b.id) await api.patch(`/configurator/admin/parameter-bindings/${b.id}/`, p); else { const { data } = await api.post('/configurator/admin/parameter-bindings/', p); b.id = data.id }
}
async function addParameterBinding() { parameterBindings.value.push({ rule: null, equipment_type: null, param_name: '', is_active: true }) }
async function deleteParameterBinding(id) { if (confirm('Delete?')) { await api.delete(`/configurator/admin/parameter-bindings/${id}/`); parameterBindings.value = parameterBindings.value.filter(x => x.id !== id) } }

function withDerivationUI(d) {
  const mode = d.transform_mode || 'copy'
  let config_text = ''
  if (mode === 'function') config_text = d.transform_config || ''
  else if (mode === 'map') config_text = d.transform_config ? JSON.stringify(d.transform_config) : ''
  return {
    ...d,
    source_scope: d.source_scope || 'product',
    condition_text: d.condition ? JSON.stringify(d.condition, null, 2) : '',
    transform_mode: mode,
    transform_config_text: config_text,
  }
}
function parseJsonText(text, label) {
  if (!text || !String(text).trim()) return null
  let v
  try { v = JSON.parse(text) } catch (e) { alert(`${label}: invalid JSON — ${e.message}`); throw e }
  if (v === null || (typeof v === 'object' && !Array.isArray(v))) return v
  alert(`${label}: ожидается JSON-объект (или пусто), получено ${Array.isArray(v) ? 'array' : typeof v}`)
  throw new Error('shape')
}

async function loadDerivationFields(typeId) {
  if (!typeId || derivationFieldOptions.value[typeId]) return
  try {
    const { data } = await api.get('/configurator/derivation-options/', { params: { source_type: typeId } })
    const s = data.source || {}
    derivationFieldOptions.value[typeId] = { product_fields: s.product_fields || [], own_params: s.own_params || [] }
    if (!derivationGlobalParams.value.length && s.global_params) derivationGlobalParams.value = s.global_params
  } catch (e) { /* пусто */ }
}
async function loadDerivationParams(typeId) {
  if (!typeId || derivationParamOptions.value[typeId]) return
  try {
    const { data } = await api.get('/configurator/derivation-options/', { params: { target_type: typeId } })
    derivationParamOptions.value[typeId] = data.target_params || []
  } catch (e) { /* пусто */ }
}

function sourceFieldOptions(d) {
  if (!d || !d.source_type) return []
  const scope = d.source_scope || 'product'
  if (scope === 'global') return derivationGlobalParams.value
  const c = derivationFieldOptions.value[d.source_type]
  if (!c) return []
  return scope === 'own' ? c.own_params : c.product_fields
}
function targetParamOptions(d) {
  if (!d || !d.target_type) return []
  return derivationParamOptions.value[d.target_type] || []
}

async function onSourceTypeChange(d) {
  d.source_product_field = null
  if (d.source_type) await loadDerivationFields(d.source_type)
}
function onScopeChange(d) {
  d.source_product_field = null
}
async function onTargetTypeChange(d) {
  d.target_param = null
  if (d.target_type) await loadDerivationParams(d.target_type)
}
function onTransformModeChange(d) {
  if (d.transform_mode === 'map') d.transform_config_text = d.transform_config_text || '{}'
  else if (d.transform_mode === 'function') d.transform_config_text = d.transform_config_text || ''
  else d.transform_config_text = ''
}

function buildDerivationPayload(d) {
  if (!d.source_type || !d.target_type) { alert('Выберите Source и Target'); return null }
  let condition = null
  try { condition = parseJsonText(d.condition_text, 'condition') } catch (e) { return null }
  if (!d.source_product_field) { alert('Выберите Field (источник)'); return null }
  if (!d.target_param) { alert('Выберите Param (цель)'); return null }

  const mode = d.transform_mode || 'copy'
  let transform_config = null
  if (mode === 'map') {
    try { transform_config = parseJsonText(d.transform_config_text, 'transform map') } catch (e) { return null }
  } else if (mode === 'function') {
    transform_config = (d.transform_config_text || '').trim() || null
    if (!transform_config) { alert('Укажите имя функции'); return null }
  }

  return {
    code: d.code,
    source_type: d.source_type,
    source_scope: d.source_scope || 'product',
    source_product_field: d.source_product_field,
    target_type: d.target_type,
    target_param: d.target_param,
    transform_mode: mode,
    transform_config,
    priority: Number(d.priority) || 0,
    is_active: d.is_active,
    condition,
  }
}
function openDerivationRule(d) { editingDerivation.value = d }
async function closeDerivationRule() {
  const saved = await saveDerivationRule(editingDerivation.value)
  if (saved) editingDerivation.value = null
}
async function saveDerivationRule(d) {
  const p = buildDerivationPayload(d)
  if (!p) return false
  if (d.id) await api.patch(`/configurator/admin/derivation-rules/${d.id}/`, p)
  else { const { data } = await api.post('/configurator/admin/derivation-rules/', p); d.id = data.id }
  return true
}
function addDerivationRule() {
  derivationRules.value.push(withDerivationUI({ code: `rule-${Date.now()}`, source_type: null, source_scope: 'product', source_product_field: null, target_type: null, target_param: null, transform_mode: 'copy', transform_config: null, priority: 0, is_active: true, condition: null }))
}
async function deleteDerivationRule(id) { if (confirm('Delete?')) { await api.delete(`/configurator/admin/derivation-rules/${id}/`); derivationRules.value = derivationRules.value.filter(x => x.id !== id) } }

async function generateSchema() {
  if (!schemaEtId.value) return
  try {
    const variant = schemaVariant.value || 'ai'
    const { data } = await api.get(`/configurator/admin/equipment-type-parameters/schema/?equipment_type=${schemaEtId.value}&variant=${variant}`)
    generatedSchema.value = data.schema
    generatedSchemaName.value = `${data.equipment_type} — ${data.name} [${variant}]`
  } catch (e) { console.warn('Schema generation failed', e) }
}

function copySchema() {
  if (!generatedSchema.value) return
  navigator.clipboard.writeText(JSON.stringify(generatedSchema.value, null, 2))
    .then(() => alert('Скопировано в буфер'))
}

function safeParseJSON(text) { try { return JSON.parse(text) } catch { return {} } }

function formatJSON(obj, field) {
  try {
    const parsed = JSON.parse(obj[field])
    obj[field] = JSON.stringify(parsed, null, 2)
    obj._jsonError = null
  } catch (e) {
    obj._jsonError = e.message
  }
}
</script>

<style scoped>
.pipeline-config { padding: 24px; max-width: 1400px; margin: 0 auto; font-family: system-ui; }
h1 { margin-bottom: 20px; font-size: 24px; }
.tabs { display: flex; gap: 4px; margin-bottom: 20px; border-bottom: 2px solid #e0e0e0; }
.tabs button { padding: 10px 20px; border: none; background: none; cursor: pointer; font-size: 14px; color: #666; border-bottom: 2px solid transparent; margin-bottom: -2px; }
.tabs button.active { color: #1976d2; border-bottom-color: #1976d2; font-weight: 600; }
.section { background: #fff; border-radius: 8px; padding: 20px; margin-bottom: 20px; box-shadow: 0 1px 3px rgba(0,0,0,.1); }
.section h2 { font-size: 18px; margin-bottom: 16px; display: flex; justify-content: space-between; align-items: center; }
table { width: 100%; border-collapse: collapse; }
th, td { padding: 8px 12px; text-align: left; border-bottom: 1px solid #eee; font-size: 13px; }
th { font-weight: 600; color: #666; background: #fafafa; }
tr.row-unsaved td { background: #fff8e1; }
.unsaved-badge { font-size: 11px; color: #b26a00; background: #ffe9c7; border-radius: 8px; padding: 1px 7px; margin-right: 6px; white-space: nowrap; }
.cell-input { border: 1px solid #ddd; padding: 4px 8px; border-radius: 4px; font-size: 13px; width: 100%; box-sizing: border-box; }
select { padding: 4px 8px; border-radius: 4px; border: 1px solid #ddd; font-size: 13px; max-width: 200px; }
.btn-add { background: #1976d2; color: #fff; border: none; padding: 6px 14px; border-radius: 4px; cursor: pointer; font-size: 13px; }
.btn-del { background: none; border: none; color: #e53935; cursor: pointer; font-size: 16px; padding: 0 4px; }
.btn-mode { background: none; border: 1px solid #999; color: #666; padding: 3px 10px; border-radius: 3px; cursor: pointer; font-size: 12px; margin-right: 2px; }
.btn-mode.active { background: #1976d2; color: #fff; border-color: #1976d2; }
.btn-edit { background: none; border: 1px solid #1976d2; color: #1976d2; padding: 2px 8px; border-radius: 3px; cursor: pointer; font-size: 12px; margin-right: 4px; }
.btn-save-sm { background: none; border: none; cursor: pointer; font-size: 14px; padding: 0 4px; }
.btn-save { background: #2e7d32; color: #fff; border: none; padding: 8px 20px; border-radius: 4px; cursor: pointer; }
.modal-overlay { position: fixed; inset: 0; background: rgba(0,0,0,.4); display: flex; align-items: center; justify-content: center; z-index: 1000; }
.modal { background: #fff; padding: 24px; border-radius: 8px; width: 800px; }
.modal-wide { width: 1000px; max-height: 80vh; overflow-y: auto; }
.modal h3 { margin-bottom: 12px; }
.modal-actions { display: flex; gap: 10px; margin-top: 12px; justify-content: flex-end; }
.prompt-editor { width: 100%; font-family: 'Courier New', monospace; font-size: 13px; padding: 8px; border: 1px solid #ddd; border-radius: 4px; }
.latency-section { background: #f5f5f5; }
.latency-row { padding: 4px 0; font-size: 13px; }
.empty { color: #999; font-style: italic; }
.json-tree-view { max-height: 60vh; overflow-y: auto; border: 1px solid #ddd; border-radius: 4px; padding: 8px; background: #fafafa; }
.json-error { color: #e53935; font-size: 12px; margin-top: -8px; margin-bottom: 8px; padding: 4px 8px; background: #ffebee; border-radius: 3px; }
.prompt-editor.invalid { border-color: #e53935; background: #fff8f8; }

.split-layout { display: flex; gap: 16px; min-height: 50vh; }
.left-panel { width: 220px; min-width: 180px; border-right: 1px solid #eee; padding-right: 12px; }
.right-panel { flex: 1; min-width: 0; overflow-y: auto; }

.et-list { list-style: none; padding: 0; margin: 0; }
.et-list li { padding: 8px 10px; cursor: pointer; border-radius: 4px; font-size: 13px; border-bottom: 1px solid #f0f0f0; }
.et-list li:hover { background: #f0f4ff; }
.et-list li.active { background: #e3edff; font-weight: 600; }
.et-list li code { font-size: 11px; color: #888; display: block; }

.et-info { margin-bottom: 16px; padding-bottom: 12px; border-bottom: 1px solid #eee; }
.et-info strong { font-size: 16px; display: block; margin-bottom: 4px; }
.et-info code { font-size: 12px; color: #888; }

.param-section { margin-top: 16px; }
.param-section h4 { font-size: 14px; color: #555; margin-bottom: 8px; border-bottom: 1px solid #f0f0f0; padding-bottom: 4px; }

.field-row { display: flex; align-items: center; gap: 8px; margin: 6px 0; }
.field-row label { font-size: 12px; color: #666; white-space: nowrap; }

.editor-row { display: flex; gap: 8px; align-items: flex-start; }
.editor-row textarea { flex: 1; }
.editor-actions { display: flex; flex-direction: column; gap: 4px; }

/* ── Equipment Types editor ── */
.et-info { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.et-info-title { min-width: 0; }
.et-info-actions { display: flex; align-items: center; gap: 10px; flex-shrink: 0; }
.et-status { font-size: 12px; color: #2e7d32; }
.et-status.error { color: #c62828; }
.et-form { display: flex; flex-direction: column; gap: 12px; }
.et-form-row { display: flex; gap: 12px; align-items: center; }
.et-form-row > label { flex: 0 0 110px; font-size: 12px; color: #666; }
.et-form-row .cell-input { flex: 1; }
.et-form-col { display: flex; flex-direction: column; gap: 4px; }
.et-form-col > label { font-size: 12px; color: #666; }
.et-form-block { border: 1px solid #e5e7eb; border-radius: 6px; padding: 10px 12px; background: #fafafa; display: flex; flex-direction: column; gap: 8px; }
.et-form-block-label { font-size: 13px; font-weight: 600; color: #374151; }
.et-chips { display: flex; flex-wrap: wrap; gap: 6px; max-height: 120px; overflow-y: auto; }
.et-chip { padding: 3px 8px; background: #e8f0fe; border: 1px solid #aecbfa; border-radius: 12px; font-family: monospace; font-size: 12px; color: #1a56b0; cursor: pointer; line-height: 1.3; }
.et-chip:hover { background: #d2e3fc; border-color: #7aa7f5; }

/* ── DerivationRule assignments editor ── */
.assignment-row { display: flex; gap: 8px; align-items: flex-start; margin-bottom: 8px; flex-wrap: wrap; }
.assignment-row select, .assignment-row > .cell-input { max-width: 260px; }
.map-pairs { display: flex; flex-direction: column; gap: 4px; flex: 1; min-width: 220px; }
.map-pair-row { display: flex; gap: 6px; align-items: center; }
.map-pair-row .cell-input { flex: 1; }
</style>
