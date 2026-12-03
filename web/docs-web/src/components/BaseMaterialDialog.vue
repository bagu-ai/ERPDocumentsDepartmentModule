<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '@/api'
import FileDropZone from './FileDropZone.vue'

// 「色素成分填写」窗口：一份表单一份基础料（客户版 / 海关版）。
// 三条来路都对得上工作台：截图识别（PP-OCR）、Excel 导入、手填；
// 存下去以后填 PCT 就用这几行，替掉模板里上一批留下的那几行。
const props = defineProps({
  modelValue: { type: Boolean, default: false },
  workId: { type: Number, default: 0 },
  workName: { type: String, default: '' },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const loading = ref(false)
const busy = ref('')
const markets = ref([])
const active = ref('customer')
const note = ref('')
const showTemplate = reactive({ customer: false, customs: false })
const rowsByMarket = reactive({ customer: [], customs: [] })
const imgZone = ref(null)
const xlsZone = ref(null)

const current = computed(() => markets.value.find((m) => m.market === active.value) || null)
const rows = computed(() => rowsByMarket[active.value] || [])
const total = computed(() =>
  rows.value.reduce((sum, r) => sum + (Number(r.pct) || 0), 0)
)
const totalText = computed(() => total.value.toFixed(3))
const totalOk = computed(() => rows.value.length > 0 && Math.abs(total.value - 10) <= 0.05)

function pickMarkets(payload) {
  markets.value = (payload && payload.markets) || []
  markets.value.forEach((m) => {
    rowsByMarket[m.market] = (m.rows || []).map((r) => ({ ...r }))
  })
}

async function load() {
  if (!props.workId) return
  loading.value = true
  note.value = ''
  try {
    pickMarkets(await api.base(props.workId))
    active.value = 'customer'
  } catch (e) {
    ElMessage.error(
      e && e.code === 'unauthorized'
        ? '接口读不到：模块可能还没升级到 20.0.1.11.0，重启 ERP 后再用这个窗口。'
        : e.message || '读不到基础料'
    )
  } finally {
    loading.value = false
  }
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) load()
  }
)

function addRow() {
  const list = rowsByMarket[active.value]
  list.push({ seq: list.length + 1, cn: '', en: '', pct: '', cas: '' })
}

function removeRow(index) {
  rowsByMarket[active.value].splice(index, 1)
}

function applyRows(list, extraNote) {
  const market = active.value
  const label = market === 'customer' ? '客户' : '海关'
  const hit = (list || []).filter((r) => r && r.sec === label)
  const picked = hit.length ? hit : list || []
  rowsByMarket[market] = picked.map((r, i) => ({
    seq: i + 1,
    cn: r.cn || r.name_cn || '',
    en: r.en || r.name_en || '',
    pct: String(r.pct === undefined || r.pct === null ? '' : r.pct),
    cas: r.cas || r.cas_no || '',
    score: r.score,
  }))
  note.value = extraNote || ''
}

function triggerImage() {
  if (imgZone.value) imgZone.value.open()
}

function triggerExcel() {
  if (xlsZone.value) xlsZone.value.open()
}

function onBadFile() {
  ElMessage.error('这个文件类型不对：图片选图片，Excel 选 .xlsx / .xlsm')
}

async function onImageFile(file) {
  if (!file) return
  busy.value = 'ocr'
  note.value = '正在认这张图（第一次要读模型，约 3-5 秒）…'
  try {
    const got = await api.baseOcr(props.workId, file)
    applyRows(got.rows, got.note)
    ElMessage.success(got.note || '认完了')
  } catch (e) {
    note.value = ''
    ElMessage.error(e.message || '这张图没认成')
  } finally {
    busy.value = ''
  }
}

async function onExcelFile(file) {
  if (!file) return
  busy.value = 'excel'
  try {
    const got = await api.baseExcel(props.workId, file)
    applyRows(got.rows, got.note)
    ElMessage.success(got.note || '读完了')
  } catch (e) {
    ElMessage.error(e.message || '这个 Excel 没读成')
  } finally {
    busy.value = ''
  }
}

async function save() {
  const clean = rows.value
    .filter((r) => String(r.cn || '').trim())
    .map((r) => ({ cn: r.cn, en: r.en, pct: r.pct, cas: r.cas }))
  busy.value = 'save'
  try {
    const payload = await api.saveBase(props.workId, {
      market: active.value,
      rows: clean,
      source: 'manual',
      note: note.value,
    })
    pickMarkets(payload)
    note.value = ''
    ElMessage.success(clean.length ? '已保存 ' + clean.length + ' 行' : '已清空，这一份回到照模板')
    emit('saved', payload)
  } catch (e) {
    ElMessage.error(e.message || '保存失败')
  } finally {
    busy.value = ''
  }
}

async function promoteToDefault() {
  busy.value = 'promote'
  try {
    const payload = await api.promoteBase(props.workId, active.value)
    pickMarkets(payload)
    ElMessage.success('已存成产品默认值：以后这个产品新建作业单会自动带出这几行')
    emit('saved', payload)
  } catch (e) {
    ElMessage.error(e.message || '存成默认值失败')
  } finally {
    busy.value = ''
  }
}

async function restoreTemplate() {
  busy.value = 'clear'
  try {
    const payload = await api.clearBase(props.workId, active.value)
    pickMarkets(payload)
    note.value = ''
    ElMessage.success('这一份回到照模板')
    emit('saved', payload)
  } catch (e) {
    ElMessage.error(e.message || '操作失败')
  } finally {
    busy.value = ''
  }
}

// 把「模板里那几行」填进表格，方便在它们基础上改
function fillFromTemplate() {
  const tpl = (current.value && current.value.template_rows) || []
  rowsByMarket[active.value] = tpl.map((r, i) => ({ ...r, seq: i + 1 }))
  note.value = '照模板那几行先摆进来，改完点保存'
}
</script>

<template>
  <el-dialog v-model="visible" title="色素成分填写（基础料）" width="880px" top="6vh">
    <div class="base-tip">
      一份表单一份基础料：填 PCT 第 2 部分最前面那几行（合计 10%，香精那 90% 另有配方）。
      <span class="muted">不填 = 照模板；模板里那份是上一批留下的。</span>
      <span class="muted">作业单：{{ workName }}</span>
    </div>

    <div class="drop-row">
      <FileDropZone
        ref="imgZone"
        class="grow"
        accept="image/*"
        :disabled="busy !== ''"
        :active-paste="visible"
        hint="把色素 / 基础料截图拖到这里，或点这里选图片"
        sub="也支持 Ctrl+V 直接粘贴截图；认出来的行进当前页签"
        @file="onImageFile"
        @invalid="onBadFile"
      />
      <FileDropZone
        ref="xlsZone"
        class="grow"
        accept=".xlsx,.xlsm"
        :disabled="busy !== ''"
        :active-paste="visible"
        hint="把 Excel 拖到这里，或点这里选 .xlsx"
        sub="按表头认列：主要成分 / 英文 / 浓度% / CAS"
        @file="onExcelFile"
        @invalid="onBadFile"
      />
    </div>
    <div class="muted drop-where" v-if="current">
      现在填的是：<b>{{ current.market_label }}</b>（换页签就换一版）<span v-if="busy === 'ocr'">　正在识别…</span>
    </div>

    <el-tabs v-model="active">
      <el-tab-pane v-for="m in markets" :key="m.market" :name="m.market">
        <template #label>
          {{ m.market_label }}
          <el-tag v-if="m.saved" size="small" type="success" effect="plain">已填 {{ m.line_count }} 行</el-tag>
          <el-tag v-else size="small" type="info" effect="plain">照模板</el-tag>
        </template>

        <div class="toolbar">
          <el-button size="small" @click="fillFromTemplate">把模板那几行摆进来</el-button>
          <el-button size="small" @click="addRow">加一行</el-button>
          <div class="spacer" />
          <el-button size="small" :disabled="busy !== ''" :loading="busy === 'promote'" @click="promoteToDefault">存为产品默认值</el-button>
          <el-button size="small" :disabled="busy !== ''" @click="restoreTemplate">恢复照模板</el-button>
          <el-button size="small" type="primary" :loading="busy === 'save'" @click="save">保存这一版</el-button>
        </div>

        <div class="muted tpl-line" v-if="current">
          模板：{{ current.template_rows.length }} 行 / 合计 {{ current.template_total }}%
          <span v-if="current.saved">　现存：{{ current.row_count }} 行 / {{ current.total_ratio }}%（{{ current.source_label }}{{ current.note ? ' · ' + current.note : '' }}）</span>
        </div>
        <div class="muted tpl-line" v-if="current && current.default">
          产品默认值：{{ current.default.line_count }} 行 / {{ current.default.total_ratio }}%（{{ current.default.source_label }}{{ current.default.note ? ' · ' + current.default.note : '' }}）——新建作业单会自动带这份
        </div>
        <div class="muted tpl-line" v-if="current && !current.default">这个产品还没有默认基础料：填好这一份后点「存为产品默认值」，下批新建作业单就不用再填</div>
        <div class="hint" v-for="(d, i) in (current && current.diff_from_default ? current.diff_from_default : [])" :key="'d' + i">
          与产品默认值不一致：{{ d }}
        </div>

        <div class="note" v-if="note">{{ note }}</div>

        <el-table :data="rows" size="small" empty-text="还没有行：上传图片/Excel，或点「把模板那几行摆进来」" max-height="360">
          <el-table-column label="#" width="46">
            <template #default="{ $index }"><span class="muted">{{ $index + 1 }}</span></template>
          </el-table-column>
          <el-table-column label="主要成分" min-width="150">
            <template #default="{ row }"><el-input v-model="row.cn" size="small" placeholder="如 琼脂" /></template>
          </el-table-column>
          <el-table-column label="英文名称" min-width="170">
            <template #default="{ row }"><el-input v-model="row.en" size="small" placeholder="如 Agar" /></template>
          </el-table-column>
          <el-table-column label="浓度%" width="110">
            <template #default="{ row }"><el-input v-model="row.pct" size="small" placeholder="6.233" /></template>
          </el-table-column>
          <el-table-column label="CAS号" min-width="130">
            <template #default="{ row }"><el-input v-model="row.cas" size="small" placeholder="9002-18-0" /></template>
          </el-table-column>
          <el-table-column label="" width="56">
            <template #default="{ $index }">
              <el-button size="small" text type="danger" @click="removeRow($index)">删</el-button>
            </template>
          </el-table-column>
        </el-table>

        <div class="foot">
          <span>共 {{ rows.length }} 行</span>
          <span :class="totalOk ? 'good' : 'bad'">合计 {{ totalText }}%</span>
          <span class="muted" v-if="!totalOk">应为 10%（差 {{ (total - 10).toFixed(3) }} 个百分点）</span>
          <div class="spacer" />
          <span class="muted">识别/导入只填表格，点「保存这一版」才落库</span>
        </div>

        <div class="tpl-box" v-if="current && current.template_rows.length">
          <el-link type="primary" :underline="false" @click="showTemplate[m.market] = !showTemplate[m.market]">
            {{ showTemplate[m.market] ? '收起模板那几行' : '看看模板里那几行' }}
          </el-link>
          <el-table v-if="showTemplate[m.market]" :data="current.template_rows" size="small" class="tpl-table">
            <el-table-column label="主要成分" prop="cn" min-width="130" />
            <el-table-column label="英文名称" prop="en" min-width="170" />
            <el-table-column label="浓度%" prop="pct" width="90" align="right" />
            <el-table-column label="CAS号" prop="cas" min-width="120" />
          </el-table>
        </div>

      </el-tab-pane>
    </el-tabs>

    <template #footer>
      <el-button @click="visible = false">关闭</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.base-tip { font-size: 12.5px; color: var(--ink-2); display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin-bottom: 6px; }
.drop-row { display: flex; gap: 10px; margin: 6px 0 4px; }
.drop-row .grow { flex: 1; min-width: 0; }
.drop-where { font-size: 11.5px; padding-bottom: 6px; }
.toolbar { display: flex; align-items: center; gap: 8px; padding: 4px 0 10px; }
.spacer { flex: 1; }
.tpl-line { font-size: 11.5px; padding-bottom: 8px; }
.note { font-size: 12px; color: #8a6d1a; background: #fdf8e8; border: 1px solid #f3e3b3; border-radius: 5px; padding: 6px 8px; margin-bottom: 8px; }
.foot { display: flex; align-items: center; gap: 12px; padding: 8px 2px; font-size: 12px; }
.good { color: #1f7a44; font-weight: 600; }
.bad { color: #b23a3a; font-weight: 600; }
.tpl-box { padding-top: 6px; }
.tpl-table { margin-top: 6px; }
</style>
