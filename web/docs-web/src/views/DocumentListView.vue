<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import PageHeader from '../components/PageHeader.vue'
import { api } from '../api'
import { canIssue } from '../session'

const router = useRouter()
const loading = ref(false)
const meta = ref({ doc_type: [], variant: [] })
const rows = ref([])
const total = ref(0)
const query = reactive({ q: '', doc_type: '', variant: '', state: '', page: 1, page_size: 20 })

async function loadMeta() {
  try {
    meta.value = await api.meta()
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function load() {
  loading.value = true
  try {
    const data = await api.documents(query)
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

function reset() {
  query.q = ''
  query.doc_type = ''
  query.variant = ''
  query.state = ''
  query.page = 1
  load()
}

function stateTag(state) {
  return state === 'issued' ? 'success' : state === 'void' ? 'info' : 'warning'
}

onMounted(async () => {
  await loadMeta()
  await load()
})
</script>

<template>
  <div class="page">
    <PageHeader title="文档台账" desc="按产品 / 批次 / 单据类型维度的文档清单；点击编号查看判定明细与版本链。">
      <el-button v-if="canIssue()" type="primary" plain :icon="'Plus'" disabled title="建单入口二期开放">新建文档</el-button>
    </PageHeader>

    <div class="card">
      <div class="filter-bar">
        <el-input v-model="query.q" placeholder="编号 / 业务键 / 签发人" clearable style="width: 220px" @keyup.enter="search" />
        <el-select v-model="query.doc_type" placeholder="单据类型" clearable style="width: 150px" @change="search">
          <el-option v-for="o in meta.doc_type" :key="o.value" :label="o.label" :value="o.value" />
        </el-select>
        <el-select v-model="query.variant" placeholder="版本口径" clearable style="width: 130px" @change="search">
          <el-option v-for="o in meta.variant" :key="o.value" :label="o.label" :value="o.value" />
        </el-select>
        <el-select v-model="query.state" placeholder="状态" clearable style="width: 120px" @change="search">
          <el-option label="草稿" value="draft" />
          <el-option label="已签发" value="issued" />
          <el-option label="已作废" value="void" />
        </el-select>
        <el-button type="primary" :icon="'Search'" @click="search">查询</el-button>
        <el-button :icon="'RefreshLeft'" @click="reset">重置</el-button>
      </div>

      <el-table :data="rows" v-loading="loading" size="small" empty-text="没有符合条件的文档">
        <el-table-column label="文档编号" min-width="150">
          <template #default="{ row }">
            <el-link type="primary" class="mono" @click="router.push(`/documents/${row.id}`)">{{ row.name }}</el-link>
          </template>
        </el-table-column>
        <el-table-column label="类型" prop="doc_type_label" width="100" />
        <el-table-column label="版本" width="60" align="center">
          <template #default="{ row }">v{{ row.revision }}</template>
        </el-table-column>
        <el-table-column label="产品" min-width="225" show-overflow-tooltip>
          <template #default="{ row }">{{ (row.product && row.product.name) || '—' }}</template>
        </el-table-column>
        <el-table-column label="批次" width="110" show-overflow-tooltip>
          <template #default="{ row }">{{ (row.batch && row.batch.name) || '—' }}</template>
        </el-table-column>
        <el-table-column label="口径" prop="variant_label" width="72" />
        <el-table-column label="状态" width="86">
          <template #default="{ row }">
            <el-tag :type="stateTag(row.state)" size="small" effect="light">{{ row.state_label }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="判定 总/待/否" width="120" align="center">
          <template #default="{ row }">
            <span class="num">{{ row.check_total }}</span>
            <span class="muted"> / {{ row.check_pending }} / {{ row.check_fail }}</span>
          </template>
        </el-table-column>
        <el-table-column label="签发日" width="96">
          <template #default="{ row }">{{ row.issued_on || '—' }}</template>
        </el-table-column>
        <el-table-column label="签发人" width="84" show-overflow-tooltip>
          <template #default="{ row }">{{ row.signer_name || '—' }}</template>
        </el-table-column>
        <el-table-column label="更新时间" min-width="130">
          <template #default="{ row }"><span class="muted">{{ row.updated || '—' }}</span></template>
        </el-table-column>
      </el-table>

      <div class="table-foot">
        <span>共 {{ total }} 条</span>
        <el-pagination
          v-model:current-page="query.page"
          v-model:page-size="query.page_size"
          :page-sizes="[20, 50, 100]"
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
