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
      <h2>Derivation Rules</h2>
      <div class="dr-scope-help">
        <button type="button" class="scope-help-toggle" @click="scopeHelpExpanded = !scopeHelpExpanded">
          <span class="scope-help-caret">{{ scopeHelpExpanded ? '▾' : '▸' }}</span>
          <template v-if="currentScopeInfo">
            <b>{{ currentScopeInfo.title }}</b>
            <span class="scope-help-short">{{ currentScopeInfo.short }}</span>
          </template>
          <span v-else>Справка по скоупам: «Из выбранного продукта» / «Заданное в фильтре» / «Глобальное (сборка)»</span>
        </button>
        <div v-if="scopeHelpExpanded" class="scope-help-body">
          <template v-if="currentScopeInfo">
            <p>{{ currentScopeInfo.detail }}</p>
            <h4 class="scope-help-h">Примеры</h4>
            <ul class="scope-help-list">
              <li v-for="(ex, i) in currentScopeInfo.examples" :key="i"><code>{{ ex }}</code></li>
            </ul>
          </template>
          <p v-else>Выбери поле в дереве слева — покажем подробное описание соответствующего скоупа.</p>

          <hr class="scope-help-divider" />
          <h4 class="scope-help-h">Шпаргалка</h4>
          <table class="scope-help-table">
            <thead>
              <tr><th>Скоуп</th><th>Что читает</th><th>Когда использовать</th></tr>
            </thead>
            <tbody>
              <tr>
                <td><b>Глобальное (сборка)</b></td>
                <td><code>global_requirements</code> сборки</td>
                <td>параметр, общий для всей сборки (Exd / IP / t°)</td>
              </tr>
              <tr>
                <td><b>Из выбранного продукта</b></td>
                <td>поле выбранной модели источника</td>
                <td>свойство конкретной выбранной позиции (резьба, материал…)</td>
              </tr>
              <tr>
                <td><b>Заданное в фильтре</b></td>
                <td><code>own_requirements</code> источника</td>
                <td>требование, заполненное пользователем в форме источника</td>
              </tr>
            </tbody>
          </table>

          <h4 class="scope-help-h">Как задать дефолт</h4>
          <p>
            Чтобы для всех детей источника задать фиксированное значение (дефолт),
            используй <b>Transform = constant</b>: источник при этом не читается, значение
            кладётся в <code>cascade_params</code> (ниже own/global — собственное требование
            пользователя его перекроет). Одно правило = одно назначение, поэтому на каждый
            тип-приёмник — отдельное правило.
          </p>
          <p>Пример — «для любого фитинга и глушителя в составе соленоидного клапана задать Наружную резьбу»:</p>
          <ul class="scope-help-list">
            <li><code>directional-valve → fitting-thread-pipe: thread_inner_outer_id = constant «2»</code></li>
            <li><code>directional-valve → fitting-silencer: thread_inner_outer_id = constant «2»</code></li>
          </ul>
        </div>
      </div>
      <div class="split-layout">
        <!-- ЛЕВО: дерево Source → (scope) → Field -->
        <div class="left-panel dr-left">
          <div class="dr-tree">
            <div class="dr-source">
              <div class="dr-source-row"
                   :class="{ active: drSelection && drSelection.sourceId === 'global' }"
                   @click="toggleDrSource('global')">
                <span class="dr-caret">{{ drExpandedSource === 'global' ? '▾' : '▸' }}</span>
                <span class="label">Глобальные правила</span>
                <span class="code">без источника · {{ drGlobalCount }}</span>
              </div>
              <div v-if="drExpandedSource === 'global'" class="dr-source-fields">
                <div v-for="g in drFieldGroups" :key="g.key" class="dr-group">
                  <div class="dr-group-head" @click="toggleDrGroup(g.key)">
                    <span class="dr-caret">{{ isGroupExpanded(g.key) ? '▾' : '▸' }}</span>
                    <span class="dr-group-label">{{ g.label }}</span>
                  </div>
                  <div v-if="isGroupExpanded(g.key)" class="dr-group-fields">
                    <div v-for="o in g.options" :key="g.key + ':' + o.value"
                         class="dr-field-row"
                         :class="{ active: drSelection && drSelection.sourceId === 'global' && drSelection.scope === g.key && drSelection.field === o.value, 'has-rules': fieldHasRules('global', g.key, o.value) }"
                         @click="selectDrField(g.key, o.value)">
                      <span class="label">{{ o.label || o.value }}</span>
                      <code>{{ o.value }}</code>
                    </div>
                    <div v-if="!g.options.length" class="empty">—</div>
                  </div>
                </div>
              </div>
            </div>
            <div v-for="et in drSourceList" :key="et.id" class="dr-source">
              <div class="dr-source-row"
                   :class="{ active: drSelection && drSelection.sourceId === et.id }"
                   @click="toggleDrSource(et.id)">
                <span class="dr-caret">{{ drExpandedSource === et.id ? '▾' : '▸' }}</span>
                <span class="label">{{ et.name || et.code }}</span>
                <span class="code">{{ et.code }} · {{ drSourceCount(et.id) }}</span>
              </div>
              <div v-if="drExpandedSource === et.id" class="dr-source-fields">
                <div v-for="g in drFieldGroups" :key="g.key" class="dr-group">
                  <div class="dr-group-head" @click="toggleDrGroup(g.key)">
                    <span class="dr-caret">{{ isGroupExpanded(g.key) ? '▾' : '▸' }}</span>
                    <span class="dr-group-label">{{ g.label }}</span>
                  </div>
                  <div v-if="isGroupExpanded(g.key)" class="dr-group-fields">
                    <div v-for="o in g.options" :key="g.key + ':' + o.value"
                         class="dr-field-row"
                         :class="{ active: drSelection && drSelection.sourceId === et.id && drSelection.scope === g.key && drSelection.field === o.value, 'has-rules': fieldHasRules(et.id, g.key, o.value) }"
                         @click="selectDrField(g.key, o.value)">
                      <span class="label">{{ o.label || o.value }}</span>
                      <code>{{ o.value }}</code>
                    </div>
                    <div v-if="!g.options.length" class="empty">—</div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- ПРАВО: редактор правил выбранного (Source, Field) -->
        <div class="right-panel dr-right">
          <div v-if="!drSelection" class="empty">
            Выберите Source и Field слева, чтобы увидеть правила.
            <div v-if="drExpandedSource === 'global'" class="actions">
              <button class="btn-add" @click="addGlobalRuleWithoutField">+ Правило без поля (constant/switch)</button>
            </div>
          </div>
          <div v-else>
            <div class="pane-head">
              <h3>Правила</h3>
              <div class="dr-head-actions">
                <span class="dr-sort-label">Сортировка:</span>
                <button type="button" class="btn-mode" :class="{ active: drSortMode === 'priority' }"
                        @click="drSortMode = 'priority'">по приоритету</button>
                <button type="button" class="btn-mode" :class="{ active: drSortMode === 'order' }"
                        @click="drSortMode = 'order'">по порядку</button>
                <button class="btn-add" @click="addDerivationRuleForSelection">+ Add</button>
              </div>
            </div>
            <p class="hint">
              {{ sourceName(drSelection.sourceId) }} → {{ drSelection.scope }}.{{ drSelection.field }} → Target
            </p>

            <div v-if="!drSelectedRules.length" class="empty">Правил нет — нажмите «+ Add».</div>

            <div v-for="(d, i) in drSelectedRules" :key="d.id || i"
                 class="dr-rule-card" :class="{ 'row-unsaved': !d.id }">
              <div class="dr-rule-head">
                <span class="dr-code-badge" title="code">{{ d.code || 'авто' }}</span>
                <span v-if="!d.id" class="unsaved-badge">не сохранено</span>
                <label class="dr-inline"><input type="checkbox" v-model="d.is_active" /> Active</label>
                <span class="spacer"></span>
                <button class="btn-save-sm" @click="saveDerivationRule(d)">💾</button>
                <button class="btn-save-sm" title="Копировать правило" @click="copyDerivationRule(d)">⧉</button>
                <button class="btn-del" @click="deleteDerivationRule(d.id)">✕</button>
              </div>

              <div class="dr-compact-grid">
                <div class="dr-cell">
                  <label class="dr-cell-label">Source</label>
                  <select v-model="d.source_field_key" @change="applyRuleSource(d)">
                    <optgroup v-for="g in drSourceOptions" :key="g.key" :label="g.label">
                      <option v-for="o in g.options" :key="o.value" :value="o.value">{{ o.label }}</option>
                    </optgroup>
                    <option v-if="d.source_field_key && !drSourceOptionKeys.includes(d.source_field_key)"
                            :value="d.source_field_key">{{ d.source_field_key }}</option>
                  </select>
                </div>
                <div class="dr-cell">
                  <label class="dr-cell-label">Transform</label>
                  <select v-model="d.transform_mode" @change="onTransformModeChange(d)">
                    <option v-for="tm in TRANSFORM_MODES" :key="tm.value" :value="tm.value">{{ tm.label }}</option>
                  </select>
                  <select v-if="d.transform_mode === 'function'" v-model="d.transform_config" class="cell-input dr-config">
                    <option :value="null">— function —</option>
                    <option v-for="fn in DERIVATION_FUNCTIONS" :key="fn" :value="fn">{{ fn }}</option>
                  </select>
                  <template v-else-if="d.transform_mode === 'constant'">
                    <select v-if="d.target_value_options && d.target_value_options.length" v-model="d.transform_config" class="cell-input dr-config">
                      <option :value="null">— значение —</option>
                      <option v-for="o in d.target_value_options" :key="o.value" :value="o.value">{{ o.label }}</option>
                    </select>
                    <input v-else v-model="d.transform_config" class="cell-input dr-config" placeholder="значение" />
                  </template>
                </div>
                <div class="dr-cell">
                  <label class="dr-cell-label">Target</label>
                  <select v-model="d.target_type" @change="onTargetTypeChange(d)">
                    <option :value="null">—</option>
                    <option v-for="et in classifierTypes" :key="et.id" :value="et.id">{{ et.name || et.code }}</option>
                  </select>
                </div>
                <div class="dr-cell">
                  <label class="dr-cell-label">Target field</label>
                  <select v-model="d.target_param" :disabled="!d.target_type" @change="onTargetParamChange(d)">
                    <option :value="null">—</option>
                    <option v-for="p in targetParamOptions(d)" :key="p.value" :value="p.value">{{ p.label || p.value }} ({{ p.value }})</option>
                  </select>
                </div>
              </div>

              <div v-if="d.transform_mode === 'map'" class="dr-extra-block">
                <div class="map-pairs">
                  <div v-for="(pair, pi) in d.transform_map_pairs" :key="pi" class="map-pair-row">
                    <select v-if="sourceValueOptions.length" v-model="pair.key" class="cell-input">
                      <option value="">— значение источника —</option>
                      <option v-for="o in sourceValueOptions" :key="o.value" :value="o.value">{{ o.label }}</option>
                    </select>
                    <input v-else v-model="pair.key" class="cell-input" placeholder="значение источника" />
                    <span>→</span>
                    <select v-if="d.target_value_options && d.target_value_options.length" v-model="pair.value" class="cell-input">
                      <option value="">— значение цели —</option>
                      <option v-for="o in d.target_value_options" :key="o.value" :value="o.value">{{ o.label }}</option>
                    </select>
                    <input v-else v-model="pair.value" class="cell-input" placeholder="значение цели" />
                    <button class="btn-del" @click="d.transform_map_pairs.splice(pi, 1)">✕</button>
                  </div>
                  <button class="btn-add-mini" @click="addMapPair(d)">+ пара</button>
                </div>
              </div>

              <div v-else-if="d.transform_mode === 'switch'" class="dr-extra-block">
                <div class="switch-editor">
                  <div v-for="(branch, bi) in d.transform_config" :key="bi" class="switch-branch">
                    <ConditionBuilder v-model="branch.condition" :field-groups="drCondFieldGroups" :load-value-options="loadConditionValueOptions" />
                    <div class="switch-branch-value">
                      <span class="switch-arrow">→</span>
                      <select v-if="d.target_value_options && d.target_value_options.length" v-model="branch.value" class="cell-input">
                        <option :value="null">— значение —</option>
                        <option v-for="o in d.target_value_options" :key="o.value" :value="o.value">{{ o.label }}</option>
                      </select>
                      <input v-else v-model="branch.value" class="cell-input" placeholder="значение" />
                      <button class="btn-del" @click="d.transform_config.splice(bi, 1)">✕</button>
                    </div>
                  </div>
                  <button class="btn-add-mini" @click="addSwitchBranch(d)">+ ветка</button>
                </div>
              </div>

              <div class="dr-compact-grid dr-compact-grid-3">
                <div class="dr-cell">
                  <label class="dr-cell-label">Группа</label>
                  <select v-model="d.composition_group">
                    <option :value="null">Для всех групп</option>
                    <option v-for="g in compositionGroups" :key="g.id" :value="g.id">{{ g.name || g.code }}</option>
                  </select>
                </div>
                <div class="dr-cell">
                  <label class="dr-cell-label" title="Приоритет среди правил одной пары source→target; больше = сильнее">Приоритет</label>
                  <input v-model.number="d.priority" class="cell-input" size="4" />
                </div>
                <div class="dr-cell">
                  <label class="dr-cell-label" title="Порядок сортировки правил в списке">Порядок сортировки</label>
                  <input v-model.number="d.sorting_order" class="cell-input" size="4" />
                </div>
              </div>

              <div v-if="d.transform_mode !== 'switch'" class="dr-if-row">
                <div class="dr-if-label">
                  <span>Если</span>
                  <span class="dr-help-wrap">
                    <button type="button" class="dr-help-btn" title="Пояснение" @click="toggleCondHelp(d)">?</button>
                    <div v-if="d._condHelpOpen" class="dr-help-popup">
                      Применяется ко всему правилу; у switch — условия в ветках.
                    </div>
                  </span>
                </div>
                <ConditionBuilder v-model="d.condition" :field-groups="drCondFieldGroups" :load-value-options="loadConditionValueOptions" />
              </div>
            </div>
          </div>
        </div>
      </div>
      <p class="hint">Одно правило = одно назначение. Source/Field выбираются слева; Target/Transform/Если — справа.</p>
    </section>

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
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue'
import api from '@/shared/api'
import JsonTableViewer from '@/components/JsonTableViewer.vue'
import VueJsonPretty from 'vue-json-pretty'
import 'vue-json-pretty/lib/styles.css'
import EquipmentTypeEditor from '@/components/admin/EquipmentTypeEditor.vue'
import ConditionBuilder from '@/components/admin/ConditionBuilder.vue'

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
const parameterRules = ref([]); const parameterBindings = ref([]); const derivationRules = ref([])
const derivationFieldOptions = ref({}); const derivationParamOptions = ref({}); const derivationGlobalParams = ref([])
const compositionGroups = ref([])
const sourceValueOptions = ref([]) // варианты значения поля-источника для map-редактора
// Выбранный (Source, scope, Field) — для правой панели (показ правил)
const drSelection = ref(null)
const drSortMode = ref('priority')
// Раскрытость дерева слева: какой Source раскрыт + какие группы полей раскрыты
const drExpandedSource = ref(null)
const drExpandedGroups = ref({ product: true, own: true, global: true })
// Свернутая справка по скоупам наверху вкладки
const scopeHelpExpanded = ref(false)

const SCOPE_INFO = {
  product: {
    title: 'Из выбранного продукта',
    short: 'Свойство уже выбранной модели источника (резьба, материал, темп. предел).',
    detail: 'Значение читается из полей ВЫБРАННОЙ позиции компонента-источника (родителя), а не из того, что ты указал в фильтрах. Становится доступным только после выбора конкретной модели. Используй, когда нужно пробросить вниз реальное свойство модели.',
    examples: [
      'Клапан → фитинг: pneumatic_connection_thread_id → thread_id — резьба выбранного клапана копируется в фитинг.',
      'Клапан → КВ: cable_gland_thread_id → thread_id — резьба отверстия выбранного клапана.',
      'Клапан → фитинг: work_temp_min → temp_min — мин. температура выбранной модели клапана.',
    ],
  },
  own: {
    title: 'Заданное в фильтре',
    short: 'Требование, которое пользователь заполнил в форме источника (родителя).',
    detail: 'Это INPUT — то, что ты указал в фильтрах компонента-источника, а не свойство модели. Например, «Управление = Моностабильный» в форме клапана. Пробрасывается вниз как есть (copy) или через преобразование (map/switch/function).',
    examples: [
      'Клапан → …: actuation_id — «Управление», выбранное пользователем в форме клапана.',
    ],
  },
  global: {
    title: 'Глобальное (сборка)',
    short: 'Общее требование всей сборки (взрывозащита, IP, температура).',
    detail: 'Задаётся один раз для всей сборки в блоке «Глобальные требования» (Exd / IP / Климат-температура). Одно и то же для всех компонентов. Для обычного проброса глобальных значений в фильтр правило не нужно (работает global_key) — правило используй для производных значений.',
    examples: [
      'Клапан → фитинг: global.exd → pipe_material_id — если задана взрывозащита, материал трубки = нерж.',
    ],
  },
}

const drSourceList = computed(() => {
  const used = new Set(derivationRules.value.map(d => Number(d.source_type)).filter(Boolean))
  return classifierTypes.value
    .filter(et => et.id && (used.has(Number(et.id)) || et.is_active))
    .slice()
    .sort((a, b) => String(a.code || a.name || '').localeCompare(String(b.code || b.name || '')))
})
const drGlobalCount = computed(() => derivationRules.value.filter(d => d.source_type === null).length)
function fieldGroupsFor(sourceId) {
  const c = sourceId ? derivationFieldOptions.value[sourceId] : null
  return [
    { key: 'product', label: 'Из выбранного продукта', options: (c && c.product_fields) || [] },
    { key: 'own', label: 'Заданное в фильтре', options: (c && c.own_params) || [] },
    { key: 'global', label: 'Глобальное (сборка)', options: derivationGlobalParams.value || [] },
  ]
}
// Поля глобального (null-source) узла — только global-группа.
const drGlobalFieldGroups = computed(() => [
  { key: 'global', label: 'Глобальное (сборка)', options: derivationGlobalParams.value || [] },
])
// Дерево слева — поля раскрытого источника
const drFieldGroups = computed(() =>
  drExpandedSource.value === 'global'
    ? drGlobalFieldGroups.value
    : fieldGroupsFor(drExpandedSource.value)
)
// Билдер условия справа — поля источника выбранного правила
const drCondFieldGroups = computed(() => {
  const src = drSelection.value ? drSelection.value.sourceId : null
  return src === 'global' ? drGlobalFieldGroups.value : fieldGroupsFor(src)
})

// Селектор Source в карточке правила: поля источника, сгруппированные по scope.
// value = "<scope>::<field>".
const drSourceOptions = computed(() => {
  const src = drSelection.value ? drSelection.value.sourceId : null
  const groups = drFieldGroupsFor(src).map(g => ({
    key: g.key,
    label: g.label,
    options: (g.options || []).map(o => ({
      value: `${g.key}::${o.value}`,
      label: o.label ? `${o.label} (${o.value})` : o.value,
    })),
  }))
  if (src === 'global') {
    groups.unshift({
      key: 'none',
      label: 'Без поля (constant/switch)',
      options: [{ value: 'global::', label: '— без поля —' }],
    })
  }
  return groups
})
const drSourceOptionKeys = computed(() =>
  drSourceOptions.value.flatMap(g => g.options.map(o => o.value))
)
function drFieldGroupsFor(sourceId) {
  return sourceId === 'global' ? drGlobalFieldGroups.value : fieldGroupsFor(sourceId)
}
function applyRuleSource(d) {
  const key = d.source_field_key || ''
  const idx = key.indexOf('::')
  const scope = idx >= 0 ? key.slice(0, idx) : 'product'
  const field = idx >= 0 ? key.slice(idx + 2) : ''
  d.source_scope = scope
  d.source_product_field = field
  const src = drSelection.value ? drSelection.value.sourceId : null
  if (src != null) {
    drSelection.value = { sourceId: src, scope, field }
    if (src !== 'global') loadSourceValueOptions(src, field)
  }
}
let condHelpRule = null
let condHelpTimer = null
function closeCondHelp() {
  if (condHelpRule) condHelpRule._condHelpOpen = false
  condHelpRule = null
  if (condHelpTimer) { clearTimeout(condHelpTimer); condHelpTimer = null }
  document.removeEventListener('pointerdown', onCondHelpOutside)
}
function onCondHelpOutside(e) {
  if (e.target && e.target.closest && e.target.closest('.dr-help-wrap')) return
  closeCondHelp()
}
function toggleCondHelp(d) {
  if (d._condHelpOpen) { closeCondHelp(); return }
  closeCondHelp()
  d._condHelpOpen = true
  condHelpRule = d
  document.addEventListener('pointerdown', onCondHelpOutside)
  condHelpTimer = setTimeout(closeCondHelp, 3000)
}
onBeforeUnmount(closeCondHelp)
// Описание текущего скоупа (для справки наверху вкладки)
const currentScopeInfo = computed(() => {
  const scope = drSelection.value && drSelection.value.scope
  return scope ? SCOPE_INFO[scope] || null : null
})
const drSelectedRules = computed(() => {
  const sel = drSelection.value
  if (!sel) return []
  const isGlobal = sel.sourceId === 'global'
  return derivationRules.value
    .filter(d =>
      (isGlobal ? d.source_type === null : Number(d.source_type) === Number(sel.sourceId)) &&
      (d.source_scope || 'product') === sel.scope &&
      d.source_product_field === sel.field
    )
    .slice()
    .sort((a, b) => {
      if (drSortMode.value === 'order') {
        return (Number(a.sorting_order) || 0) - (Number(b.sorting_order) || 0)
          || (Number(b.priority) || 0) - (Number(a.priority) || 0)
      }
      return (Number(b.priority) || 0) - (Number(a.priority) || 0)
        || (Number(a.sorting_order) || 0) - (Number(b.sorting_order) || 0)
    })
})
// Для уже существующих правил подгружаем типизированные варианты цели
// (map/constant/switch рендерят селектор значения цели).
watch(drSelectedRules, (rules) => {
  for (const d of rules) {
    if (['map', 'constant', 'switch'].includes(d.transform_mode) && d.target_type && d.target_param && d.target_value_options === undefined) {
      loadTargetValueOptions(d)
    }
  }
})
const DERIVATION_FUNCTIONS = ['lower', 'upper', 'strip', 'none_if_empty', 'thread_to_pipe_diameter']
const TRANSFORM_MODES = [
  { value: 'copy', label: 'copy (прямое)' },
  { value: 'map', label: 'map (словарь)' },
  { value: 'function', label: 'function (имя)' },
  { value: 'constant', label: 'constant (константа)' },
  { value: 'switch', label: 'switch (цепочка условий)' },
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
  const cgResp = await safe(api.get('/ai-assistant/composition-groups/'))
  compositionGroups.value = Array.isArray(cgResp) ? cgResp : (cgResp.results || [])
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

function mapToPairs(obj) {
  if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return []
  return Object.entries(obj).map(([key, value]) => ({ key, value: String(value) }))
}
function pairsToMap(pairs) {
  const out = {}
  for (const p of (pairs || [])) {
    const k = (p.key || '').trim()
    if (k) out[k] = p.value
  }
  return out
}
function withDerivationUI(d) {
  const mode = d.transform_mode || 'copy'
  const scope = d.source_scope || 'product'
  const field = d.source_product_field || ''
  return {
    ...d,
    source_scope: scope,
    source_field_key: `${scope}::${field}`,
    sorting_order: d.sorting_order ?? 0,
    _condHelpOpen: false,
    condition: d.condition || null,
    transform_mode: mode,
    transform_map_pairs: mode === 'map' ? mapToPairs(d.transform_config) : [],
    transform_config: mode === 'switch' ? (Array.isArray(d.transform_config) ? d.transform_config : []) : d.transform_config,
  }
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

function targetParamOptions(d) {
  if (!d || !d.target_type) return []
  return derivationParamOptions.value[d.target_type] || []
}

async function onTargetTypeChange(d) {
  d.target_param = null
  d.target_value_options = []
  if (d.target_type) await loadDerivationParams(d.target_type)
}
function onTargetParamChange(d) {
  loadTargetValueOptions(d)
}
function onTransformModeChange(d) {
  if (d.transform_mode === 'map') {
    if (!d.transform_config || typeof d.transform_config !== 'object' || Array.isArray(d.transform_config)) d.transform_config = {}
    d.transform_map_pairs = mapToPairs(d.transform_config)
    const sel = drSelection.value
    if (sel && sel.sourceId && sel.field) loadSourceValueOptions(sel.sourceId, sel.field)
    if (d.target_type && d.target_param) loadTargetValueOptions(d)
  } else if (d.transform_mode === 'function') {
    d.transform_config = typeof d.transform_config === 'string' ? d.transform_config : ''
    d.transform_map_pairs = []
  } else if (d.transform_mode === 'constant') {
    d.transform_config = null
    d.transform_map_pairs = []
    if (d.target_type && d.target_param) loadTargetValueOptions(d)
  } else if (d.transform_mode === 'switch') {
    d.transform_config = Array.isArray(d.transform_config) ? d.transform_config : []
    d.transform_map_pairs = []
    d.condition = null // у switch условия живут в ветках, гейта правила нет
    if (d.target_type && d.target_param) loadTargetValueOptions(d)
  } else {
    d.transform_config = null
    d.transform_map_pairs = []
  }
}

function buildDerivationPayload(d) {
  if (!d.target_type) { alert('Выберите Target'); return null }
  if (!d.target_param) { alert('Выберите Param (цель)'); return null }

  const mode = d.transform_mode || 'copy'
  if (['copy', 'map', 'function'].includes(mode) && !d.source_product_field) {
    alert('Выберите Field (источник)'); return null
  }
  let transform_config = null
  if (mode === 'map') {
    transform_config = pairsToMap(d.transform_map_pairs)
  } else if (mode === 'function') {
    transform_config = (d.transform_config || '').trim() || null
    if (!transform_config) { alert('Укажите имя функции'); return null }
  } else if (mode === 'constant') {
    if (d.transform_config === null || d.transform_config === undefined || d.transform_config === '') { alert('Укажите значение константы'); return null }
    transform_config = d.transform_config
  } else if (mode === 'switch') {
    transform_config = (Array.isArray(d.transform_config) ? d.transform_config : []).filter(b => b && (b.condition || b.value))
  }

  return {
    code: d.code || '',
    source_type: d.source_type,
    source_scope: d.source_scope || 'product',
    source_product_field: d.source_product_field,
    target_type: d.target_type,
    target_param: d.target_param,
    transform_mode: mode,
    transform_config,
    priority: Number(d.priority) || 0,
    sorting_order: Number(d.sorting_order) || 0,
    is_active: d.is_active,
    condition: mode === 'switch' ? null : (d.condition || null),
    composition_group: d.composition_group || null,
  }
}
async function saveDerivationRule(d) {
  const p = buildDerivationPayload(d)
  if (!p) return false
  if (d.id) await api.patch(`/configurator/admin/derivation-rules/${d.id}/`, p)
  else { const { data } = await api.post('/configurator/admin/derivation-rules/', p); d.id = data.id; if (data.code) d.code = data.code }
  return true
}
function copyDerivationRule(d) {
  // Копия остаётся в том же типе оборудования (source_type/scope/field не меняются).
  // Код очищается — сервер присвоит уникальный: base-2, base-3 и т.д.
  const clone = JSON.parse(JSON.stringify({ ...d, id: null, code: '', _condHelpOpen: false }))
  const copy = withDerivationUI(clone)
  const idx = derivationRules.value.indexOf(d)
  if (idx >= 0) derivationRules.value.splice(idx + 1, 0, copy)
  else derivationRules.value.push(copy)
  if (copy.target_type && copy.target_param) loadTargetValueOptions(copy)
  return copy
}
function drSourceCount(id) {
  return derivationRules.value.filter(d => Number(d.source_type) === Number(id)).length
}
function fieldHasRules(sourceId, scope, field) {
  return derivationRules.value.some(d =>
    (sourceId === 'global' ? d.source_type === null : Number(d.source_type) === Number(sourceId)) &&
    (d.source_scope || 'product') === scope &&
    d.source_product_field === field
  )
}
function sourceName(id) {
  if (id === 'global') return 'Глобальные правила'
  const et = classifierTypes.value.find(x => Number(x.id) === Number(id))
  return et ? (et.name || et.code) : String(id)
}
function toggleDrSource(id) {
  if (drExpandedSource.value === id) {
    drExpandedSource.value = null
    return
  }
  drExpandedSource.value = id
  drExpandedGroups.value = { product: true, own: true, global: true }
  if (id && id !== 'global') loadDerivationFields(id)
}
function isGroupExpanded(key) {
  return !!drExpandedGroups.value[key]
}
function toggleDrGroup(key) {
  const next = { ...drExpandedGroups.value }
  next[key] = !next[key]
  drExpandedGroups.value = next
}
function selectDrField(scope, field) {
  const srcId = drExpandedSource.value
  if (srcId == null) return
  drSelection.value = { sourceId: srcId, scope, field }
  if (srcId !== 'global') loadSourceValueOptions(srcId, field)
}
function addDerivationRuleForSelection() {
  const sel = drSelection.value
  if (!sel || !sel.field) return
  derivationRules.value.push(withDerivationUI({
    code: '',
    source_type: sel.sourceId === 'global' ? null : sel.sourceId,
    source_scope: sel.scope,
    source_product_field: sel.field,
    target_type: null,
    target_param: null,
    transform_mode: 'copy',
    transform_config: null,
    priority: 0,
    sorting_order: 0,
    is_active: true,
    condition: null,
    composition_group: null,
  }))
}
function addGlobalRuleWithoutField() {
  // Глобальное/constant правило без поля-источника (source_type=null, пустой field).
  derivationRules.value.push(withDerivationUI({
    code: '',
    source_type: null,
    source_scope: 'global',
    source_product_field: '',
    target_type: null,
    target_param: null,
    transform_mode: 'constant',
    transform_config: null,
    priority: 0,
    sorting_order: 0,
    is_active: true,
    condition: null,
    composition_group: null,
  }))
  drSelection.value = { sourceId: 'global', scope: 'global', field: '' }
}
function addSwitchBranch(d) {
  if (!Array.isArray(d.transform_config)) d.transform_config = []
  d.transform_config.push({ condition: null, value: null })
}
function addMapPair(d) {
  if (!d.transform_map_pairs) d.transform_map_pairs = []
  d.transform_map_pairs.push({ key: '', value: '' })
}
async function loadSourceValueOptions(sourceId, field) {
  if (!sourceId || !field) { sourceValueOptions.value = []; return }
  try {
    const { data } = await api.get('/configurator/derivation-value-options/', { params: { source_type: sourceId, source_field: field } })
    sourceValueOptions.value = data.source_options || []
  } catch { sourceValueOptions.value = [] }
}
async function loadTargetValueOptions(d) {
  if (!d.target_type || !d.target_param) { d.target_value_options = []; return }
  try {
    const { data } = await api.get('/configurator/derivation-value-options/', { params: { target_type: d.target_type, target_param: d.target_param } })
    d.target_value_options = data.target_options || []
  } catch { d.target_value_options = [] }
}
async function loadConditionValueOptions(namespacedField) {
  const sel = drSelection.value
  const sourceId = sel ? sel.sourceId : null
  if (!sourceId || !namespacedField) return []
  try {
    const { data } = await api.get('/configurator/derivation-value-options/', { params: { source_type: sourceId, condition_field: namespacedField } })
    return data.condition_options || []
  } catch { return [] }
}
async function deleteDerivationRule(id) {
  if (!confirm('Delete?')) return
  if (id) await api.delete(`/configurator/admin/derivation-rules/${id}/`)
  derivationRules.value = derivationRules.value.filter(x => x.id !== id)
}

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

/* ── Derivation Rules: Source → Field tree + rule editor ── */
.dr-left { width: 260px; }
.dr-scope-help { border: 1px solid #e5e7eb; border-radius: 8px; background: #f8fafc; margin-bottom: 14px; }
.scope-help-toggle {
  width: 100%; text-align: left; background: none; border: none;
  padding: 10px 12px; cursor: pointer; font-size: 13px; color: #333;
  display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
}
.scope-help-toggle:hover { background: #eef2ff; }
.scope-help-caret { color: #666; min-width: 12px; }
.scope-help-short { color: #666; font-weight: 400; }
.scope-help-body { padding: 4px 12px 12px 32px; font-size: 13px; color: #444; }
.scope-help-body p { margin: 4px 0; }
.scope-help-h { margin: 10px 0 4px; font-size: 12px; color: #333; }
.scope-help-list { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 4px; }
.scope-help-list code { font-size: 12px; color: #2563eb; background: #eef2ff; padding: 1px 5px; border-radius: 4px; }
.scope-help-divider { border: none; border-top: 1px solid #e5e7eb; margin: 12px 0; }
.scope-help-table { border-collapse: collapse; width: 100%; font-size: 12px; margin: 6px 0 4px; }
.scope-help-table th, .scope-help-table td { border: 1px solid #e5e7eb; padding: 5px 8px; text-align: left; vertical-align: top; }
.scope-help-table th { background: #eef2ff; color: #374151; font-weight: 600; }
.scope-help-table code { color: #2563eb; background: #eef2ff; padding: 1px 4px; border-radius: 3px; font-size: 11px; }
.dr-tree { display: flex; flex-direction: column; gap: 2px; }
.dr-source-row, .dr-field-row { display: flex; gap: 8px; align-items: center; padding: 6px 8px; cursor: pointer; border-radius: 4px; font-size: 13px; }
.dr-source-row:hover, .dr-field-row:hover { background: #f0f4ff; }
.dr-field-row.has-rules { background: #e6f4ea; }
.dr-field-row.has-rules:hover { background: #d4edda; }
.dr-source-row.active, .dr-field-row.active { background: #e3edff; font-weight: 600; }
.dr-source-row .label, .dr-field-row .label { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.dr-source-row .code, .dr-field-row code { font-size: 11px; color: #888; white-space: nowrap; }
.dr-caret { width: 12px; color: #999; font-size: 11px; }
.dr-source-fields { margin-left: 16px; border-left: 1px solid #e5e7eb; padding-left: 8px; }
.dr-group { margin: 4px 0; }
.dr-group-head { display: flex; align-items: center; gap: 6px; padding: 3px 8px; cursor: pointer; border-radius: 3px; user-select: none; }
.dr-group-head:hover { background: #f0f4ff; }
.dr-group-label { font-size: 11px; text-transform: uppercase; letter-spacing: .03em; color: #9aa0a6; }
.dr-group-fields { padding-left: 8px; }
.dr-right { padding-left: 4px; }
.pane-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }
.pane-head h3 { margin: 0; font-size: 15px; }
.dr-rule-card { border: 1px solid #e5e7eb; border-radius: 8px; padding: 10px 12px; margin-bottom: 10px; background: #fff; }
.dr-rule-card.row-unsaved { background: #fff8e1; }
.dr-rule-head { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; }
.dr-head-actions { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.dr-sort-label { font-size: 12px; color: #666; }
.dr-compact-grid { display: grid; grid-template-columns: 1.5fr 1.2fr 1.1fr 1.1fr; gap: 8px; margin-bottom: 8px; }
.dr-compact-grid-3 { grid-template-columns: 1.6fr 0.6fr 0.8fr; }
.dr-cell { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.dr-cell > select, .dr-cell > input { width: 100%; box-sizing: border-box; }
.dr-cell-label { font-size: 11px; color: #888; text-transform: uppercase; letter-spacing: .03em; }
.dr-extra-block { margin-bottom: 8px; }
.dr-if-row { display: flex; align-items: flex-start; gap: 8px; margin-top: 4px; }
.dr-if-label { display: flex; align-items: center; gap: 4px; font-size: 12px; color: #555; white-space: nowrap; padding-top: 4px; }
.dr-help-wrap { position: relative; display: inline-flex; }
.dr-help-btn { width: 16px; height: 16px; line-height: 14px; padding: 0; border-radius: 50%; border: 1px solid #9aa0a6; background: #fff; color: #666; font-size: 11px; cursor: pointer; }
.dr-help-btn:hover { background: #eef2ff; border-color: #2563eb; color: #2563eb; }
.dr-help-popup { position: absolute; z-index: 20; top: 20px; left: 0; width: max-content; max-width: min(320px, 60vw); padding: 8px 10px; font-size: 12px; line-height: 1.35; color: #333; background: #fff; border: 1px solid #d0d7de; border-radius: 6px; box-shadow: 0 4px 12px rgba(0,0,0,.12); white-space: normal; overflow-wrap: anywhere; text-align: left; }
.dr-if-row .condition-builder { flex: 1; min-width: 300px; }
.dr-code { width: 200px !important; flex: 0 0 auto !important; }
.dr-code-badge { font-family: monospace; font-size: 12px; color: #555; background: #f0f0f0; border-radius: 4px; padding: 2px 8px; }
.btn-add-mini { background: none; border: 1px solid #1976d2; color: #1976d2; padding: 2px 8px; border-radius: 3px; cursor: pointer; font-size: 12px; }
.switch-editor { display: flex; flex-direction: column; gap: 6px; flex: 1; min-width: 280px; }
.switch-branch { border: 1px solid #e5e7eb; border-radius: 6px; padding: 8px; background: #fafafa; display: flex; flex-direction: column; gap: 6px; }
.switch-branch-value { display: flex; gap: 6px; align-items: center; }
.switch-arrow { color: #888; }
.dr-inline { display: flex; align-items: center; gap: 4px; font-size: 12px; color: #555; white-space: nowrap; }
.dr-inline input.cell-input { width: 60px; }
.spacer { flex: 1; }
.dr-rule-row { display: flex; gap: 10px; align-items: center; margin-bottom: 8px; flex-wrap: wrap; }
.dr-rule-row > label { flex: 0 0 70px; font-size: 12px; color: #666; }
.dr-config { width: 200px; }
.dr-cond { align-items: flex-start; }
.dr-cond .condition-builder { flex: 1; min-width: 300px; }
</style>
