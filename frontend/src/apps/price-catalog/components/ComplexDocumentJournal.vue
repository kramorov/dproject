<!-- Журнал комплексных документов установки цен (SKU × тип цены × валюта).
     Документы формируются из расчёта цены сборки; открытие строки — редактор. -->
<template>
  <div class="cd-journal">
    <div class="cd-filters">
      <input
        v-model="search"
        class="cd-input cd-search"
        placeholder="Поиск по названию / коду..."
        @input="onSearchInput"
      />
      <select v-model="status" class="cd-input" @change="applyFilters">
        <option value="">Все статусы</option>
        <option value="draft">Черновик</option>
        <option value="posted">Проведён</option>
      </select>
      <button v-if="hasFilters" class="cd-btn" @click="resetFilters">Сбросить</button>
    </div>

    <div v-if="error" class="cd-error">
      {{ error }}
      <button class="cd-btn" @click="fetchList">Повторить</button>
    </div>

    <div v-if="loading" class="cd-hint">Загрузка...</div>
    <div v-else-if="!error && !items.length" class="cd-hint">
      Документов установки цен не найдено. Они формируются из расчёта цены сборки
      кнопкой «Сформировать документ установки цен».
    </div>
    <div v-else-if="items.length" class="cd-table-wrap">
      <table class="cd-table">
        <thead>
          <tr>
            <th>Код</th>
            <th>Название</th>
            <th>Дата</th>
            <th>Сборка</th>
            <th>Статус</th>
            <th>Позиций</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in items" :key="item.id" @click="$emit('open', item.id)">
            <td class="cd-code">{{ item.code || '—' }}</td>
            <td>{{ item.name }}</td>
            <td>{{ formatDate(item.document_date) }}</td>
            <td>{{ item.assembly_name || '—' }}</td>
            <td>
              <span class="cd-status" :class="'st-' + item.status">
                {{ item.status_label || item.status }}
              </span>
            </td>
            <td>{{ item.items_count ?? '—' }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="total > limit" class="cd-pager">
      <button class="cd-btn" :disabled="offset <= 0" @click="goPage(page - 1)">←</button>
      <span>Стр. {{ page }} из {{ pages }}</span>
      <button class="cd-btn" :disabled="offset + limit >= total" @click="goPage(page + 1)">→</button>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import priceApi from '../api'

const emit = defineEmits(['open'])

const items = ref([])
const total = ref(0)
const limit = ref(25)
const offset = ref(0)
const search = ref('')
const status = ref('')
const loading = ref(false)
const error = ref('')

const page = computed(() => Math.floor(offset.value / limit.value) + 1)
const pages = computed(() => Math.max(1, Math.ceil(total.value / limit.value)))
const hasFilters = computed(() => !!search.value || !!status.value)

async function fetchList() {
  loading.value = true
  error.value = ''
  try {
    const params = { limit: limit.value, offset: offset.value }
    if (search.value.trim()) params.search = search.value.trim()
    if (status.value) params.status = status.value
    const { data } = await priceApi.complexDocuments(params)
    items.value = data.data || []
    total.value = data.total || 0
  } catch (e) {
    error.value = e?.displayMessage || e?.response?.data?.error || 'Не удалось загрузить документы'
    items.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

let searchTimer = null
function onSearchInput() {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    offset.value = 0
    fetchList()
  }, 300)
}

function applyFilters() {
  offset.value = 0
  fetchList()
}

function resetFilters() {
  search.value = ''
  status.value = ''
  offset.value = 0
  fetchList()
}

function goPage(n) {
  offset.value = Math.max(0, (n - 1) * limit.value)
  fetchList()
}

function formatDate(value) {
  if (!value) return '—'
  return new Date(value).toLocaleDateString('ru-RU')
}

onMounted(fetchList)
</script>

<style scoped>
.cd-journal {
  display: flex;
  flex-direction: column;
  gap: 12px;
  font-family: -apple-system, BlinkMacSystemFont, sans-serif;
}
.cd-filters {
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
  padding: 8px 12px;
  border: 1px solid #d1d5db;
  border-radius: 6px;
  background: #fff;
}
.cd-input {
  padding: 3px 8px;
  border: 1px solid #cbd5e1;
  border-radius: 4px;
  font-size: 0.82rem;
  height: 28px;
  box-sizing: border-box;
  background: #fff;
}
.cd-search {
  min-width: 260px;
}
.cd-btn {
  padding: 4px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 4px;
  background: #f8fafc;
  color: #334155;
  cursor: pointer;
  font-size: 0.78rem;
}
.cd-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.cd-error {
  background: #fee2e2;
  color: #b91c1c;
  padding: 8px 12px;
  border-radius: 6px;
  font-size: 0.82rem;
  display: flex;
  gap: 8px;
  align-items: center;
}
.cd-hint {
  color: #6b7280;
  font-size: 0.85rem;
  padding: 12px 0;
}
.cd-table-wrap {
  overflow-x: auto;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  background: #fff;
}
.cd-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.8rem;
}
.cd-table th,
.cd-table td {
  padding: 5px 8px;
  border-bottom: 1px solid #eef2f7;
  text-align: left;
}
.cd-table th {
  background: #f9fafb;
  font-weight: 600;
  white-space: nowrap;
}
.cd-table tbody tr {
  cursor: pointer;
}
.cd-table tbody tr:hover {
  background: #eff6ff;
}
.cd-code {
  font-family: monospace;
  color: #475569;
  white-space: nowrap;
}
.cd-status {
  display: inline-block;
  padding: 1px 8px;
  border-radius: 10px;
  font-size: 0.72rem;
  white-space: nowrap;
}
.cd-status.st-draft {
  background: #e2e8f0;
  color: #475569;
}
.cd-status.st-posted {
  background: #dcfce7;
  color: #166534;
}
.cd-status.st-deleted {
  background: #fee2e2;
  color: #991b1b;
}
.cd-pager {
  display: flex;
  gap: 8px;
  align-items: center;
  font-size: 0.78rem;
  color: #475569;
}
</style>
