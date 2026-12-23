<template>
  <div class="condition-builder">
    <label class="cb-always">
      <input type="checkbox" :checked="mode === 'always'" @change="onToggleAlways" />
      <span>Без условия (срабатывает всегда)</span>
    </label>

    <div v-if="mode === 'flat'" class="cb-row">
      <select v-model="ns" class="cb-ns" @change="onNsChange">
        <option v-for="g in fieldGroups" :key="g.key" :value="g.key">{{ g.label }}</option>
      </select>

      <select v-model="fieldName" class="cb-field" @change="onFieldNameChange">
        <option value="" disabled>— поле —</option>
        <option v-for="o in currentGroupOptions" :key="o.value" :value="o.value">
          {{ o.label || o.value }}
        </option>
      </select>

      <select v-model="operator" class="cb-op" @change="onOperatorChange">
        <option v-for="o in OPERATORS" :key="o.value" :value="o.value">{{ o.label }}</option>
      </select>

      <template v-if="operator && operator !== 'is_set' && operator !== 'is_not_set'">
        <input
          v-if="operator === 'in' || operator === 'not_in'"
          v-model="valueText"
          class="cb-value"
          placeholder="значения через запятую"
          @input="emitChange"
        />
        <input
          v-else-if="operator === 'gte' || operator === 'lte'"
          v-model="valueText"
          type="number"
          class="cb-value"
          placeholder="число"
          @input="emitChange"
        />
        <select
          v-else-if="valueOptions.length"
          v-model="valueText"
          class="cb-value"
          @change="emitChange"
        >
          <option value="">— значение —</option>
          <option v-for="o in valueOptions" :key="o.value" :value="o.value">{{ o.label }}</option>
        </select>
        <input v-else v-model="valueText" class="cb-value" placeholder="значение" @input="emitChange" />
      </template>
      <span v-else class="cb-novalue">—</span>
    </div>

    <div v-else-if="mode === 'complex'" class="cb-complex">
      <div class="cb-complex-note">
        Сложное условие (JSON) — в этом редакторе не редактируется, при сохранении остаётся как есть.
      </div>
      <pre class="cb-raw">{{ rawJson }}</pre>
      <button type="button" class="cb-reset" @click="resetToAlways">Сбросить условие</button>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch } from 'vue'

const OPERATORS = [
  { value: 'exact', label: 'Равно' },
  { value: 'not_exact', label: 'Не равно' },
  { value: 'icontains', label: 'Содержит' },
  { value: 'gte', label: 'Не меньше' },
  { value: 'lte', label: 'Не больше' },
  { value: 'in', label: 'В списке' },
  { value: 'not_in', label: 'Не в списке' },
  { value: 'is_set', label: 'Задано' },
  { value: 'is_not_set', label: 'Не задано' },
]

const props = defineProps({
  // condition: {field, operator, value} | {all/any…} | null
  modelValue: { type: Object, default: null },
  // [{key, label, options:[{value,label}]}] — сгруппировано по неймспейсу
  fieldGroups: { type: Array, default: () => [] },
  // async (namespacedField) => [{value,label}] — типизированные варианты значения
  loadValueOptions: { type: Function, default: null },
})
const emit = defineEmits(['update:modelValue'])

// 'always' — условие null; 'flat' — {field, operator, value}; 'complex' — прочее JSON (read-only)
const mode = ref('always')
const ns = ref('product')
const fieldName = ref('')
const operator = ref('exact')
const valueText = ref('')
const valueOptions = ref([])
const rawJson = ref('')
let lastEmitted = null

const currentGroupOptions = computed(() => {
  const g = props.fieldGroups.find((x) => x.key === ns.value)
  return g ? g.options || [] : []
})

function fullField() {
  return ns.value && fieldName.value ? ns.value + '.' + fieldName.value : ''
}

async function loadOptions(f) {
  if (props.loadValueOptions) {
    try {
      valueOptions.value = (await props.loadValueOptions(f)) || []
    } catch (e) {
      valueOptions.value = []
    }
  } else {
    valueOptions.value = []
  }
}

function parseModel(v) {
  if (!v) {
    mode.value = 'always'
    ns.value = 'product'
    fieldName.value = ''
    operator.value = 'exact'
    valueText.value = ''
    valueOptions.value = []
    rawJson.value = ''
    return
  }
  if (typeof v === 'object' && typeof v.field === 'string') {
    mode.value = 'flat'
    const f = String(v.field)
    const idx = f.indexOf('.')
    if (idx === -1) {
      // плоское имя — нормализуем в product.*
      ns.value = 'product'
      fieldName.value = f
    } else {
      ns.value = f.slice(0, idx)
      fieldName.value = f.slice(idx + 1)
    }
    operator.value = v.operator || 'exact'
    const val = v.value
    if (Array.isArray(val)) valueText.value = val.join(', ')
    else if (val === null || val === undefined) valueText.value = ''
    else valueText.value = String(val)
    loadOptions(fullField())
    return
  }
  // Сложное/незнакомое условие (all/any, param вместо field и т.п.) — не трогаем.
  mode.value = 'complex'
  rawJson.value = JSON.stringify(v, null, 2)
}

function buildValue() {
  if (operator.value === 'in' || operator.value === 'not_in') {
    return String(valueText.value || '')
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
  }
  if (operator.value === 'gte' || operator.value === 'lte') {
    const n = Number(valueText.value)
    return Number.isFinite(n) && valueText.value !== '' ? n : valueText.value
  }
  if (operator.value === 'is_set' || operator.value === 'is_not_set') return null
  return valueText.value
}

function emitChange() {
  if (mode.value === 'always') {
    lastEmitted = null
    emit('update:modelValue', null)
    return
  }
  if (mode.value !== 'flat') return
  const f = fullField()
  if (!f) return // неполное условие — не эмитим
  const obj = {
    field: f,
    operator: operator.value,
    value: buildValue(),
  }
  lastEmitted = obj
  emit('update:modelValue', obj)
}

function onToggleAlways(e) {
  if (e.target.checked) {
    mode.value = 'always'
    fieldName.value = ''
    valueText.value = ''
    rawJson.value = ''
    lastEmitted = null
    emit('update:modelValue', null)
  } else {
    mode.value = 'flat'
    ns.value = 'product'
    fieldName.value = ''
    operator.value = 'exact'
    valueText.value = ''
    valueOptions.value = []
    rawJson.value = ''
  }
}

function onOperatorChange() {
  if (operator.value === 'is_set' || operator.value === 'is_not_set') valueText.value = ''
  emitChange()
}

function onNsChange() {
  fieldName.value = ''
  valueText.value = ''
  valueOptions.value = []
}

function onFieldNameChange() {
  valueText.value = ''
  loadOptions(fullField())
  emitChange()
}

function resetToAlways() {
  mode.value = 'always'
  fieldName.value = ''
  valueText.value = ''
  rawJson.value = ''
  lastEmitted = null
  emit('update:modelValue', null)
}

watch(
  () => props.modelValue,
  (v) => {
    if (v === lastEmitted) return // наша собственная эмиссия — не перечитываем
    lastEmitted = v
    parseModel(v)
  },
  { immediate: true },
)
</script>

<style scoped>
.condition-builder {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.cb-always {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: #374151;
  cursor: pointer;
  user-select: none;
}
.cb-row {
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
}
.cb-ns {
  min-width: 120px;
}
.cb-field {
  flex: 1;
  min-width: 200px;
}
.cb-op {
  min-width: 120px;
}
.cb-value {
  flex: 1;
  min-width: 140px;
}
.cb-novalue {
  color: #999;
  font-size: 12px;
}
.cb-complex {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.cb-complex-note {
  font-size: 12px;
  color: #b26a00;
}
.cb-raw {
  margin: 0;
  padding: 8px;
  background: #fafafa;
  border: 1px solid #e5e7eb;
  border-radius: 4px;
  font-family: 'Courier New', monospace;
  font-size: 12px;
  white-space: pre-wrap;
  word-break: break-all;
  max-height: 160px;
  overflow-y: auto;
}
.cb-reset {
  align-self: flex-start;
  background: none;
  border: 1px solid #e53935;
  color: #e53935;
  padding: 3px 10px;
  border-radius: 3px;
  cursor: pointer;
  font-size: 12px;
}
select,
input.cb-value {
  padding: 5px 8px;
  border-radius: 4px;
  border: 1px solid #ddd;
  font-size: 13px;
  box-sizing: border-box;
}
</style>
