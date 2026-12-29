<!-- Панель «Расчет цены» сборки: «Калькуляция цены».
     Редактируемая таблица (SKU и текстовые строки), скидки/наценки, валюта КП,
     калькулятор поставщика, ручные курсы с пересчётом кросс-курсов,
     комментарий и «Цена для КП». -->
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
          <span>Сохранённая калькуляция</span>
          <select v-model="selectedCalcId" @change="onCalcSelect">
            <option :value="null">— Новая калькуляция —</option>
            <option v-for="c in data.calculations" :key="c.id" :value="c.id">
              {{ c.name }}<template v-if="c.document_date"> от {{ c.document_date }}</template> · {{ c.currency_code }} · {{ c.items_count }} поз.
            </option>
          </select>
        </label>
        <label class="field field-name">
          <span>Название калькуляции</span>
          <input v-model="calcName" class="calc-name" placeholder="Например, КП для заказчика" />
        </label>
        <label class="field">
          <span>Дата калькуляции</span>
          <input v-model="documentDate" type="date" class="date-input" />
        </label>
        <button class="btn-primary btn-small" :disabled="saving" @click="saveCalculation">
          {{ saving ? 'Сохранение...' : '💾 Сохранить калькуляцию' }}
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

      <label class="comment-field">
        <span>Комментарий к формированию цены</span>
        <textarea
          v-model="calcComment"
          rows="2"
          class="comment-input"
          placeholder="Например: заложен курс доллара 85, скидка партнёрская..."
        ></textarea>
      </label>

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

      <div v-if="rateCodes.length" class="rates-block">
        <div class="rates-line">
          <strong>Курсы<span v-if="data.rates_date"> на {{ data.rates_date }}</span> (₽ за 1 ед.):</strong>
          <label v-for="code in rateCodes" :key="code" class="rate-field">
            <span>{{ code }}</span>
            <input
              v-model.number="ratesState[code]"
              type="number" step="0.0001" min="0"
              class="rate-input"
              @focus="onRateFocus(code)"
              @change="onRateChange(code)"
            />
          </label>
          <span v-if="ratesAreManual" class="manual-badge">ручные</span>
          <button
            v-if="ratesAreManual"
            class="btn-ghost btn-small"
            @click="resetRates"
          >Сбросить к ЦБ</button>
        </div>
        <div class="rates-hint">
          При изменении курса одной валюты кросс-курсы остальных пересчитываются пропорционально.
        </div>
      </div>

      <div v-if="actionError" class="error-msg">{{ actionError }}</div>
      <div v-if="notice" class="notice-msg">{{ notice }}</div>

      <div v-if="!items.length" class="hint">В сборке нет выбранных позиций — добавьте строку ниже.</div>
      <template v-else>
        <p v-if="noPriceCount" class="warning-msg">
          У {{ noPriceCount }} позиций нет цены — укажите цену вручную или через калькулятор.
        </p>
        <div class="table-wrap">
          <table class="price-table">
            <thead>
              <tr>
                <th>№</th>
                <th>Артикул</th>
                <th>Наименование</th>
                <th>Кол-во</th>
                <th>Цена из БД</th>
                <th>Цена без скидки, {{ data.currency_symbol }}</th>
                <th>Скидка/наценка, %</th>
                <th>Цена, {{ data.currency_symbol }}</th>
                <th>Сумма, {{ data.currency_symbol }}</th>
                <th>Срок изготовления</th>
                <th>Калькулятор</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              <template v-for="(item, idx) in items" :key="item._key">
              <tr
                :class="{ 'no-price': toNum(item.price_no_discount) == null, 'manual-row': item.is_manual }"
              >
                <td>{{ idx + 1 }}</td>
                <td>
                  <code v-if="item.kind !== 'text'">{{ item.code }}</code>
                  <input v-else v-model="item.code" class="text-code-input" placeholder="Артикул" @input="markDirty" />
                </td>
                <td>
                  <span v-if="item.kind !== 'text'">{{ item.name }}</span>
                  <input v-else v-model="item.name" class="text-name-input" placeholder="Наименование" @input="markDirty" />
                  <span v-if="item.is_manual" class="manual-badge" title="Строка добавлена вручную">ручная</span>
                </td>
                <td>
                  <input
                    v-model.number="item.quantity"
                    type="number" min="0" step="1"
                    class="num-input qty-input"
                    @input="markDirty"
                    @blur="normalizeQuantity(item)"
                  />
                </td>
                <td class="ref-cell">
                  <template v-if="item.kind !== 'text' && toNum(item.base_price) != null">
                    {{ fmt(item.base_price) }} {{ item.base_currency_code || '' }}
                    <div v-if="item.base_price_rub != null" class="base-rub">{{ fmt(item.base_price_rub) }} ₽</div>
                  </template>
                  <template v-else>—</template>
                </td>
                <td>
                  <input
                    v-model.number="item.price_no_discount"
                    type="number" step="0.01"
                    class="num-input"
                    :placeholder="toNum(item.price_no_discount) == null ? 'нет цены' : ''"
                    @input="onPriceInput(item)"
                    @blur="normalizeMoney(item)"
                  />
                  <div class="source-line">{{ sourceLabel(item) }}</div>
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
                <td class="lead-cell">
                  <input
                    v-model.number="item.lead_time_value"
                    type="number" min="0" max="9999" step="1"
                    class="num-input lead-input"
                    :placeholder="item.lead_time_value === 0 ? 'в наличии' : ''"
                    @input="markDirty"
                    @blur="normalizeLeadTime(item)"
                  />
                  <select v-model="item.lead_time_unit" class="lead-unit" @change="markDirty">
                    <option value="calendar">календ. дн.</option>
                    <option value="working">раб. дн.</option>
                  </select>
                </td>
                <td class="supplier-cell">
                  <span v-if="item.supplier_price != null" class="supplier-info">
                    {{ fmt(item.supplier_price) }} {{ item.supplier_currency_code || '' }}<template v-if="item.markup_pct != null"> +{{ item.markup_pct }}%</template>
                  </span>
                  <button class="btn-ghost btn-small" @click="openCalculator(idx)">🧮 Калькулятор</button>
                </td>
                <td>
                  <button
                    v-if="item.is_manual"
                    class="btn-ghost btn-small"
                    title="Удалить ручную строку"
                    @click="removeRow(idx)"
                  >✕</button>
                </td>
              </tr>
              <tr class="quotation-flags-row">
                <td :colspan="12">
                  <span class="qp-flags-label">Для КП:</span>
                  <label class="qp-flag">
                    <input v-model="item.hide_in_quotation" type="checkbox" @change="markDirty" />
                    <span>Не выводить в КП</span>
                  </label>
                  <label class="qp-flag">
                    <input v-model="item.hide_article_in_quotation" type="checkbox" @change="markDirty" />
                    <span>Не показывать в КП артикул</span>
                  </label>
                  <label class="qp-flag">
                    <input v-model="item.hide_brand_in_quotation" type="checkbox" @change="markDirty" />
                    <span>Не показывать в КП бренд</span>
                  </label>
                </td>
              </tr>
              </template>
            </tbody>
          </table>
        </div>
        <div class="price-total">
          Итого расчётное: <strong>{{ fmt(total) }} {{ data.currency_symbol }}</strong>
          <span class="positions-count">· позиций: {{ items.length }}</span>
          <label class="quote-field">
            <span>Цена для КП, {{ data.currency_symbol }}</span>
            <input
              v-model.number="quotePrice"
              type="number" step="0.01" min="0" max="99999999999999.99"
              class="num-input"
              :placeholder="fmt(total)"
              @input="markDirty"
              @blur="normalizeQuotePrice"
            />
          </label>
          <span class="quote-effective">
            = <strong>{{ fmt(quoteEffective) }} {{ data.currency_symbol }}</strong>
            <template v-if="quotePrice == null"> (по итогу)</template>
          </span>
        </div>
      </template>

      <div class="add-rows">
        <div class="add-row">
          <div class="search-wrap">
            <input
              v-model="skuQuery"
              class="sku-input"
              placeholder="Добавить SKU: поиск по коду / названию..."
              @input="onSkuSearch"
            />
            <div v-if="skuResults.length" class="search-drop">
              <div
                v-for="s in skuResults"
                :key="s.id"
                class="search-item"
                @click="addSkuRow(s)"
              >
                <code>{{ s.code }}</code> — {{ s.name }}
                <span v-if="s.base_price != null" class="search-price">{{ fmt(s.base_price) }} {{ s.base_currency_code || '' }}</span>
              </div>
            </div>
          </div>
        </div>
        <div class="add-row add-text-row">
          <input v-model="newText.code" class="text-code-input" placeholder="Артикул (необяз.)" />
          <input v-model="newText.name" class="text-name-input" placeholder="Текстовая строка: наименование / услуга" />
          <input v-model.number="newText.quantity" type="number" min="0" step="1" class="num-input qty-input" placeholder="Кол-во" />
          <input v-model.number="newText.price" type="number" step="0.01" class="num-input" placeholder="Цена" />
          <button class="btn-secondary btn-small" :disabled="!newText.name.trim()" @click="addTextRow">
            + Добавить текстовую строку
          </button>
        </div>
      </div>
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
          <div class="hint">
            Значения калькулятора сохраняются вместе со строкой. При изменении курсов цена
            пересчитается из себестоимости автоматически.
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
const documentDate = ref('')
const calcComment = ref('')
const quotePrice = ref(null)

// Действующие курсы калькуляции (редактируемые).
const ratesState = reactive({})
const rateFocus = reactive({})

const calc = reactive({ open: false, index: -1 })
const calcForm = reactive({ supplier_price: null, supplier_currency_id: null, markup_pct: null })

// Комплексный документ установки цен: редактор и список по сборке.
const docEditor = reactive({ open: false, docId: null, initialDoc: null })
const documents = ref([])

// Добавление строк.
const skuQuery = ref('')
const skuResults = ref([])
const newText = reactive({ code: '', name: '', quantity: 1, price: null })
let searchTimer = null
let keySeq = 0
function nextKey() { keySeq += 1; return 'row-' + keySeq }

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
function round6(x) { return roundHalfUp(x, 6) }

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

const quoteEffective = computed(() => {
  const q = toNum(quotePrice.value)
  return q == null ? total.value : round2(q)
})

const noPriceCount = computed(() => items.value.filter(
  (it) => toNum(it.price_no_discount) == null
).length)

const rateCodes = computed(() => (
  Object.keys(ratesState).filter((code) => code !== 'RUB').sort()
))

const ratesAreManual = computed(() => {
  const cb = data.value?.cb_rates || {}
  for (const code of rateCodes.value) {
    const a = toNum(ratesState[code])
    const b = toNum(cb[code])
    if (a == null || b == null || Math.abs(a - b) > 0.000001) return true
  }
  return false
})

function currencyById(id) {
  return (data.value?.currencies || []).find((c) => c.id === id) || null
}
function currencyCode(id) {
  return currencyById(id)?.code || 'RUB'
}
const targetCurrencyCode = computed(() => currencyCode(currencyId.value))

// ── Курсы и пересчёт ───────────────────────────────────────────────────────

function setRates(rates) {
  for (const key of Object.keys(ratesState)) delete ratesState[key]
  for (const [code, value] of Object.entries(rates || {})) {
    ratesState[code] = Number(value)
  }
}

function convertAmount(amount, fromCode, toCode, rates) {
  if (amount == null) return null
  const from = (fromCode || 'RUB').toUpperCase()
  const to = (toCode || 'RUB').toUpperCase()
  if (from === to) return amount
  const rf = from === 'RUB' ? 1 : Number(rates[from])
  const rt = to === 'RUB' ? 1 : Number(rates[to])
  if (!rf || !rt) return null
  return amount * rf / rt
}

function computeCalculator(supplierPrice, supplierCode, targetCode, markupPct, rates) {
  const rSup = supplierCode === 'RUB' ? 1 : Number(rates[supplierCode])
  const rTgt = targetCode === 'RUB' ? 1 : Number(rates[targetCode])
  if (!rSup || !rTgt) return null
  const markup = toNum(markupPct) ?? 0
  const costRub = supplierPrice * rSup
  const withMarkupRub = costRub * (1 + markup / 100)
  return {
    costRub: round2(costRub),
    withMarkupRub: round2(withMarkupRub),
    result: round2(withMarkupRub / rTgt),
    rSup,
    rTgt,
  }
}

function recalcAllRows() {
  const target = targetCurrencyCode.value
  for (const it of items.value) {
    if (it.kind === 'text') continue
    if (it.price_source === 'db' && toNum(it.base_price) != null) {
      const baseCode = it.base_currency_code || 'RUB'
      const conv = convertAmount(toNum(it.base_price), baseCode, target, ratesState)
      if (conv != null) it.price_no_discount = round2(conv)
      const rub = convertAmount(toNum(it.base_price), baseCode, 'RUB', ratesState)
      if (rub != null) it.base_price_rub = round2(rub)
    } else if (it.price_source === 'calculator' && toNum(it.supplier_price) != null) {
      const res = computeCalculator(
        toNum(it.supplier_price),
        currencyCode(it.supplier_currency_id),
        target,
        it.markup_pct,
        ratesState,
      )
      if (res) it.price_no_discount = res.result
    }
  }
}

function onRateFocus(code) {
  rateFocus[code] = ratesState[code]
}

function onRateChange(code) {
  const oldRate = toNum(rateFocus[code])
  const newRate = toNum(ratesState[code])
  if (newRate == null || newRate <= 0) {
    ratesState[code] = oldRate
    return
  }
  if (oldRate && oldRate > 0 && newRate !== oldRate) {
    const factor = newRate / oldRate
    for (const cur of Object.keys(ratesState)) {
      if (cur === 'RUB' || cur === code) continue
      ratesState[cur] = round6(Number(ratesState[cur]) * factor)
    }
  }
  ratesState[code] = round6(newRate)
  recalcAllRows()
  dirty.value = true
}

function resetRates() {
  setRates(data.value?.cb_rates || {})
  recalcAllRows()
  dirty.value = true
}

// ── Источник цены ──────────────────────────────────────────────────────────

function sourceLabel(item) {
  if (item.kind === 'text') return 'текстовая строка'
  if (item.price_source === 'db') return 'из БД'
  if (item.price_source === 'calculator') return 'калькулятор'
  return 'вручную'
}

function onPriceInput(item) {
  item.price_source = 'manual'
  markDirty()
}

function normalizeQuantity(item) {
  const q = toNum(item.quantity)
  item.quantity = q == null || q < 0 ? 0 : Math.trunc(q)
}
function normalizeLeadTime(item) {
  const v = toNum(item.lead_time_value)
  if (v == null) { item.lead_time_value = null; return }
  item.lead_time_value = Math.max(0, Math.min(9999, Math.trunc(v)))
}
function normalizeMoney(item) {
  const v = toNum(item.price_no_discount)
  item.price_no_discount = v == null ? null : round2(v)
}
function normalizePct(item) {
  item.discount_pct = round3(clampPct(item.discount_pct))
}
function normalizeQuotePrice() {
  const v = toNum(quotePrice.value)
  quotePrice.value = v == null ? null : round2(Math.max(0, v))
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

function normalizeItem(it) {
  const kind = it.kind || (it.sku_id ? 'sku' : 'text')
  return {
    ...it,
    _key: nextKey(),
    kind,
    is_manual: !!it.is_manual,
    price_source: it.price_source || 'manual',
    discount_pct: it.discount_pct ?? 0,
    quantity: it.quantity ?? 1,
    lead_time_value: it.lead_time_value ?? null,
    lead_time_unit: it.lead_time_unit || 'calendar',
    hide_in_quotation: !!it.hide_in_quotation,
    hide_article_in_quotation: !!it.hide_article_in_quotation,
    hide_brand_in_quotation: !!it.hide_brand_in_quotation,
  }
}

function applyData(payload) {
  data.value = payload
  items.value = (payload.items || []).map(normalizeItem)
  currencyId.value = payload.currency_id
  varietyId.value = payload.price_variety_id
  selectedCalcId.value = payload.calculation_id ?? null
  calcName.value = payload.name || ''
  documentDate.value = payload.document_date || ''
  calcComment.value = payload.comment || ''
  quotePrice.value = payload.quote_price ?? null
  setRates(payload.rates || {})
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
    currencyId.value = data.value?.currency_id
    varietyId.value = data.value?.price_variety_id
    return
  }
  selectedCalcId.value = null
  load({ currency_id: currencyId.value, price_variety_id: varietyId.value })
}

function onCalcSelect() {
  if (!confirmDiscard('Смена калькуляции сбросит несохранённые правки — продолжить?')) {
    selectedCalcId.value = data.value?.calculation_id ?? null
    return
  }
  if (selectedCalcId.value) load({ calculation_id: selectedCalcId.value })
  else load({ currency_id: currencyId.value, price_variety_id: varietyId.value })
}

// ── Добавление / удаление строк ────────────────────────────────────────────

function onSkuSearch() {
  clearTimeout(searchTimer)
  const q = skuQuery.value.trim()
  if (!q) { skuResults.value = []; return }
  searchTimer = setTimeout(async () => {
    try {
      const params = {
        q,
        currency_id: currencyId.value,
        price_variety_id: varietyId.value,
      }
      // Справочная цена считается по курсам калькуляции, если она сохранена.
      const calcId = data.value?.calculation_id
      if (calcId) params.calculation_id = calcId
      const { data: res } = await assembliesApi.priceSkuSearch(props.assemblyId, params)
      skuResults.value = res.results || []
    } catch {
      skuResults.value = []
    }
  }, 250)
}

function addSkuRow(sku) {
  const target = targetCurrencyCode.value
  const basePrice = toNum(sku.base_price)
  const baseCode = sku.base_currency_code || 'RUB'
  let pnd = null
  if (basePrice != null) {
    const conv = convertAmount(basePrice, baseCode, target, ratesState)
    pnd = conv == null ? null : round2(conv)
  }
  const rub = basePrice != null ? convertAmount(basePrice, baseCode, 'RUB', ratesState) : null
  items.value.push({
    _key: nextKey(),
    kind: 'sku',
    is_manual: true,
    sku_id: sku.id,
    code: sku.code,
    name: sku.name,
    path: '',
    quantity: 1,
    base_price: basePrice,
    base_currency_id: sku.base_currency_id ?? null,
    base_currency_code: baseCode,
    base_price_rub: rub == null ? null : round2(rub),
    price_no_discount: pnd,
    price_source: basePrice != null ? 'db' : 'manual',
    discount_pct: 0,
    supplier_price: null,
    supplier_currency_id: null,
    supplier_currency_code: null,
    markup_pct: null,
    lead_time_value: null,
    lead_time_unit: 'calendar',
    hide_in_quotation: false,
    hide_article_in_quotation: false,
    hide_brand_in_quotation: false,
  })
  skuQuery.value = ''
  skuResults.value = []
  markDirty()
}

function addTextRow() {
  const name = newText.name.trim()
  if (!name) return
  const price = toNum(newText.price)
  items.value.push({
    _key: nextKey(),
    kind: 'text',
    is_manual: true,
    sku_id: null,
    code: (newText.code || '').trim(),
    name,
    path: '',
    quantity: Math.max(0, Math.trunc(toNum(newText.quantity) ?? 1)),
    base_price: null,
    base_currency_id: null,
    base_currency_code: null,
    base_price_rub: null,
    price_no_discount: price == null ? null : round2(price),
    price_source: 'manual',
    discount_pct: 0,
    supplier_price: null,
    supplier_currency_id: null,
    supplier_currency_code: null,
    markup_pct: null,
    lead_time_value: null,
    lead_time_unit: 'calendar',
    hide_in_quotation: false,
    hide_article_in_quotation: false,
    hide_brand_in_quotation: false,
  })
  newText.code = ''
  newText.name = ''
  newText.quantity = 1
  newText.price = null
  markDirty()
}

function removeRow(idx) {
  const item = items.value[idx]
  if (!item || !item.is_manual) return
  items.value.splice(idx, 1)
  markDirty()
}

// ── Сохранение ─────────────────────────────────────────────────────────────

function buildRatesPayload() {
  const out = {}
  for (const code of Object.keys(ratesState)) {
    if (code === 'RUB') continue
    const v = toNum(ratesState[code])
    if (v != null && v > 0) out[code] = v
  }
  return out
}

function buildItemsPayload() {
  return items.value.map((it) => ({
    kind: it.kind,
    is_manual: !!it.is_manual,
    sku_id: it.sku_id || null,
    code: it.code || '',
    name: it.name || '',
    path: it.path || '',
    quantity: Math.max(0, Math.trunc(toNum(it.quantity) ?? 0)),
    base_price: toNum(it.base_price),
    base_currency_id: it.base_currency_id || null,
    base_price_rub: toNum(it.base_price_rub),
    price_no_discount: toNum(it.price_no_discount),
    price_source: it.price_source || 'manual',
    discount_pct: round3(clampPct(it.discount_pct)),
    supplier_price: toNum(it.supplier_price),
    supplier_currency_id: it.supplier_currency_id || null,
    markup_pct: toNum(it.markup_pct),
    lead_time_value: toNum(it.lead_time_value),
    lead_time_unit: it.lead_time_unit || 'calendar',
    hide_in_quotation: !!it.hide_in_quotation,
    hide_article_in_quotation: !!it.hide_article_in_quotation,
    hide_brand_in_quotation: !!it.hide_brand_in_quotation,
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
      document_date: documentDate.value || null,
      comment: calcComment.value,
      currency_id: currencyId.value,
      price_variety_id: varietyId.value,
      quote_price: toNum(quotePrice.value),
      items: buildItemsPayload(),
    }
    // Ручные курсы отправляем, если они отличаются от снимка ЦБ или сбрасываем
    // ручные к ЦБ. Если поменялась дата калькуляции без ручных курсов —
    // не шлём: бэкенд подтянет курсы ЦБ на новую дату.
    const dateChanged = documentDate.value !== (data.value?.document_date || '')
    if (ratesAreManual.value || (data.value?.rates_manual && !dateChanged)) {
      payload.rates = buildRatesPayload()
    }
    const { data: saved } = await assembliesApi.savePriceCalculation(props.assemblyId, payload)
    applyData(saved)
    notice.value = `Калькуляция сохранена (#${saved.calculation_id})`
    return true
  } catch (e) {
    actionError.value = errText(e, 'Не удалось сохранить калькуляцию')
    return false
  } finally {
    saving.value = false
  }
}

async function deleteCalculation() {
  const id = data.value?.calculation_id
  if (!id) return
  if (typeof window !== 'undefined' && !window.confirm('Удалить сохранённую калькуляцию?')) return
  actionError.value = ''
  notice.value = ''
  deleting.value = true
  try {
    await assembliesApi.deletePriceCalculation(props.assemblyId, { calculation_id: id })
    selectedCalcId.value = null
    await load({ currency_id: currencyId.value, price_variety_id: varietyId.value })
    notice.value = 'Калькуляция удалена'
  } catch (e) {
    actionError.value = errText(e, 'Не удалось удалить калькуляцию')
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
    // Документ строится из сохранённой калькуляции — сначала сохраняем.
    if (dirty.value || !data.value?.calculation_id) {
      const ok = await saveCalculation()
      if (!ok) return
    }
    const payload = {
      calculation_id: data.value.calculation_id,
      document_date: documentDate.value || undefined,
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
  // После проведения/отмены перечитываем сохранённую калькуляцию (её снимок
  // не перезаписывается ценами из БД), если нет несохранённых правок.
  if (!dirty.value && selectedCalcId.value) reload()
}

// ── Калькулятор ────────────────────────────────────────────────────────────

const calcItem = computed(() => (
  calc.index >= 0 && items.value[calc.index] ? items.value[calc.index] : {}
))

const calcResult = computed(() => {
  const supplierPrice = toNum(calcForm.supplier_price)
  if (supplierPrice == null) return null
  const supCode = currencyCode(calcForm.supplier_currency_id)
  const targetCode = targetCurrencyCode.value
  const res = computeCalculator(
    supplierPrice, supCode, targetCode, calcForm.markup_pct, ratesState,
  )
  if (!res) return null
  return { ...res, supCode, targetCode }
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
  item.price_source = 'calculator'
  dirty.value = true
  calc.open = false
}

onMounted(() => { load(); loadDocuments() })
watch(() => props.assemblyId, (id) => { if (id) { load(); loadDocuments() } })
watch(calcName, (v) => {
  if (data.value && v !== (data.value.name || '')) dirty.value = true
})
watch(calcComment, (v) => {
  if (data.value && v !== (data.value.comment || '')) dirty.value = true
})
watch(documentDate, (v) => {
  if (data.value && v !== (data.value.document_date || '')) dirty.value = true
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
.date-input { padding: 4px 6px; border: 1px solid #cbd5e1; border-radius: 4px; font-size: 0.82rem; }

.comment-field { display: flex; flex-direction: column; gap: 2px; font-size: 0.78rem; color: #555; }
.comment-input { width: 100%; box-sizing: border-box; padding: 6px 8px; border: 1px solid #cbd5e1; border-radius: 4px; font-size: 0.82rem; font-family: inherit; resize: vertical; }

.rates-block { display: flex; flex-direction: column; gap: 2px; }
.rates-line { font-size: 0.8rem; color: #334155; display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
.rates-hint { font-size: 0.72rem; color: #6b7280; }
.rate-field { display: inline-flex; align-items: center; gap: 4px; }
.rate-input { width: 90px; padding: 2px 4px; border: 1px solid #cbd5e1; border-radius: 4px; font-size: 0.78rem; text-align: right; }
.manual-badge { display: inline-block; margin-left: 4px; padding: 0 5px; border-radius: 8px; background: #fef3c7; color: #92400e; font-size: 0.68rem; }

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
.price-table tr.manual-row td:first-child { box-shadow: inset 3px 0 0 #93c5fd; }

.num-input { width: 100px; padding: 3px 5px; border: 1px solid #cbd5e1; border-radius: 4px; font-size: 0.78rem; text-align: right; }
.qty-input { width: 64px; }
.pct-input { width: 84px; }
.text-code-input { width: 110px; padding: 3px 5px; border: 1px solid #cbd5e1; border-radius: 4px; font-size: 0.78rem; }
.text-name-input { width: 260px; padding: 3px 5px; border: 1px solid #cbd5e1; border-radius: 4px; font-size: 0.78rem; }
.calc-cell { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
.ref-cell { color: #6b7280; text-align: right; white-space: nowrap; }
.base-rub { font-size: 0.7rem; color: #9ca3af; }
.source-line { font-size: 0.68rem; color: #6b7280; text-align: right; }
.supplier-cell { display: flex; flex-direction: column; gap: 2px; white-space: nowrap; }
.lead-cell { white-space: nowrap; }
.lead-input { width: 64px; }
.lead-unit { padding: 2px 3px; border: 1px solid #cbd5e1; border-radius: 4px; font-size: 0.72rem; margin-left: 2px; }
.hide-cell { text-align: center; }
.quotation-flags-row td { background: #f8fafc; padding: 3px 8px; font-size: 0.72rem; color: #475569; border-top: none; }
.qp-flags-label { font-weight: 600; margin-right: 10px; }
.qp-flag { display: inline-flex; align-items: center; gap: 4px; margin-right: 12px; cursor: pointer; }
.supplier-info { font-size: 0.7rem; color: #6b7280; }

.price-total { margin-top: 6px; display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 10px; font-size: 0.95rem; }
.positions-count { color: #6b7280; font-size: 0.8rem; }
.quote-field { display: inline-flex; align-items: center; gap: 6px; font-size: 0.82rem; color: #334155; }
.quote-effective { font-size: 0.88rem; }

.add-rows { display: flex; flex-direction: column; gap: 6px; margin-top: 8px; padding-top: 8px; border-top: 1px dashed #e5e7eb; }
.add-row { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.search-wrap { position: relative; flex: 1 1 320px; min-width: 240px; }
.sku-input { width: 100%; box-sizing: border-box; padding: 4px 6px; border: 1px solid #cbd5e1; border-radius: 4px; font-size: 0.82rem; }
.search-drop { position: absolute; top: 100%; left: 0; right: 0; background: #fff; border: 1px solid #cbd5e1; border-radius: 4px; max-height: 220px; overflow-y: auto; z-index: 10; box-shadow: 0 4px 12px rgba(0,0,0,.1); }
.search-item { padding: 5px 8px; cursor: pointer; font-size: 0.78rem; display: flex; gap: 6px; align-items: baseline; }
.search-item:hover { background: #eff6ff; }
.search-price { margin-left: auto; color: #6b7280; font-size: 0.72rem; white-space: nowrap; }

.btn-primary { padding: 6px 14px; background: #2563eb; color: #fff; border: none; border-radius: 5px; cursor: pointer; font-size: 0.82rem; }
.btn-primary:disabled { opacity: 0.6; cursor: not-allowed; }
.btn-secondary { padding: 6px 12px; background: #eee; color: #333; border: 1px solid #ccc; border-radius: 5px; cursor: pointer; font-size: 0.82rem; }
.btn-secondary:disabled { opacity: 0.6; cursor: not-allowed; }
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
