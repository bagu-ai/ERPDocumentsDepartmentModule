<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import PageHeader from '../components/PageHeader.vue'
import { api, formatNum } from '../api'

const route = useRoute()
const router = useRouter()
const meta = ref({ entity_type: [], null_reason: [], variant: [], fact_state: [] })
const fields = ref([])
const fieldSearching = ref(false)
const existing = ref([])
const loadingExisting = ref(false)
const submitting = ref(false)
const formRef = ref(null)

const form = reactive({
  entity_type: 'batch',
  entity_key: '',
  field_code: '',
  value_num: '',
  value_text: '',
  unit: '',
  raw_text: '',
  variant: 'none',
  null_reason: 'none',
  state: 'confirmed',
  note: '',
})

const selectedField = computed(() => fields.value.find((f) => f.code === form.field_code) || null)
const isNumeric = computed(() => {
  const t = selectedField.value && selectedField.value.data_type
  return t === 'number' || t === 'integer'
})
const isEnum = computed(() => !!(selectedField.value && selectedField.value.data_type === 'enum'))
const enumOptions = computed(() => {
  const raw = selectedField.value && selectedField.value.enum_values
  if (!raw) return []
  if (Array.isArray(raw)) return raw.map((v) => ({ value: v, label: v }))
  return String(raw).split(/[,;\n]/).map((s) => s.trim()).filter(Boolean).map((v) => ({ value: v, label: v }))
})

async function searchFields(keyword) {
  fieldSearching.value = true
  try {
    const data = await api.fields({ q: keyword || '', page_size: 200 })
    fields.value = data.items || []
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    fieldSearching.value = false
  }
}

function onFieldChange() {
  const f = selectedField.value
  form.unit = (f && f.unit) || ''
  form.value_num = ''
  form.value_text = ''
  form.null_reason = 'none'
  if (f) form.entity_type = fieldScope(f)
}

function fieldScope(f) {
  // 字段注册表 entity_scope 决定事实挂在哪类实体上；unknown 时沿用当前选择
  const scope = (f && f.entity_scope) || ''
  const known = ['batch', 'product', 'formula']
  return known.includes(scope) ? scope : form.entity_type
}

async function loadExisting() {
  const key = form.entity_key.trim()
  if (!key) {
    existing.value = []
    return
  }
  loadingExisting.value = true
  try {
    const data = await api.facts({ entity_type: form.entity_type, entity_key: key, page_size: 50 })
    existing.value = data.items || []
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loadingExisting.value = false
  }
}

function resetForm(keepEntity = true) {
  form.field_code = ''
  form.value_num = ''
  form.value_text = ''
  form.unit = ''
  form.raw_text = ''
  form.null_reason = 'none'
  form.note = ''
  if (!keepEntity) {
    form.entity_key = ''
    existing.value = []
  }
}

async function submit() {
  if (!form.entity_key.trim()) {
    ElMessage.warning('请填写业务键（批次号 / 产品编码）')
    return
  }
  if (!form.field_code) {
    ElMessage.warning('请选择字段')
    return
  }
  if (isNumeric.value && !String(form.value_num).trim() && form.null_reason === 'none') {
    ElMessage.warning('数值型字段必须填数值，或选择缺失原因')
    return
  }
  submitting.value = true
  try {
    const body = {
      entity_type: form.entity_type,
      entity_key: form.entity_key.trim(),
      field_code: form.field_code,
      variant: form.variant,
      null_reason: form.null_reason,
      state: form.state,
    }
    if (isNumeric.value) body.value_num = Number(form.value_num)
    else body.value_text = form.value_text
    if (form.unit) body.unit = form.unit
    if (form.raw_text.trim()) body.raw_text = form.raw_text.trim()
    if (form.note.trim()) body.note = form.note.trim()
    const fact = await api.createFact(body)
    ElMessage.success(`已保存：${fact.fact_no}`)
    resetForm(true)
    await loadExisting()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    submitting.value = false
  }
}

onMounted(async () => {
  try {
    meta.value = await api.meta()
  } catch (e) {
    ElMessage.error(e.message)
  }
  await searchFields('')
  if (typeof route.query.entity_key === 'string') form.entity_key = route.query.entity_key
  if (typeof route.query.entity_type === 'string') form.entity_type = route.query.entity_type
  if (typeof route.query.field_code === 'string') form.field_code = route.query.field_code
  if (form.entity_key) await loadExisting()
})
</script>

<template>
  <div class="page">
    <PageHeader title="事实录入" desc="录入产品 / 批次的事实值与缺失原因；事实是判定与文档的唯一数据来源。">
      <el-button :icon="'Tickets'" @click="router.push('/facts')">查看事实列表</el-button>
    </PageHeader>

    <div class="layout">
      <div class="card entry">
        <div class="card-head"><h2>新建事实</h2></div>
        <div class="card-body">
          <el-form ref="formRef" :model="form" label-width="96px" label-position="right">
            <el-form-item label="实体类型">
              <el-select v-model="form.entity_type" style="width: 220px" @change="loadExisting">
                <el-option v-for="o in meta.entity_type" :key="o.value" :label="o.label" :value="o.value" />
              </el-select>
            </el-form-item>
            <el-form-item label="业务键" required>
              <el-input v-model="form.entity_key" placeholder="批次号 / 产品编码" style="width: 300px" @blur="loadExisting" />
              <span class="tip">同一实体的事实会聚合到该业务键下</span>
            </el-form-item>
            <el-form-item label="字段" required>
              <el-select
                v-model="form.field_code"
                filterable
                remote
                clearable
                reserve-keyword
                :remote-method="searchFields"
                :loading="fieldSearching"
                placeholder="输入编码或名称搜索（如 F25 / 压破力）"
                style="width: 420px"
                @change="onFieldChange"
              >
                <el-option v-for="f in fields" :key="f.code" :label="`${f.code} · ${f.name}`" :value="f.code">
                  <span class="mono">{{ f.code }}</span>
                  <span class="opt-name">{{ f.name }}</span>
                  <span class="opt-meta">{{ f.data_type_label }}{{ f.unit ? ' · ' + f.unit : '' }}</span>
                </el-option>
              </el-select>
            </el-form-item>

            <el-form-item v-if="selectedField" label="字段说明">
              <div class="field-meta">
                <el-tag size="small" effect="plain">{{ selectedField.data_type_label }}</el-tag>
                <el-tag v-if="selectedField.required" size="small" type="warning" effect="plain">必填项</el-tag>
                <span v-if="selectedField.unit" class="muted">单位 {{ selectedField.unit }}</span>
                <span v-if="selectedField.owner" class="muted">责任部门 {{ selectedField.owner }}</span>
                <span v-if="selectedField.source_ref" class="muted">来源 {{ selectedField.source_ref }}</span>
              </div>
            </el-form-item>

            <el-form-item v-if="isNumeric" label="数值" :required="form.null_reason === 'none'">
              <el-input v-model="form.value_num" placeholder="填写实测数值" style="width: 200px" :disabled="form.null_reason !== 'none'" />
              <span v-if="form.unit" class="tip">{{ form.unit }}</span>
            </el-form-item>
            <el-form-item v-else-if="isEnum" label="取值" :required="form.null_reason === 'none'">
              <el-select v-model="form.value_text" style="width: 260px" :disabled="form.null_reason !== 'none'">
                <el-option v-for="o in enumOptions" :key="o.value" :label="o.label" :value="o.value" />
              </el-select>
            </el-form-item>
            <el-form-item v-else label="文本值" :required="form.null_reason === 'none'">
              <el-input v-model="form.value_text" placeholder="填写文本值" style="width: 420px" :disabled="form.null_reason !== 'none'" />
            </el-form-item>

            <el-form-item label="缺失原因">
              <el-select v-model="form.null_reason" style="width: 220px">
                <el-option v-for="o in meta.null_reason" :key="o.value" :label="o.label" :value="o.value" />
              </el-select>
              <span class="tip">无值时必选，用于待核汇总的口径统计</span>
            </el-form-item>
            <el-form-item label="版本口径">
              <el-select v-model="form.variant" style="width: 180px">
                <el-option v-for="o in meta.variant" :key="o.value" :label="o.label" :value="o.value" />
              </el-select>
            </el-form-item>
            <el-form-item label="原文摘录">
              <el-input v-model="form.raw_text" type="textarea" :rows="2" placeholder="可选：检测报告原文片段" style="width: 420px" />
            </el-form-item>
            <el-form-item label="备注">
              <el-input v-model="form.note" type="textarea" :rows="2" placeholder="可选" style="width: 420px" />
            </el-form-item>
            <el-form-item label="录入后状态">
              <el-radio-group v-model="form.state">
                <el-radio value="confirmed">直接确认</el-radio>
                <el-radio value="pending">待确认</el-radio>
              </el-radio-group>
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="submitting" @click="submit">保存事实</el-button>
              <el-button @click="resetForm(true)">清空</el-button>
            </el-form-item>
          </el-form>
        </div>
      </div>

      <div class="card side">
        <div class="card-head">
          <h2>该实体已有事实</h2>
          <span class="muted">{{ existing.length }} 条</span>
        </div>
        <div class="card-body tight" v-loading="loadingExisting">
          <el-table :data="existing" size="small" empty-text="填写业务键后显示" max-height="520">
            <el-table-column label="单号" prop="fact_no" width="150">
              <template #default="{ row }"><span class="mono">{{ row.fact_no }}</span></template>
            </el-table-column>
            <el-table-column label="字段" width="150">
              <template #default="{ row }"><span class="mono">{{ row.field_code }}</span></template>
            </el-table-column>
            <el-table-column label="值">
              <template #default="{ row }">
                {{ row.value_text || (row.value_num ? formatNum(row.value_num) : '') || '—' }}
                <span v-if="row.unit" class="muted">{{ row.unit }}</span>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="80">
              <template #default="{ row }">
                <el-tag size="small" :type="row.state === 'confirmed' ? 'success' : row.state === 'void' ? 'info' : 'warning'" effect="light">{{ row.state_label }}</el-tag>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.layout { display: grid; grid-template-columns: minmax(620px, 1fr) minmax(420px, 0.8fr); gap: 14px; align-items: start; }
.side { position: sticky; top: 0; }
.tip { margin-left: 8px; color: var(--ink-3); font-size: 12px; }
.field-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.opt-name { margin-left: 8px; }
.opt-meta { margin-left: 8px; color: var(--ink-3); font-size: 11px; }
@media (max-width: 1280px) { .layout { grid-template-columns: 1fr; } }
</style>
