<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import PageHeader from '../components/PageHeader.vue'
import { api, formatNum } from '../api'
import { canIssue, session } from '../session'
import { reasonText } from '../utils/format'

const route = useRoute()
const router = useRouter()
const loading = ref(false)
const doc = ref(null)
const activeTab = ref('checks')

const signDialog = reactive({ visible: false, mode: 'issue', signer_name: '', sign_note: '', reason: '', issued_on: '', submitting: false })

const docId = computed(() => Number(route.params.id))

async function load() {
  loading.value = true
  try {
    doc.value = await api.document(docId.value)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

function stateTag(state) {
  return state === 'issued' ? 'success' : state === 'void' ? 'info' : 'warning'
}
function resultTag(result) {
  return result === 'pass' ? 'success' : result === 'fail' ? 'danger' : result === 'na' ? 'info' : 'warning'
}
function limitText(row) {
  if (row.limit_text) return row.limit_text
  if (row.limit_min !== null && row.limit_min !== undefined && row.limit_max !== null && row.limit_max !== undefined) {
    return `${formatNum(row.limit_min)} ~ ${formatNum(row.limit_max)}`
  }
  if (row.limit_min !== null && row.limit_min !== undefined) return `≥ ${formatNum(row.limit_min)}`
  if (row.limit_max !== null && row.limit_max !== undefined) return `≤ ${formatNum(row.limit_max)}`
  return '—'
}
// 缺失原因里有值(codes)说明本来就没有实测值，不能拿 0 冒充测量结果
const NO_VALUE_REASONS = ['na', 'not_provided', 'technical_failure']
function measuredText(row) {
  if (row.measured_text) return row.measured_text
  if (NO_VALUE_REASONS.includes(row.null_reason)) return '—'
  if (row.measured_num !== null && row.measured_num !== undefined) return formatNum(row.measured_num)
  return '—'
}
function reasonLabel(row) {
  if (row.reason) return row.reason
  if (row.null_reason_label) return row.null_reason_label
  return '—'
}

function openIssue() {
  signDialog.mode = 'issue'
  signDialog.signer_name = doc.value.signer_name || (session.me && session.me.name) || ''
  signDialog.sign_note = ''
  signDialog.issued_on = ''
  signDialog.visible = true
}
function openReissue() {
  signDialog.mode = 'reissue'
  signDialog.signer_name = doc.value.signer_name || (session.me && session.me.name) || ''
  signDialog.reason = ''
  signDialog.visible = true
}
function openVoid() {
  signDialog.mode = 'void'
  signDialog.reason = ''
  signDialog.visible = true
}

async function submitAction() {
  if (signDialog.mode !== 'void' && !signDialog.signer_name.trim()) {
    ElMessage.warning('请填写签发人姓名')
    return
  }
  if (signDialog.mode === 'void' && !signDialog.reason.trim()) {
    ElMessage.warning('请填写作废原因')
    return
  }
  signDialog.submitting = true
  try {
    if (signDialog.mode === 'issue') {
      const body = { signer_name: signDialog.signer_name.trim() }
      if (signDialog.sign_note.trim()) body.sign_note = signDialog.sign_note.trim()
      if (signDialog.issued_on) body.issued_on = signDialog.issued_on
      await api.issueDocument(doc.value.id, body)
      ElMessage.success('已签发')
      signDialog.visible = false
      await load()
    } else if (signDialog.mode === 'reissue') {
      const res = await api.reissueDocument(doc.value.id, { reason: signDialog.reason.trim(), signer_name: signDialog.signer_name.trim() })
      const newId = res && res.new_document && res.new_document.id
      ElMessage.success(`已生成新版本 v${res.new_document.revision}：${res.new_document.name}`)
      signDialog.visible = false
      if (newId) router.push(`/documents/${newId}`)
      else await load()
    } else {
      await api.voidDocument(doc.value.id, { reason: signDialog.reason.trim() })
      ElMessage.success('已作废')
      signDialog.visible = false
      await load()
    }
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    signDialog.submitting = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page" v-loading="loading">
    <PageHeader
      :title="doc ? doc.name : '文档详情'"
      :desc="doc ? `${doc.doc_type_label} · ${doc.variant_label} · 第 ${doc.revision} 版` : ''"
    >
      <el-button :icon="'Back'" @click="router.push('/documents')">返回台账</el-button>
      <template v-if="doc && canIssue()">
        <el-button v-if="doc.state === 'draft'" type="primary" :icon="'Stamp'" @click="openIssue">签发</el-button>
        <el-button v-if="doc.state === 'issued'" type="primary" plain :icon="'RefreshRight'" @click="openReissue">重发换版</el-button>
        <el-button v-if="doc.state !== 'void'" type="danger" plain :icon="'CircleClose'" @click="openVoid">作废</el-button>
      </template>
    </PageHeader>

    <div class="card" v-if="doc">
      <div class="card-body">
        <el-descriptions :column="3" border size="small">
          <el-descriptions-item label="状态">
            <el-tag :type="stateTag(doc.state)" size="small" effect="light">{{ doc.state_label }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="产品">{{ (doc.product && doc.product.name) || '—' }}</el-descriptions-item>
          <el-descriptions-item label="批次">{{ (doc.batch && doc.batch.name) || '—' }}</el-descriptions-item>
          <el-descriptions-item label="业务键"><span class="mono">{{ doc.entity_key || '—' }}</span></el-descriptions-item>
          <el-descriptions-item label="模板版本">{{ (doc.template && doc.template.name) || '—' }}</el-descriptions-item>
          <el-descriptions-item label="回读校验">{{ doc.verify_state_label || '—' }}</el-descriptions-item>
          <el-descriptions-item label="首次签发">{{ doc.first_issued_on || '—' }}</el-descriptions-item>
          <el-descriptions-item label="本版签发">{{ doc.issued_on || '—' }}</el-descriptions-item>
          <el-descriptions-item label="到期日">{{ doc.expiry || '—' }}</el-descriptions-item>
          <el-descriptions-item label="签发人">{{ doc.signer_name || '—' }}</el-descriptions-item>
          <el-descriptions-item label="签发时间">{{ doc.signed_at || '—' }}</el-descriptions-item>
          <el-descriptions-item label="累计签发">{{ doc.issue_count }} 次</el-descriptions-item>
          <el-descriptions-item label="判定合计">{{ doc.check_total }} 项</el-descriptions-item>
          <el-descriptions-item label="待测 / 不合格">{{ doc.check_pending }} / {{ doc.check_fail }}</el-descriptions-item>
          <el-descriptions-item label="替代旧版">{{ (doc.supersedes && doc.supersedes.name) || '—' }}</el-descriptions-item>
          <el-descriptions-item label="备注" :span="3">{{ doc.note || '—' }}</el-descriptions-item>
        </el-descriptions>
      </div>
    </div>

    <div class="card" v-if="doc">
      <el-tabs v-model="activeTab" class="tabs">
        <el-tab-pane name="checks">
          <template #label>判定明细（{{ doc.check_total }}）</template>
          <el-table :data="doc.checks" size="small" empty-text="该文档暂无判定记录">
            <el-table-column label="判定项" prop="name" min-width="180" show-overflow-tooltip />
            <el-table-column label="指标编码" width="120">
              <template #default="{ row }">
                <span :class="row.measure_code ? 'mono' : 'muted'">{{ row.measure_code || '—' }}</span>
              </template>
            </el-table-column>
            <el-table-column label="限值" width="140">
              <template #default="{ row }"><span class="num">{{ limitText(row) }}</span></template>
            </el-table-column>
            <el-table-column label="实测" width="120">
              <template #default="{ row }"><span class="num">{{ measuredText(row) }}</span></template>
            </el-table-column>
            <el-table-column label="单位" width="80">
              <template #default="{ row }">{{ row.unit || '—' }}</template>
            </el-table-column>
            <el-table-column label="判定" width="90">
              <template #default="{ row }">
                <el-tag :type="resultTag(row.result)" size="small" effect="light">{{ row.result_label }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="审批" width="100">
              <template #default="{ row }">{{ row.approval_state_label || '—' }}</template>
            </el-table-column>
            <el-table-column label="缺失原因 / 说明" min-width="160" show-overflow-tooltip>
              <template #default="{ row }">{{ reasonLabel(row) }}</template>
            </el-table-column>
          </el-table>
          <div v-if="doc.summary" class="summary-strip">
            <span>汇总：总计 {{ doc.summary.total_count }} · 已测 {{ doc.summary.tested_count }} · 合格 {{ doc.summary.pass_count }} ·
              不合格 {{ doc.summary.fail_count }} · 待测 {{ doc.summary.pending_count }}</span>
            <span v-if="doc.summary.pending_reasons" class="muted">待补原因：{{ reasonText(doc.summary.pending_reasons) }}</span>
          </div>
        </el-tab-pane>

        <el-tab-pane name="chain">
          <template #label>版本链（{{ doc.chain.length }}）</template>
          <el-table :data="doc.chain" size="small">
            <el-table-column label="文档编号" min-width="160">
              <template #default="{ row }">
                <el-link v-if="row.id !== doc.id" type="primary" class="mono" @click="router.push(`/documents/${row.id}`)">{{ row.name }}</el-link>
                <span v-else class="mono">{{ row.name }} <el-tag size="small" effect="plain">当前</el-tag></span>
              </template>
            </el-table-column>
            <el-table-column label="版本" width="80">
              <template #default="{ row }">v{{ row.revision }}</template>
            </el-table-column>
            <el-table-column label="状态" width="100">
              <template #default="{ row }">
                <el-tag :type="stateTag(row.state)" size="small" effect="light">{{ row.state === 'issued' ? '已签发' : row.state === 'void' ? '已作废' : '草稿' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="签发时间" prop="signed_at" min-width="150" />
          </el-table>
        </el-tab-pane>

        <el-tab-pane name="runs">
          <template #label>规则执行（{{ doc.runs.length }}）</template>
          <el-table :data="doc.runs" size="small" empty-text="暂无规则执行记录">
            <el-table-column label="规则版本集" prop="rule_version" width="180" />
            <el-table-column label="执行时间" prop="run_at" width="160" />
            <el-table-column label="输出" prop="output_text" min-width="260" show-overflow-tooltip />
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </div>

    <el-dialog v-model="signDialog.visible" :title="signDialog.mode === 'issue' ? '签发文档' : signDialog.mode === 'reissue' ? '重发换版' : '作废文档'" width="440px">
      <el-form label-width="86px" label-position="right">
        <template v-if="signDialog.mode !== 'void'">
          <el-form-item label="签发人" required>
            <el-input v-model="signDialog.signer_name" placeholder="填写纸质件上的签发人姓名" />
          </el-form-item>
        </template>
        <el-form-item v-if="signDialog.mode === 'issue'" label="签发日期">
          <el-date-picker v-model="signDialog.issued_on" type="date" value-format="YYYY-MM-DD" placeholder="留空则取今天" style="width: 100%" />
        </el-form-item>
        <el-form-item v-if="signDialog.mode === 'issue'" label="签发备注">
          <el-input v-model="signDialog.sign_note" type="textarea" :rows="2" placeholder="可选" />
        </el-form-item>
        <el-form-item v-if="signDialog.mode !== 'issue'" label="原因" :required="signDialog.mode === 'void'">
          <el-input v-model="signDialog.reason" type="textarea" :rows="3" :placeholder="signDialog.mode === 'void' ? '必填，写入备注' : '换版原因'" />
        </el-form-item>
      </el-form>
      <p class="dialog-hint" v-if="signDialog.mode === 'reissue'">重发会作废当前版本，并生成 v{{ (doc && doc.revision || 1) + 1 }} 草稿。</p>
      <template #footer>
        <el-button @click="signDialog.visible = false">取消</el-button>
        <el-button :type="signDialog.mode === 'void' ? 'danger' : 'primary'" :loading="signDialog.submitting" @click="submitAction">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.tabs { padding: 4px 12px 12px; }
.summary-strip {
  display: flex; flex-direction: column; gap: 2px;
  padding: 10px 4px 2px; color: var(--ink-2); font-size: 12.5px;
}
.dialog-hint { margin: 0; color: var(--ink-3); font-size: 12px; }
</style>
