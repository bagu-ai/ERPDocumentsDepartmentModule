<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import PageHeader from '../components/PageHeader.vue'
import { api } from '../api'
import { renderAsync } from 'docx-preview'
import * as XLSX from 'xlsx'

const loading = ref(false)
const rows = ref([])
const total = ref(0)
const byStep = ref({})
const byMarket = ref({})
const query = reactive({ q: '', work_state: '', step_code: '', market: '', page: 1, page_size: 30 })
const preview = reactive({ visible: false, loading: false, data: null, art: null, file: null, kind: '', sheets: [], rendered: false, header: [], footer: [], pdfUrl: '', pdfMode: false })
const downloading = ref(0)

function toBlob(b64) {
  const bin = atob(b64 || '')
  const bytes = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i)
  return new Blob([bytes])
}

async function downloadArtifact(row) {
  downloading.value = row.id
  try {
    const got = await api.artifactFile(row.id)
    const url = URL.createObjectURL(toBlob(got.content_base64))
    const a = document.createElement('a')
    a.href = url
    a.download = got.file_name || row.file_name
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
    ElMessage.success('已下载：' + (got.file_name || row.file_name))
  } catch (e) {
    ElMessage.error(e.message || '下载失败')
  } finally {
    downloading.value = 0
  }
}

// 合并单元格的文字会被抽重复（同一句连着出现 2–3 次），压成一份
function dedupeLine(line) {
  let text = line
  for (let guard = 0; guard < 3; guard += 1) {
    const half = text.length / 2
    if (Number.isInteger(half) && text.slice(0, half) === text.slice(half)) {
      text = text.slice(0, half).trim()
      continue
    }
    const third = text.length / 3
    if (Number.isInteger(third) && text.slice(0, third) === text.slice(third, third * 2) && text.slice(third, third * 2) === text.slice(third * 2)) {
      text = text.slice(0, third).trim()
      continue
    }
    break
  }
  return text
}

function b64ToBytes(b64) {
  const bin = atob(b64 || '')
  const bytes = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i)
  return bytes
}

function releasePdf() {
  if (preview.pdfUrl) {
    URL.revokeObjectURL(preview.pdfUrl)
    preview.pdfUrl = ''
  }
}

async function viewArtifact(row) {
  releasePdf()
  preview.visible = true
  preview.loading = true
  preview.data = null
  preview.art = row
  preview.rendered = false
  preview.pdfMode = false
  preview.kind = ''
  try {
    // 优先：服务器转 PDF，整份文档 1:1 看
    try {
      const pdf = await api.artifactPdf(row.id)
      const blob = new Blob([b64ToBytes(pdf.content_base64)], { type: 'application/pdf' })
      preview.pdfUrl = URL.createObjectURL(blob)
      preview.pdfMode = true
      preview.file = { size: pdf.size, sha256: '', file_name: pdf.file_name }
      preview.loading = false
      return
    } catch (pdfErr) {
      preview.pdfMode = false
    }
    const got = await api.artifactFile(row.id)
    preview.file = got
    await new Promise((r) => setTimeout(r, 30))
    const host = document.getElementById('artifact-preview-host')
    if (host) host.innerHTML = ''
    const name = (got.file_name || row.file_name || '').toLowerCase()
    if (name.endsWith('.docx')) {
      if (host) {
        await renderAsync(b64ToBytes(got.content_base64), host, null, {
          className: 'docx',
          inWrapper: true,
          ignoreWidth: false,
          ignoreHeight: false,
          breakPages: true,
          experimental: true,
        })
      }
      preview.kind = 'docx'
      try {
        const meta = await api.artifactPreview(row.id)
        preview.header = (meta.header || []).map(dedupeLine)
        preview.footer = (meta.footer || []).map(dedupeLine)
      } catch (e) {
        preview.header = []
      }
    } else if (name.endsWith('.xlsx')) {
      const wb = XLSX.read(b64ToBytes(got.content_base64), { type: 'array' })
      preview.sheets = wb.SheetNames.map((n) => ({ name: n, html: XLSX.utils.sheet_to_html(wb.Sheets[n]) }))
      preview.kind = 'xlsx'
    } else {
      preview.kind = 'other'
    }
    preview.rendered = true
  } catch (e) {
    ElMessage.error(e.message || '预览失败')
  } finally {
    preview.loading = false
  }
}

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

<style scoped>
.docx-header-strip { background: #fff; padding: 6px 12px; margin-bottom: 8px; display: flex; gap: 10px; align-items: center; flex-wrap: wrap; font-size: 12px; border-left: 3px solid #409eff; }
.docx-host { background: #fff; padding: 12px; }
.docx-host :deep(.docx-wrapper) { background: #fff; padding: 0; }
.docx-host :deep(.docx-wrapper > section.docx) { box-shadow: 0 1px 6px rgba(0, 0, 0, 0.12); margin-bottom: 14px; }
.xlsx-host :deep(table) { border-collapse: collapse; font-size: 12px; }
.xlsx-host :deep(td), .xlsx-host :deep(th) { border: 1px solid #d9dde3; padding: 3px 6px; }
</style>
        </el-table-column>
        <el-table-column label="步骤" width="90" prop="step_code" />
        <el-table-column label="去向" width="90">
          <template #default="{ row }">{{ row.market_label || '通用' }}</template>
        </el-table-column>
        <el-table-column label="文件" min-width="330">
          <template #default="{ row }">
            <el-link type="primary" class="mono" @click="viewArtifact(row)">{{ row.file_name }}</el-link>
          </template>
        </el-table-column>
        <el-table-column label="大小" width="90" align="right">
          <template #default="{ row }">{{ (row.file_size / 1024).toFixed(1) }} KB</template>
        </el-table-column>
        <el-table-column label="生成时间" width="150">
          <template #default="{ row }"><span class="muted">{{ row.generated_at || '—' }}</span></template>
        </el-table-column>
        <el-table-column label="操作" width="150" align="center">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="viewArtifact(row)">查看</el-button>
            <el-button link type="primary" size="small" :loading="downloading === row.id" @click="downloadArtifact(row)">下载</el-button>
          </template>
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
    <el-dialog v-model="preview.visible" :title="preview.art ? preview.art.file_name : '文件预览'" width="1000px" top="4vh" destroy-on-close>
      <div v-loading="preview.loading" style="max-height: 74vh; overflow: auto; background: #f3f4f6; padding: 10px">
        <iframe v-if="preview.pdfMode" :src="preview.pdfUrl" title="PDF 预览" style="width: 100%; height: 74vh; border: 0; background: #fff" />
        <div v-if="preview.kind === 'docx' && !preview.pdfMode" class="docx-header-strip">
          <template v-if="preview.header.length">
            <span class="muted">页眉</span>
            <span v-for="(line, i) in preview.header" :key="'h' + i" class="mono">{{ line }}</span>
          </template>
          <span v-else class="muted">（这份文件没有页眉文字）</span>
        </div>
        <div v-show="preview.kind === 'docx' && !preview.pdfMode" id="artifact-preview-host" class="docx-host"></div>
        <template v-if="preview.kind === 'xlsx' && !preview.pdfMode">
          <div v-for="sheet in preview.sheets" :key="sheet.name" style="background: #fff; margin-bottom: 12px; padding: 8px">
            <div style="font-weight: 600; margin-bottom: 6px">{{ sheet.name }}</div>
            <div v-html="sheet.html" class="xlsx-host"></div>
          </div>
        </template>
        <div v-if="preview.kind === 'other'" class="muted">这个类型暂不支持网页预览，直接下载打开。</div>
      </div>
      <template #footer>
        <span class="muted" style="margin-right: auto; font-size: 12px">{{ preview.file ? ((preview.file.size / 1024).toFixed(1) + ' KB · ' + preview.file.sha256.slice(0, 12) + '…') : '' }}</span>
        <el-button @click="preview.visible = false">关闭</el-button>
        <el-button type="primary" :loading="!!downloading" @click="preview.art && downloadArtifact(preview.art)">下载</el-button>
      </template>
    </el-dialog>
  </div>
</template>