<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import PageHeader from '../components/PageHeader.vue'
import { api } from '../api'

const router = useRouter()
const loading = ref(false)
const rows = ref([])
const total = ref(0)

async function load() {
  loading.value = true
  try {
    const data = await api.workTodos()
    rows.value = data.items || []
    total.value = data.total || 0
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

function stateTag(state) {
  return state === 'done' ? 'success' : state === 'running' ? 'warning' : 'info'
}

onMounted(load)
</script>

<template>
  <div class="page">
    <PageHeader title="待核汇总" desc="还没走完五步的作业单：缺哪一步、有没有产物，都在这儿。">
      <el-button :icon="'Refresh'" @click="load">刷新</el-button>
    </PageHeader>

    <div class="card">
      <el-table :data="rows" v-loading="loading" size="small" empty-text="没有还没走完的作业单">
        <el-table-column label="作业单" min-width="230">
          <template #default="{ row }">
            <el-link type="primary" class="mono" @click="router.push(`/batches/${row.id}`)">{{ row.name }}</el-link>
            <el-tag size="small" :type="stateTag(row.state)" effect="light" style="margin-left: 6px">{{ row.state_label }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="产品" min-width="170" show-overflow-tooltip>
          <template #default="{ row }">{{ (row.product && row.product.name) || '—' }}</template>
        </el-table-column>
        <el-table-column label="批号" width="120">
          <template #default="{ row }"><span class="mono">{{ row.lot_no || '—' }}</span></template>
        </el-table-column>
        <el-table-column label="进度" width="80" align="center">
          <template #default="{ row }">{{ row.step_done }}/{{ row.step_total }}</template>
        </el-table-column>
        <el-table-column label="还没做/没做完的步骤" min-width="280">
          <template #default="{ row }">
            <el-tag v-for="st in row.outstanding" :key="st.code" size="small" :type="st.state === 'running' ? 'warning' : 'info'" effect="plain" style="margin-right: 4px">
              {{ st.label }}
            </el-tag>
            <span v-if="!row.outstanding.length" class="muted">五步都做完了</span>
          </template>
        </el-table-column>
        <el-table-column label="产物" width="70" align="right" prop="artifact_count" />
        <el-table-column label="更新时间" width="150">
          <template #default="{ row }"><span class="muted">{{ row.updated_at || '—' }}</span></template>
        </el-table-column>
      </el-table>
      <div class="table-foot"><span>共 {{ total }} 张单没走完</span></div>
    </div>
  </div>
</template>
