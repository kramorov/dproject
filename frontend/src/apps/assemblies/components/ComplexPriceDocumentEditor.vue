<!-- Редактор комплексного документа установки цен: строки SKU × тип цены × валюта.
     «Записать» — сохранить черновик без проведения; «Провести» — записать цены в срез
     последних (PriceHistory); «Отменить проведение» — вернуть прошлые цены. -->
<template>
  <div class="modal-backdrop" @click.self="requestClose">
    <div class="doc-modal">
      <div class="doc-modal-head">
        <h3>
          📋 Документ установки цен
          <span v-if="doc" class="doc-code">{{ doc.code || '#' + doc.id }}</span>
          <span v-if="doc" class="doc-status" :class="'st-' + doc.status">{{ doc.status_label || doc.status }}</span>
        </h3>
        <button class="modal-x" @click="requestClose">✕</button>
      </div>

      <div class="doc-modal-body">
        <div v-if="loadError" class="error-msg">{{ loadError }}</div>
        <div v-if="actionError" class="error-msg">{{ actionError }}</div>
        <div v-if="notice" class="notice-msg">{{ notice }}</div>

        <div v-if="loading" class="hint">Загрузка документа...</div>
        <template v-else-if="doc">
          <div class="doc-header-grid">
            <label class="field">
              <span>Название</span>
              <input v-model="name" :disabled="!isDraft" />
            </label>
            <label class="field">
              <span>Дата документа</span>
              <input v-model="documentDate" type="date" :disabled="!isDraft" />
            </label>
            <label class="field field-wide">
              <span>Комментарий</span>
              <input v-model="description" :disabled="!isDraft" />
            </label>
          </div>

          <div v-if="doc.rates_date && rateCodes.length" class="rates-line">
            Курсы ЦБ на {{ doc.rates_date }}:
            <span v-for="r in rateCodes" :key="r.code">{{ r.code }} {{ r.value }}</span>
          </div>

          <div v-if="!items.length" class="hint">В документе нет строк — добавьте позиции ниже.</div>
          <div v-else class="table-wrap">
            <table class="doc-table">
              <thead>
                <tr>
                  <th>№</th>
                  <th>Артикул</th>
                  <th>Наименование</th>
                  <th>Тип цены</th>
                  <th>Валюта</th>
                  <th>Цена</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(item, idx) in items" :key="item._key">
                  <td>{{ idx + 1 }}</td>
                  <td><code>{{ item.sku_code }}</code></td>
                  <td>{{ item.sku_name }}</td>
                  <td>
                    <select v-model.number="item.price_variety_id" :disabled="!isDraft" class="cell-select">
                      <option v-for="v in doc.varieties" :key="v.id" :value="v.id">{{ v.name }}</option>
                    </select>
                  </td>
                  <td>
                    <select v-model.number="item.currency_id" :disabled="!isDraft" class="cell-select cur-select">
                      <option v-for="c in doc.currencies" :key="c.id" :value="c.id">{{ c.code }}</option>
                    </select>
                  </td>
                  <td>
                    <input
                      v-model.number="item.price"
                      type="number" step="0.01"
                      class="num-input"
                      :disabled="!isDraft"
                      @blur="normalizePrice(item)"
                    />
                  </td>
                  <td>
                    <button v-if="isDraft" class="btn-ghost btn-small" title="Удалить строку" @click="removeRow(idx)">✕</button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <div v-if="isDraft" class="add-row">
            <div class="search-wrap">
              <input
                v-model="skuQuery"
                class="sku-input"
                placeholder="Поиск SKU (код / название)..."
                @input="onSkuSearch"
              />
              <div v-if="skuResults.length" class="search-drop">
                <div
                  v-for="s in skuResults"
                  :key="s.id"
                  class="search-item"
                  @click="pickSku(s)"
                >{{ s.code }} — {{ s.name }}</div>
              </div>
            </div>
            <select v-model.number="newRow.price_variety_id" class="cell-select">
              <option v-for="v in doc.varieties" :key="v.id" :value="v.id">{{ v.name }}</option>
            </select>
            <select v-model.number="newRow.currency_id" class="cell-select cur-select">
              <option v-for="c in doc.currencies" :key="c.id" :value="c.id">{{ c.code }}</option>
            </select>
            <input v-model.number="newRow.price" type="number" step="0.01" class="num-input" placeholder="Цена" />
            <button class="btn-secondary btn-small" :disabled="!pickedSku" @click="addRow">+ Добавить</button>
          </div>
        </template>

        <div v-if="doc" class="doc-actions">
          <template v-if="isDraft">
            <button class="btn-secondary btn-small" :disabled="busy" @click="save">💾 Записать</button>
            <button class="btn-primary btn-small" :disabled="busy || !items.length" @click="post">
              {{ busy ? '...' : '✓ Провести' }}
            </button>
          </template>
          <template v-else-if="isPosted">
            <button class="btn-secondary btn-small" :disabled="busy" @click="unpost">↩ Отменить проведение</button>
          </template>
          <button v-if="!doc.is_deleted" class="btn-secondary btn-small" :disabled="busy" @click="removeDocument">🗑 Удалить</button>
          <button class="btn-secondary btn-small" @click="requestClose">Закрыть</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import priceApi from '@/apps/price-catalog/api'

const props = defineProps({
  docId: { type: Number, required: true },
  initialDoc: { type: Object, default: null },
})
const emit = defineEmits(['close', 'changed', 'deleted'])

const doc = ref(null)
const items = ref([])
const loading = ref(false)
const busy = ref(false)
const loadError = ref('')
const actionError = ref('')
const notice = ref('')

const name = ref('')
const documentDate = ref('')
const description = ref('')

let keySeq = 0
function nextKey() { keySeq += 1; return 'row-' + keySeq }

const isDraft = computed(() => doc.value?.status === 'draft')
const isPosted = computed(() => !!doc.value?.is_posted)

// Снимок сохранённого состояния для отслеживания несохранённых правок.
const baseline = ref('')
const dirty = computed(() => (
  !!doc.value && doc.value.status === 'draft' && snapshot() !== baseline.value
))

const rateCodes = computed(() => {
  const rates = doc.value?.rates || {}
  return Object.entries(rates)
    .filter(([code]) => code !== 'RUB')
    .map(([code, value]) => ({ code, value: Number(value) }))
})

function errText(e, fallback) {
  return e?.displayMessage || e?.response?.data?.error || fallback
}

function applyDoc(payload) {
  doc.value = payload
  name.value = payload.name || ''
  documentDate.value = payload.document_date || ''
  description.value = payload.description || ''
  items.value = (payload.items || []).map((it) => ({
    ...it,
    _key: nextKey(),
  }))
  newRow.price_variety_id = payload.default_price_variety_id
    || payload.varieties?.[0]?.id || null
  newRow.currency_id = payload.default_currency_id
    || payload.currencies?.[0]?.id || null
  baseline.value = snapshot()
}

function requestClose() {
  if (dirty.value && typeof window !== 'undefined') {
    if (!window.confirm('Есть несохранённые изменения документа — закрыть без сохранения?')) return
  }
  emit('close')
}

async function load() {
  loading.value = true
  loadError.value = ''
  actionError.value = ''
  notice.value = ''
  try {
    if (props.initialDoc && props.initialDoc.id === props.docId) {
      applyDoc(props.initialDoc)
    } else {
      const { data } = await priceApi.complexDocument(props.docId)
      applyDoc(data)
    }
  } catch (e) {
    loadError.value = errText(e, 'Не удалось загрузить документ')
  } finally {
    loading.value = false
  }
}

function payload() {
  return {
    name: name.value,
    document_date: documentDate.value,
    description: description.value,
    items: snapshotItems(),
  }
}

function snapshotItems() {
  return items.value
    .filter((it) => it.sku_id)
    .map((it) => ({
      sku_id: it.sku_id,
      price_variety_id: it.price_variety_id,
      currency_id: it.currency_id,
      price: toNumber(it.price),
      comment: it.comment || '',
    }))
}

function snapshot() {
  return JSON.stringify({
    name: name.value,
    document_date: documentDate.value,
    description: description.value,
    items: snapshotItems(),
  })
}

function toNumber(value) {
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

function normalizePrice(item) {
  const v = toNumber(item.price)
  item.price = v == null ? null : round2(v)
}

async function save() {
  actionError.value = ''
  notice.value = ''
  busy.value = true
  try {
    const { data } = await priceApi.saveComplexDocument(props.docId, payload())
    applyDoc(data)
    notice.value = 'Документ записан (черновик, цены в срез не попали)'
    emit('changed', data)
  } catch (e) {
    actionError.value = errText(e, 'Не удалось записать документ')
  } finally {
    busy.value = false
  }
}

async function post() {
  actionError.value = ''
  notice.value = ''
  busy.value = true
  try {
    const { data } = await priceApi.postComplexDocument(props.docId, payload())
    applyDoc(data)
    notice.value = 'Документ проведён: цены записаны в срез последних'
    emit('changed', data)
  } catch (e) {
    actionError.value = errText(e, 'Не удалось провести документ')
  } finally {
    busy.value = false
  }
}

async function unpost() {
  actionError.value = ''
  notice.value = ''
  busy.value = true
  try {
    const { data } = await priceApi.unpostComplexDocument(props.docId)
    applyDoc(data)
    notice.value = 'Проведение отменено, прошлые цены восстановлены'
    emit('changed', data)
  } catch (e) {
    actionError.value = errText(e, 'Не удалось отменить проведение')
  } finally {
    busy.value = false
  }
}

async function removeDocument() {
  if (typeof window !== 'undefined'
      && !window.confirm('Пометить документ установки цен на удаление?')) return
  actionError.value = ''
  notice.value = ''
  busy.value = true
  try {
    await priceApi.deleteComplexDocument(props.docId)
    emit('deleted', props.docId)
    emit('close')
  } catch (e) {
    actionError.value = errText(e, 'Не удалось удалить документ')
  } finally {
    busy.value = false
  }
}

// ── Добавление строки с поиском SKU ──
const skuQuery = ref('')
const skuResults = ref([])
const pickedSku = ref(null)
const newRow = reactive({ price_variety_id: null, currency_id: null, price: null })
let searchTimer = null

function onSkuSearch() {
  clearTimeout(searchTimer)
  const q = skuQuery.value.trim()
  if (!q) { skuResults.value = []; return }
  searchTimer = setTimeout(async () => {
    try {
      const { data } = await priceApi.complexSkuSearch(q)
      skuResults.value = data.results || []
    } catch {
      skuResults.value = []
    }
  }, 250)
}

function pickSku(sku) {
  pickedSku.value = sku
  skuQuery.value = `${sku.code} — ${sku.name}`
  skuResults.value = []
}

function addRow() {
  if (!pickedSku.value) return
  const price = toNumber(newRow.price)
  items.value.push({
    _key: nextKey(),
    sku_id: pickedSku.value.id,
    sku_code: pickedSku.value.code,
    sku_name: pickedSku.value.name,
    price_variety_id: newRow.price_variety_id,
    currency_id: newRow.currency_id,
    price: price == null ? null : round2(price),
    comment: '',
  })
  pickedSku.value = null
  skuQuery.value = ''
  newRow.price = null
}

function removeRow(idx) {
  items.value.splice(idx, 1)
}

watch(() => props.docId, () => { load() })
load()
</script>

<style scoped>
.modal-backdrop { position: fixed; inset: 0; background: rgba(0, 0, 0, .35); display: flex; align-items: center; justify-content: center; z-index: 70; }
.doc-modal { background: #fff; border-radius: 10px; width: min(980px, 96vw); max-height: 90vh; display: flex; flex-direction: column; }
.doc-modal-head { display: flex; justify-content: space-between; align-items: center; padding: 12px 16px; border-bottom: 1px solid #eee; }
.doc-modal-head h3 { margin: 0; font-size: 1rem; display: flex; align-items: center; gap: 8px; }
.doc-code { font-family: monospace; font-size: .8rem; color: #64748b; background: #f1f5f9; padding: 1px 6px; border-radius: 4px; }
.doc-status { font-size: .72rem; padding: 1px 8px; border-radius: 10px; }
.st-draft { background: #e2e8f0; color: #475569; }
.st-posted { background: #dcfce7; color: #166534; }
.doc-modal-body { padding: 14px 16px; display: flex; flex-direction: column; gap: 10px; overflow-y: auto; }
.doc-header-grid { display: grid; grid-template-columns: 2fr 1fr; gap: 10px; }
.field-wide { grid-column: 1 / -1; }
.field { display: flex; flex-direction: column; gap: 2px; font-size: .78rem; color: #555; }
.field input { padding: 4px 6px; border: 1px solid #cbd5e1; border-radius: 4px; font-size: .82rem; }
.rates-line { font-size: .75rem; color: #6b7280; display: flex; gap: 10px; flex-wrap: wrap; }
.hint { color: #888; font-size: .85rem; padding: 8px 0; }
.error-msg { background: #fee; color: #c00; padding: 8px 12px; border-radius: 6px; font-size: .82rem; }
.notice-msg { background: #e8f5e9; color: #2e7d32; padding: 8px 12px; border-radius: 6px; font-size: .82rem; }
.table-wrap { overflow-x: auto; max-height: 42vh; overflow-y: auto; }
.doc-table { width: 100%; border-collapse: collapse; font-size: .78rem; }
.doc-table th, .doc-table td { border: 1px solid #e5e7eb; padding: 4px 6px; text-align: left; vertical-align: middle; }
.doc-table th { background: #f9fafb; font-weight: 600; white-space: nowrap; position: sticky; top: 0; }
.num-input { width: 110px; padding: 3px 5px; border: 1px solid #cbd5e1; border-radius: 4px; font-size: .78rem; text-align: right; }
.cell-select { padding: 3px 4px; border: 1px solid #cbd5e1; border-radius: 4px; font-size: .78rem; background: #fff; }
.cur-select { width: 72px; }
.add-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: flex-start; }
.search-wrap { position: relative; flex: 1 1 240px; min-width: 200px; }
.sku-input { width: 100%; padding: 4px 6px; border: 1px solid #cbd5e1; border-radius: 4px; font-size: .82rem; box-sizing: border-box; }
.search-drop { position: absolute; top: 100%; left: 0; right: 0; background: #fff; border: 1px solid #cbd5e1; border-radius: 4px; max-height: 180px; overflow-y: auto; z-index: 5; }
.search-item { padding: 4px 8px; cursor: pointer; font-size: .78rem; }
.search-item:hover { background: #eff6ff; }
.doc-actions { display: flex; justify-content: flex-end; gap: 8px; padding-top: 6px; border-top: 1px solid #eee; }
.btn-primary { padding: 6px 14px; background: #2563eb; color: #fff; border: none; border-radius: 5px; cursor: pointer; font-size: .82rem; }
.btn-primary:disabled { opacity: .6; cursor: not-allowed; }
.btn-secondary { padding: 6px 12px; background: #eee; color: #333; border: 1px solid #ccc; border-radius: 5px; cursor: pointer; font-size: .82rem; }
.btn-secondary:disabled { opacity: .6; cursor: not-allowed; }
.btn-ghost { padding: 4px 8px; border: 1px solid #cbd5e1; border-radius: 5px; background: #f8fafc; color: #334155; cursor: pointer; font-size: .75rem; }
.btn-small { padding: 4px 10px; font-size: .78rem; }
.modal-x { border: none; background: transparent; font-size: 1.1rem; cursor: pointer; color: #888; }
</style>
