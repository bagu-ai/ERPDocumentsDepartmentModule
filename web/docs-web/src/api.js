// 与 Odoo 后端 /api/v1/docs 通信的统一封装。
// 约定：成功 {ok:true,data}；失败 {ok:false,error:{code,message}} 或 HTTP 错误。
const BASE = '/api/v1/docs'

export class ApiError extends Error {
  constructor(message, code, status) {
    super(message)
    this.name = 'ApiError'
    this.code = code || 'unknown'
    this.status = status || 0
  }
}

export class UnauthorizedError extends ApiError {
  constructor(message) {
    super(message || '登录已过期，请重新登录。', 'unauthorized', 401)
    this.name = 'UnauthorizedError'
  }
}

function buildQuery(query) {
  if (!query) return ''
  const usp = new URLSearchParams()
  Object.entries(query).forEach(([k, v]) => {
    if (v === undefined || v === null || v === '') return
    usp.append(k, String(v))
  })
  const s = usp.toString()
  return s ? `?${s}` : ''
}

// 不是 JSON 的响应该怎么理解：真的掉登录 vs 服务刚重启
async function explainNotJson(res) {
  const url = res.url || ''
  // 1) 被 303 到登录页：这才是真的没登录/会话过期
  if (res.redirected && url.includes('/web/login')) {
    throw new UnauthorizedError()
  }
  // 2) 会话还在（能查到 session 信息）→ 多半是服务重启/502 之类，别吓人
  try {
    const info = await fetch('/web/session/get_session_info', {
      credentials: 'same-origin',
      headers: { Accept: 'application/json' },
    })
    const type = info.headers.get('content-type') || ''
    if (info.ok && type.includes('application/json')) {
      const data = await info.json()
      if (data && data.uid) {
        throw new ApiError(
          '后端服务刚重启过，这一次没拿到数据；稍等几秒再点一次就行（不用重新登录）。',
          'server_busy',
          res.status
        )
      }
    }
  } catch (e) {
    if (e instanceof ApiError) throw e
    /* 查不到就按未登录处理 */
  }
  throw new UnauthorizedError()
}

async function parseResponse(res) {
  const type = res.headers.get('content-type') || ''
  // 5xx 一律是后端自己出错（HTML 错误页），别伪装成"登录过期"
  if (res.status >= 500) {
    throw new ApiError(
      '后端处理出错（HTTP ' + res.status + '）：这次操作没有成功，日志里有记录。请把刚才的操作告诉管理员。',
      'server_error',
      res.status
    )
  }
  if (!type.includes('application/json')) {
    await explainNotJson(res)
  }
  let payload = null
  try {
    payload = await res.json()
  } catch (e) {
    throw new ApiError('后端返回的不是合法 JSON。', 'bad_json', res.status)
  }
  // 403 有两种：真的没登录（session 过期）和「登着但没有这个模型的权限」。
  // 后者把服务端原话给出去（写明是哪个模型、需要什么权限），不要一律说成登录过期。
  if (res.status === 403 && payload && payload.error && payload.error.code === 'access_denied') {
    throw new ApiError(payload.error.message || '没有这项权限', 'access_denied', 403)
  }
  if (payload && payload.ok === false) {
    throw new ApiError((payload.error && payload.error.message) || '请求失败', (payload.error && payload.error.code) || 'error', res.status)
  }
  if (!res.ok) {
    throw new ApiError((payload && payload.error && payload.error.message) || `HTTP ${res.status}`, 'http_error', res.status)
  }
  return payload ? payload.data : null
}

async function request(path, { method = 'GET', body = null, query = null } = {}) {
  const opts = {
    method,
    credentials: 'same-origin',
    headers: { Accept: 'application/json', 'X-Requested-With': 'XMLHttpRequest' },
  }
  if (body !== null) {
    opts.headers['Content-Type'] = 'application/json'
    opts.body = JSON.stringify(body)
  }
  let res
  try {
    res = await fetch(BASE + path + buildQuery(query), opts)
  } catch (e) {
    throw new ApiError('无法连接后端服务，请确认 ERP 服务已启动。', 'network_error', 0)
  }
  try {
    return await parseResponse(res)
  } catch (e) {
    // 服务刚重启的那一下：等一会儿自动重试一次，别打断手上正在做的事
    if (e && e.code === 'server_busy') {
      await new Promise((resolve) => setTimeout(resolve, 1500))
      const again = await fetch(BASE + path + buildQuery(query), opts)
      return parseResponse(again)
    }
    throw e
  }
}

async function requestForm(path, formData) {
  let res
  try {
    res = await fetch(BASE + path, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { Accept: 'application/json', 'X-Requested-With': 'XMLHttpRequest' },
      body: formData,
    })
  } catch (e) {
    throw new ApiError('无法连接后端服务，请确认 ERP 服务已启动。', 'network_error', 0)
  }
  return parseResponse(res)
}

export const api = {
  bootstrap: () => request('/bootstrap'),
  me: () => request('/me'),
  meta: () => request('/meta'),
  dashboard: () => request('/dashboard'),
  documents: (query) => request('/documents', { query }),
  document: (id) => request(`/documents/${id}`),
  issueDocument: (id, body) => request(`/documents/${id}/issue`, { method: 'POST', body: body || {} }),
  reissueDocument: (id, body) => request(`/documents/${id}/reissue`, { method: 'POST', body: body || {} }),
  voidDocument: (id, body) => request(`/documents/${id}/void`, { method: 'POST', body: body || {} }),
  checkSummary: (query) => request('/check-summary', { query }),
  fields: (query) => request('/fields', { query }),
  facts: (query) => request('/facts', { query }),
  createFact: (body) => request('/facts', { method: 'POST', body }),
  voidFact: (id, body) => request(`/facts/${id}/void`, { method: 'POST', body: body || {} }),
  banlists: () => request('/banlists'),
  banlistLines: (id, query) => request(`/banlists/${id}/lines`, { query }),
  formulas: () => request('/formulas'),
  formula: (id) => request(`/formulas/${id}`),
  batches: (query) => request('/batches', { query }),
  batch: (id) => request(`/batches/${id}`),
  createBatch: (body) => request('/batches', { method: 'POST', body }),
  pendingBatches: (query) => request('/pending-batches', { query }),
  concludeBatch: (id) => request(`/batches/${id}/conclude`, { method: 'POST', body: {} }),
  // ⑤ TDS：上传 CoA（docx）→ 两份 TDS
  runTds: (id, file) => {
    const fd = new FormData()
    fd.append('file', file)
    return requestForm(`/batches/${id}/tds`, fd)
  },
  tdsExport: (id) => request(`/tds/${id}/export`),
  // ④ CoA：两张记录表图片 → 一份英文 CoA
  runCoa: (id, labFile, identFile, issue) => {
    const fd = new FormData()
    fd.append('lab', labFile)
    fd.append('ident', identFile)
    if (issue) fd.append('issue', issue)
    return requestForm(`/batches/${id}/coa`, fd)
  },
  coaExport: (id) => request(`/coa/${id}/export`),
  coaDetail: (id) => request(`/coa/${id}`),
  coaSaveValues: (id, values) => request(`/coa/${id}/values`, { method: 'POST', body: { values } }),
  // ③ MSDS：一次出四份（客户/海关 × 中/英），第 9 部分那几个数随请求带
  runMsds: (id, fields) => request(`/batches/${id}/msds`, { method: 'POST', body: fields || {} }),
  msdsExport: (id) => request(`/msds/${id}/export`),
  batchStep: (id, code, body) => request(`/batches/${id}/steps/${code}`, { method: 'POST', body: body || {} }),
  batchArtifact: (id, body) => request(`/batches/${id}/artifacts`, { method: 'POST', body }),
  // ① 成分核对：跑一次、看细表、导出 xlsx
  runScreen: (id, body) => request(`/batches/${id}/screen`, { method: 'POST', body: body || {} }),
  screen: (id) => request(`/screens/${id}`),
  screenExport: (id) => request(`/screens/${id}/export`),
  // ② PCT：填表、看明细、下载
  runPct: (id, body) => request(`/batches/${id}/pct`, { method: 'POST', body: body || {} }),
  pct: (id) => request(`/pct/${id}`),
  pctExport: (id) => request(`/pct/${id}/export`),
  // 成分表导入：预览（applyReview）与落库（apply）
  importFormula: (id, file, apply, extra) => {
    const fd = new FormData()
    fd.append('file', file)
    if (apply) fd.append('apply', '1')
    // 草稿单（还没批次）：这两项用来建批次
    if (extra) {
      for (const key of ['lot_no', 'production_date', 'flavor_code', 'flavor_name', 'particle_size', 'unit_weight', 'product_raw', 'code']) {
        if (extra[key]) fd.append(key, extra[key])
      }
    }
    return requestForm(`/batches/${id}/formula/import`, fd)
  },
  // 开一张空白作业单（产品/批次等第①步导入成分表时自动认）
  blankBatch: (body) => request('/batches/blank', { method: 'POST', body: body || {} }),
  artifactFile: (id) => request(`/artifacts/${id}/file`),
  artifactPdf: (id) => request(`/artifacts/${id}/pdf`),
  artifactPreview: (id) => request(`/artifacts/${id}/preview`),
  // 待核汇总·批次作业（未走完五步的作业单）
  workTodos: () => request('/work-todos'),
  // 导入一份新的禁用清单版本（xlsx）
  importBanlist: (formData) => requestForm('/banlists/import', formData),
  // 文档台账·批次产物（含作废单）
  artifacts: (params) => request('/artifacts' + buildQuery(params)),
  // 作废作业单（释放批次，同批次可重开）
  voidWork: (id) => request(`/batches/${id}/void`, { method: 'POST', body: {} }),
  // 直接用第④步已出的 CoA 生成 TDS（不用再拖一遍）
  tdsFromCoa: (id) => request(`/batches/${id}/tds/from-coa`, { method: 'POST', body: {} }),
  // 手填/改作业单参数（香型、香精编号、粒径、单粒重、批号、生产日期）
  saveParams: (id, body) => request(`/batches/${id}/params`, { method: 'POST', body }),
  // 成分表里有哪些配方块（选配方窗口用）
  formulaBlocks: (id, file) => {
    const fd = new FormData()
    fd.append('file', file)
    return requestForm(`/batches/${id}/formula/blocks`, fd)
  },
  importFormulaBlock: (id, file, extra, apply) => {
    const fd = new FormData()
    fd.append('file', file)
    if (apply) fd.append('apply', '1')
    for (const key of ['product_raw', 'code', 'lot_no', 'production_date']) {
      if (extra && extra[key]) fd.append(key, extra[key])
    }
    return requestForm(`/batches/${id}/formula/import`, fd)
  },
  // 基础料（色素）：现状、保存、清空、图片识别、Excel 导入
  base: (id) => request(`/batches/${id}/base`),
  saveBase: (id, body) => request(`/batches/${id}/base`, { method: 'POST', body }),
  clearBase: (id, market) => request(`/batches/${id}/base/${market}`, { method: 'DELETE' }),
  promoteBase: (id, market) => request(`/batches/${id}/base/promote`, { method: 'POST', body: { market } }),
  baseOcr: (id, file) => {
    const fd = new FormData()
    fd.append('file', file)
    return requestForm(`/batches/${id}/base/ocr`, fd)
  },
  baseExcel: (id, file) => {
    const fd = new FormData()
    fd.append('file', file)
    return requestForm(`/batches/${id}/base/excel`, fd)
  },
}

// 核对结果的 xlsx 由后端按库里的结论重新生成、base64 传回，这里直接落盘
export async function downloadScreenFile(screenId) {
  const data = await api.screenExport(screenId)
  const bin = atob(data.content_base64 || '')
  const bytes = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i)
  const blob = new Blob([bytes], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = data.file_name || '核对.xlsx'
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 5000)
  return data
}

// PCT 的 docx 同样由后端按库里的成分行重新生成、base64 传回
export async function downloadPctFile(pctId) {
  const data = await api.pctExport(pctId)
  const bin = atob(data.content_base64 || '')
  const bytes = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i)
  const blob = new Blob([bytes], { type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = data.file_name || 'PCT.docx'
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 5000)
  return data
}

export async function downloadTdsFile(tdsId) {
  const data = await api.tdsExport(tdsId)
  const bin = atob(data.content_base64 || '')
  const bytes = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i)
  const blob = new Blob([bytes], { type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = data.file_name || 'TDS.docx'
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 5000)
  return data
}

export async function downloadCoaFile(coaId) {
  const data = await api.coaExport(coaId)
  const bin = atob(data.content_base64 || '')
  const bytes = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i)
  const blob = new Blob([bytes], { type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = data.file_name || 'COA.docx'
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 5000)
  return data
}

export async function downloadMsdsFile(msdsId) {
  const data = await api.msdsExport(msdsId)
  const bin = atob(data.content_base64 || '')
  const bytes = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i)
  const blob = new Blob([bytes], { type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = data.file_name || 'MSDS.docx'
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 5000)
  return data
}

// 登录 / 登出走 Odoo 标准会话接口（同源 Cookie）。
export async function login(db, user, password) {
  const res = await fetch('/web/session/authenticate', {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ jsonrpc: '2.0', method: 'call', params: { db, login: user, password } }),
  })
  const payload = await res.json()
  if (payload.error) {
    const msg = (payload.error.data && payload.error.data.message) || payload.error.message || '登录失败'
    throw new ApiError(msg, 'login_failed', res.status)
  }
  const result = payload.result || {}
  if (!result.uid) throw new ApiError('账号或密码不正确。', 'login_failed', 200)
  return result
}

export async function logout() {
  try {
    await fetch('/web/session/destroy', {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ jsonrpc: '2.0', method: 'call', params: {} }),
    })
  } catch (e) {
    /* 忽略：会话可能已经失效 */
  }
}

export function formatDate(value) {
  return value || '—'
}

export function formatNum(value) {
  if (value === null || value === undefined || value === '') return '—'
  const n = Number(value)
  if (Number.isNaN(n)) return String(value)
  return n.toLocaleString('zh-CN', { maximumFractionDigits: 6 })
}
