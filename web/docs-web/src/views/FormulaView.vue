<script setup>
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import PageHeader from '../components/PageHeader.vue'
import { api } from '../api'

const formulas = ref([])
const current = ref(null)
const detail = ref(null)
const loading = ref(false)
const loadingDetail = ref(false)

const summary = computed(() => (detail.value && detail.value.summary) || {})

async function loadFormulas() {
  loading.value = true
  try {
    const data = await api.formulas()
    formulas.value = data.items || []
    if (!current.value && formulas.value.length) await select(formulas.value[0])
    else if (current.value) {
      const again = formulas.value.find((f) => f.id === current.value.id)
      if (again) current.value = again
    }
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

async function select(item) {
  current.value = item
  loadingDetail.value = true
  try {
    detail.value = await api.formula(item.id)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loadingDetail.value = false
  }
}

function pct(v) {
  if (v === null || v === undefined || v === '') return '—'
  const n = Number(v)
  if (Number.isNaN(n)) return String(v)
  return n.toFixed(3).replace(/0+$/, '').replace(/\.$/, '') + '%'
}

function verdictTag(verdict) {
  return verdict === 'fail' ? 'danger' : verdict === 'pass' ? 'success' : 'info'
}

onMounted(loadFormulas)
</script>

<template>
  <div class="page">
    <PageHeader title="配方成分" desc="配方组 → 成分行 → 与启用禁用清单（CN / RU / RU92）逐条精确比对；命中即给出清单版本、行号与条目名。">
      <el-button :icon="'Refresh'" @click="loadFormulas">刷新</el-button>
    </PageHeader>

    <div class="layout">
      <div class="card lists" v-loading="loading">
        <div class="card-head"><h2>配方组</h2></div>
        <div class="card-body">
          <div v-for="item in formulas" :key="item.id" class="list-item"
            :class="{ active: current && current.id === item.id }" @click="select(item)">
            <div class="list-top">
              <strong>{{ item.variant_label }}</strong>
              <el-tag size="small" effect="plain">{{ item.version }}</el-tag>
            </div>
            <div class="list-sub">{{ item.product ? item.product.name : '—' }}</div>
            <div class="list-sub">
              成分 {{ item.line_count }} · 命中 <span :class="item.hit_count ? 'bad' : ''">{{ item.hit_count }}</span>
              · 缺 CAS {{ item.line_count - item.cas_count }}
            </div>
            <div class="list-sub">{{ item.formula_type_label }} · 投放率 {{ item.dosage_rate }} · {{ item.state_label }}</div>
          </div>
          <el-empty v-if="!formulas.length && !loading" description="暂无配方" :image-size="60" />
        </div>
      </div>

      <div class="right" v-loading="loadingDetail">
        <div class="stat-grid" v-if="detail">
          <div class="stat accent">
            <div class="label">成分行</div>
            <div class="value">{{ summary.total_count }}</div>
            <div class="sub">{{ detail.flavor_code }} · 投放率 {{ detail.dosage_rate }}</div>
          </div>
          <div class="stat danger">
            <div class="label">命中禁用物质</div>
            <div class="value">{{ summary.hit_count }}</div>
            <div class="sub">逐条比对启用清单</div>
          </div>
          <div class="stat ok">
            <div class="label">未见命中</div>
            <div class="value">{{ summary.clear_count }}</div>
            <div class="sub">清单中无同名/同 CAS 条目</div>
          </div>
          <div class="stat warn">
            <div class="label">缺 CAS 号</div>
            <div class="value">{{ summary.cas_missing }}</div>
            <div class="sub">只能按名称精确比对</div>
          </div>
        </div>

        <div class="card" v-if="detail">
          <div class="filter-bar">
            <span class="muted">比对基准</span>
            <el-tag v-for="b in detail.banlists" :key="b.list_code" size="small" effect="plain">
              {{ b.list_code }} {{ b.version_label }} · {{ b.line_count }} 行
            </el-tag>
            <div class="spacer" />
            <span class="muted">{{ summary.compare_mode }}</span>
            <el-tag :type="verdictTag(summary.verdict)" effect="dark">{{ summary.verdict_label }}</el-tag>
          </div>
          <el-table :data="detail.ingredients" size="small" empty-text="该配方没有成分行">
            <el-table-column label="行号" prop="seq" width="54" align="center" />
            <el-table-column label="中文名" min-width="150" show-overflow-tooltip>
              <template #default="{ row }">{{ row.material_name_cn || '—' }}</template>
            </el-table-column>
            <el-table-column label="英文名" min-width="96" show-overflow-tooltip>
              <template #default="{ row }">{{ row.material_name_en || '—' }}</template>
            </el-table-column>
            <el-table-column label="CAS 号" width="104">
              <template #default="{ row }"><span class="mono">{{ row.cas_no || row.cas_raw || '—' }}</span></template>
            </el-table-column>
            <el-table-column label="香精内 %" width="86" align="right">
              <template #default="{ row }"><span class="num">{{ pct(row.pct_flavor) }}</span></template>
            </el-table-column>
            <el-table-column label="成品 %" width="82" align="right">
              <template #default="{ row }"><span class="num">{{ pct(row.pct_finished) }}</span></template>
            </el-table-column>
            <el-table-column label="类型" prop="kind_label" width="88" />
            <el-table-column label="合规" width="98">
              <template #default="{ row }">
                <el-tag :type="row.status === 'hit' ? 'danger' : 'success'" size="small" effect="light">
                  {{ row.status_label }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="命中清单条目" min-width="240">
              <template #default="{ row }">
                <span v-if="!row.matches.length" class="muted">—</span>
                <div v-for="m in row.matches" :key="m.line_id" class="hit">
                  <el-tag size="small" type="danger" effect="plain" :title="m.list_code + ' ' + m.version_label">{{ m.list_code }}</el-tag>
                  <span class="mono">第 {{ m.seq }} 行</span>
                  <span class="hit-name" :title="m.list_code + ' ' + m.version_label + ' · 第 ' + m.seq + ' 行 · ' + (m.name_cn || m.cas_no || '')">{{ m.name_cn }}</span>
                </div>
              </template>
            </el-table-column>
          </el-table>
          <div class="table-foot">
            <span>共 {{ summary.total_count }} 条成分</span>
            <span class="muted">命中按「清单条目 = 成分」精确比对；缺 CAS 号的成分只按中文名/英文名比对，不视为已排除风险</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.layout { display: grid; grid-template-columns: 250px minmax(0, 1fr); gap: 14px; align-items: start; }
.right { min-width: 0; }
.list-item { padding: 10px 12px; border: 1px solid var(--line); border-radius: 6px; cursor: pointer; margin-bottom: 8px; }
.list-item:hover { border-color: #93b4f8; }
.list-item.active { border-color: var(--brand); background: var(--brand-soft); }
.list-top { display: flex; align-items: center; justify-content: space-between; margin-bottom: 2px; }
.list-sub { color: var(--ink-3); font-size: 11.5px; line-height: 17px; }
.bad { color: var(--danger); font-weight: 600; }
.hit { display: flex; align-items: center; gap: 6px; line-height: 22px; }
.hit-name { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>
