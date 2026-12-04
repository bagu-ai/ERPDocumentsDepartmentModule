# 资料部模块接口契约（qa_docs v20.0.1.10.0）

> 面向独立 Web 前端（`web/docs-web`，Vue 3 + Vite + Element Plus）。
> 后端实现：`addons/qa_docs/controllers/api_v1.py`；同源部署，无需 CORS。
> 最后核对：2026-12-04（第①步核对、第②步 PCT 为 2026-12-03/04 新增，已在 `erp_qc_test` 的快照库 `erp_qc_docs_dev` 上实测）。

## 0. 通用约定

| 项 | 约定 |
|---|---|
| 基址 | `/api/v1/docs` |
| 认证 | Odoo 会话 Cookie（`session_id`）。登录：`POST /web/session/authenticate {db,login,password}` |
| 返回 | 成功 `{"ok": true, "data": ...}`；失败 `{"ok": false, "error": {"code": "...", "message": "中文提示"}}` |
| 失败状态码 | 403 `access_denied`；422 `validation_error` / `rejected`（UserError）；400 `invalid_argument` |
| 分页 | 查询参数 `page`（1 起）、`page_size`（默认 20/50，上限 200）；返回 `{total, page, page_size, items}` |
| 时间 | 日期 `YYYY-MM-DD`，时间 `YYYY-MM-DD HH:MM:SS`（本地时区，null 表示空） |
| 空值 | Odoo 的 Char/Text 空值是 `False` 而不是 `None`，直接序列化会变成 JSON `false`、前端渲染出 "false" 字样。接口层统一用 `s()` 归一为 `null`；前端一律按"空"处理 |
| 前端登录态 | 未登录访问接口 → 403 `access_denied`（Odoo 会先 303 到 /web/login，前端需自行判定并跳转登录页） |

## 1. 会话与身份

### GET /me
返回当前用户能力，前端据此显示/隐藏按钮。

```json
{"uid": 5, "name": "Docs Demo User", "login": "docs",
 "is_docs_user": true, "can_issue": false, "is_admin": false,
 "company": {"id": 1, "name": "My Company"}}
```

- `can_issue`：仅 `qa_docs.group_docs_manager` 或 `base.group_system` 为 true → 控制「签发 / 重发 / 作废」。

### GET /meta
下拉数据源：`doc_type[]`（8 种单据类型）、`variant[]`、`state[]`、`doc_state[]`、`fact_state[]`、`entity_type[]`、`data_type[]`、`products[]`、`batches[]`。

## 2. 工作台

### GET /dashboard
```json
{"documents": {"total": 3, "draft": 2, "issued": 0, "void": 1},
 "checks": {"total": 15, "pending": 3, "fail": 0},
 "facts": {"total": 34, "pending": 0, "confirmed": 34},
 "banlists": {"versions": 3, "lines": 7952},
 "pending_documents": [ ... 待核文档摘要 ... ]}
```

## 3. 文档台账

### GET /documents
筛选：`q`（编号/业务键/签发人模糊）、`doc_type`、`variant`、`state`、`product_id`、`batch_id`、`page`、`page_size`（默认 20）。
返回 `items[]`，每项主要字段：`id / name / doc_type / doc_type_label / variant / variant_label / state / state_label / revision / product{id,name} / batch{id,name} / entity_key / issued_on / expiry / first_issued_on / issue_count / signer_name / signed_at / verify_state / check_total / check_pass / check_fail / check_pending / note`。

### GET /documents/&lt;id&gt;
在列表字段基础上加：
- `checks[]`：判定明细（`code / name / result / result_label / limit_min / limit_max / limit_text / measured_num / measured_text / unit / method / approval_state / measure_code / null_reason / null_reason_label / reason / source_version / limit_checksum`）
  - `limit_text` 是限值的权威展示值（`limit_min/limit_max` 有 `0.0` 默认值，不可据此判断"未设限值"）；`measured_text` 为空时看 `null_reason`（`na`/`not_provided`/`technical_failure` 表示"没有实测值"，`not_detected` 等表示实测结果为未检出）。
- `summary`：`total_count / tested_count / pass_count / fail_count / pending_count / na_count / is_complete / pending_reasons`
- `chain[]`：同产品同批次同类型同版本的全部版本 `{id, name, revision, state, signed_at}`
- `runs[]`：规则执行记录 `{id, rule_version, run_at, output_text, inputs}`

### POST /documents/&lt;id&gt;/issue
请求体：`{"signer_name": "资料部 张三", "sign_note": "可选", "issued_on": "可选 YYYY-MM-DD"}`。
**实测：不传 `signer_name` 会被拒（"请填写签发人后再签发。"）。** 需 `can_issue`。
副作用：`state=draft→issued`、写 `issued_on`、`first_issued_on`（仅首次）、`issue_count+1`、`signer_name`、`signed_at`。

### POST /documents/&lt;id&gt;/reissue
请求体：`{"reason": "换版原因", "signer_name": "可选"}`。需 `can_issue`，仅 `issued` 可重发。
返回 `{"ok": true, "data": {"new_document": {...}, "old_document": {...}}}` —— **新单据 id 在 `data.new_document.id`**；旧单据自动置 `void`，新单据 `revision+1`、`state=draft`、`supersedes_id` 指向旧单。

### POST /documents/&lt;id&gt;/void
请求体：`{"reason": "作废原因"}`。需 `can_issue`。副作用：`state=void`，`note` 追加 `作废：<reason>`。

## 4. 待核汇总

### GET /check-summary
筛选：`state`、`q`、`product_id`、`batch_id`、`page`、`page_size`（默认 20）。
每项：`document_id / document_name / product / batch / variant / state / total_count / tested_count / pass_count / fail_count / pending_count / na_count / is_complete / updated_at / pending_reasons`。
`pending_reasons` 是后端 `string_agg` 出来的中文标签串（同一原因会重复，如 `待实测,待实测,待实测`），**前端需按逗号拆分去重后再展示**（资料部工作台用 `utils/format.js` 的 `reasonList/reasonText`）。

## 5. 字段注册表

### GET /fields
筛选：`q`（编码/名称/负责人）、`entity_scope`、`state`、`page_size`（默认 200，上限 200）。
每项：`id / code / name / data_type / data_type_label / unit / enum_values / entity_scope / required / owner / state / effective_version / source_ref / note`。

## 6. 事实

### GET /facts
筛选：`entity_type`、`entity_key`、`field_code`、`state`、`variant`、`null_reason`、`product_id`、`batch_id`、`formula_id`、`source_id`、`q`（单号/字段编码/原文/业务键）、`page_size`（默认 50）。
每项：`id / fact_no / source_fact_no / entity_type / entity_type_label / entity_key / field_code / value_text / value_num / unit / raw_text / variant / variant_label / null_reason / null_reason_label / state / state_label / source / product / batch / formula / confirmed_by / confirmed_at / revision / note`。

### POST /facts
必填 `entity_type`（batch/product/formula…）、`entity_key`、`field_code`（必须在字段注册表中且 `active`）。
可选 `value_text` / `value_num` / `unit` / `raw_text` / `variant` / `source_fact_no` / `state`（默认 `pending`）/ `null_reason` / `note`。
校验：数值型字段 (`number`/`integer`) 必须有 `value_num` 或非 `none` 的 `null_reason`，否则 422「数值型字段必须填数值，或选择缺失原因。」；未登记字段 → 422「字段编码 X 未在字段注册表中登记。」
当 `state=confirmed` 时后端自动写 `confirmed_by=当前用户`、`confirmed_at=now`。

### POST /facts/&lt;id&gt;/void
请求体 `{"reason": "..."}` → `state=void`，reason 并入 `note`。

## 7. 禁用清单

### GET /banlists
每项：`id / name / list_code / version_label / effective_from / file_sha256 / state / state_label / line_count / name_count / cas_count / source / note`。
`name_count`=`line_count` 中有中文名的行数，`cas_count`=有 CAS 号的行数（清单是"CAS 索引 + 中文名条目"的混合表，两者不重叠）。
实测 3 个版本：CN 7686 行（有中文名 5017 / 有 CAS 号 2669）、RU 189 行（113 / 76）、RU92 77 行（77 / 55），合计 7952 行。

### GET /banlists/&lt;id&gt;/lines
筛选：`q`（CAS/中文名/英文名）、`match_type`、`has_name`（`1`/`true` 时只返回有中文名的行）、`page`、`page_size`（默认 50，上限 200）。
每项：`id / cas_no / cas_raw / name_cn / name_en / reason / match_type / source_row / seq`。空字段返回 `null`。
实测：CN 全部 7686 行；`has_name=1` → 5017 行（首行为 seq 2670，说明原始行序是"仅 CAS 号的 1–2669 行在前"）；`q=酸` → 1463 行。

## 7.1 配方成分与合规核对

> 成分合规的核对入口：把配方组的成分行逐条与「启用清单」比对（CAS 号 → 中文名 → 英文名，精确匹配），命中即返回清单版本、行号与条目名。

### GET /formulas
每项：`id / name / formula_type / formula_type_label / product{id,name} / flavor_code / variant / variant_label / version / dosage_rate / state / state_label / effective_from / line_count / cas_count / hit_count / verdict / verdict_label`；
另有顶层 `banlists[]`（本次比对基准：`list_code / version_label / line_count`）。
`verdict`：`fail`（有命中）/ `pass`（未见命中）/ `empty`（无成分行）。
实测：2 个配方组（HU-72164-2 客户版 v1、海关版 v1）——客户版 10 行命中 3、海关版 7 行命中 1。

### GET /formulas/&lt;id&gt;
在列表字段基础上加：
- `ingredients[]`：`id / seq / material_name_cn / material_name_en / cas_no / cas_raw / pct_flavor / pct_finished / kind / kind_label / status / status_label / matches[]`
  - `status`：`hit`（命中）/ `clear`（未见命中）
  - `matches[]`：`line_id / list_code / version_label / seq / cas_no / cas_raw / name_cn / name_en / reason / match_by`，`match_by` 为 `cas`/`name_cn`/`name_en`
- `summary`：`total_count / hit_count / clear_count / cas_missing / verdict / verdict_label / compare_mode`
- `banlists[]`：同列表接口。
实测客户版：成分 10、命中 3（CN 第 5671 行 乙酸异戊酯、CN 第 7594 行 乙酸己酯、RU 第 189 行 留兰香油）、缺 CAS 10 条。
**口径**：缺 CAS 号的成分只能按名称比对，`clear` 只代表"清单中无同名/同 CAS 条目"，不等于已排除风险；前端必须显示 `cas_missing`。

## 7.2 批次作业（五步流水线）

> 一个批次一张作业单（`qa.doc.batch`），固定五步：`check` ①成分表与核对、`pct` ②PCT、`msds` ③MSDS、`coa` ④CoA、`tds` ⑤TDS。每一步留下结论与产物文件登记（`qa.doc.batch.artifact`：文件名、大小、类型、路径、sha256、去向）。

### GET /batches
筛选：`state`（draft/running/done/void）、`q`（`name`/`lot_no`/`flavor_name`/`flavor_code` 四字段 OR ilike）、`page`、`page_size`（默认 20）。
每项：`id / name（批次号 / 批号）/ state / state_label / batch{id,name} / product{id,name} / lot_no / prod_date / flavor_name / flavor_code / particle_size / unit_weight / formula_customer / formula_customs / operator / note / step_done_count / step_total / artifact_count`；列表不带 `steps`。
顶层另有 `steps_catalog[]`（`code / label`，下拉用）、`stats{total, running, done, draft, artifacts}`。
实测：`{"ok":true,"data":{"total":2,"stats":{"total":2,"running":0,"done":2,"draft":0,"artifacts":22}}}`。

### GET /batches/&lt;id&gt;
在列表字段基础上加：
- `steps[]`：`id / seq / code / label / state / state_label / conclusion / note / updated_at / artifacts[]`（按需分组的产物）
- `artifacts[]`：全部产物 `id / step_code / market / market_label / file_name / file_size / kind / kind_label / path / file_sha256 / generated_at`
不存在或无权访问 → 422 `{"error":{"code":"rejected","message":"批次作业单不存在或无权访问。"}}`。

### POST /batches/&lt;id&gt;/coa（multipart/form-data）
表单字段：`lab` = 图一「胶囊检测记录表」图片、`ident` = 图二「标识管理记录表」图片；可选 `issue`（签发日期，不填印今天）。
识别：PP-OCR 取字块（`base_ocr.read_tokens_any`，Odoo venv 没装 rapidocr 时走 `qa_docs.ocr_python` 指定的外部解释器）→ `coa_ocr.read_tokens` 按标签找值 → `coa_ocr.build` 合并（香型/粒径取作业单）→ `coa.fill` 填 `static/docx/coa.docx`。
校验：两张图放反（标题认不出）→ 422；作业单编号与图上编号不同一串（按基础编号）→ 422「不是同一批货」；香型空着 → 422。
产出：`data/qa_docs/coa/COA-<编号>-<批号>.docx`（客户版式英文单，一张作业单只留最近一份），进附件 + 登记产物（`step_code=coa, market=customer`）。
返回：`{"coa": {…, values, parts, trace, missing}, "result": {…}, "work": {…}}`。

### GET /coa/&lt;id&gt;、GET /coa/&lt;id&gt;/export
详情（含填进去的 `values`、两图识别结果 `parts`、每个值来源 `trace`）与重新生成下载。

### POST /batches/&lt;id&gt;/tds（multipart/form-data）
表单字段 `file` = 一份 CoA 的 `.docx`（④出的那份或客户给的那份都行）。
读 CoA：PRODUCT CODE / LOT NUMBER / DESCRIPTION、质检表（项目/规格/实测 三列都有字的行）、Issue Date；编号与作业单对不上 → 422「不是同一批货」，香型空着 → 422。
组分 = 第②步基础料（没填就用模板那几行）+ 这一版配方，写「approx.xxx%」，合计必须接近 100%。
产出：`data/qa_docs/tds/TDS-<编号>-<生产日期>-<批次>-KH|HG[-报关资料].docx`，页眉 `Code：…` 由 `naming.stamp(doc, "TDS", …)` 加在页眉表下面一行；进附件 + 登记产物（`step_code=tds`）。
返回：`{"tds": […], "result": {coa, flavor, product_code, lot, issue, variants[]}, "work": {…}}`。

### GET /tds/&lt;id&gt;、GET /tds/&lt;id&gt;/export
详情（含 `components` 与 `qc`）与重新生成下载（`{file_name,size,sha256,content_base64}`）。

### POST /batches/&lt;id&gt;/conclude
定论：**五步全部完成或跳过**才允许收口。少哪几步 → 422「还有 N 步没做完，不能定论：① …」；成功后作业单状态按步骤推导（全 done/skip → `done`）。返回 `{result:{state, steps, artifacts}, work:{…}}`。

### POST /batches/blank
> 20.0.1.29.0 起：新建作业单**不再要求人填批号 / 生产日期 / 香精编号 / 粒径 / 单粒重**。
> 产品与香精编号由第①步成分表自动认；批号、生产日期、粒径、单粒重由两张记录表认出来后回填（`qa.doc.batch._fill_from_coa()`，批次上已有值不覆盖）。
> **20.0.1.30.0 起两张记录表的拖区也在第①步**（成分表下面），④ 只出文件；记录表识别要求作业单已有批次（成分表没导 → 422「先在第①步导入成分表」）。

开一张**空白作业单**（没有批次：`batch_id` 为空），前端「新建作业单」按钮直接调它，不弹任何表单。
可选 `flavor_name` / `flavor_code` / `particle_size` / `unit_weight` / `note`；返回 `work`。
之后第①步导入成分表时（`POST /batches/<id>/formula/import` 多带 `lot_no` / `production_date`），
后端从成分表认出**唯一一套**配方（产品 + 香精编号）→ 建 `qa.batch` 并挂到这张单（`_bind_draft_batch`）；
成分表里有多套配方 → 422「认不准用哪一套」，不猜。

### GET /pending-batches
还没开作业单的**胶囊批次**（`qa.batch.batch_type = capsule` 且没有 `qa.doc.batch`）：产品 / 批号 / 生产日期都是批次上现成的，资料部认领即可，不再手打一遍。
查询参数 `q`（批号 / 产品编号 / 品名，子串、不区分大小写）；返回 `{total, items:[{id, name, lot_no, production_date, qty, state, state_label, product:{id,name,code}}]}`（最多 100 条）。

### POST /batches
三种开单方式，按优先级：
1. `batch_id`：**从已有批次认领**（推荐）——批次是上游建的，只建作业单，产品/批号/日期不重填；该批次已有作业单 → 422「该批次已有作业单…」
2. `product_text`（**操作人员手填的「编号 品名」或只填编号**）：批次还没进 ERP 时，按产品+批号+日期找/建批次再开单
3. `product_id`：后端兼容用

`product_text` 走 `qa.doc.batch.resolve_product()`：先按编号找（`default_code =ilike`）、再按品名找，都没有才 `product.product` 建一个（**只填一串编号时，产品名与编号都用这串**，如 `HU-72260-2B`）；返回值多一个 `product_created` 告诉你是不是新建的（前端据此提醒「填错了去产品里改」）。多重空格不会建出重复产品。
可选 `lot_no` / `production_date`（YYYY-MM-DD）/ `flavor_name` / `flavor_code` / `particle_size` / `unit_weight` / `note`。
行为：按 `qa.batch.find_batch("capsule", product, lot_no, prod_date)` 找既有批次，没有就建一条 `qa.batch`（`batch_type=capsule`、`state=running`）；随后建作业单并自动生成 5 行步骤。
重复：同一 `qa.batch` 已有作业单 → 422「该批次已有作业单，请直接在列表里打开。」。缺产品 → 422「请先选产品。」。
返回体等同 `GET /batches/&lt;id&gt;`（含 `steps[]`）。

### POST /batches/&lt;id&gt;/steps/&lt;code&gt;
请求体：`{"state": "todo|running|done|rerun|skip", "conclusion": "可选", "note": "可选"}`；只传需要改的键。`state` 不在 Selection 内 → 422「步骤状态不合法：X」。
副作用：写 `updated_at`，并 `_sync_state()` 回写作业单——五步全 `done`/`skip` → `done`；任一步非 `todo` → `running`；否则 `draft`。返回体等同 `GET /batches/&lt;id&gt;`。

### POST /batches/&lt;id&gt;/artifacts
请求体：`{"step_code": "check|pct|msds|coa|tds", "market": "none|customer|customs", "file_name": "...", "file_size": 10197, "kind": "xlsx|docx|pdf|image|other", "path": "D:\\...", "file_sha256": "可选"}`。
校验：`step_code` 非法 → 422「请指定产物属于哪一步。」；`file_name` 空 → 422「请填文件名。」。返回体等同 `GET /batches/&lt;id&gt;`。
**口径**：产物只登记元数据（不搬文件、不做版本链），`path` 是原件所在位置，取件靠路径。

### 实测（2026-12-03 16:43）
作业单 1：`B/2026/0001 / 201026-004`（`[HU-72164-2] 芳香胶囊（Apple）`，2026-10-20 投产）——5 步 `done`，11 个产物（核对 xlsx×2、PCT×2、MSDS×4、CoA×1、TDS×2）。
作业单 2：`B/2026/0002 / 261126-001`（`[HU-72260-2B] 芳香胶囊（Cherry）`，2026-11-26 投产）——5 步 `done`，11 个产物。
合计 `artifacts=22`，`stats.done=2`；页面 `http://127.0.0.1:8069/qa/docs/batches`（截图 `docs/screenshots/10-batches.png`、`11-batch-apple.png`）。

## 7.3 成分核对（第①步）

> 一个作业单 × 一个口径一行（`qa.doc.screen`），逐行结论在 `qa.doc.screen.line`；每跑一次覆盖同口径上一次，不同口径各留一行。

### POST /batches/&lt;id&gt;/screen
请求体：`{"markets": ["customer", "customs"]}`，缺省两版都跑。
行为：读库里的配方成分 → 按启用的禁用清单逐行判定 → 落库 + 出 xlsx（`data/qa_docs/checks/`）+ 进附件 + 登记产物（`step_code=check`），最后把两版结论压成一行写进第①步 `conclusion`（**步骤状态仍由人工点**）。
返回：`{"screens": [核对对象…（含 lines/suspects）], "work": {…同 GET /batches/&lt;id&gt;}}`。
失败：作业单不存在或无权访问 → 422；口径非法 → 422「核对口径不合法：X」；没有配方 → 422「这张作业单的产品还没有配方…」。

### GET /screens/&lt;id&gt;
`id / name / market / market_label / list_codes / list_text / verdict_label / counts{total,hit,suspect,clear,cas_missing} / run_at / operator / formulas[] / file{name,size,sha256,path}`，另加：
- `lines[]`：`id / seq / variant / variant_label / flavor_code_label / product_text / name_cn / name_en / cas_no / cas_missing / pct / verdict / verdict_label / entry / list_code / basis / score / reason / severity / severity_label`
- `suspects[]`：按（归一化名 + 名单条目）合并的疑似条目，带 `score_pct`、`rows`、`flavors[]`

### GET /screens/&lt;id&gt;/export
按库里现存的逐行结论重新出表（不依赖磁盘上那份还在不在）：`{file_name, size, sha256, content_base64}`，前端解 base64 直接下载。

## 7.4 PCT（第②步）

> 一个作业单 × 一个版本一行（`qa.doc.pct`），逐行成分在 `qa.doc.pct.line`；重跑覆盖同版本上一次。
> docx 在 Odoo 进程内用 python-docx 现场填（`services/docx_writer/pct.py`），版式是内置的 `static/docx/pct_customer.docx` / `pct_customs.docx`（与桌面版工作台 config/forms 里那两份同一批字节）；`qa.doc.template` 挂了附件则改用附件那一份。

### POST /batches/&lt;id&gt;/pct
请求体：`{"market": "customer"|"customs"}`；不传则两版都填（缺哪版配方就报缺哪版）。
填两处：第 1 部分「产品标识」的商品名或俗名 / 香型 / 粒径 / 单粒重；第 2 部分「成分/组成信息」里香精那一段逐行（主要成分 / 英文名称 / 浓度% / CAS号）。
基础料那几行：作业单上填/识别过（见 7.5）就用那几行，没有就照模板保留；浓度取配方的「成品 %」，不重算。
「商品名或俗名」与文件名/页眉同一串（产品编号）；香型末尾的「香」不跟空格（`Apple 香` → `Apple香`，与工作台一致）。
产出：`data/qa_docs/pct/PCT-&lt;产品编号&gt;-&lt;生产日期&gt;-&lt;批次&gt;-KH|HG[-报关资料].docx`，进 `ir.attachment`（`res_model=qa.doc.pct`），并登记产物（`step_code=pct` + 对应 `market`），最后把两版合计写进第②步 `conclusion`（**状态仍由人工点**）。
返回：`{"pcts": […（含 lines）], "work": {…}}`。
失败：作业单不存在 → 422；该版本没有配方 → 422「…这份还没有…配方」；产品标识缺项 → 422「这份 PCT 还差：「…」」（粒径有值而单粒重空着时按 3.50mm→21.00±1.50mg、3.00mm→13.50±1.50mg 这两套带出来，表外的粒径不猜）。

### GET /pct/&lt;id&gt;
`id / name / market / market_label / state / formula / template{id,name,version,text} / ident{product,flavor,diameter,weight} / doc_code / totals{base_n,base_total,flavor_total,grand_total,rows} / warnings[] / run_at / operator / file{name,size,sha256,path}`，另加 `lines[]`：`id / seq / is_base / name_cn / name_en / ratio / cas_no`。

### GET /pct/&lt;id&gt;/export
按库里存的成分行重新生成一份：`{file_name, size, sha256, content_base64}`。

### 实测（2026-12-04 00:05，快照库 erp_qc_docs_dev）
作业单 1（`HU-72164-2` / 香精编号 `SS-102203-4` / `Apple 香` / 3.50mm / 21.00±1.50mg，2026-10-20 投产，批号 201026-004）：
- 客户版 `PCT-HU-72164-2-20261020-004-KH.docx` 41,318 B，页眉 `编码：PCT-HU-72164-2-20261020-004-KH`，基础料 10%（6 行）+ 香精 90%（10 行）= 100%，无提醒；
- 海关版 `PCT-HU-72164-2-20261020-004-HG-报关资料.docx` 40,978 B，页眉 `编码：PCT-HU-72164-2-20261020-004-HG`，基础料 10%（5 行）+ 香精 90%（7 行）= 100%。
第②步 `conclusion`：`客户版 基础料 10%（6 行）+ 香精 90%（10 行）= 100%；海关版 基础料 10%（5 行）+ 香精 90%（7 行）= 100%`。
HTTP 实测（2026-12-04 00:08，快照库临时实例 :8071，`admin` 会话）：
- `POST /batches/1/pct {"market":"customer"}` → 200，`pcts[0].id=7`、`totals` 100%、`lines=16`（基础料 6 + 香精 10）；
- `GET /pct/7` → 200，`lines=16`，首行「琼脂」末行「辛癸酸甘油酯」；
- `GET /pct/7/export` → 200，`size=41318`、解 base64 得 41,318 B、docx 魔数 `PK`、重算 sha256 与登记值一致；
- `GET /batches?page_size=5` → 列表项带 `pcts[]`（该作业单 2 条）。

**注意**：`erp_qc_test` 里的 pilot 配方只有中文名和百分比，英文名与 CAS 是空的——这两份 PCT 的「英文名称」「CAS号」两列因此空着。不是填表的问题，是配方行缺数据：补上 `qa.doc.ingredient.material_name_en` / `cas_no` 再跑一次就齐了。

## 7.4.1 成分表导入（配方行的来路）

> 调香师给的成分表（一个 xlsx 里「汇总 / 成分明细 / 最终」三张表）读成 ERP 的配方行：`qa.doc.formula` / `qa.doc.ingredient`（客户版、海关版各一套）。
> 移植自工作台 `src/ingredients.py`，只搬「读」这一段；三张表互相对账没搬——ERP 第①步核的是禁用清单，不是三张表对账。

### POST /batches/&lt;id&gt;/formula/import（multipart/form-data）

表单字段：`file` = 成分表 xlsx（≤12 MB）；`apply` = `1` 才真落库，不传只预览。
挑块规则（照工作台 `_pick_block`，不替人猜）：产品编号 + 香精编号都对得上就用；产品对不上就只按香精编号挑并说明；香精编号对不上就报错并列出同产品的块；块上没有「客户 / 海关」后缀就报错让人补（两版配方各填各的，猜错就印错表）。
浓度取「最终表」的**调整后比例**（成品占比，落 `pct_finished`），原料比例落 `pct_flavor`；`kind` 沿用库里已有的（载体 MCT 不会被冲掉），新行默认 `aroma`。

返回：`{"summary": {"sheet": "最终", "file": "成分表-20261113.xlsx", "applied": false, "notes": [], "variants": [{"market": "customer", "market_label": "客户版", "formula_id": 25, "created": false, "rows": 10, "pct_finished_sum": 90.0, "pct_flavor_sum": 100.0, "missing_en": 0, "missing_cas": 0, "warnings": []}]}, "work": {…}}`

落库是**整份替换**：同一 产品 + 香精编号 + 版本 的旧行被新的替代，重导不会出现两套行，也不会重复建配方。

实测（2026-12-04，快照库 erp_qc_docs_dev，真实文件 `D:\成分合规工作台\输出\成分表-20261113.xlsx` 594,131 B）：
- 解析：459 个配方块 / 3,989 行；作业单 1 的两块 = `SS-102203-4 客户 10 行`、`SS-102203-4 海关 7 行`，成品合计都 90.0%、原料合计 100.0%、缺英文 0、缺 CAS 0；
- 干跑：配方 25=10 行 / 26=7 行原样未动；
- 落库：配方 25（customer）10 行、26（customs）7 行，英文名保持原表写法（`LEAF ALCOHOL`），CAS 齐全；作业单挂上 25/26；
- 重填 PCT：客户版 41,397 B / 海关版 41,009 B，与工作台真产物**表 0 与成分表逐格 0 差异**（英文列 `Leaf Alcohol` / `Spearmint Oil` 等大小写由 `en_name` 统一，与工作台一致）。
- 生产库（erp_qc_test，20.0.1.12.0）干跑同一份文件：200，客户版 10 行 / 海关版 7 行、成品 90.0% / 原料 100.0%、缺英文 0 缺 CAS 0、`created=false`（将替换配方 25/26）；干跑前后配方行数 25=10 / 26=7、有英文名的行数 0 —— 预览不写库。

## 7.4.2 添加剂名录与「按名录补 CAS」

> 两份中国烟草总公司企业标准的附录 A 落库：`YQ 52—2015`（许可使用，797 条）、`YQ 53—2015`（临时许可，184 条），共 981 条，存在 `qa.doc.additive.list` / `qa.doc.additive`。
> 用途：配方行 / 基础料行的 CAS 空着时按名字查一个补上（PCT / MSDS / CoA 都要 CAS）。名录里本来就没有 CAS 的 89 条（天然提取物、混合物）留空；CAS 校验位对不上的 17 条原样存 `cas_raw` 且 `cas_ok=false`，**不参与自动填**。

### POST /batches/&lt;id&gt;/formula/fill-cas
请求体：`{"apply": true|false}`，缺省只预览。
逻辑：`qa.doc.additive.cas_for()` 做**确定性匹配**——名录一格写多个别名时按「；、/」拆开逐个比，**不按 ASCII 逗号拆**（「D,L-薄荷醇」是另一个物质，拆开就会把 L-薄荷醇 填上 89-78-1）；查不到的把 `suggest()` 候选一起返回，绝不按相似度自动填。
返回：`{"result": {"applied": false, "matched": [{"ingredient_id", "market", "name_cn", "cas_no", "basis", "additive"}], "missing": [{"name_cn", "name_en", "suggest": [...]}]}, "work": {…}}`

实测（生产库 erp_qc_test，2026-12-04）：名录 981 条（有 CAS 892 / 无 CAS 89 / 校验位不对 17）；抽查 2-甲基丁酸乙酯 → 7452-79-1（A.1#180）、叶醇 → 928-96-1（A.1#246，名录写作「顺式-3-己烯-1-醇；叶醇」）、乙酸异戊酯 → 123-92-2、留兰香油 → 8008-79-5；L-薄荷醇 与 辛癸酸甘油酯**不自动填**（名录里只有 D,L-薄荷醇 / 辛癸酸甘油三酯，不是同一物质）。

## 7.5 基础料（色素）成分（第②步的前置输入）

> 一份 PCT = 基础料（合计 10%，琼脂/洁冷胶/色素）+ 香精成分（合计 90%）。香精来自配方；基础料按产品和口径配，模板里那份只是上一批留下的。存 `qa.doc.base` / `qa.doc.base.line`，**没有记录 = 照模板**。
> 工作台对应能力：Excel 导入（`parse_base_sheet`）+ 截图识别（`src/ocr.py`）+ 手改。

### GET /batches/&lt;id&gt;/base
返回 `{"markets": […], "work": {…}}`，每项：
- `market / market_label / saved / source / source_label / note / line_count / total_ratio / total_ok`
- `rows[]`：`seq / cn / en / pct / cas`（已存的那几行）
- `template_rows[]` + `template_total`：模板里那几行（照模板时印的就是它们）

### POST /batches/&lt;id&gt;/base
请求体：`{"market":"customer|customs","rows":[{"cn":"琼脂","en":"Agar","pct":6.253,"cas":"9002-18-0"}],"source":"manual|ocr|excel|paste","note":"可选"}`。
整份替换；`rows` 传空 = 删掉这一份，回到照模板。校验：浓度认不出 → 422「第 N 行…的浓度认不出来」；不在 0~100 → 422；一版最多 30 行。返回体同 GET。

### DELETE /batches/&lt;id&gt;/base/&lt;market&gt;
删掉这一口径 → 回到照模板。返回体同 GET。

### 产品默认基础料（新建作业单自动带出）

> 基础料（色素配比）跟着**产品**走，但 `qa.doc.base` 存的是「作业单 × 口径」。为免每批重填、也免忘填照模板印错配比，新增 `qa.doc.base.default` / `.line`：一个产品一个口径一份默认值。
> 新建作业单时（`qa.doc.batch.create()` 里）把默认值**复制**成该单的 `qa.doc.base` 快照（note 记「按产品默认值带出」）——是复制不是引用：改了默认值，历史作业单保持当年那份。

`GET /batches/<id>/base` 每个市场的返回里多了两项：
- `default`：`{id, source, source_label, note, line_count, total_ratio, rows[]}`（该产品这一版的默认值；null = 还没设）
- `diff_from_default[]`：这一单的基础料与默认值差在哪（文本数组；一样就是空）。填 PCT 时若有差异，会追加进 `warnings`：「基础料与产品默认值不一致：…」

### POST /batches/<id>/base/promote
请求体：`{"market": "customer"|"customs"}`。把**这一单这一版**现有的基础料存成产品默认值（`note` 记来自哪张作业单）。默认值只影响**新建**的作业单，已有作业单不动。这一版还没填基础料 → 422「这一单这一版还没填基础料…」。返回体同 `GET /batches/<id>/base`。

回填历史数据：`scripts/promote_base_to_default.py`（Odoo shell 跑；只补「产品 + 口径还没有默认值」的，已有默认值不动）。

实测（生产库 erp_qc_test，2026-12-04）：回填 2 份默认值——HU-72164-2 客户版 5 行/10.0%、海关版 4 行/10.0%（note 记「回填：来自作业单 B/2026/0001 / 201026-004」）；`GET /batches/1/base` 两版 `diff_from_default` 均为 0 条；重填 PCT 41,397 B / 41,009 B、`warnings=[]`。用例 62 个 0 failed / 0 error（新增 `tests/test_base_default.py` 4 个：自动带出、改默认值不动老单、差异提示、没默认值不带）。
### POST /batches/&lt;id&gt;/base/ocr（multipart/form-data）
表单字段 `file` = 一张「基础料/色素」截图或照片（≤12 MB）。**只认不存**，返回：
`{"rows":[{"cn":"琼脂","en":"","pct":"6.233","cas":"","sec":"客户","score":0.857}],"totals":[{"sec":"客户","pct":10.0}],"blocks":4,"ms":3421,"note":"认出 4 行：客户版 4 行"}`
图上单独一块写着「客户版」「海关版」时，口径落到 `sec`，页面据此分到两版。

### POST /batches/&lt;id&gt;/base/excel（multipart/form-data）
`file` = 基础料 Excel（≤12 MB）。按表头认列（主要成分 / 英文 / 浓度% / CAS），读到「合计/总计」停。返回 `{"rows":[…],"note":"从「色素组成」读到 3 行","blocks":3}`。

### 识别引擎跑在哪
PP-OCR（`rapidocr_onnxruntime`，离线，模型随包，不联网也不上传）。Odoo 的 Python 里没装时，自动找一个装了它的解释器去跑 `services/base_ocr.py`（同一份代码、两种跑法，逻辑不复制），选中的解释器写进系统参数 `qa_docs.ocr_python`，之后不再探测。
实测（2026-12-04，快照库临时实例 :8071，`admin` 会话）：
- `GET /batches/1/base` → 200，两版各一份；客户版存 5 行/10.0%、海关版存 4 行/10.0%；模板行 6 / 5 行、合计都 10.0%；
- `POST /batches/1/base` → 200，写入 4 行、`total_ratio=10.0`、`total_ok=true`；
- `POST /batches/1/base/ocr`（上传 `base_sample.png` 8,382 B）→ 200，认 4 行、3,293 ms，名字「琼脂 / 洁冷胶 / 亮蓝 / 卡拉胶」，`sec=客户`；
- `POST /batches/1/base/excel`（上传 3 行 xlsx）→ 200，读出 3 行并带英文名与 CAS；
- 浓度写成 `abc` → 422「第 1 行「琼脂」的浓度认不出来：abc」；
- `DELETE /batches/1/base/customs` → 200，`saved=false`（回到照模板）。
识别解释器自动探测并写进系统参数：`qa_docs.ocr_python = D:\python\python3.13.12\python.exe`。

## 8. 前端页面壳

### GET /qa/docs、GET /qa/docs/&lt;subpath&gt;
`auth="public"`，返回 `qa_docs/static/docs-web/index.html`（Vite 产物）。未构建时返回 200 + 「资料部前端尚未构建」占位页。
前端路由用 history 模式，基址 `/qa/docs`，静态资源基址 `/qa_docs/static/docs-web/`。

## 9. 前端必须遵守的业务口径

1. 签发/重发/作废按钮只在 `me.can_issue === true` 时出现；后端二次校验。
2. 签发前必须填写「签发人姓名」（后端硬校验）。
3. 重发的新单据 id 取自 `data.new_document.id`。
4. 事实的数值型字段必须先选字段，再决定填数值还是填缺失原因。
5. 禁用清单只读，不做编辑入口。
6. `qa.test.completed` 事件不自动写事实/判定；前端也不提供"从检测结果一键生成事实"的入口（一期）。

## 10. 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| 20.0.1.7.0 | 2026-12-03 | 首版 JSON API + SPA 页壳；实测 12 个端点、签发/重发/作废全链路 |
| 20.0.1.7.0 修订① | 2026-12-03 | 空 Char 归一为 `null`（`s()` / `null_reason_pair()`）；判定明细补 `null_reason_label`、`reason`、`measure_code`、`source_version`、`limit_checksum` |
| 20.0.1.7.0 修订② | 2026-12-03 | 禁用清单补 `name_count` / `cas_count`，行接口补 `has_name` 筛选；`pending_reasons` 去重口径写入契约 |
| 20.0.1.7.0 修订③ | 2026-12-03 | 新增 `GET /formulas`、`GET /formulas/<id>`：配方成分与启用清单逐条比对（第 9 页「配方成分」） |
| 20.0.1.8.0 修订④ | 2026-12-03 | 新增批次作业（`qa.doc.batch` / `.step` / `.artifact`）与 5 个端点 `GET/POST /batches`、`GET /batches/<id>`、`POST /batches/<id>/steps/<code>`、`POST /batches/<id>/artifacts`；新建「批次作业」页（第 10 页），实测 2 张作业单 / 10 步 / 22 个产物 |
| 20.0.1.9.0 | 2026-12-03 | 新增第①步成分核对（`qa.doc.screen` / `.line`）与 3 个端点 `POST /batches/<id>/screen`、`GET /screens/<id>`、`GET /screens/<id>/export`（本节为补记：代码先落、契约后补） |
| 20.0.1.26.0 | 2026-12-04 | 第③步接通：`qa.doc.msds`（作业单×口径×语言四条）+ `POST /batches/<id>/msds`（一次出四份）+ `GET /msds/<id>/export`；作业单新增 `msds_density/solubility/cap_mg/appearance/ph/maker` 六列；ECHA 查询带文件缓存（`echa.lookup_cached/toxicity_cached`）；前端第③步六个输入框 + 填四份 + 下载 |
| 20.0.1.25.0 | 2026-12-04 | MSDS 四份版式写入器 `services/docx_writer/msds.py` 移植（工作台 msds.py 69,038 B）：第 1/2/3/9/11/12/16 部分填表、象形图、签名；**与工作台同输入对照：段落 0 差异 / 表格行 0 差异**；`toxlib.merge_records()` 出 msds 要的原始形状（ECHA 优先、库补缺，中英各一套） |
| 20.0.1.24.0 | 2026-12-04 | 第 2 部分判定引擎 `services/hazard.py` 移植（工作台原样搬入：CLP 加和、SCL 按危类卡、M 因子、象形图/信号词/P 码/H 码文字）；用 HU-72164-2 客户版配方对照工作台，verdicts/H 码/象形图/信号词/P 码/summary **逐项一致** |
| 20.0.1.23.0 | 2026-12-04 | MSDS 数据源补齐：`services/echa.py` 增 `toxicity()`（注册卷宗第 11/12 部分：经口/经皮/吸入/鱼/甲壳/藻 + 生物降解，读卷宗 HTML），`services/toxlib.py` 定口径 **ECHA 优先、毒理库补缺、四份文件同一套**；与工作台自己的 ECHA 缓存逐项比对一致（分类 EC/clp/SCL 全同，毒性六项仅 1 处种属更全）；用例 91 个 |
| 20.0.1.22.0 | 2026-12-04 | MSDS 数据源准备：`services/echa.py`（ECHA CHEM 公开数据：EC 号 / 统一分类 + 标定业界分类 / SCL / M 因子，带 500 重试与 403 报错）、`static/docx/msds/*.docx` 四份版式 + 5 个 GHS 象形图、`data-samples/组分毒性库.csv`（62 条 CAS 的六格毒性数）；`scripts/check_echa.py` 连通性自检 |
| 20.0.1.21.0 | 2026-12-04 | CoA 修两处：`_save_upload` 文件名改用 uuid（Odoo 的 `Datetime.now()` 微秒恒为 0，同一秒连传两张会互相覆盖——图一被图二顶掉）；两张记录表放反时自动换回来，认错时错误信息带上文件名与「认出来的是哪张」 |
| 20.0.1.20.0 | 2026-12-04 | 第④步 CoA 落地：`services/coa_ocr.py`（记录表按标签找值）+ `services/docx_writer/coa.py`（填 25 处）+ `qa.doc.coa` + 3 个端点；用样例两张记录表跑出与工作台 `HU-72164-2 Certificate of Analyse.docx` 逐格 0 差异 |
| 20.0.1.19.0 | 2026-12-04 | 第⑤步 TDS 落地：`services/docx_writer/tds.py`（移植工作台 tds.py：标题/批号/表头/12 行质检/香型段/组分/页眉日期）+ `qa.doc.tds` + 3 个端点；与工作台真产物逐行比对 0 差异（只多页眉 `Code：…` 那行） |
| 20.0.1.18.0 | 2026-12-04 | 新增全屏「作业流程」界面（`/qa/docs/batches/<id>/flow`：左五步、右当前步、上一步/下一步）与 `POST /batches/<id>/conclude` 定论（五步走完才允许收口）；新建/认领后直接进流程界面 |
| 20.0.1.17.0 | 2026-12-04 | 新增 `GET /pending-batches`（还没开单的胶囊批次）与 `POST /batches` 的 `batch_id` 认领开单；前端「新建作业单」默认改成从批次列表点选，手工建批次收成次要页签 |
| 20.0.1.16.0 | 2026-12-04 | 产品只填一串编号（如 `HU-72260-2B`）时，产品名与编号都用这串；**带 A/B/C… 后缀的按基础编号 `HU-72260-2` 认同一套成分**：成分表导入按基础编号配块，`_ensure_formulas()` 在本产品没配方时向兄弟产品借（借来的不回填作业单字段） |
| 20.0.1.15.0 | 2026-12-04 | `POST /batches` 支持 `product_text`：操作人员手填「编号 品名」，库里没有就自动建产品（`resolve_product`，先编号再品名，不产生重复）；返回带 `product_created` |
| 20.0.1.14.0 | 2026-12-04 | 新增产品默认基础料 `qa.doc.base.default`：新建作业单自动带出、与默认值不一致会提示、`POST /batches/<id>/base/promote` 存为默认值 |
| 20.0.1.13.0 | 2026-12-04 | 新增添加剂名录 `qa.doc.additive(.list)`（YQ 52/53—2015，981 条）与 `POST /batches/<id>/formula/fill-cas`（确定性匹配补 CAS，相似度只给候选） |
| 20.0.1.12.0 | 2026-12-04 | 新增成分表导入 `POST /batches/<id>/formula/import`：真实成分表（最终/明细/汇总）→ 客户版+海关版配方行，干跑预览、整份替换、`kind` 沿用；实测作业单 1 导入后重填 PCT 与工作台产物 0 差异 |
| 20.0.1.11.0 | 2026-12-04 | 新增基础料（色素）成分：`qa.doc.base` / `.line` + 5 个端点（`GET/POST /batches/<id>/base`、`DELETE /batches/<id>/base/<market>`、`POST /batches/<id>/base/ocr`、`POST /batches/<id>/base/excel`）；图片识别沿用工作台 PP-OCR（`services/base_ocr.py`，可进程内或外部解释器跑，解释器自动探测并写 `qa_docs.ocr_python`）；PCT 填表改为「有基础料用基础料、没有照模板」；批次页新增「② PCT」卡片与「色素成分填写」窗口（`web/docs-web/src/components/BaseMaterialDialog.vue`，构建产物已在 `static/docs-web`） |
| 20.0.1.10.0 | 2026-12-04 | 新增第②步 PCT（`qa.doc.pct` / `.line`）与 3 个端点 `POST /batches/<id>/pct`、`GET /pct/<id>`、`GET /pct/<id>/export`；docx 在 Odoo 进程内生成（`external_dependencies: python-docx`）；实测作业单 1 两版合计 100%、页眉与文件名与桌面工作台同源 |
