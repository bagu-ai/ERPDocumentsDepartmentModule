<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import PageHeader from '../components/PageHeader.vue'
import { api } from '../api'
import { reasonList } from '../utils/format'

const router = useRouter()
const loading = ref(false)
const rows = ref([])
const total = ref(0)
const query = reactive({ q: '', state: '', page: 1, page_size: 20 })

async function load() {
  loading.value = true
  try {
    const data = await api.checkSummary(query)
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
function percent(row) {
  if (!row.total_count) return 0
  return Math.round((row.tested_count / row.total_count) * 100)
}
function stateTag(state) {
  return state === 'issued' ? 'success' : state === 'void' ? 'info' : 'warning'
}
onMounted(load)
</script>

<template>
  <div class="page">
    <PageHeader title="待核汇总" desc="以文档为单位汇总判定完成度；待测项与不合格项会在这里暴露，用于安排补测。">
      <el-button :icon="'Refresh'" @click="load">刷新</el-button>
    </PageHeader>

    <div class="card">
      <div class="filter-bar">
        <el-input v-model="query.q" placeholder="文档编号" clearable style="width: 220px" @keyup.enter="search" />
        <el-select v-model="query.state" placeholder="文档状态" clearable style="width: 130px" @change="search">
          <el-option label="草稿" value="draft" />
          <el-option label="已签发" value="issued" />
          <el-option label="已作废" value="void" />
        </el-select>
        <el-button type="primary" :icon="'Search'" @click="search">查询</el-button>
      </div>

      <el-table :data="rows" v-loading="loading" size="small" empty-text="暂无汇总数据">
        <el-table-column label="文档编号" min-width="160">
          <template #default="{ row }">
            <el-link type="primary" class="mono" @click="router.push(`/documents/${row.document_id}`)">{{ row.document_name }}</el-link>
          </template>
        </el-table-column>
        <el-table-column label="产品" min-width="230" show-overflow-tooltip>
          <template #default="{ row }">{{ (row.product && row.product.name) || '—' }}</template>
        </el-table-column>
        <el-table-column label="批次" width="130">
          <template #default="{ row }">{{ (row.batch && row.batch.name) || '—' }}</template>
        </el-table-column>
        <el-table-column label="状态" width="92">
          <template #default="{ row }">
            <el-tag :type="stateTag(row.state)" size="small" effect="light">{{ row.state === 'issued' ? '已签发' : row.state === 'void' ? '已作废' : '草稿' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="完成度" min-width="180">
          <template #default="{ row }">
            <el-progress :percentage="percent(row)" :stroke-width="10" :text-inside="true"
              :status="row.fail_count > 0 ? 'exception' : row.pending_count > 0 ? 'warning' : 'success'" />
            <span class="muted num">{{ row.tested_count }}/{{ row.total_count }}</span>
          </template>
        </el-table-column>
        <el-table-column label="合格" prop="pass_count" width="70" align="center" />
        <el-table-column label="不合格" width="78" align="center">
          <template #default="{ row }">
            <span :class="row.fail_count > 0 ? 'bad' : 'muted'">{{ row.fail_count }}</span>
          </template>
        </el-table-column>
        <el-table-column label="待测" prop="pending_count" width="70" align="center" />
        <el-table-column label="不适用" prop="na_count" width="80" align="center" />
        <el-table-column label="待补原因" min-width="220">
          <template #default="{ row }">
            <template v-if="reasonList(row.pending_reasons).length">
              <el-tag v-for="r in reasonList(row.pending_reasons)" :key="r.label" size="small" type="warning" effect="plain" class="reason-tag">
                {{ r.label }}<span v-if="r.count > 1">×{{ r.count }}</span>
              </el-tag>
            </template>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
      </el-table>

      <div class="table-foot">
        <span>共 {{ total }} 条</span>
        <el-pagination v-model:current-page="query.page" v-model:page-size="query.page_size" :page-sizes="[20, 50, 100]"
          :total="total" layout="sizes, prev, pager, next" background @current-change="load" @size-change="search" />
      </div>
    </div>
  </div>
</template>

<style scoped>
.bad { color: var(--danger); font-weight: 600; }
.reason-tag { margin: 1px 4px 1px 0; }
</style>
