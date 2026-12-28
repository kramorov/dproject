<!-- Предпросмотр КП (для отладки вместо .docx): попап с окном настройки вида КП.
     Закрывается ТОЛЬКО по кнопкам (клик вне области не закрывает).
     Опции — чек-боксы: таблица состава, срок изготовления, анализ соответствия,
     описание компонентов, не выводить артикул, спецификация, пакет сертификатов. -->
<template>
  <div class="modal-backdrop">
    <div class="qp-modal">
      <div class="qp-head">
        <h3>
          📄 Предпросмотр КП
          <span v-if="preview" class="qp-number">{{ preview.number }} от {{ preview.date }} (предварительный номер)</span>
        </h3>
        <button class="modal-x" title="Закрыть" @click="close">✕</button>
      </div>

      <div class="qp-body">
        <div class="qp-settings">
          <div class="qp-settings-title">Настройки вида КП</div>
          <label v-for="opt in optionsList" :key="opt.key" class="qp-check">
            <input v-model="options[opt.key]" type="checkbox" />
            <span>{{ opt.label }}</span>
          </label>
          <p v-if="options.lead_time" class="qp-note">
            Общий срок изготовления (максимум по строкам) выводится всегда
            в календарных днях.
          </p>
        </div>

        <div class="qp-content">
          <div v-if="loading" class="hint">Формирование предпросмотра...</div>
          <div v-else-if="error" class="error-msg">{{ error }}</div>
          <template v-else-if="preview">
            <div class="qp-meta">
              <strong>{{ preview.assembly_name }}</strong>
              <span v-if="preview.calculation_id" class="qp-badge">калькуляция #{{ preview.calculation_id }}</span>
              <span v-if="preview.comment" class="qp-comment">{{ preview.comment }}</span>
            </div>

            <!-- Таблица состава -->
            <section v-if="options.table_composition && preview.table" class="qp-section">
              <h4>Таблица состава</h4>
              <table class="qp-table">
                <thead>
                  <tr>
                    <th v-for="h in preview.table.headers" :key="h">{{ h }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in preview.table.rows" :key="row.n">
                    <td>{{ row.n }}</td>
                    <td>
                      <code v-if="row.article">{{ row.article }}</code>
                      <span v-else-if="row.hide_article" class="qp-hidden">скрыт</span>
                      <span v-else>—</span>
                    </td>
                    <td>{{ row.description }}</td>
                    <td class="qp-num">{{ row.qty }}</td>
                    <td v-if="options.lead_time">{{ row.lead_time || '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </section>

            <!-- Общий срок изготовления -->
            <section v-if="preview.lead_time_total_days != null" class="qp-section qp-lead-total">
              <h4>Срок изготовления</h4>
              <div>Общий срок изготовления: <strong>{{ preview.lead_time_total_label }}</strong></div>
            </section>

            <!-- Анализ соответствия -->
            <section v-if="options.compliance && preview.compliance" class="qp-section">
              <h4>Анализ соответствия</h4>
              <p v-if="!preview.compliance.length" class="hint">Нет данных анализа соответствия.</p>
              <div v-for="comp in preview.compliance" :key="comp.component_id" class="qp-compliance-block">
                <div class="qp-compliance-head">
                  <strong>{{ comp.title }}</strong>
                  <span v-if="comp.selected_article"><code>{{ comp.selected_article }}</code></span>
                  <span v-else-if="comp.hide_article" class="qp-hidden">артикул скрыт</span>
                  <span class="qp-assess">{{ comp.status }}</span>
                </div>
                <table class="qp-table qp-table-sm">
                  <thead>
                    <tr>
                      <th>Параметр</th>
                      <th>Требование</th>
                      <th>Факт</th>
                      <th>Оценка</th>
                      <th>Комментарий</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="(r, i) in comp.rows" :key="i">
                      <td>{{ r.label }}</td>
                      <td>{{ r.filter_value }}</td>
                      <td>{{ r.actual_value }}</td>
                      <td>{{ r.assessment_label }}</td>
                      <td>{{ r.reason }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </section>

            <!-- Описание компонентов -->
            <section v-if="options.descriptions && preview.descriptions" class="qp-section">
              <h4>Описание компонентов</h4>
              <p v-if="!preview.descriptions.length" class="hint">Нет выбранных компонентов.</p>
              <div v-for="d in preview.descriptions" :key="d.component_id" class="qp-desc-block">
                <div class="qp-desc-head">
                  <strong v-if="!d.hide_article"><code>{{ d.article }}</code></strong>
                  <strong v-if="!d.hide_article && d.brand"> · {{ d.brand }}</strong>
                  <span> — {{ d.name }}</span>
                  <span class="qp-qty">× {{ d.quantity }}</span>
                </div>
                <div v-if="d.description" class="qp-desc-text">{{ d.description }}</div>
                <table v-if="d.accessories.length" class="qp-table qp-table-sm">
                  <thead>
                    <tr>
                      <th>Позиция</th>
                      <th>Роль</th>
                      <th>Артикул</th>
                      <th>Найдено</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="a in d.accessories" :key="a.component_id">
                      <td>{{ a.purpose }}</td>
                      <td>{{ a.role_label }}<span v-if="a.thread_name"> ({{ a.thread_name }})</span></td>
                      <td><code v-if="a.article">{{ a.article }}</code><span v-else>—</span></td>
                      <td>{{ a.name }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </section>

            <!-- Спецификации -->
            <section v-if="options.specification && preview.specifications" class="qp-section">
              <h4>Спецификации</h4>
              <p v-if="!preview.specifications.length" class="hint">Нет спецификаций.</p>
              <div v-for="spec in preview.specifications" :key="spec.sku_id" class="qp-spec-block">
                <div class="qp-spec-head">
                  <strong v-if="!spec.hide_article"><code>{{ spec.article }}</code> — </strong>
                  <span>{{ spec.name }}</span>
                </div>
                <table class="qp-table qp-table-sm">
                  <tbody>
                    <tr v-for="(r, i) in spec.rows" :key="i">
                      <td class="qp-spec-label">{{ r.label }}</td>
                      <td>{{ r.value }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </section>

            <!-- Пакет сертификатов -->
            <section v-if="options.certificates && preview.certificates" class="qp-section">
              <h4>Пакет сертификатов</h4>
              <p v-if="!preview.certificates.length" class="hint">Нет позиций для сертификатов.</p>
              <table v-else class="qp-table qp-table-sm">
                <thead>
                  <tr>
                    <th>SKU</th>
                    <th>Сертификаты</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="g in preview.certificates" :key="g.sku_id">
                    <td>
                      <template v-if="!g.hide_article && g.article"><code>{{ g.article }}</code> — </template>
                      <template v-else-if="g.hide_article"><span class="qp-hidden">артикул скрыт</span> — </template>
                      {{ g.name }}
                    </td>
                    <td>
                      <template v-if="g.certs.length">
                        <span v-for="c in g.certs" :key="c.cert_id" class="qp-cert">
                          {{ c.variety }} · {{ c.code || c.name }}<template v-if="!c.has_email"> (без email-версии)</template>
                        </span>
                      </template>
                      <span v-else class="hint">нет сертификатов</span>
                    </td>
                  </tr>
                </tbody>
              </table>
              <div class="qp-cert-actions">
                <button
                  class="btn-primary btn-small"
                  :disabled="certsLoading"
                  @click="downloadCertificates"
                >{{ certsLoading ? 'Формирование архива...' : '⬇ Скачать пакет сертификатов (ZIP)' }}</button>
                <span v-if="certsError" class="error-msg">{{ certsError }}</span>
                <span v-if="certsDone" class="notice-msg">Архив скачан ({{ certsDone }}).</span>
              </div>
            </section>

            <div class="qp-total">
              <span>Итого расчётное: <strong>{{ fmtMoney(preview.total) }} {{ preview.currency_symbol }}</strong></span>
              <span>Цена для КП: <strong>{{ fmtMoney(preview.quote_price_effective) }} {{ preview.currency_symbol }}</strong></span>
            </div>
          </template>
        </div>
      </div>

      <div class="qp-footer">
        <button class="btn-primary" @click="close">Закрыть</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { reactive, ref, watch } from 'vue'
import assembliesApi from '@/apps/assemblies/api'

const props = defineProps({
  assemblyId: { type: Number, required: true },
  calculationId: { type: Number, default: null },
})
const emit = defineEmits(['close'])

const OPTION_DEFS = [
  { key: 'table_composition', label: 'Таблица состава' },
  { key: 'lead_time', label: 'Срок изготовления' },
  { key: 'compliance', label: 'Анализ соответствия' },
  { key: 'descriptions', label: 'Выводить описание компонентов' },
  { key: 'hide_article', label: 'Не выводить артикул' },
  { key: 'specification', label: 'Спецификация' },
  { key: 'certificates', label: 'Сформировать пакет сертификатов' },
]

const options = reactive({
  table_composition: true,
  lead_time: true,
  compliance: false,
  descriptions: false,
  hide_article: false,
  specification: true,
  certificates: false,
})
const optionsList = OPTION_DEFS

const preview = ref(null)
const loading = ref(false)
const error = ref('')
const certsLoading = ref(false)
const certsError = ref('')
const certsDone = ref('')
let requestSeq = 0

function buildParams() {
  const params = {}
  if (props.calculationId) params.calculation_id = props.calculationId
  for (const opt of OPTION_DEFS) {
    params[opt.key] = options[opt.key] ? '1' : '0'
  }
  return params
}

async function blobErrorText(e, fallback) {
  if (e?.displayMessage) return e.displayMessage
  const data = e?.response?.data
  if (data instanceof Blob) {
    try {
      const parsed = JSON.parse(await data.text())
      if (parsed?.error) return parsed.error
    } catch {
      // не JSON — отдаём fallback
    }
  } else if (data?.error) {
    return data.error
  }
  return fallback
}

async function loadPreview() {
  requestSeq += 1
  const seq = requestSeq
  loading.value = true
  error.value = ''
  try {
    const { data } = await assembliesApi.quotationPreview(props.assemblyId, buildParams())
    if (seq !== requestSeq) return
    preview.value = data
  } catch (e) {
    if (seq !== requestSeq) return
    error.value = e?.displayMessage || e?.response?.data?.error || 'Ошибка формирования предпросмотра КП'
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

async function downloadCertificates() {
  if (certsLoading.value) return
  certsLoading.value = true
  certsError.value = ''
  certsDone.value = ''
  try {
    const params = {}
    if (props.calculationId) params.calculation_id = props.calculationId
    const r = await assembliesApi.quotationCertificates(props.assemblyId, params)
    const url = URL.createObjectURL(r.data)
    const a = document.createElement('a')
    a.href = url
    a.download = `certificates_assembly_${props.assemblyId}.zip`
    a.click()
    URL.revokeObjectURL(url)
    certsDone.value = 'certificates_assembly_' + props.assemblyId + '.zip'
  } catch (e) {
    certsError.value = await blobErrorText(e, 'Ошибка формирования пакета сертификатов')
  } finally {
    certsLoading.value = false
  }
}

function fmtMoney(value) {
  const n = Number(value || 0)
  return n.toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function close() {
  emit('close')
}

watch(options, () => {
  loadPreview()
}, { deep: true })

loadPreview()
</script>

<style scoped>
.modal-backdrop { position: fixed; inset: 0; background: rgba(0, 0, 0, .35); display: flex; align-items: center; justify-content: center; z-index: 70; }
.qp-modal { background: #fff; border-radius: 10px; width: min(1100px, 96vw); max-height: 92vh; display: flex; flex-direction: column; }
.qp-head { display: flex; justify-content: space-between; align-items: center; padding: 10px 16px; border-bottom: 1px solid #eee; }
.qp-head h3 { margin: 0; font-size: 1rem; }
.qp-number { margin-left: 8px; font-weight: 400; font-size: 0.82rem; color: #6b7280; }
.modal-x { border: none; background: transparent; font-size: 1.1rem; cursor: pointer; color: #888; }
.qp-body { display: flex; gap: 0; overflow: hidden; flex: 1; }
.qp-settings { width: 240px; flex: 0 0 240px; border-right: 1px solid #eee; padding: 12px 14px; overflow-y: auto; display: flex; flex-direction: column; gap: 6px; }
.qp-settings-title { font-weight: 600; font-size: 0.85rem; margin-bottom: 2px; }
.qp-check { display: flex; align-items: flex-start; gap: 6px; font-size: 0.82rem; cursor: pointer; }
.qp-note { font-size: 0.72rem; color: #6b7280; margin: 2px 0 0; }
.qp-content { flex: 1; padding: 12px 16px; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; }
.qp-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 0.88rem; }
.qp-badge { padding: 1px 6px; border-radius: 8px; background: #e0f2fe; color: #075985; font-size: 0.72rem; }
.qp-comment { flex-basis: 100%; font-size: 0.8rem; color: #475569; white-space: pre-wrap; }
.qp-section h4 { margin: 0 0 6px; font-size: 0.88rem; }
.qp-table { width: 100%; border-collapse: collapse; font-size: 0.78rem; margin-bottom: 8px; }
.qp-table th, .qp-table td { border: 1px solid #e5e7eb; padding: 4px 6px; text-align: left; vertical-align: top; }
.qp-table th { background: #f9fafb; font-weight: 600; }
.qp-table-sm { font-size: 0.74rem; }
.qp-num { text-align: right; white-space: nowrap; }
.qp-hidden { color: #b45309; font-style: italic; }
.qp-lead-total { padding: 8px 10px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; font-size: 0.82rem; }
.qp-compliance-block, .qp-desc-block, .qp-spec-block { margin-bottom: 10px; }
.qp-compliance-head, .qp-desc-head, .qp-spec-head { font-size: 0.82rem; margin-bottom: 4px; display: flex; flex-wrap: wrap; gap: 6px; align-items: baseline; }
.qp-assess { font-size: 0.72rem; color: #475569; }
.qp-qty { color: #6b7280; font-size: 0.76rem; }
.qp-desc-text { font-size: 0.78rem; color: #334155; margin-bottom: 4px; white-space: pre-wrap; }
.qp-spec-label { width: 40%; color: #475569; }
.qp-cert { display: inline-block; margin: 2px 6px 2px 0; padding: 1px 6px; border: 1px solid #cbd5e1; border-radius: 8px; font-size: 0.72rem; background: #f8fafc; }
.qp-cert-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 6px; }
.qp-total { display: flex; flex-wrap: wrap; gap: 16px; font-size: 0.88rem; padding-top: 6px; border-top: 1px solid #eee; }
.qp-footer { display: flex; justify-content: flex-end; padding: 10px 16px; border-top: 1px solid #eee; }
.hint { color: #888; font-size: 0.82rem; }
.error-msg { background: #fee; color: #c00; padding: 4px 8px; border-radius: 4px; font-size: 0.78rem; }
.notice-msg { background: #e8f5e9; color: #2e7d32; padding: 4px 8px; border-radius: 4px; font-size: 0.78rem; }
.btn-primary { padding: 5px 12px; background: #2563eb; color: #fff; border: none; border-radius: 5px; cursor: pointer; font-size: 0.82rem; }
.btn-primary:disabled { opacity: 0.6; cursor: not-allowed; }
.btn-small { padding: 4px 10px; font-size: 0.78rem; }
</style>
