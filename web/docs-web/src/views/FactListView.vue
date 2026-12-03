<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import PageHeader from '../components/PageHeader.vue'
import { api, formatNum } from '../api'

const router = useRouter()
const loading = ref(false)
const meta = ref({ entity_type: [], fact_state: [] })
const rows = ref([])
const total = ref(0)
const query = reactive({ entity_type: 'batch', entity_key: '', field_code: '', state: '', q: '', page: 1, page_size: 50 })

async function load() {
  loading.value = true
  try {
    const data = await api.facts(query)
    rows.value = data.items || []
    total.value = data.total || 0
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}
function search() {
  query.page = 1
  load()
}
function stateTag(state) {
  return state === 'confirmed' ? 'success' : state === 'void' ? 'info' : state === 'conflict' ? 'danger' : 'warning'
}
function displayValue(row) {
  if (row.value_text) return row.value_text
  if (row.value_num !== null && row.value_num !== undefined && Number(row.value_num) !== 0) return formatNum(row.value_num)
  if (row.value_num === 0) return '0'
  return '—'
}
async function voidFact(row) {
  let reason = ''
  try {
    const res = await ElMessageBox.prompt('填写作废原因（写入备注）', `作废事实 ${row.fact_no}`, {
      confirmButtonText: '作废', cancelButtonText: '取消', inputPattern: /\S+/, inputErrorMessage: '原因不能为空', type: 'warning',
    })
    reason = res.value
  } catch (e) {
    return
  }
  try {
    await api.voidFact(row.id, { reason })
    ElMessage.success('已作废')
    load()
  } catch (e) {
    ElMessage.error(e.message)
  }
}
onMounted(async () => {
  try {
    meta.value = await api.meta()
  } catch (e) {
    ElMessage.error(e.message)
  }
  await load()
})
</script>

<template>
  <div class="page">
    <PageHeader title="事实列表" desc="事实是判定与文档的唯一数据来源；作废只改状态、不删除记录。">
      <el-button type="primary" :icon="'EditPen'" @click="router.push('/facts/new')">录入事实</el-button>
    </PageHeader>

    <div class="card">
      <div class="filter-bar">
        <el-select v-model="query.entity_type" placeholder="实体类型" clearable style="width: 130px" @change="search">
          <el-option v-for="o in meta.entity_type" :key="o.value" :label="o.label" :value="o.value" />
        </el-select>
        <el-input v-model="query.entity_key" placeholder="业务键（批次号 / 产品编码）" clearable style="width: 220px" @keyup.enter="search" />
        <el-input v-model="query.field_code" placeholder="字段编码，如 F25" clearable style="width: 160px" @keyup.enter="search" />
        <el-select v-model="query.state" placeholder="状态" clearable style="width: 120px" @change="search">
          <el-option v-for="o in meta.fact_state" :key="o.value" :label="o.label" :value="o.value" />
        </el-select>
        <el-input v-model="query.q" placeholder="单号 / 原文 / 业务键" clearable style="width: 200px" @keyup.enter="search" />
        <el-button type="primary" :icon="'Search'" @click="search">查询</el-button>
      </div>

      <el-table :data="rows" v-loading="loading" size="small" empty-text="没有符合条件的事实">
        <el-table-column label="单号" width="160">
          <template #default="{ row }"><span class="mono">{{ row.fact_no }}</span></template>
        </el-table-column>
        <el-table-column label="实体" width="100">
          <template #default="{ row }">{{ row.entity_type_label }}</template>
        </el-table-column>
        <el-table-column label="业务键" min-width="160" show-overflow-tooltip>
          <template #default="{ row }"><span class="mono">{{ row.entity_key }}</span></template>
        </el-table-column>
        <el-table-column label="字段" width="170">
          <template #default="{ row }">
            <span class="mono">{{ row.field_code }}</span>
          </template>
        </el-table-column>
        <el-table-column label="值" min-width="150">
          <template #default="{ row }">
            <span class="num">{{ displayValue(row) }}</span>
            <span v-if="row.unit" class="muted"> {{ row.unit }}</span>
          </template>
        </el-table-column>
        <el-table-column label="缺失原因" width="110">
          <template #default="{ row }">{{ row.null_reason && row.null_reason !== 'none' ? row.null_reason_label : '—' }}</template>
        </el-table-column>
        <el-table-column label="口径" prop="variant_label" width="80" />
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="stateTag(row.state)" size="small" effect="light">{{ row.state_label }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="确认人 / 时间" min-width="170">
          <template #default="{ row }">
            <template v-if="row.confirmed_by">
              <div>{{ row.confirmed_by.name }}</div>
              <div class="muted small">{{ row.confirmed_at || '' }}</div>
            </template>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="80" fixed="right">
          <template #default="{ row }">
            <el-button v-if="row.state !== 'void'" link type="danger" @click="voidFact(row)">作废</el-button>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
      </el-table>

      <div class="table-foot">
        <span>共 {{ total }} 条</span>
        <el-pagination v-model:current-page="query.page" v-model:page-size="query.page_size" :page-sizes="[50, 100, 200]"
          :total="total" layout="sizes, prev, pager, next, jumper" background @current-change="load" @size-change="search" />
      </div>
    </div>
  </div>
</template>
<style scoped>
.small { font-size: 11px; }
</style>
