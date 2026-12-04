<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import PageHeader from '../components/PageHeader.vue'
import { api } from '../api'

const router = useRouter()

// 只有这一件事：认领一个已有批次，或（批次还没进 ERP 时）手工建一个
const STEPS = ['成分表与核对', 'PCT', 'MSDS', 'CoA', 'TDS']
const mode = ref('pick')
const pending = ref([])
const pendingQuery = ref('')
const pendingLoading = ref(false)
const picked = ref(null)
const saving = ref(false)

const form = reactive({
  product_text: '',
  lot_no: '',
  production_date: '',
  flavor_code: '',
  flavor_name: '',
  particle_size: '',
  unit_weight: '',
  note: '',
})

async function loadPending() {
  pendingLoading.value = true
  try {
    const got = await api.pendingBatches({ q: pendingQuery.value })
    pending.value = got.items || []
    if (picked.value && !pending.value.some((b) => b.id === picked.value.id)) picked.value = null
  } catch (e) {
    ElMessage.error(e.message || '读不到待开单批次')
  } finally {
    pendingLoading.value = false
  }
}

function pickBatch(row) {
  picked.value = row
}

async function submit() {
  let payload
  if (mode.value === 'pick') {
    if (!picked.value) {
      ElMessage.warning('先在列表里点一个批次')
      return
    }
    payload = {
      batch_id: picked.value.id,
      flavor_code: form.flavor_code,
      flavor_name: form.flavor_name,
      particle_size: form.particle_size,
      unit_weight: form.unit_weight,
      note: form.note,
    }
  } else {
    if (!String(form.product_text || '').trim()) {
      ElMessage.warning('请填产品名（如 HU-72260-2B）')
      return
    }
    payload = { ...form }
  }
  saving.value = true
  try {
    const created = await api.createBatch(payload)
    if (created && created.product_created && created.product) {
      ElMessage.warning('库里原来没有这个产品，已新建：' + created.product.name)
    }
    ElMessage.success('作业单已建立：' + created.name)
    router.replace({ name: 'batch-flow', params: { id: created.id } })
  } catch (e) {
    ElMessage.error(e.message || '建单失败')
  } finally {
    saving.value = false
  }
}

onMounted(loadPending)
</script>
<template>
  <div class="page">
    <PageHeader title="新建作业单" desc="先认领/建一个批次；建好后就是这套五步作业界面，从第①步开始。">
      <template #actions>
        <el-button @click="router.push('/batches')">返回批次列表</el-button>
      </template>
    </PageHeader>

    <div class="work-layout">
      <aside class="step-rail">
        <div class="rail-title">五步作业</div>
        <div
          v-for="(label, idx) in STEPS"
          :key="label"
          class="rail-step"
          :class="{ active: idx === 0, muted: idx > 0 }"
        >
          <div class="rail-top">
            <span class="rail-seq">{{ idx + 1 }}</span>
            <span class="rail-label">{{ label }}</span>
            <el-tag size="small" type="info" effect="plain">待开单</el-tag>
          </div>
          <div class="rail-concl">{{ idx === 0 ? '建单后从这里开始' : '建单后自动解锁' }}</div>
        </div>
      </aside>

      <section class="step-panel">
        <div class="card">
          <div class="card-head">
            <h2>① 开单</h2>
            <el-radio-group v-model="mode" size="small">
              <el-radio-button value="pick">从已有批次开单</el-radio-button>
              <el-radio-button value="manual">批次还没进 ERP：手工建</el-radio-button>
            </el-radio-group>
            <span class="muted">{{ mode === 'pick' ? '产品 / 批号 / 日期都是批次上现成的' : '填产品名、批号、日期，系统建批次并开单' }}</span>
          </div>
          <div class="card-body">
            <div v-if="mode === 'pick'">
              <el-input
                v-model="pendingQuery"
                size="small"
                placeholder="搜批号 / 产品编号 / 品名"
                clearable
                style="margin-bottom: 10px; max-width: 320px"
                @keyup.enter="loadPending"
                @clear="loadPending"
              />
              <el-table
                :data="pending"
                size="small"
                height="300"
                row-key="id"
                highlight-current-row
                v-loading="pendingLoading"
                empty-text="没有待开单的批次"
                @current-change="(row) => { if (row) pickBatch(row) }"
              >
                <el-table-column label="产品" min-width="200">
                  <template #default="{ row }">
                    <div>{{ row.product ? row.product.name : '—' }}</div>
                    <div class="muted mono">{{ row.product ? row.product.code : '' }}</div>
                  </template>
                </el-table-column>
                <el-table-column label="批号" width="130">
                  <template #default="{ row }"><span class="mono">{{ row.lot_no || '—' }}</span></template>
                </el-table-column>
                <el-table-column label="生产日期" width="110" prop="production_date" />
                <el-table-column label="批次" width="120">
                  <template #default="{ row }"><span class="mono">{{ row.name }}</span></template>
                </el-table-column>
              </el-table>
              <div class="muted" style="font-size: 12px; margin-top: 6px">
                <template v-if="pending.length">
                  共 {{ pending.length }} 个待开单批次；
                  <span v-if="picked">已选：{{ picked.name }} · {{ picked.product ? picked.product.code : '' }}</span>
                  <span v-else>还没选（在表里点一行）</span>
                </template>
                <template v-else>
                  没有待开单的批次（都开过了）。
                  <el-button link type="primary" size="small" @click="mode = 'manual'">批次还没进 ERP？手工建</el-button>
                </template>
              </div>
            </div>

            <template v-else>
              <el-form label-width="96px" label-position="right" style="max-width: 560px">
                <el-form-item label="产品名" required>
                  <el-input v-model="form.product_text" placeholder="如 HU-72260-2B" />
                </el-form-item>
                <el-form-item label="批号">
                  <el-input v-model="form.lot_no" placeholder="如 261126-001" />
                </el-form-item>
                <el-form-item label="生产日期">
                  <el-date-picker v-model="form.production_date" type="date" value-format="YYYY-MM-DD" placeholder="选日期" style="width: 100%" />
                </el-form-item>
              </el-form>
            </template>

            <el-form label-width="96px" label-position="right" style="max-width: 560px; margin-top: 4px">
              <el-form-item label="香精编号">
                <el-input v-model="form.flavor_code" placeholder="如 SS-102398-5(客户)" />
              </el-form-item>
              <el-form-item label="香精名称">
                <el-input v-model="form.flavor_name" placeholder="如 Cherry 香" />
              </el-form-item>
              <el-form-item label="粒径">
                <el-input v-model="form.particle_size" placeholder="如 3.50mm" />
              </el-form-item>
              <el-form-item label="单粒重">
                <el-input v-model="form.unit_weight" placeholder="如 21.00±1.50mg" />
              </el-form-item>
              <el-form-item label="备注">
                <el-input v-model="form.note" type="textarea" :rows="2" placeholder="选填" />
              </el-form-item>
            </el-form>

            <div class="actions">
              <el-button @click="router.push('/batches')">取消</el-button>
              <el-button type="primary" :loading="saving" @click="submit">
                {{ mode === 'pick' ? '认领开单' : '建立作业单' }}
              </el-button>
            </div>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.work-layout { display: grid; grid-template-columns: 268px minmax(0, 1fr); gap: 14px; align-items: start; }
.step-rail { display: flex; flex-direction: column; gap: 6px; }
.rail-title { font-size: 12px; color: var(--ink-3); padding: 2px 2px 4px; }
.rail-step { border: 1px solid var(--line); border-radius: 6px; padding: 8px 10px; background: #fff; }
.rail-step.active { border-color: #2f6fd0; background: #f2f7ff; box-shadow: inset 3px 0 0 #2f6fd0; }
.rail-step.muted { background: #fbfcfe; opacity: 0.75; }
.rail-top { display: flex; align-items: center; gap: 6px; }
.rail-seq { width: 18px; height: 18px; border-radius: 50%; background: #eef2f8; color: #3d4a5c; font-size: 11px; display: inline-flex; align-items: center; justify-content: center; }
.rail-step.active .rail-seq { background: #2f6fd0; color: #fff; }
.rail-label { flex: 1; font-size: 13px; font-weight: 600; color: #24303f; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rail-concl { font-size: 11px; color: var(--ink-3); margin-top: 4px; }
.step-panel { min-width: 0; }
.step-panel > .card { width: 100%; }
.actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 12px; padding-top: 10px; border-top: 1px dashed var(--line); }
@media (max-width: 1100px) { .work-layout { grid-template-columns: 1fr; } }
</style>
