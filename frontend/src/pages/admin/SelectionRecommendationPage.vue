<!-- SelectionRecommendationPage.vue — CRUD рекомендаций по выбору -->
<template>
  <div class="rec-admin">
    <h2>💡 Рекомендации по выбору</h2>
    <p class="hint">Текстовые рекомендации (Markdown) для пары «источник → приёмник». Показываются попапом в сборке.</p>

    <div class="toolbar">
      <button class="btn btn-add" @click="openNew">+ Добавить</button>
      <span class="count">{{ list.length }} записей</span>
    </div>

    <div v-if="error" class="error-msg">{{ error }}</div>

    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Источник</th>
            <th>Приёмник</th>
            <th>Заголовок</th>
            <th>Порядок</th>
            <th>Активно</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in list" :key="r.id">
            <td><code>{{ r.source_type_code || '*' }}</code></td>
            <td><code>{{ r.target_type_code }}</code></td>
            <td>{{ r.title }}</td>
            <td>{{ r.sorting_order }}</td>
            <td><input type="checkbox" :checked="r.is_active" @change="toggle(r)" /></td>
            <td>
              <button class="btn" @click="openEdit(r)">✏️</button>
              <button class="btn btn-del" @click="del(r)">🗑️</button>
            </td>
          </tr>
          <tr v-if="!list.length">
            <td colspan="6" class="empty">Нет записей</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- Модалка редактирования -->
    <div v-if="editing" class="modal-backdrop" @click.self="closeEdit">
      <div class="modal">
        <h3>{{ editing.id ? 'Редактировать' : 'Новая рекомендация' }}</h3>

        <div class="form-row">
          <label>Источник (source)</label>
          <select v-model="editing.source_type">
            <option :value="null">* — любой источник</option>
            <option v-for="et in equipmentTypes" :key="et.id" :value="et.id">{{ et.code }}</option>
          </select>
        </div>

        <div class="form-row">
          <label>Приёмник (target)</label>
          <select v-model="editing.target_type">
            <option :value="null">— выберите —</option>
            <option v-for="et in equipmentTypes" :key="et.id" :value="et.id">{{ et.code }}</option>
          </select>
        </div>

        <div class="form-row">
          <label>Заголовок</label>
          <input v-model="editing.title" type="text" />
        </div>

        <div class="form-row">
          <label>Текст (Markdown)</label>
          <textarea v-model="editing.text" rows="14" class="md-input"></textarea>
        </div>

        <div class="form-row form-row--inline">
          <label>Порядок</label>
          <input v-model.number="editing.sorting_order" type="number" class="num" />
          <label class="chk"><input type="checkbox" v-model="editing.is_active" /> Активно</label>
        </div>

        <details>
          <summary>Переводы (en/cn)</summary>
          <div class="form-row">
            <label>title_i18n (JSON)</label>
            <textarea v-model="editing.title_i18n_text" rows="3" class="md-input"></textarea>
          </div>
          <div class="form-row">
            <label>text_i18n (JSON)</label>
            <textarea v-model="editing.text_i18n_text" rows="6" class="md-input"></textarea>
          </div>
        </details>

        <div class="modal-actions">
          <button class="btn btn-primary" @click="save" :disabled="saving">{{ saving ? '...' : 'Сохранить' }}</button>
          <button class="btn" @click="closeEdit">Отмена</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import api from '@/shared/api'

const ENDPOINT = '/configurator/admin/selection-recommendations/'

function parseJson(text, fallback) {
  if (!text || !text.trim()) return fallback
  try { return JSON.parse(text) } catch (e) { return fallback }
}

export default {
  name: 'SelectionRecommendationPage',
  data() {
    return {
      list: [],
      equipmentTypes: [],
      editing: null,
      saving: false,
      error: '',
    }
  },
  async mounted() {
    await Promise.all([this.load(), this.loadTypes()])
  },
  methods: {
    async load() {
      try {
        const { data } = await api.get(ENDPOINT)
        this.list = data.results || data
      } catch (e) { this.error = 'Ошибка загрузки: ' + (e.response?.data?.detail || e.message) }
    },
    async loadTypes() {
      try {
        const { data } = await api.get('/configurator/admin/equipment-types/')
        this.equipmentTypes = data.results || data
      } catch (e) { /* селектор останется пустым */ }
    },
    openNew() {
      this.editing = {
        id: null, source_type: null, target_type: null,
        title: '', text: '', sorting_order: 0, is_active: true,
        title_i18n_text: '', text_i18n_text: '',
      }
    },
    openEdit(r) {
      this.editing = {
        id: r.id, source_type: r.source_type, target_type: r.target_type,
        title: r.title || '', text: r.text || '',
        sorting_order: r.sorting_order || 0, is_active: !!r.is_active,
        title_i18n_text: r.title_i18n ? JSON.stringify(r.title_i18n, null, 2) : '',
        text_i18n_text: r.text_i18n ? JSON.stringify(r.text_i18n, null, 2) : '',
      }
    },
    closeEdit() { this.editing = null },
    async save() {
      const e = this.editing
      if (!e.target_type) { this.error = 'Укажите приёмник (target)'; return }
      const payload = {
        source_type: e.source_type,
        target_type: e.target_type,
        title: e.title,
        text: e.text,
        sorting_order: e.sorting_order,
        is_active: e.is_active,
        title_i18n: parseJson(e.title_i18n_text, {}),
        text_i18n: parseJson(e.text_i18n_text, {}),
      }
      this.saving = true
      this.error = ''
      try {
        if (e.id) {
          await api.patch(ENDPOINT + e.id + '/', payload)
        } else {
          await api.post(ENDPOINT, payload)
        }
        this.closeEdit()
        await this.load()
      } catch (err) {
        const d = err.response?.data
        this.error = 'Ошибка сохранения: ' + (d ? JSON.stringify(d) : err.message)
      } finally { this.saving = false }
    },
    async toggle(r) {
      try { await api.patch(ENDPOINT + r.id + '/', { is_active: !r.is_active }) }
      catch (e) { console.warn('toggle failed', e) }
      await this.load()
    },
    async del(r) {
      if (!confirm('Удалить рекомендацию?')) return
      try { await api.delete(ENDPOINT + r.id + '/') } catch (e) { console.warn('delete failed', e) }
      await this.load()
    },
  },
}
</script>

<style scoped>
.rec-admin { max-width: 1200px; margin: 0 auto; padding: 16px; font-family: system-ui, sans-serif; }
h2 { font-size: 1.3rem; margin-bottom: 6px; }
.hint { color: #888; font-size: 0.82rem; margin-bottom: 12px; }
.toolbar { display: flex; gap: 12px; align-items: center; margin-bottom: 8px; }
.count { color: #888; font-size: 0.8rem; }
.table-wrap { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: 0.82rem; }
th, td { padding: 5px 8px; border: 1px solid #e0e0e0; text-align: left; }
th { background: #f8f8f8; font-weight: 600; }
tr:hover { background: #f4f4ff; }
.empty { color: #999; text-align: center; }
.btn { padding: 4px 10px; border: 1px solid #ccc; border-radius: 3px; cursor: pointer; font-size: 0.8rem; background: #fafafa; }
.btn-add { background: #e8f5e9; }
.btn-primary { background: #e3f2fd; color: #1565c0; }
.btn-del { background: #ffebee; color: #c00; }
.error-msg { background: #fee; color: #c00; padding: 8px 12px; border-radius: 4px; margin: 12px 0; }

.modal-backdrop { position: fixed; inset: 0; background: rgba(0,0,0,.45); display: flex; align-items: center; justify-content: center; z-index: 50; }
.modal { background: #fff; border-radius: 8px; padding: 18px; width: min(720px, 94vw); max-height: 90vh; overflow: auto; }
.modal h3 { margin: 0 0 14px; font-size: 1.05rem; }
.form-row { margin-bottom: 10px; display: flex; flex-direction: column; gap: 3px; }
.form-row label { font-size: 0.78rem; color: #555; }
.form-row input, .form-row select, .form-row textarea { padding: 6px 8px; border: 1px solid #ccc; border-radius: 4px; font-size: 0.85rem; font-family: inherit; }
.form-row--inline { flex-direction: row; align-items: center; gap: 14px; }
.form-row--inline .num { width: 80px; }
.chk { display: flex; align-items: center; gap: 4px; }
.md-input { font-family: ui-monospace, Consolas, monospace; }
details { margin-bottom: 12px; font-size: 0.8rem; color: #555; }
details summary { cursor: pointer; }
.modal-actions { display: flex; gap: 10px; justify-content: flex-end; margin-top: 14px; }
</style>
