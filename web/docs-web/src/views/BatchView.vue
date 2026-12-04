<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import PageHeader from '../components/PageHeader.vue'
import BaseMaterialDialog from '../components/BaseMaterialDialog.vue'
import FileDropZone from '../components/FileDropZone.vue'
import {
  api,
  downloadCoaFile,
  downloadMsdsFile,
  downloadPctFile,
  downloadScreenFile,
  downloadTdsFile,
} from '../api'

const route = useRoute()
const router = useRouter()

const items = ref([])
const stats = ref({ total: 0, running: 0, done: 0, draft: 0, artifacts: 0 })
const catalog = ref([])
const current = ref(null)
const loading = ref(false)
const loadingDetail = ref(false)
const busy = ref(false)
const activeStep = ref('')
const screenDetails = ref({}) // 核对口径 -> 细表（逐行结论）
const screening = ref(false)
const pctRunning = ref(false) // ② PCT 正在填
const pctDetails = ref({}) // PCT 版本 -> 明细（逐行成分）
const baseDialog = ref(false) // 「色素成分填写」窗口
const tdsRunning = ref(false)
const coaRunning = ref(false)
const msdsRunning = ref(false)
// 草稿单（还没批次）：第①步要先收批号/生产日期，导入成分表时顺手把批次建出来
const pickDialog = reactive({
  visible: false,
  file: null,
  blocks: [],
  tab: 'product',
  query: '',
  selected: null,
})
const pickLoading = ref(false)

const pickList = computed(() => {
  const q = String(pickDialog.query || '').trim().toLowerCase()
  const key = pickDialog.tab === 'code' ? 'code' : 'product'
  const hits = q
    ? pickDialog.blocks.filter((b) => String(b[key] || '').toLowerCase().includes(q))
    : pickDialog.blocks
  // 一套配方 = 同一产品 + 同一香精编号下的客户版和海关版：合成一行，导入时两块一起进
  const map = new Map()
  for (const b of hits) {
    const k = (b.product || '') + '|' + (b.code || '')
    let row = map.get(k)
    if (!row) {
      row = { product: b.product, code: b.code, versions: [], rows: 0, pct: b.pct_finished_sum }
      map.set(k, row)
    }
    row.versions.push((b.scope_label || '未标口径') + ' ' + b.rows + ' 行')
    row.rows += b.rows || 0
  }
  return Array.from(map.values())
})

const paramDialog = reactive({
  visible: false,
  saving: false,
  form: {
    trade_name: '', flavor_name: '', flavor_code: '', particle_size: '',
    unit_weight: '', lot_no: '', production_date: '',
  },
})

function openParams() {
  const w = current.value || {}
  Object.assign(paramDialog.form, {
    trade_name: w.trade_name || '',
    flavor_name: w.flavor_name || '',
    flavor_code: w.flavor_code || '',
    particle_size: w.particle_size || '',
    unit_weight: w.unit_weight || '',
    lot_no: w.lot_no && w.lot_no !== '-' ? w.lot_no : '',
    production_date: w.prod_date || '',
  })
  paramDialog.visible = true
}

async function saveParams() {
  if (!current.value) return
  paramDialog.saving = true
  try {
    current.value = await api.saveParams(current.value.id, { ...paramDialog.form })
    ElMessage.success('参数已保存')
    paramDialog.visible = false
  } catch (e) {
    ElMessage.error(hintOf(e) || '保存失败')
  } finally {
    paramDialog.saving = false
  }
}

const baseFilled = computed(() => {
  const b = (current.value && current.value.base) || {}
  return !!(b.customer && b.customs)
})

function switchStep(code) {
  if (code !== 'check' && !baseFilled.value) {
    const b = (current.value && current.value.base) || {}
    const missing = []
    if (!b.customer) missing.push('客户版')
    if (!b.customs) missing.push('海关版')
    ElMessage.warning('先把「色素成分」填上（' + missing.join('、') + '），再进下一步')
    activeStep.value = 'check'
    return
  }
  activeStep.value = code
}

const hasFormula = computed(() => {
  const f = current.value && current.value.formulas
  return !!(f && (f.customer || f.customs))
})
const formulaText = computed(() => {
  const f = (current.value && current.value.formulas) || {}
  const c = f.customer ? f.customer.rows + ' 行' : '—'
  const m = f.customs ? f.customs.rows + ' 行' : '—'
  return '客户版 ' + c + ' / 海关版 ' + m
})
// 批号占位「-」不算真批号：显式说"等记录表带出"
const lotText = computed(() => {
  const lot = (current.value && current.value.lot_no) || ''
  return lot && lot !== '-' ? lot : '待记录表带出'
})

const draftForm = reactive({
  lot_no: '',
  production_date: '',
  flavor_code: '',
  flavor_name: '',
  particle_size: '',
  unit_weight: '',
})

function fillDraftForm() {
  const w = current.value || {}
  Object.assign(paramDialog.form, {
    trade_name: w.trade_name || '',
    flavor_name: w.flavor_name || '',
    flavor_code: w.flavor_code || '',
    particle_size: w.particle_size || '',
    unit_weight: w.unit_weight || '',
    lot_no: w.lot_no && w.lot_no !== '-' ? w.lot_no : '',
    production_date: w.prod_date || '',
  })
  Object.assign(draftForm, {
    lot_no: '',
    production_date: '',
    flavor_code: w.flavor_code || '',
    flavor_name: w.flavor_name || '',
    particle_size: w.particle_size || '',
    unit_weight: w.unit_weight || '',
  })
}
const msds = computed(() => (current.value && current.value.msds) || [])
const msdsForm = reactive({ density: '', solubility: '', cap_mg: '', appearance: '', ph: '', maker: '', date: '' })
const coaLabFile = ref(null)
const coaIdentFile = ref(null)
const coaIssue = ref('')
const coa = computed(() => (current.value && current.value.coa) || null)
const tds = computed(() => (current.value && current.value.tds) || [])
const formulaDialog = reactive({ visible: false }) // 拖/粘 成分表的入口
// 新建作业单：默认从「还没开单的批次」认领，手工建批次收成次要入口
const createMode = ref('pick')
const pending = ref([])
const pendingCount = ref(0)
const pendingQuery = ref('')
const pendingLoading = ref(false)
const pickedBatch = ref(null)
const isFlow = computed(() => route.name === 'batch-flow')
const flowBusy = ref(false)

const stepIndex = computed(() => {
  const steps = (current.value && current.value.steps) || []
  return steps.findIndex((s) => s.code === activeStep.value)
})

function goStep(delta) {
  const steps = (current.value && current.value.steps) || []
  const next = steps[stepIndex.value + delta]
  if (next) activeStep.value = next.code
}

async function finishStepAndNext() {
  if (!current.value) return
  await setStep(activeStep.value, 'done')
  goStep(1)
}

async function concludeNow() {
  if (!current.value) return
  flowBusy.value = true
  try {
    const got = await api.concludeBatch(current.value.id)
    current.value = got.work
    ElMessage.success('已定论：五步走完，作业单可以归档了')
    router.push('/batches')
  } catch (e) {
    ElMessage.error(e.message || '还不能定论')
  } finally {
    flowBusy.value = false
  }
}
const importDialog = reactive({ visible: false, busy: false, file: null, summary: null })
const pcts = computed(() => (current.value && current.value.pcts) || [])

// 模块还没升级时，新接口不存在（拿回来的是 HTML）——别只报「登录过期」误导人
function hintOf(e) {
  if (e && e.code === 'unauthorized') {
    return '登录状态过期或后端刚重启：按 Ctrl+F5 刷新页面再试一次；还不行就重新登录。'
  }
  return (e && e.message) || ''
}

const showAllLines = ref({}) // 口径 -> 是否连「不在名单里」的行一起看

const filters = reactive({ q: '', state: '' })

const dialog = reactive({ visible: false, saving: false })
const products = ref([])
const form = reactive({
  product_text: '',
  lot_no: '',
  production_date: '',
  flavor_name: '',
  flavor_code: '',
  particle_size: '',
  unit_weight: '',
  note: '',
})

const stepMap = computed(() => {
  const map = {}
  ;(current.value ? current.value.steps : []).forEach((st) => {
    map[st.code] = st
  })
  return map
})

const allArtifacts = computed(() => (current.value && current.value.artifacts) || [])

const screens = computed(() => (current.value && current.value.screens) || [])

function screenRows(market) {
  const detail = screenDetails.value[market]
  if (!detail) return []
  const lines = detail.lines || []
  return showAllLines.value[market] ? lines : lines.filter((l) => l.verdict !== 'clear')
}

const shownArtifacts = computed(() =>
  activeStep.value ? allArtifacts.value.filter((a) => a.step_code === activeStep.value) : allArtifacts.value
)

const emptySteps = computed(() => {
  const steps = (current.value && current.value.steps) || []
  return steps.filter((st) => !st.artifacts.length).length
})

const marketCounts = computed(() => {
  const out = { none: 0, customer: 0, customs: 0 }
  allArtifacts.value.forEach((a) => {
    if (out[a.market] === undefined) out[a.market] = 0
    out[a.market] += 1
  })
  return out
})

function sizeText(bytes) {
  const n = Number(bytes || 0)
  if (!n) return '—'
  if (n < 1024) return n + ' B'
  if (n < 1024 * 1024) return (n / 1024).toFixed(1) + ' KB'
  return (n / 1024 / 1024).toFixed(2) + ' MB'
}

function baseName(p) {
  if (!p) return ''
  const parts = String(p).split(/[\\/]/)
  return parts[parts.length - 1]
}

function dirName(p) {
  if (!p) return ''
  const idx = Math.max(String(p).lastIndexOf('\\'), String(p).lastIndexOf('/'))
  return idx > 0 ? String(p).slice(0, idx) : ''
}

function stateTag(state) {
  if (state === 'done') return 'success'
  if (state === 'running') return 'warning'
  if (state === 'void') return 'info'
  return 'info'
}

function stepTag(state) {
  if (state === 'done') return 'success'
  if (state === 'running') return 'warning'
  if (state === 'skip') return 'info'
  if (state === 'rerun') return 'danger'
  return 'info'
}

async function loadList(preferId, keepStep) {
  loading.value = true
  try {
    const data = await api.batches({ q: filters.q, state: filters.state })
    items.value = data.items || []
    stats.value = data.stats || stats.value
    catalog.value = data.steps_catalog || []
    const target = preferId || (current.value && current.value.id)
    if (target && items.value.some((it) => it.id === target)) await select(target, keepStep)
    else if (items.value.length) await select(items.value[0].id, keepStep)
    else current.value = null
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

async function select(id, keepStep) {
  loadingDetail.value = true
  try {
    current.value = await api.batch(id)
    const steps = current.value.steps || []
    if (!keepStep || !steps.some((st) => st.code === activeStep.value)) {
      const next = steps.find((st) => st.state !== 'done' && st.state !== 'skip') || steps[0]
      activeStep.value = next ? next.code : ''
    }
    screenDetails.value = {}
    pctDetails.value = {}
    await loadScreenDetails()
    await loadPctDetails()
  } catch (e) {
    ElMessage.error(e.message)
    current.value = null
  } finally {
    loadingDetail.value = false
  }
}

async function loadScreenDetails() {
  const list = (current.value && current.value.screens) || []
  for (const sc of list) {
    const have = screenDetails.value[sc.market]
    if (have && have.id === sc.id) continue
    try {
      screenDetails.value = { ...screenDetails.value, [sc.market]: await api.screen(sc.id) }
    } catch (e) {
      /* 细表拉不到不影响其它内容 */
    }
  }
}

async function runScreen(markets) {
  if (!current.value) return
  screening.value = true
  try {
    const data = await api.runScreen(current.value.id, { markets })
    current.value = data.work
    const next = {}
    ;(data.screens || []).forEach((sc) => {
      next[sc.market] = sc
    })
    screenDetails.value = next
    ElMessage.success('核对跑完了：' + (data.screens || []).map((x) => x.market_label + ' ' + x.verdict_label).join('；'))
    await loadList(current.value.id, true)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    screening.value = false
  }
}

async function saveScreen(sc) {
  try {
    const got = await downloadScreenFile(sc.id)
    ElMessage.success('已导出 ' + got.file_name + '（' + sizeText(got.size) + '）')
  } catch (e) {
    ElMessage.error(e.message)
  }
}

function pctLines(market) {
  const detail = pctDetails.value[market]
  return detail ? detail.lines || [] : []
}

async function loadPctDetails() {
  for (const rec of pcts.value) {
    try {
      pctDetails.value = { ...pctDetails.value, [rec.market]: await api.pct(rec.id) }
    } catch (e) {
      /* 明细拿不到不影响合计展示 */
    }
  }
}

async function runPct(markets) {
  pctRunning.value = true
  try {
    const data = await api.runPct(current.value.id, markets && markets.length ? { market: markets[0] } : {})
    current.value = data.work
    pctDetails.value = {}
    await loadPctDetails()
    const done = (data.pcts || []).map((p) => p.market_label + ' ' + p.totals.grand_total + '%')
    ElMessage.success('PCT 填好了：' + done.join('；'))
  } catch (e) {
    const msg = hintOf(e) || 'PCT 没填成'
    ElMessage.error(msg)
    // 「还差香型/粒径/单粒重」这类：直接把填写窗口弹出来，不用人再去找入口
    if (msg.includes('还差') || msg.includes('填齐')) openParams()
  } finally {
    pctRunning.value = false
  }
}

async function savePct(rec) {
  try {
    const got = await downloadPctFile(rec.id)
    ElMessage.success('已下载 ' + got.file_name)
  } catch (e) {
    ElMessage.error(e.message || '下载失败')
  }
}

async function voidWork() {
  if (!current.value) return
  try {
    await ElMessageBox.confirm(
      '作废这张单？状态会变成「已作废」，批次会让出来（同批次可以重新开单），这一步不可撤销。',
      '作废作业单',
      { type: 'warning', confirmButtonText: '作废', cancelButtonText: '取消' }
    )
  } catch (e) {
    return
  }
  try {
    current.value = await api.voidWork(current.value.id)
    ElMessage.success('已作废，批次已释放')
    await loadList(current.value.id)
  } catch (e) {
    ElMessage.error(e.message || '作废失败')
  }
}

async function createBlank() {
  try {
    const work = await api.blankBatch({})
    ElMessage.success('新作业单已建立：把成分表拖进第①步就开始')
    router.push({ name: 'batch-flow', params: { id: work.id } })
  } catch (e) {
    ElMessage.error(e.message || '建单失败')
  }
}

async function onBaseSaved(payload) {
  if (payload && payload.work) current.value = payload.work
}

function pickFormula() {
  if (!current.value) return
  formulaDialog.visible = true
}

async function onFormulaFile(file) {
  if (!file || !current.value) return
  formulaDialog.visible = false
  pickLoading.value = true
  try {
    const got = await api.formulaBlocks(current.value.id, file)
    const blocks = got.blocks || []
    if (!blocks.length) {
      ElMessage.error('这份成分表里没读到配方块')
      return
    }
    // 不管几块，都先把「选配方」窗口打开：人得看见这份表里到底有什么、要做的是哪一块
    pickDialog.file = file
    pickDialog.blocks = blocks
    pickDialog.tab = blocks.some((b) => b.code) ? 'code' : 'product'
    pickDialog.query = draftForm.flavor_code || ''
    if (blocks.length === 1) pickDialog.selected = blocks[0]
    else pickDialog.selected = null
    pickDialog.visible = true
  } catch (e) {
    ElMessage.error(hintOf(e).replace('这一块', '成分表导入') || '这份成分表没读成')
  } finally {
    pickLoading.value = false
  }
}

async function previewImport(file, block) {
  importDialog.busy = true
  try {
    const got = await api.importFormulaBlock(current.value.id, file, block
      ? { product_raw: block.product, code: block.code, ...draftForm }
      : { ...draftForm }, false)
    importDialog.file = file
    importDialog.block = block || null
    importDialog.summary = got.summary
    importDialog.visible = true
  } finally {
    importDialog.busy = false
  }
}

async function confirmPick() {
  if (!pickDialog.selected || !pickDialog.file) {
    ElMessage.warning('先在列表里点一块配方')
    return
  }
  pickDialog.visible = false
  try {
    await previewImport(pickDialog.file, pickDialog.selected)
  } catch (e) {
    ElMessage.error(hintOf(e) || '这一块没读成')
  }
}

async function confirmImport() {
  if (!importDialog.file || !current.value) return
  importDialog.busy = true
  try {
    const got = await api.importFormulaBlock(current.value.id, importDialog.file,
      importDialog.block
        ? { product_raw: importDialog.block.product, code: importDialog.block.code, ...draftForm }
        : { ...draftForm }, true)
    current.value = got.work
    const rows = (got.summary.variants || []).map((v) => v.market_label + ' ' + v.rows + ' 行')
    ElMessage.success('成分表已导入：' + rows.join('；'))
    importDialog.visible = false
    importDialog.summary = null
    importDialog.file = null
  } catch (e) {
    ElMessage.error(hintOf(e) || '导入失败')
  } finally {
    importDialog.busy = false
  }
}

function fillMsdsForm() {
  const w = current.value || {}
  Object.assign(msdsForm, {
    density: w.msds_density || '',
    solubility: w.msds_solubility || '',
    cap_mg: w.msds_cap_mg || '',
    appearance: w.msds_appearance || '',
    ph: w.msds_ph || '',
    maker: w.msds_maker || '',
    date: w.msds_date || '',
  })
}

async function runMsds() {
  if (!current.value) return
  msdsRunning.value = true
  try {
    const got = await api.runMsds(current.value.id, { ...msdsForm })
    current.value = got.work
    const made = (got.msds || []).map((m) => m.scope_label + m.lang_label)
    ElMessage.success('MSDS 四份填好了：' + made.join('、'))
  } catch (e) {
    ElMessage.error(hintOf(e) || 'MSDS 没填成')
  } finally {
    msdsRunning.value = false
  }
}

async function saveMsds(rec) {
  try {
    const got = await downloadMsdsFile(rec.id)
    ElMessage.success('已下载 ' + got.file_name)
  } catch (e) {
    ElMessage.error(e.message || '下载失败')
  }
}

watch(
  [coaLabFile, coaIdentFile],
  ([lab, ident]) => {
    // 两张都放齐就自动认（用户口径：拖完就该出结果，不用再点一下）
    if (lab && ident && current.value && !coaRunning.value) runCoa()
  }
)

const coaLabUrl = ref('')
const coaIdentUrl = ref('')

function setPreview(target, file) {
  if (target.value) URL.revokeObjectURL(target.value)
  target.value = file ? URL.createObjectURL(file) : ''
}

function onCoaLab(file) {
  coaLabFile.value = file || null
  setPreview(coaLabUrl, file)
}

function onCoaIdent(file) {
  coaIdentFile.value = file || null
  setPreview(coaIdentUrl, file)
}

async function runCoa() {
  if (!current.value) return
  if (!coaLabFile.value || !coaIdentFile.value) {
    ElMessage.warning('两张记录表的图都要放上来：图一检测记录表、图二标识管理记录表')
    return
  }
  coaRunning.value = true
  try {
    const got = await api.runCoa(current.value.id, coaLabFile.value, coaIdentFile.value, coaIssue.value)
    current.value = got.work
    ElMessage.success('CoA 填好了：' + (got.coa && got.coa.file ? got.coa.file.name : ''))
    coaLabFile.value = null
    coaIdentFile.value = null
    setPreview(coaLabUrl, null)
    setPreview(coaIdentUrl, null)
  } catch (e) {
    ElMessage.error(hintOf(e) || '这份 CoA 没填成')
  } finally {
    coaRunning.value = false
  }
}

async function saveCoa() {
  if (!coa.value) return
  try {
    const got = await downloadCoaFile(coa.value.id)
    ElMessage.success('已下载 ' + got.file_name)
  } catch (e) {
    ElMessage.error(e.message || '下载失败')
  }
}

async function onCoaFile(file) {
  if (!file || !current.value) return
  tdsRunning.value = true
  try {
    const got = await api.runTds(current.value.id, file)
    current.value = got.work
    const made = (got.tds || []).map((t) => t.market_label + ' ' + t.file.name)
    ElMessage.success('TDS 填好了：' + made.join('；'))
  } catch (e) {
    ElMessage.error(hintOf(e) || '这份 CoA 没填成 TDS')
  } finally {
    tdsRunning.value = false
  }
}

async function tdsFromCoa() {
  if (!current.value) return
  tdsRunning.value = true
  try {
    const got = await api.tdsFromCoa(current.value.id)
    current.value = got.work
    const made = (got.tds || []).map((t) => t.market_label + ' ' + t.file.name)
    ElMessage.success('TDS 填好了：' + made.join('；'))
  } catch (e) {
    ElMessage.error(hintOf(e) || '用第④步的 CoA 出 TDS 失败')
  } finally {
    tdsRunning.value = false
  }
}

async function saveTds(rec) {
  try {
    const got = await downloadTdsFile(rec.id)
    ElMessage.success('已下载 ' + got.file_name)
  } catch (e) {
    ElMessage.error(e.message || '下载失败')
  }
}

function toggleAll(market) {
  showAllLines.value = { ...showAllLines.value, [market]: !showAllLines.value[market] }
}

async function setStep(code, state) {
  if (!current.value) return
  busy.value = true
  try {
    const payload = { state }
    if (state === 'done' && !stepMap.value[code].conclusion) payload.conclusion = '已人工复核'
    current.value = await api.batchStep(current.value.id, code, payload)
    ElMessage.success('已更新「' + stepMap.value[code].label + '」为 ' + (state === 'done' ? '已完成' : state === 'skip' ? '跳过' : '进行中'))
    await loadList(current.value.id, true)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    busy.value = false
  }
}

async function refreshPendingCount() {
  try {
    const got = await api.pendingBatches({})
    pendingCount.value = got.total || 0
  } catch (e) {
    pendingCount.value = 0
  }
}

async function loadPending() {
  pendingLoading.value = true
  try {
    const got = await api.pendingBatches({ q: pendingQuery.value })
    pending.value = got.items || []
    pendingCount.value = got.total || 0
    if (pickedBatch.value && !pending.value.some((b) => b.id === pickedBatch.value.id)) {
      pickedBatch.value = null
    }
  } catch (e) {
    ElMessage.error(e.message || '读不到待开单批次')
  } finally {
    pendingLoading.value = false
  }
}

function pickBatch(row) {
  pickedBatch.value = row
}

function queryProducts(query, cb) {
  const q = String(query || '').trim().toLowerCase()
  const list = (products.value || [])
    .filter(
      (p) =>
        !q ||
        String(p.default_code || '').toLowerCase().includes(q) ||
        String(p.name || '').toLowerCase().includes(q)
    )
    .slice(0, 20)
    .map((p) => ({ value: (p.default_code ? p.default_code + ' ' : '') + p.name }))
  cb(list)
}

async function openCreate() {
  dialog.visible = true
  createMode.value = 'pick'
  pickedBatch.value = null
  pendingQuery.value = ''
  await loadPending()
  // 没有待开单批次 → 直接落到「手工建批次」那一页，不让人对着空表发呆
  if (!pending.value.length) createMode.value = 'manual'
  try {
    const meta = await api.meta()
    products.value = meta.products || []
  } catch (e) {
    /* 产品建议拿不到不影响认领批次 */
  }
}

async function submitCreate() {
  let payload
  if (createMode.value === 'pick') {
    // 从已有批次认领：产品/批号/生产日期都是批次上的，不再重打
    if (!pickedBatch.value) {
      ElMessage.warning('先在左边列表里点一个批次')
      return
    }
    payload = {
      batch_id: pickedBatch.value.id,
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
  dialog.saving = true
  try {
    const created = await api.createBatch(payload)
    if (created && created.product_created && created.product) {
      ElMessage.warning(
        '库里原来没有这个产品，已新建：' + created.product.name + '（如填错了去「产品」里改）'
      )
    }
    dialog.visible = false
    Object.assign(form, {
      product_text: '',
      lot_no: '',
      production_date: '',
      flavor_name: '',
      flavor_code: '',
      particle_size: '',
      unit_weight: '',
      note: '',
    })
    ElMessage.success('已新建作业单 ' + created.name)
    activeStep.value = 'check'
    refreshPendingCount()
    await loadList(created.id)
    // 新单直接进「作业流程」整屏界面，按五步从头走
    router.replace({ name: 'batch-flow', params: { id: created.id } })
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    dialog.saving = false
  }
}

function onRowClick(row) {
  activeStep.value = row.code
}

watch(
  () => route.params.id,
  (id) => {
    if (id) select(Number(id))
  }
)

watch(
  () => current.value && current.value.id,
  () => fillDraftForm()
)

watch(
  () => activeStep.value === 'msds' && current.value && current.value.id,
  (on) => {
    if (on) fillMsdsForm()
  }
)

onMounted(() => {
  loadList(route.params.id ? Number(route.params.id) : null)
  refreshPendingCount()
})
</script>

<template>
  <div class="page">
    <PageHeader
      v-if="!isFlow"
      title="批次作业"
      desc="一个批次一张作业单，按 ①成分表与核对 → ②PCT → ③MSDS → ④CoA → ⑤TDS 五步推进；每一步留下结论与产物文件，缺哪一步一目了然。"
    >
      <el-button :icon="'Refresh'" @click="loadList()">刷新</el-button>
      <el-button type="primary" :icon="'Plus'" @click="createBlank">新建作业单</el-button>
    </PageHeader>

    <div class="stat-grid" v-if="!isFlow">
      <div class="stat accent">
        <div class="label">作业单</div>
        <div class="value">{{ stats.total }}</div>
        <div class="sub">全部批次台账</div>
      </div>
      <div class="stat warn">
        <div class="label">进行中</div>
        <div class="value">{{ stats.running }}</div>
        <div class="sub">已动手、未走完五步</div>
      </div>
      <div class="stat ok">
        <div class="label">已完成</div>
        <div class="value">{{ stats.done }}</div>
        <div class="sub">五步全部完成或跳过</div>
      </div>
      <div class="stat">
        <div class="label">交付物</div>
        <div class="value">{{ stats.artifacts }}</div>
        <div class="sub">已归档的 xlsx / docx 文件</div>
      </div>
    </div>

    <div class="layout" :class="{ 'flow-mode': isFlow }">
      <div class="card lists" v-if="!isFlow" v-loading="loading">
        <div class="card-head">
          <h2>批次列表</h2>
          <span class="muted">{{ items.length }} / {{ stats.total }}</span>
        </div>
        <div class="card-body">
          <div class="list-filters">
            <el-input v-model="filters.q" size="small" placeholder="批号 / 香精" clearable @keyup.enter="loadList()" @clear="loadList()" />
            <el-select v-model="filters.state" size="small" placeholder="全部状态" clearable @change="loadList()">
              <el-option label="进行中" value="running" />
              <el-option label="已完成" value="done" />
              <el-option label="草稿" value="draft" />
            </el-select>
          </div>
          <div
            v-for="item in items"
            :key="item.id"
            class="list-item"
            :class="{ active: current && current.id === item.id }"
            @click="select(item.id)"
          >
            <div class="list-top">
              <strong class="mono">{{ item.lot_no || '—' }}</strong>
              <el-tag size="small" :type="stateTag(item.state)" effect="plain">{{ item.state_label }}</el-tag>
            </div>
            <div class="list-sub">{{ item.product ? item.product.name : '—' }}</div>
            <div class="list-sub">
              <span class="mono">{{ item.batch ? item.batch.name : '—' }}</span> · {{ item.prod_date || '无生产日期' }}
            </div>
            <div class="list-sub">
              步骤 <span :class="item.step_done_count === item.step_total ? 'good' : 'bad'">{{ item.step_done_count }}/{{ item.step_total }}</span>
              · 交付物 {{ item.artifact_count }}
            </div>
          </div>
          <el-empty v-if="!items.length && !loading" description="还没有作业单" :image-size="60" />
        </div>
      </div>

      <div class="right" v-loading="loadingDetail">
        <template v-if="current">
          <div class="flow-bar" v-if="isFlow">
            <div class="flow-bar-left">
              <el-button size="small" text @click="router.push('/batches')">← 返回列表</el-button>
              <b class="mono">{{ current.name }}</b>
              <span class="muted">{{ current.product ? current.product.name : '' }} · {{ current.lot_no || '' }}</span>
            </div>
            <div class="flow-bar-right">
              <span class="muted">五步 {{ current.step_done_count }}/{{ current.step_total }}</span>
              <el-tag :type="stateTag(current.state)" effect="plain" size="small">{{ current.state_label }}</el-tag>
              <el-button
                size="small"
                type="primary"
                :loading="flowBusy"
                :disabled="current.step_done_count < current.step_total"
                @click="concludeNow"
              >
                定论
              </el-button>
            </div>
          </div>

          <div class="card sheet">
            <div class="sheet-head">
              <div>
                <h2 class="sheet-title">{{ current.product ? current.product.name : '—' }}</h2>
                <div class="sheet-meta">
                  <span>批次 <b class="mono">{{ current.batch ? current.batch.name : '—' }}</b></span>
                  <span>批号 <b class="mono">{{ lotText }}</b></span>
                  <span>生产日期 <b>{{ current.prod_date || '—' }}</b></span>
                  <span v-if="current.flavor_code">香精 <b class="mono">{{ current.flavor_code }}</b> {{ current.flavor_name }}</span>
                  <span v-if="current.particle_size">粒径 <b>{{ current.particle_size }}</b></span>
                  <span v-if="current.unit_weight">单粒重 <b>{{ current.unit_weight }}</b></span>
                  <span>操作员 <b>{{ current.operator ? current.operator.name : '—' }}</b></span>
                </div>
              </div>
              <div class="sheet-state">
                <el-tag :type="stateTag(current.state)" effect="dark" size="large">{{ current.state_label }}</el-tag>
                <div class="muted">五步 {{ current.step_done_count }}/{{ current.step_total }} · 交付物 {{ current.artifact_count }}</div>
                <div class="sheet-actions" v-if="!isFlow">
                  <el-button size="small" type="primary" @click="router.push({ name: 'batch-flow', params: { id: current.id } })">进入流程</el-button>
                  <el-button v-if="current.state !== 'void'" size="small" type="danger" plain @click="voidWork">作废</el-button>
                </div>
              </div>
            </div>

            <div class="work-layout">
              <aside class="step-rail">
                <div class="rail-title">五步作业</div>
                <div
                  v-for="st in current.steps"
                  :key="st.code"
                  class="rail-step"
                  :class="{ active: activeStep === st.code, done: st.state === 'done' }"
                  @click="switchStep(st.code)"
                >
                  <div class="rail-top">
                    <span class="rail-seq">{{ st.seq }}</span>
                    <span class="rail-label">{{ st.label }}</span>
                    <el-tag size="small" :type="stepTag(st.state)" effect="plain">{{ st.state_label }}</el-tag>
                  </div>
                  <div class="rail-concl">
                    <span v-if="st.code === 'check' && hasFormula" style="color: #1f7a3d">配方 {{ formulaText }}</span>
                    <span v-else>{{ st.conclusion || '未填结论' }}</span>
                  </div>
                  <div class="rail-foot">
                    <span>{{ st.artifacts.length }} 个产物</span>
                    <span class="muted">{{ st.updated_at || '未更新' }}</span>
                  </div>
                </div>
                <div class="rail-actions">
                  <el-button size="small" :disabled="busy" @click="setStep(activeStep, 'running')">标记进行中</el-button>
                  <el-button size="small" type="primary" :disabled="busy" @click="setStep(activeStep, 'done')">完成本步</el-button>
                  <el-button size="small" :disabled="busy" @click="setStep(activeStep, 'skip')">跳过</el-button>
                  <el-button size="small" :disabled="busy" @click="setStep(activeStep, 'todo')">重置</el-button>
                </div>
              </aside>

              <section class="step-panel">

          <div class="card" v-if="activeStep === 'check'">
            <div class="card-head">
              <h2>① 成分表与核对</h2>
              <span class="muted">数据库里的配方成分 × 启用中的禁用清单，按 CAS 号 → 中文名 → 英文名 → 名称包含 → 高相似度 逐条比</span>
              <div class="spacer" />
              <div class="step-actions">
                <el-button type="primary" :loading="importDialog.busy" @click="pickFormula">导入成分表</el-button>
                <el-button type="primary" @click="baseDialog = true">色素成分填写</el-button>
                <el-button type="primary" :loading="pctRunning" @click="runPct([])">填 PCT</el-button>
                <el-button type="primary" :loading="screening" @click="runScreen(['customer', 'customs'])">成分核对</el-button>
              </div>
            </div>
            <div class="card-body">
              <div class="draft-box">
                <div class="imported-bar" v-if="hasFormula">
                  <span class="imported-dot">✓</span>
                  <span>成分表已导入：<b>{{ formulaText }}</b></span>
                  <span class="muted" style="font-size: 12px">配方已进库，可以跑成分核对或直接走 ②</span>
                  <div class="spacer" />
                  <el-button size="small" @click="pickFormula">重新导入</el-button>
                </div>
                <div class="draft-head" v-else>先把成分表拖进来，产品与香精编号从表里认</div>
                <div class="param-grid">
                  <label class="param-field">
                    <span class="muted">商品名或俗名（可改）</span>
                    <el-input v-model="paramDialog.form.trade_name" size="small" placeholder="默认用产品编号，如 HU-72165-2" />
                  </label>
                  <label class="param-field">
                    <span class="muted">香型</span>
                    <el-input v-model="paramDialog.form.flavor_name" size="small" placeholder="如 Apricot 香" />
                  </label>
                  <label class="param-field">
                    <span class="muted">香精编号</span>
                    <el-input v-model="paramDialog.form.flavor_code" size="small" placeholder="如 SS-102549-1" />
                  </label>
                  <label class="param-field">
                    <span class="muted">批号</span>
                    <el-input v-model="paramDialog.form.lot_no" size="small" placeholder="待记录表带出" />
                  </label>
                  <label class="param-field">
                    <span class="muted">生产日期</span>
                    <el-date-picker v-model="paramDialog.form.production_date" type="date" value-format="YYYY-MM-DD" size="small" placeholder="选日期" style="width: 100%" />
                  </label>
                  <label class="param-field">
                    <span class="muted">粒径（可选可手填）</span>
                    <el-select
                      v-model="paramDialog.form.particle_size"
                      size="small"
                      filterable
                      allow-create
                      default-first-option
                      clearable
                      placeholder="3.50mm / 3.00mm，或手填"
                    >
                      <el-option label="3.50mm" value="3.50mm" />
                      <el-option label="3.00mm" value="3.00mm" />
                    </el-select>
                  </label>
                  <label class="param-field">
                    <span class="muted">单粒重（可选可手填）</span>
                    <el-select
                      v-model="paramDialog.form.unit_weight"
                      size="small"
                      filterable
                      allow-create
                      default-first-option
                      clearable
                      placeholder="21.00±1.50mg / 13.50±1.50mg，或手填"
                    >
                      <el-option label="21.00±1.50mg" value="21.00±1.50mg" />
                      <el-option label="13.50±1.50mg" value="13.50±1.50mg" />
                    </el-select>
                  </label>
                  <div class="param-save">
                    <el-button size="small" type="primary" :loading="paramDialog.saving" @click="saveParams">保存参数</el-button>
                  </div>
                </div>
                <FileDropZone
                  v-if="!hasFormula"
                  accept=".xlsx,.xlsm"
                  :disabled="importDialog.busy"
                  hint="把成分表 xlsx 拖到这里，或点这里选文件（Ctrl+V 也行）"
                  sub="含「汇总 / 成分明细 / 最终」三张表，直接用，程序不改它"
                  :active-paste="true"
                  @file="onFormulaFile"
                  @invalid="() => ElMessage.error('成分表要 .xlsx 文件')"
                />
              </div>

              <div class="records-block">
                <div class="draft-head">两张记录表（图二带出批号/生产日期，图一带出粒径/单粒重；第④步出 CoA 就用它们）</div>
                <div class="coa-drop-row">
                  <div class="coa-drop-col">
                    <div class="muted" style="font-size: 12px; margin-bottom: 4px">图一 · 胶囊检测记录表</div>
                    <FileDropZone
                      accept=".png,.jpg,.jpeg,.bmp,.webp"
                      :disabled="coaRunning"
                      hint="把检测记录表的照片拖到这里"
                      sub="压力值 / 粒径 / 10粒平均 / 压陷量 / 粒形 / 颜色"
                      @file="onCoaLab"
                      @invalid="() => ElMessage.error('图一要图片（png / jpg / bmp / webp）')"
                    />
                    <div class="coa-picked" v-if="coaLabFile">
                      <img :src="coaLabUrl" alt="" class="coa-thumb" />
                      <div>
                        <div>胶囊检测记录表 —— 认过了；再拖一张就重认</div>
                        <div class="muted mono" style="font-size: 11px">{{ coaLabFile.name }}</div>
                      </div>
                    </div>
                  </div>
                  <div class="coa-drop-col">
                    <div class="muted" style="font-size: 12px; margin-bottom: 4px">图二 · 标识管理记录表</div>
                    <FileDropZone
                      accept=".png,.jpg,.jpeg,.bmp,.webp"
                      :disabled="coaRunning"
                      hint="把标识管理记录表的照片拖到这里"
                      sub="产品编号 / 生产批次 / 生产日期 / 包装规格 / 保质期"
                      @file="onCoaIdent"
                      @invalid="() => ElMessage.error('图二要图片（png / jpg / bmp / webp）')"
                    />
                    <div class="coa-picked" v-if="coaIdentFile">
                      <img :src="coaIdentUrl" alt="" class="coa-thumb" />
                      <div>
                        <div>标识管理记录表 —— 认过了；再拖一张就重认</div>
                        <div class="muted mono" style="font-size: 11px">{{ coaIdentFile.name }}</div>
                      </div>
                    </div>
                  </div>
                </div>
                <div class="coa-actions">
                  <div class="spacer" />
                  <el-button size="small" type="primary" :loading="coaRunning" @click="runCoa">填这份 CoA</el-button>
                </div>
                <div class="muted" style="font-size: 12px; margin-top: 6px">
                  <span v-if="coaRunning">两张记录表放齐了，正在认（PP-OCR）并回填批号 / 生产日期 / 粒径 / 单粒重…</span>
                  <span v-else-if="coa" class="coa-done">认完了，该有的都到了 —— 批号 {{ coa.lot || '—' }} · 签发 {{ coa.issue || '—' }} · {{ coa.file ? coa.file.name : '' }}</span>
                  <span v-else-if="coaLabFile && coaIdentFile">两张都放好了，马上自动认</span>
                  <span v-else>两张都拖进来就自动认；也可以点右边的「填这份 CoA」</span>
                </div>
                <div v-if="coaRunning" class="muted" style="margin-top: 8px">正在认两张记录表（PP-OCR）、填 CoA…</div>
              </div>
              <div v-if="!screens.length" class="screen-empty">
                <div>这张作业单还没跑过成分核对。</div>
                <div class="muted">
                  跑一遍会读配方里客户版/海关版的全部成分行逐条比对，两种口径各出一份 Excel（海关核对 / 客户RU核对），结论回写到第①步。
                </div>
                <el-button size="small" type="primary" :loading="screening" @click="runScreen(['customer', 'customs'])">跑成分核对</el-button>
              </div>
              <div v-else class="screen-grid">
                <div class="screen-block" v-for="sc in screens" :key="sc.id">
                  <div class="screen-head">
                    <div>
                      <strong>{{ sc.market_label }}</strong>
                      <span class="muted mono">{{ sc.list_codes || sc.market }}</span>
                    </div>
                    <div class="screen-btns">
                      <el-button size="small" text :loading="screening" @click="runScreen([sc.market])">重跑</el-button>
                      <el-button size="small" :disabled="!sc.file" @click="saveScreen(sc)">导出 Excel</el-button>
                    </div>
                  </div>
                  <div class="screen-list">{{ sc.list_text || '清单来源未记录' }}</div>
                  <div class="chips">
                    <span class="chip hit">禁用 {{ sc.counts.hit }}</span>
                    <span class="chip sus">像 {{ sc.counts.suspect }}</span>
                    <span class="chip ok">不在名单 {{ sc.counts.clear }}</span>
                    <span class="chip warn" v-if="sc.counts.cas_missing">缺 CAS {{ sc.counts.cas_missing }}</span>
                    <span class="muted fname">{{ sc.file ? sc.file.name + ' · ' + sizeText(sc.file.size) : '还没出表' }}</span>
                  </div>
                  <div class="hint" v-if="sc.counts.cas_missing">
                    有 {{ sc.counts.cas_missing }} 行没填 CAS 号，只按名字比对；清单里只登 CAS 号、没写名字的条目对这些行查不到，补上 CAS 再跑才算核完。
                  </div>
                  <el-table :data="screenRows(sc.market)" size="small" empty-text="没有要人看的行" max-height="286">
                    <el-table-column label="成分名称" min-width="128">
                      <template #default="{ row }">
                        <div class="fname">{{ row.name_cn }}</div>
                        <div class="muted">{{ row.flavor_code_label }} · {{ row.variant_label }}</div>
                      </template>
                    </el-table-column>
                    <el-table-column label="比例%" width="62" align="right">
                      <template #default="{ row }"><span class="num">{{ row.pct }}</span></template>
                    </el-table-column>
                    <el-table-column label="结论" width="76">
                      <template #default="{ row }">
                        <el-tag size="small" :type="row.verdict === 'hit' ? 'danger' : row.verdict === 'suspect' ? 'warning' : 'info'" effect="plain">
                          {{ row.verdict_label }}
                        </el-tag>
                      </template>
                    </el-table-column>
                    <el-table-column label="名单里的哪一条" min-width="158">
                      <template #default="{ row }">
                        <div>{{ row.entry || '—' }}</div>
                        <div class="muted" v-if="row.score_pct !== null">像的程度 {{ row.score_pct }}%</div>
                      </template>
                    </el-table-column>
                    <el-table-column label="怎么判的" min-width="150" prop="basis" />
                  </el-table>
                  <div class="screen-foot">
                    <el-button size="small" text @click="toggleAll(sc.market)">
                      {{ showAllLines[sc.market] ? '只看要人看的行' : '连「不在名单里」的 ' + sc.counts.clear + ' 行一起看' }}
                    </el-button>
                    <div class="spacer" />
                    <span class="muted">{{ sc.verdict_label }}</span>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div class="card" v-if="activeStep === 'pct'">
            <div class="card-head">
              <h2>② PCT（产品成分分析表）</h2>
              <span class="muted">
                配方成分 → 客户版 / 海关版两份 docx；在第①步点「填 PCT」一次出两份（基础料用「色素成分填写」，没填就照模板）
              </span>
            </div>
            <div class="card-body">
              <div v-if="!pcts.length" class="screen-empty">
                <div>这张作业单还没填过 PCT。</div>
                <div class="muted">
                  填一遍会读配方里客户版 / 海关版的成分行，套进固定版式的两份 docx：文件名与页眉按「PCT-编号-生产日期-批次-KH|HG」
                  （海关版文件名另带「-报关资料」），填完进附件并把合计回写到第②步。
                </div>
                <el-button size="small" type="primary" :loading="pctRunning" @click="runPct([])">填 PCT</el-button>
              </div>
              <div v-else class="screen-grid">
                <div class="screen-block" v-for="rec in pcts" :key="rec.id">
                  <div class="screen-head">
                    <div>
                      <strong>{{ rec.market_label }}</strong>
                      <span class="muted mono">{{ rec.doc_code || '' }}</span>
                    </div>
                    <div class="screen-btns">
                      <el-button size="small" text :loading="pctRunning" @click="runPct([rec.market])">重跑</el-button>
                      <el-button size="small" :disabled="!rec.file" @click="savePct(rec)">下载 docx</el-button>
                    </div>
                  </div>
                  <div class="screen-list">{{ rec.file ? rec.file.name : '还没出文件' }}</div>
                  <div class="chips">
                    <span class="chip ok">合计 {{ rec.totals.grand_total }}%</span>
                    <span class="chip">基础料 {{ rec.totals.base_total }}%（{{ rec.totals.base_n }} 行）</span>
                    <span class="chip">香精 {{ rec.totals.flavor_total }}%（{{ rec.totals.rows }} 行）</span>
                    <span class="muted fname">{{ rec.base_text || '' }}</span>
                  </div>
                  <div class="hint" v-for="w in rec.warnings" :key="w">{{ w }}</div>
                  <el-table :data="pctLines(rec.market)" size="small" empty-text="还没读到明细" max-height="256">
                    <el-table-column label="主要成分" min-width="152">
                      <template #default="scope">
                        <div class="fname">{{ scope.row.name_cn }}</div>
                        <div class="muted">{{ scope.row.name_en || '缺英文名' }}</div>
                      </template>
                    </el-table-column>
                    <el-table-column label="浓度%" width="76" align="right">
                      <template #default="scope"><span class="num">{{ scope.row.ratio }}</span></template>
                    </el-table-column>
                    <el-table-column label="CAS号" min-width="110">
                      <template #default="scope"><span class="mono">{{ scope.row.cas_no || '—' }}</span></template>
                    </el-table-column>
                    <el-table-column label="段" width="70">
                      <template #default="scope">
                        <el-tag size="small" :type="scope.row.is_base ? 'info' : 'success'" effect="plain">
                          {{ scope.row.is_base ? '基础料' : '香精' }}
                        </el-tag>
                      </template>
                    </el-table-column>
                  </el-table>
                  <div class="screen-foot">
                    <div class="spacer" />
                    <span class="muted">{{ rec.run_at || '' }}</span>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div class="card" v-if="activeStep === 'msds'">
            <div class="card-head">
              <h2>③ MSDS（安全技术说明书）</h2>
              <span class="muted">一次出四份：客户版 / 海关版 × 中文 / 英文。组分取②基础料 + 配方，分类与毒性查 ECHA（有缓存），第 2 部分按 CLP 加和</span>
            </div>
            <div class="card-body">
              <div class="msds-grid">
                <div class="msds-field">
                  <span class="muted">密度（g/cm3）</span>
                  <el-input v-model="msdsForm.density" size="small" placeholder="如 1.02" />
                </div>
                <div class="msds-field">
                  <span class="muted">溶解度（g/100gH2O）</span>
                  <el-input v-model="msdsForm.solubility" size="small" placeholder="如 4.10" />
                </div>
                <div class="msds-field">
                  <span class="muted">单粒胶囊重</span>
                  <el-input v-model="msdsForm.cap_mg" size="small" placeholder="如 21.63" />
                </div>
                <div class="msds-field">
                  <span class="muted">外观</span>
                  <el-input v-model="msdsForm.appearance" size="small" placeholder="如 青绿色" />
                </div>
                <div class="msds-field">
                  <span class="muted">pH 值</span>
                  <el-input v-model="msdsForm.ph" size="small" placeholder="如 7.1" />
                </div>
                <div class="msds-field">
                  <span class="muted">制表人</span>
                  <el-input v-model="msdsForm.maker" size="small" placeholder="如 李国澳" />
                </div>
                <div class="msds-field">
                  <span class="muted">制表日期</span>
                  <el-date-picker v-model="msdsForm.date" type="date" value-format="YYYY-MM-DD" size="small" placeholder="不填印今天" style="width: 100%" />
                </div>
              </div>
              <div class="msds-actions">
                <span class="muted" style="font-size: 11.5px">填了才改，没填的照模板；四份用同一套数</span>
                <div class="spacer" />
                <el-button size="small" type="primary" :loading="msdsRunning" @click="runMsds">填四份 MSDS</el-button>
              </div>
              <div v-if="msdsRunning" class="muted" style="margin-top: 8px">正在查 ECHA（分类 + 卷宗毒性，查过会走缓存）、填四份…</div>
              <div v-if="!msds.length" class="screen-empty" style="margin-top: 8px">
                <div>还没出过 MSDS。</div>
                <div class="muted">上面几个数填好后点「填四份 MSDS」；ECHA 查不到的写「无分类 / 无数据」，不猜。</div>
              </div>
              <div v-else class="msds-list">
                <div class="screen-block" v-for="rec in msds" :key="rec.id">
                  <div class="screen-head">
                    <div>
                      <strong>{{ rec.scope_label }}{{ rec.lang_label }}</strong>
                      <span class="muted mono">{{ rec.file ? rec.file.name : '' }}</span>
                    </div>
                    <div class="screen-btns">
                      <el-button size="small" :disabled="!rec.file" @click="saveMsds(rec)">下载 docx</el-button>
                    </div>
                  </div>
                  <div class="chips">
                    <span class="chip ok">组分 {{ rec.row_count }} 行</span>
                    <span class="chip">缺 EC/分类 {{ rec.missing }} 行</span>
                    <span class="muted fname">{{ rec.hazard_text || '—' }}</span>
                  </div>
                  <div class="hint" v-for="w in rec.warnings" :key="w">{{ w }}</div>
                </div>
              </div>
            </div>
          </div>
          <div class="card" v-if="activeStep === 'coa'">
            <div class="card-head">
              <h2>④ CoA（分析证书）</h2>
              <span class="muted">两张记录表 → 一份英文 CoA；图二管身份/包装/日期，图一管压力值、粒径、粒重等指标</span>
            </div>
            <div class="card-body">
              <div v-if="!coa" class="screen-empty" style="margin-top: 8px">
                <div>还没出过 CoA。</div>
                <div class="muted">两张记录表在第①步导入（顺带把批号 / 生产日期 / 粒径 / 单粒重带出来）；这里只出文件与下载。</div>
              </div>
              <div v-else class="screen-block" style="margin-top: 10px">
                <div class="screen-head">
                  <div>
                    <strong>{{ coa.file ? coa.file.name : 'CoA' }}</strong>
                    <span class="muted mono">{{ coa.product_code }} · {{ coa.lot }}</span>
                  </div>
                  <div class="screen-btns">
                    <el-button size="small" :disabled="!coa.file" @click="saveCoa">下载 docx</el-button>
                  </div>
                </div>
                <div class="chips">
                  <span class="chip ok">填了 {{ Object.keys(coa.values || {}).length || 0 }} 格</span>
                  <span class="chip">Issue {{ coa.issue || '—' }}</span>
                  <span class="muted fname">{{ coa.lab_name || '' }} / {{ coa.ident_name || '' }}</span>
                </div>
                <div class="hint" v-if="coa.missing && coa.missing.length">没认到：{{ coa.missing.join('、') }}</div>
                <div class="hint" v-for="w in coa.warnings" :key="w">{{ w }}</div>
                <div class="screen-foot"><div class="spacer" /><span class="muted">{{ coa.run_at || '' }}</span></div>
              </div>
            </div>
          </div>
          <div class="card" v-if="activeStep === 'tds'">
            <div class="card-head">
              <h2>⑤ TDS（技术数据表）</h2>
              <span class="muted">上传一份 CoA（docx）→ 客户版 / 海关版两份；批号与质检取 CoA，组分取基础料 + 配方</span>
            </div>
            <div class="card-body">
              <div v-if="coa" class="imported-bar" style="margin-bottom: 10px">
                <span class="imported-dot">✓</span>
                <span>第④步已有 CoA：<b>{{ coa.file ? coa.file.name : 'CoA' }}</b></span>
                <div class="spacer" />
                <el-button size="small" type="primary" :loading="tdsRunning" @click="tdsFromCoa">用这份 CoA 出 TDS</el-button>
              </div>
              <FileDropZone
                v-if="!coa"
                accept=".docx"
                :disabled="tdsRunning"
                hint="把 CoA（.docx）拖到这里，或点这里选文件"
                sub="第④步出过 CoA 就自动用那份；客户另给的 CoA 拖这里"
                @file="onCoaFile"
                @invalid="() => ElMessage.error('TDS 要的是 CoA 的 .docx 文件')"
              />
              <div v-if="tdsRunning" class="muted" style="margin-top: 8px">正在填 TDS（读 CoA、写质检、换组分）…</div>
              <div v-if="!tds.length" class="screen-empty" style="margin-top: 8px">
                <div>还没出过 TDS。</div>
                <div class="muted">需要一份 CoA：拖进来就行；填的时候会核对编号（CoA 上的编号跟作业单对不上会拦下）。</div>
              </div>
              <div v-else class="screen-grid" style="padding: 8px 0 0">
                <div class="screen-block" v-for="rec in tds" :key="rec.id">
                  <div class="screen-head">
                    <div><strong>{{ rec.market_label }}</strong><span class="muted mono">{{ rec.product_code }}</span></div>
                    <div class="screen-btns">
                      <el-button size="small" :disabled="!rec.file" @click="saveTds(rec)">下载 docx</el-button>
                    </div>
                  </div>
                  <div class="screen-list">{{ rec.file ? rec.file.name : '还没出文件' }}</div>
                  <div class="chips">
                    <span class="chip ok">组分合计 {{ rec.ing_total }}%</span>
                    <span class="chip">质检 {{ rec.qc_rows }} 行</span>
                    <span class="chip">组分 {{ rec.ing_rows }} 行</span>
                    <span class="muted fname">批号 {{ rec.lot || '—' }} · 页眉日期 {{ rec.header_date || '—' }}</span>
                  </div>
                  <div class="hint" v-for="w in rec.warnings" :key="w">{{ w }}</div>
                  <div class="screen-foot"><div class="spacer" /><span class="muted">CoA：{{ rec.coa_name || '—' }} · {{ rec.run_at || '' }}</span></div>
                </div>
              </div>
            </div>
          </div>
          <div class="card">
            <div class="filter-bar">
              <span class="muted">产物</span>
              <el-radio-group v-model="activeStep" size="small">
                <el-radio-button label="">全部 {{ allArtifacts.length }}</el-radio-button>
                <el-radio-button v-for="st in current.steps" :key="st.code" :label="st.code">
                  {{ st.seq }} · {{ st.artifacts.length }}
                </el-radio-button>
              </el-radio-group>
              <div class="spacer" />
              <span class="muted">客户版 {{ marketCounts.customer }} · 海关版 {{ marketCounts.customs }} · 通用 {{ marketCounts.none }}</span>
            </div>
            <el-table :data="shownArtifacts" size="small" empty-text="这一步还没有产物文件">
              <el-table-column label="步骤" width="132">
                <template #default="{ row }">{{ stepMap[row.step_code] ? stepMap[row.step_code].label : row.step_code }}</template>
              </el-table-column>
              <el-table-column label="去向" width="72">
                <template #default="{ row }">
                  <el-tag size="small" :type="row.market === 'customs' ? 'warning' : row.market === 'customer' ? 'success' : 'info'" effect="plain">
                    {{ row.market === 'customs' ? '海关' : row.market === 'customer' ? '客户' : '通用' }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="文件" min-width="300">
                <template #default="{ row }">
                  <div class="fname">{{ row.file_name }}</div>
                  <div class="fpath mono" :title="row.path">{{ row.path ? row.path : '未登记路径' }}</div>
                </template>
              </el-table-column>
              <el-table-column label="类型" width="66" prop="kind_label" />
              <el-table-column label="大小" width="82" align="right">
                <template #default="{ row }"><span class="num">{{ sizeText(row.file_size) }}</span></template>
              </el-table-column>
              <el-table-column label="生成" width="118">
                <template #default="{ row }"><span class="mono">{{ row.generated_at || '—' }}</span></template>
              </el-table-column>
            </el-table>
            <div class="table-foot">
              <span>共 {{ shownArtifacts.length }} 个产物文件</span>
              <span class="muted">
                缺产物步骤 {{ emptySteps }} 个；产物只是登记（文件名 / 大小 / 路径 / 时间），点开目录取原件
              </span>
            </div>
          </div>

          <div class="card" v-if="current.note">
            <div class="card-head"><h2>备注</h2></div>
            <div class="card-body">{{ current.note }}</div>
          </div>

              <div class="flow-nav" v-if="isFlow">
                <el-button size="small" :disabled="stepIndex <= 0" @click="goStep(-1)">上一步</el-button>
                <span class="muted">第 {{ stepIndex + 1 }} / {{ (current.steps || []).length }} 步</span>
                <el-button
                  size="small"
                  type="primary"
                  :disabled="busy"
                  @click="finishStepAndNext"
                >完成本步并继续</el-button>
                <el-button size="small" :disabled="stepIndex >= (current.steps || []).length - 1" @click="goStep(1)">下一步</el-button>
              </div>
              </section>
            </div>
          </div>
        </template>
        <el-empty v-else-if="!loadingDetail" description="左侧选一张作业单，或新建" :image-size="80" />
      </div>
    </div>

    <el-dialog v-model="paramDialog.visible" title="填写作业单参数" width="620px">
      <div class="muted" style="font-size: 12px; margin-bottom: 12px">
        这些正常由成分表 + 两张记录表自动带出；这里是手动补/改的入口（改完 PCT / MSDS / CoA / TDS 都会用新值重新出）。
      </div>
      <el-form label-width="92px" label-position="right">
        <el-form-item label="香型">
          <el-input v-model="paramDialog.form.flavor_name" placeholder="如 Cherry 香" />
        </el-form-item>
        <el-form-item label="香精编号">
          <el-input v-model="paramDialog.form.flavor_code" placeholder="如 SS-102398-5" />
        </el-form-item>
        <el-form-item label="粒径">
          <el-input v-model="paramDialog.form.particle_size" placeholder="如 3.50mm" />
        </el-form-item>
        <el-form-item label="单粒重">
          <el-input v-model="paramDialog.form.unit_weight" placeholder="如 21.00±1.50mg" />
        </el-form-item>
        <el-form-item label="批号">
          <el-input v-model="paramDialog.form.lot_no" placeholder="如 261126-001" />
        </el-form-item>
        <el-form-item label="生产日期">
          <el-date-picker v-model="paramDialog.form.production_date" type="date" value-format="YYYY-MM-DD" placeholder="选日期" style="width: 100%" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="paramDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="paramDialog.saving" @click="saveParams">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="pickDialog.visible" title="选这一批要做的配方" width="780px">
      <div class="muted" style="font-size: 12px; margin-bottom: 10px">
        这份成分表里读到 {{ pickDialog.blocks.length }} 块配方，按产品合成了 {{ pickList.length }} 套；点一行选中，客户版和海关版会一起导入。
      </div>
      <el-radio-group v-model="pickDialog.tab" size="small" style="margin-bottom: 8px">
        <el-radio-button value="product">编号及英文品名</el-radio-button>
        <el-radio-button value="code">香精编号</el-radio-button>
      </el-radio-group>
      <el-input
        v-model="pickDialog.query"
        size="small"
        clearable
        :placeholder="pickDialog.tab === 'code' ? '如 SS-102398-5' : '如 TB-71149、Spearmint'"
        style="margin-bottom: 10px"
      />
      <el-table
        :data="pickList"
        size="small"
        height="320"
        :row-key="(row) => row.product + '|' + row.code"
        highlight-current-row
        empty-text="没有匹配的配方"
        @current-change="(row) => { if (row) pickDialog.selected = row }"
      >
        <el-table-column label="编号及英文品名" min-width="240">
          <template #default="{ row }"><span class="mono">{{ row.product || '—' }}</span></template>
        </el-table-column>
        <el-table-column label="香精编号" width="170">
          <template #default="{ row }"><span class="mono">{{ row.code || '—' }}</span></template>
        </el-table-column>
        <el-table-column label="版本（导入时一起进）" min-width="200">
          <template #default="{ row }">
            <span class="mono">{{ row.versions.join(' / ') }}</span>
          </template>
        </el-table-column>
        <el-table-column label="行数合计" width="90" align="right" prop="rows" />
        <el-table-column label="成品合计%" width="100" align="right">
          <template #default="{ row }"><span class="num">{{ row.pct }}</span></template>
        </el-table-column>
      </el-table>
      <div class="muted" style="font-size: 12px; margin-top: 6px">
        <span v-if="pickDialog.selected">已选：{{ pickDialog.selected.product }} · {{ pickDialog.selected.code }}（{{ pickDialog.selected.versions.join(' / ') }}）</span>
        <span v-else>还没选（在表里点一行）</span>
      </div>
      <template #footer>
        <el-button @click="pickDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="importDialog.busy" @click="confirmPick">用这一块导入</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="formulaDialog.visible" title="导入成分表" width="560px">
      <FileDropZone
        accept=".xlsx,.xlsm"
        :active-paste="formulaDialog.visible"
        hint="把成分表 xlsx 拖到这里，或点这里选文件"
        sub="一个文件里三张表（汇总 / 成分明细 / 最终）；拖进来只预览，确认后才写库"
        @file="onFormulaFile"
        @invalid="() => ElMessage.error('成分表要 .xlsx 或 .xlsm 文件')"
      />
      <div class="muted" style="margin-top: 8px; font-size: 12px">
        也可以先在资源管理器/微信里复制文件，再 Ctrl+V 粘贴进来（取剪贴板里的第一个文件）。
      </div>
      <template #footer>
        <el-button @click="formulaDialog.visible = false">取消</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="importDialog.visible" title="导入成分表（预览）" width="720px">
      <div class="muted" v-if="importDialog.summary">
        读的是「{{ importDialog.summary.sheet }}」表；点「确认导入」才会写进配方，写之前什么都不会变。
      </div>
      <el-table :data="importDialog.summary ? importDialog.summary.variants : []" size="small" style="margin-top: 8px">
        <el-table-column label="版本" prop="market_label" width="86" />
        <el-table-column label="行数" prop="rows" width="62" align="right" />
        <el-table-column label="成品合计%" prop="pct_finished_sum" width="104" align="right" />
        <el-table-column label="原料合计%" prop="pct_flavor_sum" width="104" align="right" />
        <el-table-column label="缺英文" prop="missing_en" width="78" align="right" />
        <el-table-column label="缺CAS" prop="missing_cas" width="74" align="right" />
        <el-table-column label="去向" min-width="150">
          <template #default="{ row }">
            <span class="mono">{{ row.created ? '新建配方' : '替换现有配方 #' + row.formula_id }}</span>
          </template>
        </el-table-column>
      </el-table>
      <div class="hint" v-for="(v, i) in (importDialog.summary ? importDialog.summary.variants : [])" :key="'w' + i">
        <span v-for="w in v.warnings" :key="w">{{ v.market_label }}：{{ w }}　</span>
      </div>
      <div class="hint" v-for="(n, i) in (importDialog.summary ? importDialog.summary.notes : [])" :key="'n' + i">{{ n }}</div>
      <template #footer>
        <el-button @click="importDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="importDialog.busy" @click="confirmImport">确认导入</el-button>
      </template>
    </el-dialog>

    <BaseMaterialDialog
      v-model="baseDialog"
      :work-id="current ? current.id : 0"
      :work-name="current ? current.name : ''"
      @saved="onBaseSaved"
    />

    <el-dialog v-model="dialog.visible" title="新建批次作业单" width="620px">
      <el-radio-group v-model="createMode" size="small" style="margin-bottom: 10px">
        <el-radio-button label="pick">从已有批次开单（推荐）</el-radio-button>
        <el-radio-button label="manual">批次还没进 ERP：手工建</el-radio-button>
      </el-radio-group>

      <div v-if="createMode === 'pick'">
        <div class="muted" style="font-size: 12px; margin-bottom: 6px">
          产品 / 批号 / 生产日期都是批次上现成的，这里只认领、不再重打一遍。
        </div>
        <el-input
          v-model="pendingQuery"
          size="small"
          placeholder="搜批号 / 产品编号 / 品名"
          clearable
          style="margin-bottom: 8px"
          @keyup.enter="loadPending"
          @clear="loadPending"
        />
        <el-table
          :data="pending"
          size="small"
          height="240"
          row-key="id"
          highlight-current-row
          v-loading="pendingLoading"
          empty-text="没有待开单的批次（都开过了）"
          @current-change="(row) => { if (row) pickBatch(row) }"
        >
          <el-table-column label="产品" min-width="180">
            <template #default="{ row }">
              <div>{{ row.product ? row.product.name : '—' }}</div>
              <div class="muted mono">{{ row.product ? row.product.code : '' }}</div>
            </template>
          </el-table-column>
          <el-table-column label="批号" width="126">
            <template #default="{ row }"><span class="mono">{{ row.lot_no || '—' }}</span></template>
          </el-table-column>
          <el-table-column label="生产日期" width="104" prop="production_date" />
          <el-table-column label="批次" width="110">
            <template #default="{ row }"><span class="mono">{{ row.name }}</span></template>
          </el-table-column>
        </el-table>
        <div class="muted" style="font-size: 11.5px; margin-top: 6px">
          共 {{ pending.length }} 个待开单批次；
          <span v-if="pickedBatch">已选：{{ pickedBatch.name }} · {{ pickedBatch.product ? pickedBatch.product.code : '' }}</span>
          <span v-else>还没选（在表里点一行）</span>
        </div>
      </div>

      <el-form label-width="92px" label-position="right" style="margin-top: 10px">
        <template v-if="createMode === 'manual'">
          <el-form-item label="产品名" required>
            <el-autocomplete
              v-model="form.product_text"
              :fetch-suggestions="queryProducts"
              placeholder="如 HU-72260-2B"
              style="width: 100%"
              clearable
              :trigger-on-focus="false"
            />
            <div class="muted" style="font-size: 11.5px; width: 100%; margin-top: 2px">
              直接填产品名（如 HU-72260-2B），库里没有会自动建；带 A、B、C… 的按前面那串认同一套成分。
            </div>
          </el-form-item>
          <el-form-item label="批号">
            <el-input v-model="form.lot_no" placeholder="如 261126-001" />
          </el-form-item>
          <el-form-item label="生产日期">
            <el-date-picker v-model="form.production_date" type="date" value-format="YYYY-MM-DD" placeholder="选日期" style="width: 100%" />
          </el-form-item>
        </template>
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
      <template #footer>
        <el-button @click="dialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="dialog.saving" @click="submitCreate">{{ createMode === 'pick' ? '认领开单' : '建立作业单' }}</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.layout { display: grid; grid-template-columns: 250px minmax(0, 1fr); gap: 14px; align-items: start; }
.right { min-width: 0; display: flex; flex-direction: column; gap: 12px; }
.list-filters { display: flex; flex-direction: column; gap: 6px; margin-bottom: 10px; }
.list-item { padding: 9px 11px; border: 1px solid var(--line); border-radius: 6px; cursor: pointer; margin-bottom: 8px; }
.list-item:hover { border-color: #93b4f8; }
.list-item.active { border-color: var(--brand); background: var(--brand-soft); }
.list-top { display: flex; align-items: center; justify-content: space-between; margin-bottom: 2px; }
.list-sub { color: var(--ink-3); font-size: 11.5px; line-height: 17px; }
.bad { color: var(--danger); font-weight: 600; }
.good { color: var(--success, #16a34a); font-weight: 600; }

.sheet-head { display: flex; align-items: flex-start; justify-content: space-between; padding: 14px 16px; border-bottom: 1px solid var(--line); gap: 16px; }
.sheet-title { font-size: 15px; font-weight: 600; margin: 0 0 6px; }
.sheet-meta { display: flex; flex-wrap: wrap; gap: 4px 16px; color: var(--ink-3); font-size: 12px; }
.sheet-meta b { color: var(--ink-1); font-weight: 600; }
.sheet-state { text-align: right; display: flex; flex-direction: column; align-items: flex-end; gap: 6px; font-size: 11.5px; }

.flow { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 8px; padding: 14px 16px; }
.flow-step { border: 1px solid var(--line); border-radius: 6px; padding: 9px 10px; cursor: pointer; background: #fff; display: flex; flex-direction: column; gap: 5px; min-height: 96px; }
.flow-step:hover { border-color: #93b4f8; }
.flow-step.done { background: #f6fbf7; }
.flow-step.active { border-color: var(--brand); box-shadow: 0 0 0 2px rgba(29, 78, 216, .12); }
.flow-top { display: flex; align-items: center; gap: 6px; }
.flow-seq {
  width: 18px; height: 18px; border-radius: 4px; background: var(--brand-soft); color: var(--brand);
  font-size: 11px; font-weight: 700; display: grid; place-items: center; flex-shrink: 0;
}
.flow-label { font-size: 12.5px; font-weight: 600; flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.flow-concl { color: var(--ink-2); font-size: 11.5px; line-height: 16px; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.flow-foot { margin-top: auto; display: flex; align-items: center; justify-content: space-between; font-size: 11px; color: var(--ink-3); }
.flow-actions { display: flex; align-items: center; gap: 8px; padding: 10px 16px; border-top: 1px solid var(--line); background: #fbfcfe; font-size: 12px; }
.fname { font-size: 12.5px; }
.fpath { color: var(--ink-3); font-size: 11px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sheet-actions { display: flex; gap: 6px; margin-top: 8px; flex-wrap: wrap; }
.screen-empty { display: flex; flex-direction: column; gap: 8px; align-items: flex-start; padding: 16px; color: var(--ink-2); font-size: 12.5px; }
.screen-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; padding: 12px 14px; }
.screen-block { border: 1px solid var(--line); border-radius: 6px; overflow: hidden; display: flex; flex-direction: column; min-width: 0; }
.screen-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 7px 10px; background: #f7f9fc; border-bottom: 1px solid var(--line); font-size: 13px; }
.screen-head .mono { margin-left: 6px; font-size: 11px; color: var(--ink-3); }
.screen-btns { display: flex; gap: 4px; }
.screen-list { padding: 6px 10px; font-size: 11.5px; color: var(--ink-3); border-bottom: 1px dashed var(--line); line-height: 16px; }
.chips { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; padding: 7px 10px; font-size: 11.5px; }
.chip { padding: 1px 8px; border-radius: 10px; font-weight: 600; font-size: 11.5px; }
.chip.hit { background: #fdeaea; color: #b42318; }
.chip.sus { background: #fff4e5; color: #b25e09; }
.chip.ok { background: #eef7f0; color: #15803d; }
.chip.warn { background: #eef2ff; color: #3346b8; }
.hint { padding: 0 10px 8px; font-size: 11.5px; color: #8a5a00; line-height: 16px; }
.screen-foot { display: flex; align-items: center; gap: 8px; padding: 6px 8px; border-top: 1px solid var(--line); background: #fbfcfe; font-size: 11.5px; }
.work-layout { display: grid; grid-template-columns: 268px minmax(0, 1fr); gap: 14px; padding: 12px 14px 4px; align-items: start; }
.step-rail { display: flex; flex-direction: column; gap: 6px; position: sticky; top: 8px; }
.rail-title { font-size: 12px; color: var(--ink-3); letter-spacing: .02em; padding: 2px 2px 4px; }
.rail-step { border: 1px solid var(--line); border-radius: 6px; padding: 8px 10px; cursor: pointer; background: #fff; transition: border-color .15s, background .15s; }
.rail-step:hover { border-color: #b9cdf0; background: #fafcff; }
.rail-step.active { border-color: #2f6fd0; background: #f2f7ff; box-shadow: inset 3px 0 0 #2f6fd0; }
.rail-step.done { background: #f7fbf8; }
.rail-top { display: flex; align-items: center; gap: 6px; }
.rail-seq { width: 18px; height: 18px; border-radius: 50%; background: #eef2f8; color: #3d4a5c; font-size: 11px; display: inline-flex; align-items: center; justify-content: center; }
.rail-step.active .rail-seq { background: #2f6fd0; color: #fff; }
.rail-label { flex: 1; font-size: 13px; font-weight: 600; color: #24303f; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rail-concl { font-size: 11.5px; color: var(--ink-3); margin-top: 4px; line-height: 15px; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.rail-foot { display: flex; justify-content: space-between; font-size: 11px; color: var(--ink-3); margin-top: 4px; }
.rail-actions { display: flex; flex-wrap: wrap; gap: 6px; padding-top: 8px; border-top: 1px dashed var(--line); margin-top: 4px; }
.rail-actions .el-button { margin-left: 0; }
.step-panel { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
.step-panel .card { margin: 0; }
.placeholder-box { padding: 14px 6px; font-size: 12.5px; line-height: 20px; }
@media (max-width: 1100px) { .work-layout { grid-template-columns: 1fr; } .step-rail { position: static; } }
.layout.flow-mode { grid-template-columns: minmax(0, 1fr); }
.flow-bar { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 8px 12px; border: 1px solid var(--line); border-radius: 6px; background: #fff; margin-bottom: 4px; }
.flow-bar-left { display: flex; align-items: center; gap: 10px; min-width: 0; }
.flow-bar-right { display: flex; align-items: center; gap: 10px; }
.flow-nav { display: flex; align-items: center; justify-content: center; gap: 12px; padding: 12px 0 4px; }
.coa-drop-row { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.coa-drop-col { min-width: 0; }
.coa-actions { display: flex; align-items: center; gap: 8px; margin-top: 8px; }
.coa-picked { display: flex; align-items: center; gap: 8px; margin-top: 6px; font-size: 12px; }
.coa-thumb { width: 54px; height: 40px; object-fit: cover; border: 1px solid var(--line); border-radius: 4px; background: #fff; }
.coa-done { color: #1f7b3f; font-weight: 600; }
.coa-issue-hit { font-size: 12px; color: #1f5b34; background: #f0f9f2; border: 1px solid #b7dfc2; border-radius: 4px; padding: 1px 7px; }
.coa-issue-hit { font-size: 12px; color: #1f5b34; background: #f0f9f2; border: 1px solid #b7dfc2; border-radius: 4px; padding: 1px 7px; }
@media (max-width: 1100px) { .coa-drop-row { grid-template-columns: 1fr; } }
.msds-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px 14px; }
.msds-field { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.msds-actions { display: flex; align-items: center; gap: 10px; margin-top: 10px; }
.msds-list { display: flex; flex-direction: column; gap: 10px; margin-top: 10px; }
@media (max-width: 1100px) { .msds-grid { grid-template-columns: 1fr 1fr; } }

/* ---- 整页排版优化（2026-12-04）：卡片铺满、页脚不重叠、抬头按钮一行 ---- */
.step-panel > .card { width: 100%; }
.work-layout { gap: 10px; padding: 10px 14px 4px; }
.sheet-head { padding: 10px 14px 8px; align-items: flex-start; }
.sheet-title { font-size: 16px; line-height: 22px; }
.sheet-meta { display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 12px; }
.sheet-actions { justify-content: flex-end; margin-top: 6px; }
.sheet-actions .el-button { margin-left: 0; }
.screen-grid { grid-template-columns: repeat(auto-fit, minmax(380px, 1fr)); gap: 10px; padding: 10px 12px; }
.screen-block { max-width: 100%; }
.screen-block .el-table { font-size: 12px; }
.screen-foot { flex-wrap: wrap; row-gap: 2px; }
.screen-foot .muted { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rail-step { padding: 7px 9px; }
.rail-concl { font-size: 11px; line-height: 14px; }
.card-head h2 { font-size: 13.5px; }
@media (max-width: 1280px) { .screen-grid { grid-template-columns: 1fr; } }
.step-actions { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.step-actions .el-button { height: 34px; min-width: 116px; padding: 0 16px; font-size: 13.5px; font-weight: 600; border-radius: 6px; box-shadow: 0 2px 6px rgba(47, 111, 208, 0.28); }
.step-actions .el-button:hover { box-shadow: 0 3px 10px rgba(47, 111, 208, 0.38); transform: translateY(-1px); }
.step-actions .el-button + .el-button { margin-left: 0; }
.param-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px 14px; align-items: end; margin: 8px 0 4px; }
.param-field { display: flex; flex-direction: column; gap: 3px; font-size: 11.5px; }
.param-save { display: flex; align-items: end; }
@media (max-width: 1100px) { .param-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.imported-bar { display: flex; align-items: center; gap: 8px; background: #f0f9f2; border: 1px solid #b7dfc2; color: #1f5b34; border-radius: 6px; padding: 8px 10px; font-size: 13px; }
.imported-dot { width: 18px; height: 18px; border-radius: 50%; background: #2fa05a; color: #fff; display: inline-flex; align-items: center; justify-content: center; font-size: 12px; }
.draft-box { border: 1px dashed #9db9ea; background: #f7faff; border-radius: 6px; padding: 12px; margin-bottom: 12px; display: flex; flex-direction: column; gap: 10px; }
.draft-head { font-size: 13px; font-weight: 600; color: #24303f; }
.records-block { border-top: 1px dashed var(--line); margin-top: 12px; padding-top: 10px; display: flex; flex-direction: column; gap: 8px; }
.auto-row { display: flex; flex-wrap: wrap; gap: 6px 18px; font-size: 12.5px; }
.auto-item { display: inline-flex; align-items: baseline; gap: 5px; }
.auto-item .muted { font-size: 11.5px; }
</style>