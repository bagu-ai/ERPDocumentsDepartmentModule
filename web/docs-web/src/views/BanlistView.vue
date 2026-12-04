<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import PageHeader from '../components/PageHeader.vue'
import { api } from '../api'

const lists = ref([])
const current = ref(null)
const lines = ref([])
const total = ref(0)
const loading = ref(false)
const loadingLines = ref(false)
const onlyNamed = ref(false)
const query = reactive({ q: '', page: 1, page_size: 50 })
const imp = reactive({ visible: false, busy: false, name: '', list_code: '', version_label: '', effective_from: '', file: null })

function pickImportFile(file) {
  imp.file = file || null
}

async function submitImport() {
  if (!imp.file) {
    ElMessage.error('先选一份 xlsx')
    return
  }
  if (!(imp.name && imp.list_code && imp.version_label)) {
    ElMessage.error('清单名称 / 清单代码 / 版本 都要填')
    return
  }
  imp.busy = true
  try {
    const fd = new FormData()
    fd.append('file', imp.file)
    fd.append('name', imp.name)
    fd.append('list_code', imp.list_code)
    fd.append('version_label', imp.version_label)
    if (imp.effective_from) fd.append('effective_from', imp.effective_from)
    const got = await api.importBanlist(fd)
    ElMessage.success('已导入 ' + got.banlist.list_code + ' ' + got.banlist.version_label + '：' + got.banlist.lines + ' 行')
    imp.visible = false
    imp.name = ''
    imp.list_code = ''
    imp.version_label = ''
    imp.effective_from = ''
    imp.file = null
    await loadLists()
  } catch (e) {
    ElMessage.error(e.message || '导入失败')
  } finally {
    imp.busy = false
  }
}

async function loadLists() {
  loading.value = true
  try {
    const data = await api.banlists()
    lists.value = data.items || []
    if (!current.value && lists.value.length) selectList(lists.value[0])
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

async function selectList(item) {
  current.value = item
  query.q = ''
  query.page = 1
  onlyNamed.value = false
  await loadLines()
}

async function loadLines() {
  if (!current.value) return
  loadingLines.value = true
  try {
    const data = await api.banlistLines(current.value.id, { ...query, has_name: onlyNamed.value ? 1 : undefined })
    lines.value = data.items || []
    total.value = data.total || 0
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loadingLines.value = false
  }
}

function search() {
  query.page = 1
  loadLines()
}

onMounted(loadLists)
</script>

<template>
  <div class="page">
    <PageHeader title="禁用清单" desc="法规禁用物质清单（CN / RU / RU92）只读展示，用于配方与成分的合规自查。">
      <el-button :icon="'Refresh'" @click="loadLists">刷新</el-button>
      <el-button type="primary" plain :icon="'Plus'" @click="imp.visible = true">导入清单版本</el-button>
    </PageHeader>

    <div class="layout">
      <div class="card lists" v-loading="loading">
        <div class="card-head"><h2>清单版本</h2></div>
        <div class="card-body">
          <div v-for="item in lists" :key="item.id" class="list-item" :class="{ active: current && current.id === item.id }" @click="selectList(item)">
            <div class="list-top">
              <strong>{{ item.list_code }}</strong>
              <el-tag size="small" effect="plain">{{ item.version_label }}</el-tag>
            </div>
            <div class="list-sub">生效 {{ item.effective_from || '—' }} · {{ item.line_count }} 行</div>
            <div class="list-sub">有中文名 {{ item.name_count }} · 有 CAS 号 {{ item.cas_count }}</div>
            <div class="list-sub">{{ item.name || '' }}</div>
          </div>
          <el-empty v-if="!lists.length && !loading" description="暂无清单" :image-size="60" />
        </div>
      </div>

      <div class="card lines">
        <div class="filter-bar">
          <el-input v-model="query.q" :placeholder="`在 ${current ? current.list_code + ' ' + current.version_label : ''} 中搜索 CAS / 中文名 / 英文名`"
            clearable style="width: 380px" @keyup.enter="search" />
          <el-button type="primary" :icon="'Search'" @click="search">查询</el-button>
          <el-switch v-model="onlyNamed" active-text="只看有中文名" @change="search" />
          <span class="muted tip">仅含 CAS 号的行中文名留空</span>
          <div class="spacer" />
          <span class="muted" v-if="current">SHA256 <span class="mono">{{ (current.file_sha256 || '').slice(0, 16) }}…</span></span>
        </div>
        <el-table :data="lines" v-loading="loadingLines" size="small" empty-text="没有匹配的条目" max-height="620">
          <el-table-column label="行号" prop="seq" width="70" align="center" />
          <el-table-column label="CAS 号" width="140">
            <template #default="{ row }"><span class="mono">{{ row.cas_no || row.cas_raw || '—' }}</span></template>
          </el-table-column>
          <el-table-column label="中文名" min-width="200" show-overflow-tooltip>
            <template #default="{ row }">{{ row.name_cn || '—' }}</template>
          </el-table-column>
          <el-table-column label="英文名" min-width="220" show-overflow-tooltip>
            <template #default="{ row }">{{ row.name_en || '—' }}</template>
          </el-table-column>
          <el-table-column label="匹配方式" width="100">
            <template #default="{ row }">{{ row.match_type || '—' }}</template>
          </el-table-column>
          <el-table-column label="备注" min-width="200" show-overflow-tooltip>
            <template #default="{ row }">{{ row.reason || '—' }}</template>
          </el-table-column>
        </el-table>
        <div class="table-foot">
          <span>共 {{ total }} 行</span>
          <el-pagination v-model:current-page="query.page" v-model:page-size="query.page_size" :page-sizes="[50, 100, 200]"
            :total="total" layout="sizes, prev, pager, next, jumper" background @current-change="loadLines" @size-change="search" />
        </div>
      </div>
    </div>
  </div>

    <el-dialog v-model="imp.visible" title="导入禁用清单版本（xlsx）" width="560px">
      <el-form label-width="96px" label-position="right">
        <el-form-item label="清单名称">
          <el-input v-model="imp.name" placeholder="如 中国禁用成分（2026-12）" />
        </el-form-item>
        <el-form-item label="清单代码">
          <el-input v-model="imp.list_code" placeholder="CN / RU / RU92 / EU" />
        </el-form-item>
        <el-form-item label="版本">
          <el-input v-model="imp.version_label" placeholder="如 2026-12-01" />
        </el-form-item>
        <el-form-item label="生效日">
          <el-date-picker v-model="imp.effective_from" type="date" value-format="YYYY-MM-DD" placeholder="选日期" style="width: 100%" />
        </el-form-item>
        <el-form-item label="文件">
          <el-input type="file" accept=".xlsx,.xlsm" @change="(e) => pickImportFile(e.target.files && e.target.files[0])" />
          <div class="muted" style="font-size: 12px">表头要有 CAS / 中文名称 / 英文名称（说明列可选）</div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="imp.visible = false">取消</el-button>
        <el-button type="primary" :loading="imp.busy" @click="submitImport">导入</el-button>
      </template>
    </el-dialog>
</template>

<style scoped>
.layout { display: grid; grid-template-columns: 260px minmax(0, 1fr); gap: 14px; align-items: start; }
.list-item { padding: 10px 12px; border: 1px solid var(--line); border-radius: 6px; cursor: pointer; margin-bottom: 8px; }
.list-item:hover { border-color: #93b4f8; }
.list-item.active { border-color: var(--brand); background: var(--brand-soft); }
.list-top { display: flex; align-items: center; justify-content: space-between; margin-bottom: 2px; }
.list-sub { color: var(--ink-3); font-size: 11.5px; line-height: 17px; }
.tip { font-size: 12px; margin-left: 10px; }
</style>