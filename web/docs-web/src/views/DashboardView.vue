<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import PageHeader from '../components/PageHeader.vue'
import { api } from '../api'
import { session } from '../session'
import { reasonList } from '../utils/format'

const router = useRouter()
const loading = ref(false)
const data = ref(null)

async function load() {
  loading.value = true
  try {
    data.value = await api.dashboard()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

onMounted(load)

function openDoc(id) {
  if (id) router.push(`/documents/${id}`)
}
function stateTag(state) {
  return state === 'issued' ? 'success' : state === 'void' ? 'info' : 'warning'
}
</script>

<template>
  <div class="page" v-loading="loading">
    <PageHeader
      title="工作台"
      :desc="`当前账号：${(session.me && session.me.name) || ''}　今日：${new Date().toLocaleDateString('zh-CN')}`"
    >
      <el-button :icon="'Refresh'" @click="load">刷新</el-button>
      <el-button type="primary" :icon="'EditPen'" @click="router.push('/facts/new')">录入事实</el-button>
    </PageHeader>

    <div class="stat-grid" v-if="data">
      <div class="stat accent">
        <div class="label">作业单</div>
        <div class="value">{{ data.batches.total }}</div>
        <div class="sub">进行中 {{ data.batches.running }} · 已完成 {{ data.batches.done }} · 作废 {{ data.batches.void }}</div>
      </div>
      <div class="stat warn">
        <div class="label">待走步骤</div>
        <div class="value">{{ data.batches.todo }}</div>
        <div class="sub">产出的文件 {{ data.batches.artifacts }} 个</div>
      </div>
      <div class="stat ok">
        <div class="label">事实条目</div>
        <div class="value">{{ data.facts.total }}</div>
        <div class="sub">待确认 {{ data.facts.pending }} · 已确认 {{ data.facts.confirmed }}</div>
      </div>
      <div class="stat">
        <div class="label">禁用清单</div>
        <div class="value">{{ data.banlists.lines }}</div>
        <div class="sub">已生效版本 {{ data.banlists.versions }} 个</div>
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <h2>常用入口</h2>
        <span class="muted">做资料去「批次作业」：一个批次一张单，① 核对 → ② PCT → ③ MSDS → ④ CoA → ⑤ TDS</span>
      </div>
      <div class="card-body quick">
        <el-button type="primary" @click="router.push('/batches')">批次作业（含 ② PCT / 色素成分填写）</el-button>
        <el-button @click="router.push('/formulas')">配方成分</el-button>
        <el-button @click="router.push('/banlists')">禁用清单</el-button>
        <el-button @click="router.push('/documents')">文档台账</el-button>
        <el-button @click="router.push('/facts/new')">录入事实</el-button>
      </div>
    </div>

    <div class="card" v-if="data">
      <div class="card-head">
        <h2>最近作业单</h2>
        <el-button link type="primary" @click="router.push('/batches')">进入批次作业</el-button>
      </div>
      <div class="card-body tight">
        <el-table :data="data.batches.recent" size="small" empty-text="还没有作业单">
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
          <el-table-column label="产物" width="70" align="right" prop="artifact_count" />
        </el-table>
      </div>
    </div>

    <div class="card" v-if="data && data.documents.total">
      <div class="card-head">
        <h2>历史登记文档（旧 pilot）</h2>
        <el-button link type="primary" @click="router.push('/checks')">查看全部</el-button>
      </div>
      <div class="card-body tight">
        <el-table :data="data.pending_documents" size="small" empty-text="暂无待核文档">
          <el-table-column label="文档编号" min-width="150">
            <template #default="{ row }">
              <el-link type="primary" @click="openDoc(row.document_id)">{{ row.document_name }}</el-link>
            </template>
          </el-table-column>
          <el-table-column label="产品" prop="product.name" min-width="180" show-overflow-tooltip />
          <el-table-column label="批次" prop="batch.name" width="130" />
          <el-table-column label="判定" width="200">
            <template #default="{ row }">
              <span class="num">{{ row.tested_count }}/{{ row.total_count }}</span>
              <span class="muted"> · 合格 {{ row.pass_count }} · 待测 {{ row.pending_count }} · 不合格 {{ row.fail_count }}</span>
            </template>
          </el-table-column>
          <el-table-column label="待补原因" min-width="200">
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
      </div>
    </div>

    <div class="card" v-if="data">
      <div class="card-head">
        <h2>最近文档</h2>
        <el-button link type="primary" @click="router.push('/documents')">进入台账</el-button>
      </div>
      <div class="card-body tight">
        <el-table :data="data.recent_documents" size="small">
          <el-table-column label="文档编号" min-width="150">
            <template #default="{ row }">
              <el-link type="primary" @click="openDoc(row.id)">{{ row.name }}</el-link>
            </template>
          </el-table-column>
          <el-table-column label="类型" prop="doc_type_label" width="120" />
          <el-table-column label="版本" width="70">
            <template #default="{ row }">v{{ row.revision }}</template>
          </el-table-column>
          <el-table-column label="产品" prop="product.name" min-width="180" show-overflow-tooltip />
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <el-tag :type="stateTag(row.state)" size="small" effect="light">{{ row.state_label }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="签发日" prop="issued_on" width="110" />
        </el-table>
      </div>
    </div>
  </div>
</template>
<style scoped>
.quick { display: flex; flex-wrap: wrap; gap: 8px; }
.reason-tag { margin: 1px 4px 1px 0; }
</style>
