<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import PageHeader from '../components/PageHeader.vue'
import { api } from '../api'

const loading = ref(false)
const rows = ref([])
const total = ref(0)
const byStep = ref({})
const byMarket = ref({})
const query = reactive({ q: '', work_state: '', step_code: '', market: '', page: 1, page_size: 30 })

const STEPS = [
  { code: '', label: '全部' },
  { code: 'pct', label: 'PCT' },
  { code: 'msds', label: 'MSDS' },
  { code: 'coa', label: 'CoA' },
  { code: 'tds', label: 'TDS' },
  { code: 'check', label: '核对表' },
]
const MARKETS = [
  { code: '', label: '全部去向' },
  { code: 'customer', label: '客户版' },
  { code: 'customs', label: '海关版' },
  { code: 'none', label: '通用' },
]
const totalAll = computed(() => Object.values(byStep.value).reduce((a, b) => a + b, 0))
const stepCount = (code) => (code ? byStep.value[code] || 0 : totalAll.value)
const marketCount = (code) => (code ? byMarket.value[code] || 0 : Object.values(byMarket.value).reduce((a, b) => a + b, 0))

async function load() {
  loading.value = true
  try {
    const data = await api.artifacts(query)
    rows.value = data.items || []
    total.value = data.total || 0
    byStep.value = data.by_step || {}
    byMarket.value = data.by_market || {}
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

function pickStep(code) {
  query.step_code = code
  query.page = 1
  load()
}

function search() {
  query.page = 1
  load()
}

onMounted(load)
</script>

<template>
  <div class="page">
    <PageHeader title="文档台账" desc="五步作业产出的全部文件，按类型与去向分开看。">
      <el-button :icon="'Refresh'" @click="load">刷新</el-button>
    </PageHeader>

    <el-radio-group :model-value="query.step_code" size="small" style="margin-bottom: 10px" @change="pickStep">
      <el-radio-button v-for="s in STEPS" :key="s.code" :value="s.code">
        {{ s.label }} {{ stepCount(s.code) }}
      </el-radio-button>
    </el-radio-group>

    <div class="card">
      <div class="filter-bar">
        <el-input v-model="query.q" placeholder="文件名 / 作业单 / 批号" clearable style="width: 240px" @keyup.enter="search" @clear="search" />
        <el-select v-model="query.market" placeholder="去向" clearable style="width: 130px" @change="search">
          <el-option v-for="m in MARKETS.slice(1)" :key="m.code" :label="m.label + '（' + marketCount(m.code) + '）'" :value="m.code" />
        </el-select>
        <el-select v-model="query.work_state" placeholder="作业单状态" clearable style="width: 150px" @change="search">
          <el-option label="已完成" value="done" />
          <el-option label="进行中" value="running" />
          <el-option label="草稿" value="draft" />
          <el-option label="已作废" value="void" />
        </el-select>
        <el-button type="primary" :icon="'Search'" @click="search">查询</el-button>
      </div>
      <el-table :data="rows" v-loading="loading" size="small" empty-text="这一类还没有产物">
        <el-table-column label="作业单" min-width="230">
          <template #default="{ row }">
            <span class="mono">{{ row.work ? row.work.name : '—' }}</span>
            <el-tag v-if="row.work && row.work.state === 'void'" type="info" size="small" style="margin-left: 6px">已作废</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="步骤" width="90" prop="step_code" />
        <el-table-column label="去向" width="90">
          <template #default="{ row }">{{ row.market_label || '通用' }}</template>
        </el-table-column>
        <el-table-column label="文件" min-width="330">
          <template #default="{ row }"><span class="mono">{{ row.file_name }}</span></template>
        </el-table-column>
        <el-table-column label="大小" width="90" align="right">
          <template #default="{ row }">{{ (row.file_size / 1024).toFixed(1) }} KB</template>
        </el-table-column>
        <el-table-column label="生成时间" width="150">
          <template #default="{ row }"><span class="muted">{{ row.generated_at || '—' }}</span></template>
        </el-table-column>
      </el-table>
      <div class="table-foot">
        <span>共 {{ total }} 条</span>
        <el-pagination
          v-model:current-page="query.page"
          v-model:page-size="query.page_size"
          :page-sizes="[30, 60, 120]"
          :total="total"
          layout="sizes, prev, pager, next, jumper"
          background
          @current-change="load"
          @size-change="search"
        />
      </div>
    </div>
  </div>
</template>
