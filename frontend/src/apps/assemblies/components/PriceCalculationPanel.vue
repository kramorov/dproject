<!-- Панель «Расчет цены» сборки: редактируемая таблица, скидки, валюта КП,
     калькулятор поставщика, сохранение расчётов и запись цен в БД. -->
<template>
  <div class="price-panel">
    <div v-if="loading" class="hint">Загрузка...</div>
    <div v-else-if="error" class="error-msg">
      {{ error }}
      <button class="btn-secondary btn-small" @click="reload">Повторить</button>
    </div>
    <template v-else-if="data">
      <div class="price-toolbar">
        <label class="field">
          <span>Валюта КП</span>
          <select v-model.number="currencyId" @change="onCurrencyOrVarietyChange">
            <option v-for="c in data.currencies" :key="c.id" :value="c.id">
              {{ c.code }} ({{ c.symbol }})
            </option>
          </select>
        </label>
        <label class="field">
          <span>Вид цены</span>
          <select v-model.number="varietyId" @change="onCurrencyOrVarietyChange">
            <option v-for="v in data.varieties" :key="v.id" :value="v.id">{{ v.name }}</option>
          </select>
        </label>
        <label class="field">
          <span>Сохранённый расчёт</span>
          <select v-model="selectedCalcId" @change="onCalcSelect">
            <option :value="null">— Свежий расчёт —</option>
            <option v-for="c in data.calculations" :key="c.id" :value="c.id">
              {{ c.name }} · {{ c.currency_code }} · {{ c.items_count }} поз.
            </option>
          </select>
        </label>
        <label class="field field-name">
          <span>Название расчёта</span>
          <input v-model="calcName" class="calc-name" placeholder="Например, КП для заказчика" />
        </label>
        <button class="btn-primary btn-small" :disabled="saving" @click="saveCalculation">
          {{ saving ? 'Сохранение...' : '💾 Сохранить расчёт' }}
        </button>
        <button
          v-if="data.calculation_id"
          class="btn-secondary btn-small"
          :disabled="deleting"
          @click="deleteCalculation"
        >🗑 Удалить</button>
        <button class="btn-secondary btn-small" :disabled="applying" @click="makePriceDocument">
          {{ applying ? 'Формирование...' : '📄 Сформировать документ установки цен' }}
        </button>
      </div>

      <div v-if="documents.length" class="docs-line">
        Документы по сборке:
        <button
          v-for="d in documents"
          :key="d.id"
          class="doc-chip"
          :class="'st-' + d.status"
          :title="d.name"
          @click="openDocument(d.id)"
        >
          {{ d.code || ('#' + d.id) }} · {{ d.status_label }} · {{ d.items_count ?? 0 }} поз.
        </button>
      </div>

      <div v-if="displayRates.length" class="rates-line">
        Курсы ЦБ<span v-if="data.rates_date"> на {{ data.rates_date }}</span>:
        <span v-for="r in displayRates" :key="r.code">{{ r.code }} {{ r.value }}</span>
      </div>

      <div v-if="actionError" class="error-msg">{{ actionError }}</div>
      <div v-if="notice" class="notice-msg">{{ notice }}</div>

      <div v-if="!items.length" class="hint">В сборке нет выбранных позиций с SKU для расчёта.</div>
      <template v-else>
        <p v-if="noPriceCount" class="warning-msg">
          У {{ noPriceCount }} позиций нет цены в БД — они включены в таблицу.
          Укажите цену вручную или через калькулятор.
        </p>
        <div class="table-wrap">
          <table class="price-table">
            <thead>
              <tr>
                <th>№</th>
                <th>Артикул</th>
                <th>Наименование</th>
                <th>Кол-во</th>
                <th>Цена из БД, ₽</th>
                <th>Цена без скидки, {{ data.currency_symbol }}</th>
                <th>Скидка/наценка, %</th>
                <th>Цена, {{ data.currency_symbol }}</th>
                <th>Сумма, {{ data.currency_symbol }}</th>
                <th>Поставщик</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(item, idx) in items" :key="item.n" :class="{ 'no-price': toNum(item.price_no_discount) == null }">
                <td>{{ item.n }}</td>
                <td><code>{{ item.code }}</code></td>
                <td>{{ item.name }}</td>
                <td>
                  <input
                    v-model.number="item.quantity"
                    type="number" min="0" step="1"
                    class="num-input qty-input"
                    @input="markDirty"
                    @blur="normalizeQuantity(item)"
                  />
                </td>
                <td class="ref-cell">{{ item.base_price_rub != null ? fmt(item.base_price_rub) : '—' }}</td>
                <td>
                  <input
                    v-model.number="item.price_no_discount"
                    type="number" step="0.01"
                    class="num-input"
                    :placeholder="toNum(item.price_no_discount) == null ? 'нет цены' : ''"
                    @input="markDirty"
                    @blur="normalizeMoney(item)"
                  />
                </td>
                <td>
                  <input
                    v-model.number="item.discount_pct"
                    type="number" step="0.001" min="-99.999" max="99.999"
                    class="num-input pct-input"
                    @input="markDirty"
                    @blur="normalizePct(item)"
                  />
                </td>
                <td class="calc-cell">{{ linePrice(item) != null ? fmt(linePrice(item)) : '—' }}</td>
                <td class="calc-cell">{{ lineSum(item) != null ? fmt(lineSum(item)) : '—' }}</td>
                <td class="supplier-cell">
                  <span v-if="item.supplier_price != null" class="supplier-info">
                    {{ fmt(item.supplier_price) }} {{ item.supplier_currency_code || '' }}<template v-if="item.markup_pct != null"> +{{ item.markup_pct }}%</template>
                  </span>
                  <button class="btn-ghost btn-small" @click="openCalculator(idx)">🧮 Калькулятор</button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="price-total">
          Итого: <strong>{{ fmt(total) }} {{ data.currency_symbol }}</strong>
          <span class="positions-count">· позиций: {{ items.length }}</span>
        </div>
      </template>
    </template>

    <div v-if="calc.open" class="modal-backdrop" @click.self="closeCalculator">
      <div class="calc-modal">
        <div class="calc-modal-head">
          <h3>🧮 Калькулятор цены</h3>
          <button class="modal-x" @click="closeCalculator">✕</button>
        </div>
        <div class="calc-modal-body">
          <div class="calc-item-name">
            <code>{{ calcItem.code }}</code> — {{ calcItem.name }}
          </div>
          <div class="calc-grid">
            <label class="field">
              <span>Цена поставщика (себестоимость)</span>
              <input v-model.number="calcForm.supplier_price" type="number" step="0.01" class="num-input" />
            </label>
            <label class="field">
              <span>Валюта поставщика</span>
              <select v-model.number="calcForm.supplier_currency_id">
                <option v-for="c in data.currencies" :key="c.id" :value="c.id">
                  {{ c.code }} ({{ c.symbol }})
                </option>
              </select>
            </label>
            <label class="field">
              <span>Наценка, %</span>
              <input v-model.number="calcForm.markup_pct" type="number" step="0.001" class="num-input" />
            </label>
            <label class="field">
              <span>Валюта КП</span>
              <input class="num-input" :value="targetCurrencyCode" disabled />
            </label>
          </div>
          <div class="calc-result">
            <template v-if="calcResult">
              <div>Курс поставщика: <strong>{{ calcResult.supCode }} = {{ calcResult.rSup }} ₽</strong></div>
              <div>Курс валюты КП: <strong>{{ calcResult.targetCode }} = {{ calcResult.rTgt }} ₽</strong></div>
              <div>Себестоимость: <strong>{{ fmt(calcResult.costRub) }} ₽</strong></div>
              <div>С наценкой {{ toNum(calcForm.markup_pct) ?? 0 }}%: <strong>{{ fmt(calcResult.withMarkupRub) }} ₽</strong></div>
              <div class="calc-final">
                Цена без скидки в {{ calcResult.targetCode }}:
                <strong>{{ fmt(calcResult.result) }} {{ data.currency_symbol }}</strong>
              </div>
            </template>
            <div v-else class="hint">Укажите цену поставщика.</div>
          </div>
          <div class="calc-actions">
            <button class="btn-primary btn-small" :disabled="!calcResult" @click="applyCalculator">Применить</button>
            <button class="btn-secondary btn-small" @click="closeCalculator">Отмена</button>
          </div>
        </div>
      </div>
    </div>
    <ComplexPriceDocumentEditor
      v-if="docEditor.open && docEditor.docId"
      :doc-id="docEditor.docId"
      :initial-doc="docEditor.initialDoc"
      @close="closeDocument"
      @changed="onDocumentChanged"
      @deleted="onDocumentChanged"
    />
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import assembliesApi from '@/apps/assemblies/api'
import ComplexPriceDocumentEditor from '@/apps/assemblies/components/ComplexPriceDocumentEditor.vue'

const props = defineProps({
  assemblyId: { type: Number, required: true },
})
const emit = defineEmits(['calculation-change'])

const data = ref(null)
const items = ref([])
const loading = ref(false)
const error = ref('')
const actionError = ref('')
const notice = ref('')
const saving = ref(false)
const deleting = ref(false)
const applying = ref(false)

const currencyId = ref(null)
const varietyId = ref(null)
const selectedCalcId = ref(null)
const calcName = ref('')

const calc = reactive({ open: false, index: -1 })
const calcForm = reactive({ supplier_price: null, supplier_currency_id: null, markup_pct: null })

// Комплексный документ установки цен: редактор и список по сборке.
const docEditor = reactive({ open: false, docId: null, initialDoc: null })
const documents = ref([])

function toNum(value) {
  if (value === null || value === undefined || value === '') return null
  const n = Number(String(value).replace(',', '.'))
  return Number.isFinite(n) ? n : null
}

function roundHalfUp(x, digits) {
  // Округление как Python ROUND_HALF_UP (а не банковское как toFixed).
  const n = Number(x)
  if (!Number.isFinite(n)) return n
  const factor = 10 ** digits
  const sign = n < 0 ? -1 : 1
  const scaled = Number((Math.abs(n) * factor).toPrecision(12))
  return sign * (Math.floor(scaled + 0.5) / factor)
}
function round2(x) { return roundHalfUp(x, 2) }
function round3(x) { return roundHalfUp(x, 3) }

function clampPct(value) {
  const n = toNum(value)
  if (n == null) return 0
  return Math.max(-99.999, Math.min(99.999, n))
}

function linePrice(item) {
  const pnd = toNum(item.price_no_discount)
  if (pnd == null) return null
  const d = clampPct(item.discount_pct)
  return round2(pnd * (1 - d / 100))
}

function lineSum(item) {
  const price = linePrice(item)
  if (price == null) return null
  const qty = toNum(item.quantity)
  if (qty == null) return 0
  return round2(price * Math.max(0, Math.trunc(qty)))
}

const total = computed(() => round2(
  items.value.reduce((acc, it) => acc + (lineSum(it) ?? 0), 0)
))

const noPriceCount = computed(() => items.value.filter(
  (it) => toNum(it.price_no_discount) == null
).length)

const displayRates = computed(() => {
  const rates = data.value?.rates || {}
  return Object.entries(rates)
    .filter(([code]) => code !== 'RUB')
    .map(([code, value]) => ({ code, value: Number(value) }))
})

function normalizeQuantity(item) {
  const q = toNum(item.quantity)
  item.quantity = q == null || q < 0 ? 0 : Math.trunc(q)
}
function normalizeMoney(item) {
  const v = toNum(item.price_no_discount)
  item.price_no_discount = v == null ? null : round2(v)
}
function normalizePct(item) {
  item.discount_pct = round3(clampPct(item.discount_pct))
}

const dirty = ref(false)
function markDirty() { dirty.value = true }
function confirmDiscard(message) {
  if (!dirty.value) return true
  if (typeof window === 'undefined') return true
  return window.confirm(message || 'Есть несохранённые изменения — продолжить без сохранения?')
}

function fmt(value) {
  const n = toNum(value)
  if (n == null) return '—'
  return n.toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function errText(e, fallback) {
  return e?.displayMessage || e?.response?.data?.error || fallback
}

function applyData(payload) {
  data.value = payload
  items.value = (payload.items || []).map((it) => ({ ...it }))
  currencyId.value = payload.currency_id
  varietyId.value = payload.price_variety_id
  selectedCalcId.value = payload.calculation_id ?? null
  calcName.value = payload.name || ''
  dirty.value = false
  emit('calculation-change', payload.calculation_id ?? null)
}

async function load(params = {}) {
  loading.value = true
  error.value = ''
  actionError.value = ''
  notice.value = ''
  try {
    const { data: payload } = await assembliesApi.price(props.assemblyId, params)
    applyData(payload)
  } catch (e) {
    error.value = errText(e, 'Ошибка расчёта цены')
  } finally {
    loading.value = false
  }
}

function reload() {
  if (selectedCalcId.value) load({ calculation_id: selectedCalcId.value })
  else load({ currency_id: currencyId.value, price_variety_id: varietyId.value })
}

function onCurrencyOrVarietyChange() {
  if (!confirmDiscard('Смена валюты/вида цены сбросит несохранённые правки — продолжить?')) {
    // Откатить выбор к данным последнего расчёта.
    currencyId.value = data.value?.currency_id
    varietyId.value = data.value?.price_variety_id
    return
  }
  selectedCalcId.value = null
  load({ currency_id: currencyId.value, price_variety_id: varietyId.value })
}

function onCalcSelect() {
  if (!confirmDiscard('Смена сохранённого расчёта сбросит несохранённые правки — продолжить?')) {
    selectedCalcId.value = data.value?.calculation_id ?? null
    return
  }
  if (selectedCalcId.value) load({ calculation_id: selectedCalcId.value })
  else load({ currency_id: currencyId.value, price_variety_id: varietyId.value })
}

function buildItemsPayload() {
  return items.value.map((it) => ({
    sku_id: it.sku_id,
    code: it.code,
    name: it.name,
    path: it.path,
    quantity: Math.max(0, Math.trunc(toNum(it.quantity) ?? 0)),
    base_price_rub: toNum(it.base_price_rub),
    price_no_discount: toNum(it.price_no_discount),
    discount_pct: round3(clampPct(it.discount_pct)),
    supplier_price: toNum(it.supplier_price),
    supplier_currency_id: it.supplier_currency_id || null,
    markup_pct: toNum(it.markup_pct),
  }))
}

async function saveCalculation() {
  actionError.value = ''
  notice.value = ''
  saving.value = true
  try {
    const payload = {
      calculation_id: data.value?.calculation_id || null,
      name: calcName.value,
      currency_id: currencyId.value,
      price_variety_id: varietyId.value,
      items: buildItemsPayload(),
    }
    const { data: saved } = await assembliesApi.savePriceCalculation(props.assemblyId, payload)
    applyData(saved)
    notice.value = `Расчёт сохранён (#${saved.calculation_id})`
  } catch (e) {
    actionError.value = errText(e, 'Не удалось сохранить расчёт')
  } finally {
    saving.value = false
  }
}

async function deleteCalculation() {
  const id = data.value?.calculation_id
  if (!id) return
  if (typeof window !== 'undefined' && !window.confirm('Удалить сохранённый расчёт?')) return
  actionError.value = ''
  notice.value = ''
  deleting.value = true
  try {
    await assembliesApi.deletePriceCalculation(props.assemblyId, { calculation_id: id })
    selectedCalcId.value = null
    await load({ currency_id: currencyId.value, price_variety_id: varietyId.value })
    notice.value = 'Расчёт удалён'
  } catch (e) {
    actionError.value = errText(e, 'Не удалось удалить расчёт')
  } finally {
    deleting.value = false
  }
}

// ── Комплексный документ установки цен ─────────────────────────────────────
async function loadDocuments() {
  try {
    const { data: res } = await assembliesApi.complexDocuments({ assembly_id: props.assemblyId })
    documents.value = res.data || []
  } catch {
    documents.value = []
  }
}

async function makePriceDocument() {
  actionError.value = ''
  notice.value = ''
  applying.value = true
  try {
    const payload = {
      name: calcName.value || undefined,
      calculation_id: data.value?.calculation_id || undefined,
      currency_id: currencyId.value,
      price_variety_id: varietyId.value,
      items: buildItemsPayload().map((it) => ({
        sku_id: it.sku_id,
        price_no_discount: it.price_no_discount,
        supplier_price: it.supplier_price,
        supplier_currency_id: it.supplier_currency_id,
      })),
    }
    const { data: doc } = await assembliesApi.priceDocument(props.assemblyId, payload)
    docEditor.initialDoc = doc
    docEditor.docId = doc.id
    docEditor.open = true
    await loadDocuments()
    notice.value = `Черновик документа ${doc.code || '#' + doc.id} сформирован — проверьте строки и проведите`
  } catch (e) {
    actionError.value = errText(e, 'Не удалось сформировать документ установки цен')
  } finally {
    applying.value = false
  }
}

function openDocument(id) {
  docEditor.initialDoc = null
  docEditor.docId = id
  docEditor.open = true
}

function closeDocument() {
  docEditor.open = false
  docEditor.docId = null
  docEditor.initialDoc = null
}

function onDocumentChanged() {
  loadDocuments()
  // После проведения/отмены могла измениться цена из БД — обновляем расчёт,
  // но не стираем несохранённые правки пользователя в таблице.
  if (!dirty.value) reload()
}

function currencyById(id) {
  return (data.value?.currencies || []).find((c) => c.id === id) || null
}
function currencyCode(id) {
  return currencyById(id)?.code || 'RUB'
}
const targetCurrencyCode = computed(() => currencyCode(currencyId.value))

const calcItem = computed(() => (
  calc.index >= 0 && items.value[calc.index] ? items.value[calc.index] : {}
))

const calcResult = computed(() => {
  const supplierPrice = toNum(calcForm.supplier_price)
  if (supplierPrice == null) return null
  const rates = data.value?.rates || {}
  const supCode = currencyCode(calcForm.supplier_currency_id)
  const targetCode = targetCurrencyCode.value
  const rSup = supCode === 'RUB' ? 1 : Number(rates[supCode])
  const rTgt = targetCode === 'RUB' ? 1 : Number(rates[targetCode])
  if (!rSup || !rTgt) return null
  const markup = toNum(calcForm.markup_pct) ?? 0
  const costRub = supplierPrice * rSup
  const withMarkupRub = costRub * (1 + markup / 100)
  const result = round2(withMarkupRub / rTgt)
  return {
    costRub: round2(costRub),
    withMarkupRub: round2(withMarkupRub),
    result,
    supCode,
    targetCode,
    rSup,
    rTgt,
  }
})

function openCalculator(index) {
  const item = items.value[index]
  if (!item) return
  calc.index = index
  calcForm.supplier_price = item.supplier_price ?? null
  calcForm.supplier_currency_id = item.supplier_currency_id ?? currencyId.value ?? null
  calcForm.markup_pct = item.markup_pct ?? null
  calc.open = true
}

function closeCalculator() {
  calc.open = false
  calc.index = -1
}

function applyCalculator() {
  const item = items.value[calc.index]
  const res = calcResult.value
  if (!item || !res) return
  const markup = toNum(calcForm.markup_pct)
  item.supplier_price = round2(toNum(calcForm.supplier_price))
  item.supplier_currency_id = calcForm.supplier_currency_id
  item.supplier_currency_code = currencyCode(calcForm.supplier_currency_id)
  item.markup_pct = markup == null ? null : round3(markup)
  item.price_no_discount = res.result
  dirty.value = true
  calc.open = false
}

onMounted(() => { load(); loadDocuments() })
watch(() => props.assemblyId, (id) => { if (id) { load(); loadDocuments() } })
watch(calcName, (v) => {
  if (data.value && v !== (data.value.name || '')) dirty.value = true
})

defineExpose({ reload, load })
</script>

<style scoped>
.price-panel { display: flex; flex-direction: column; gap: 8px; }

.price-toolbar { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 10px; margin-bottom: 4px; }
.field { display: flex; flex-direction: column; gap: 2px; font-size: 0.78rem; color: #555; }
.field select, .field input { padding: 4px 6px; border: 1px solid #cbd5e1; border-radius: 4px; font-size: 0.82rem; background: #fff; }
.field-name { flex: 1 1 180px; min-width: 160px; }
.calc-name { padding: 5px 8px; border: 1px solid #cbd5e1; border-radius: 4px; font-size: 0.82rem; }

.rates-line { font-size: 0.75rem; color: #6b7280; display: flex; gap: 10px; flex-wrap: wrap; }
.docs-line { font-size: 0.78rem; color: #475569; display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
.doc-chip { padding: 2px 8px; border: 1px solid #cbd5e1; border-radius: 10px; background: #f8fafc; cursor: pointer; font-size: 0.74rem; color: #334155; }
.doc-chip:hover { background: #eef2ff; border-color: #93c5fd; }
.doc-chip.st-posted { background: #dcfce7; border-color: #86efac; color: #166534; }
.doc-chip.st-draft { background: #f1f5f9; }

.hint { color: #888; font-size: 0.85rem; padding: 8px 0; }
.error-msg { background: #fee; color: #c00; padding: 8px 12px; border-radius: 6px; font-size: 0.82rem; }
.warning-msg { background: #fff8e1; color: #8a6d3b; padding: 8px 12px; border-radius: 6px; border: 1px solid #f0c36d; font-size: 0.82rem; margin: 0; }
.notice-msg { background: #e8f5e9; color: #2e7d32; padding: 8px 12px; border-radius: 6px; font-size: 0.82rem; }

.table-wrap { overflow-x: auto; }
.price-table { width: 100%; border-collapse: collapse; font-size: 0.78rem; background: #fff; }
.price-table th, .price-table td { border: 1px solid #e5e7eb; padding: 4px 6px; text-align: left; vertical-align: middle; }
.price-table th { background: #f9fafb; font-weight: 600; white-space: nowrap; }
.price-table tr.no-price td { background: #fffaf0; }

.num-input { width: 100px; padding: 3px 5px; border: 1px solid #cbd5e1; border-radius: 4px; font-size: 0.78rem; text-align: right; }
.qty-input { width: 64px; }
.pct-input { width: 84px; }
.calc-cell { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
.ref-cell { color: #6b7280; text-align: right; white-space: nowrap; }
.supplier-cell { display: flex; flex-direction: column; gap: 2px; white-space: nowrap; }
.supplier-info { font-size: 0.7rem; color: #6b7280; }

.price-total { margin-top: 6px; text-align: right; font-size: 0.95rem; }
.positions-count { color: #6b7280; font-size: 0.8rem; margin-left: 6px; }

.btn-primary { padding: 6px 14px; background: #2563eb; color: #fff; border: none; border-radius: 5px; cursor: pointer; font-size: 0.82rem; }
.btn-primary:disabled { opacity: 0.6; cursor: not-allowed; }
.btn-secondary { padding: 6px 12px; background: #eee; color: #333; border: 1px solid #ccc; border-radius: 5px; cursor: pointer; font-size: 0.82rem; }
.btn-ghost { padding: 4px 8px; border: 1px solid #cbd5e1; border-radius: 5px; background: #f8fafc; color: #334155; cursor: pointer; font-size: 0.75rem; }
.btn-ghost:hover { background: #eef2ff; border-color: #93c5fd; }
.btn-small { padding: 4px 10px; font-size: 0.78rem; }

.modal-backdrop { position: fixed; inset: 0; background: rgba(0, 0, 0, .35); display: flex; align-items: center; justify-content: center; z-index: 60; }
.calc-modal { background: #fff; border-radius: 10px; width: min(560px, 94vw); max-height: 86vh; overflow-y: auto; }
.calc-modal-head { display: flex; justify-content: space-between; align-items: center; padding: 12px 16px; border-bottom: 1px solid #eee; }
.calc-modal-head h3 { margin: 0; font-size: 1rem; }
.modal-x { border: none; background: transparent; font-size: 1.1rem; cursor: pointer; color: #888; }
.calc-modal-body { padding: 14px 16px; display: flex; flex-direction: column; gap: 10px; }
.calc-item-name { font-size: 0.85rem; color: #333; }
.calc-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.calc-result { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; padding: 10px 12px; font-size: 0.82rem; display: flex; flex-direction: column; gap: 4px; }
.calc-final { margin-top: 4px; font-size: 0.9rem; }
.calc-actions { display: flex; gap: 8px; justify-content: flex-end; }
</style>
