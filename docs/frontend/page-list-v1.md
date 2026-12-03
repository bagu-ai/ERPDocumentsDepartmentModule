# 资料部前端页面清单（v1 · 待确认）

> 日期：2026-12-03　模块：`qa_docs` 20.0.1.8.0　状态：**一期已交付（10 页），二期 5 页待开放**
> 数据取值：`erp_qc_test` 现库实测行数（2026-12-03 16:44，含 2 张批次作业单 / 22 个交付物）
> 交付证据：`docs/screenshots/01-login.png … 11-batch-apple.png`（11 张，1 068 024 字节）

## 0. 起点（改造前的状态 · 留档）

| 事实 | 证据 |
|---|---|
| 目前没有独立前端 | 模块内无 `controllers/`、`static/src/` 只有空目录；页面就是 Odoo 自带的 `views/qa_doc_views.xml`（39 个视图），外观是 Odoo 后台 |
| 菜单有 15 项，但都是 Odoo 清单/表单 | `views/menus.xml` 15 个 `<menuitem>`：字段注册、禁用清单、文档、判定、待核汇总、事实、事实录入、配方与成分、素材、规则、投影位、清单条目、图证切片、规则执行、文档模板 |
| 没有对外 HTTP 接口 | HANDOFF.md §7.2：「没有 `controllers/`：如果要做外部接口，按 `/api/v1/docs/...` 前缀新建」 |
| 设计说明书不含界面设计 | `数据库设计说明书-v1.1.md` 第 47 行：「不包含……前端交互设计与报表版式设计，上述内容另行成文」 |

当时的结论：要"符合要求的前端"，必须新建 **① 后端 API（`/api/v1/docs/*`）② 独立 Web 前端**。

> 现状（2026-12-03）：二者**均已建成** —— 后端 `qa_docs/controllers/api_v1.py`（`/api/v1/docs/*`，契约 `docs/contracts/module-api.md`），前端 `web/docs-web`（10 页，见 §2.1、§2.2）。Odoo 后台仅留给管理员。

## 1. 技术形态（建议默认值，可改）

```
浏览器 ──> 前端 SPA（Vue 3 + Vite + Element Plus）  http://127.0.0.1:8069/qa/docs
                │  axios + 会话 Cookie
                ▼
           Odoo 20 JSON/HTTP 接口层（qa_docs/controllers/api_v1.py）
                │ ORM（复用现有权限、记录规则、审计）
                ▼
           PostgreSQL 17  erp_qc_test
```

- 前端独立仓库目录：`D:\odoo20\erp-qc\web\docs-web`（与三个部门合并时把各模块挂到同一个壳的 `/docs`、`/capsule`、`/flavor` 路由下）
- 后端只加 `controllers/`，**不改表结构**；权限沿用 `qa_docs.group_docs_*` 与记录规则
- Odoo 后台保留给管理员（用户、权限、数据修复），业务人员只进新前端
- 语言中文单语；登录复用 Odoo 账号（`/web/login` 拿 session，后续可过渡到 token）

## 2. 页面清单

优先级：**P1 = 一期必做**（有数据、天天用）；P2 = 二期（结构就绪、缺数据或低频）。

| # | 页面 | 数据来源模型 | 主要内容 / 操作 | 现有数据 | 优先级 |
|---|---|---|---|---|---|
| 1 | 登录 | `res.users` | 账号口令、记住我、失败提示 | 3 用户 | P1 |
| 2 | 我的工作台 | `qa.doc.check.summary`、`qa.doc.document` | 4 张数字卡：待核文档 / 待签文档 / 本月文档 / 事实条数；下方"待我处理"列表（点卡片进对应页） | 待核 3、文档 3、事实 34 | P1 |
| 3 | 文档台账 | `qa.doc.document` | 列表：单号 `name`、类型 `doc_type`、产品、批次、版本 `revision`、状态 `state`、签发人 `signer_name`、签发时间 `signed_at`、有效期 `expiry`；筛选：类型/状态/产品/批次/日期区间；行内：查看、导出 PDF | 3 | P1 |
| 4 | 文档详情 | `qa.doc.document` + `qa.doc.check` + `qa.doc.check.summary` | 头部信息卡 + 判定汇总（总项/已测/合格/不合格/待核）+ 版本链 `supersedes_id`；按钮：签发（门禁校验）、重发、作废、下载 | 3 文档 / 15 判定 | P1 |
| 5 | 待核汇总 | `qa.doc.check.summary` | 每份文档一行：`total_count` / `tested_count` / `pass_count` / `fail_count` / `pending_count` / `na_count` + `pending_items` 待核项目名；点行进"判定"并带文档过滤 | 3 | P1 |
| 6 | 事实录入 | `qa.doc.fact` + `qa.doc.field` | 选产品/批次/配方 → 按字段注册表动态生成表单（`data_type`、`unit`、`enum_values`、`required`）；提交时校验未注册字段；缺失可填 `null_reason` | 136 字段 / 34 事实 | P1 |
| 7 | 事实列表 | `qa.doc.fact` | 列：`fact_no`、实体（类型+键）、`field_code`、值（数值/文本）、单位、来源、确认人、状态；筛选：产品/批次/字段/状态/variant | 34 | P1 |
| 8 | 禁用清单 | `qa.doc.banlist` + `qa.doc.banlist.line` | 左：版本列表（`list_code`、`version_label`、`effective_from`、`file_sha256`、`line_count`）；右：条目检索（CAS 规范化匹配、名称兜底、`match_type`），显示 CAS/中英文名/禁用原因/来源行号 | 3 版本 / 7952 条目 | P1 |
| 9 | 判定明细 | `qa.doc.check` | 列表：文档、对象、限值（`limit_min`/`limit_max`/`limit_text`）、实测、单位、`result`（pass/fail/pending/na）、`null_reason`、判定人/时间；支持按文档内联编辑"实测值 → 自动结论" | 15 | P2 |
| 10 | 配方成分 | `qa.doc.formula` + `qa.doc.ingredient` + `qa.doc.banlist.line` | 左：配方组卡（客户版 / 海关版、版本、产品、香精编号、投放率、成分数/命中数/缺 CAS 数）；右：4 个统计 + 成分表（行号、中英文名、CAS 号、香精内 %、成品 %、类型、合规结论、命中清单条目 seq）。比对基准=启用状态的 3 个清单版本，按 CAS 号 → 中文名 → 英文名 精确匹配 | 2 配方 / 17 成分 / 3 清单版本 | **P1 · 已交付** |
| 11 | 素材与图证 | `qa.doc.source` + `qa.doc.source.slice` | 来源文件卡（`file_sha256`、`file_size`、`kind`、`version_label`、`received_at`）+ 切片看图（页码 `page_no`、`bbox_*` 画框、`ocr_text`、`confidence` 低置信度标红） | 4 来源 / 0 切片 | P2 |
| 12 | 模板与投影位 | `qa.doc.template` + `qa.doc.projection` | 模板版本 + 投影锚点（`anchor_part`/`anchor_field`/`field_code`/`literal_text`/`render_mode`），可视化"字段→文档位置"映射 | 2 模板 / 6 投影位 | P2 |
| 13 | 规则与执行 | `qa.doc.rule` + `qa.doc.rule.run` | 规则定义（`code`、`inputs`、`condition`、`code_location`、版本）；执行记录（输入 JSON、输出、耗时、失败原因） | 0 / 0 | P2 |
| 14 | 字段注册 | `qa.doc.field` | 136 行字典：`code`、名称、`data_type`、`unit`、`enum_values`、`entity_scope`、`required`、`owner`、生效版本；只读为主，管理员可新增 | 136 | P2 |
| 15 | 我的设置 | `res.users` | 改密码、语言（暂只中文）、所属资料组 | 3 | P2 |
| 16 | 批次作业（新增） | `qa.doc.batch` + `qa.doc.batch.step` + `qa.doc.batch.artifact` + `qa.batch` | 一个批次一张作业单，五步流水线（①成分表与核对 ②PCT ③MSDS ④CoA ⑤TDS）：左列表（批号/香精/步骤进度/交付物数）+ 右上五步进度条（每步状态、结论、产物数、更新时间）+ 产物表（步骤、去向客户/海关、文件名、路径、大小、生成时间）；可"标记进行中 / 完成本步 / 跳过 / 重置"，可新建作业单 | 2 作业单 / 10 步骤 / 22 交付物 | **P1 · 已交付** |

**不做（明确出界）**：胶囊部/香料部页面、报表版式设计、Odoo 后台用户权限管理（保留在 Odoo）、BI 大屏。

### 2.1 一期交付记录（2026-12-03，已上线可用）

前端壳：`D:\odoo20\erp-qc\web\docs-web`（Vue 3 + Vite + Element Plus），入口 `http://127.0.0.1:8069/qa/docs`，由 `qa_docs` 控制器直接吐 SPA 壳（无需另起 Node 服务）。

| 页面 | 路由 | 对应清单 | 数据实测 |
|---|---|---|---|
| 登录 | `/login` | #1 | 3 用户（admin 可签发 / docs 只读） |
| 我的工作台 | `/` | #2 | 待核 3、文档 3、事实 34 |
| 文档台账 | `/documents` | #3 | 3 文档，产品名完整显示 |
| 文档详情 | `/documents/:id` | #4 | 3 文档 / 15 判定 + 版本链 + 签发门禁 |
| 待核汇总 | `/checks` | #5 | 3 行，待补原因已去重（`待实测 ×3`） |
| 事实录入 | `/facts/new` | #6 | 136 字段动态表单 |
| 事实列表 | `/facts` | #7 | 34 条 |
| 禁用清单 | `/banlists` | #8 | 3 版本 / 7952 启用条目，含"只看有中文名"过滤 |
| 配方成分 | `/formulas` | #10（原 P2，提前做） | 2 配方 / 17 成分 / 命中 3+1 |
| 批次作业 | `/batches`、`/batches/:id` | #16（新增） | 2 作业单（Apple 201026-004、Cherry 261126-001）/ 各 5 步全部完成 / 各 11 个交付物 |

### 2.2 批次作业（工作台骨架，2026-12-03 交付）

目的是把"资料部一整套流程"从散落文件变成可追溯的台账：一个批次一张作业单，五步走完即一套文件齐。

| 层 | 落地 | 实测 |
|---|---|---|
| 表 | `qa_doc_batch.py`（170 行）：`qa.doc.batch`（批次作业单，唯一约束 `unique(batch_id)`）、`qa.doc.batch.step`（5 行，`code` 检查/首次运行自动建）、`qa.doc.batch.artifact`（产物登记：步骤、去向、文件名、大小、类型、路径、sha256） | 模块 20.0.1.8.0 加载 `Module qa_docs loaded in 1.86s, 1598 queries` |
| 状态机 | 五步全 done/skip → 作业单 `done`；任一步被动过 → `running`；否则 `draft` | 两张单均 `done` 5/5 |
| ACL | `ir.access.csv` 新增 9 行（user/manager 带 `company_id in company_ids` 记录规则，system 全开） | 升级无权限报错 |
| 接口 | `GET /api/v1/docs/batches`（筛选 state/q、分页、stats、steps_catalog）、`GET /batches/{id}`、`POST /batches`（产品+批号找或建 `qa.batch`，重号拒绝）、`POST /batches/{id}/steps/{code}`、`POST /batches/{id}/artifacts` | 5 个端点全部 200，见 `module-api.md` §7.2 |
| 页面 | `views/BatchView.vue`（456 行），路由 `/batches`、`/batches/:id`，导航第 2 项「批次作业」 | 构建 `✓ built in 5.64s`，`BatchView-*.js 13.94 kB`，`CONSOLE_ERRORS=0` |
| 实测数据 | 作业单 1：`B/2026/0001 / 201026-004`（Apple，2026-10-20 投产，11 个产物：核对 xlsx×2、PCT×2、MSDS×4、CoA、TDS×2）；作业单 2：`B/2026/0002 / 261126-001`（Cherry，2026-11-26 投产，11 个产物） | `LIST total 2 {"total":2,"running":0,"done":2,"draft":0,"artifacts":22}` |

截图：`docs/screenshots/10-batches.png`（列表 + Cherry 五步全绿）、`11-batch-apple.png`（Apple 第 ③ 步 MSDS 四份文件：客户/海关 × 中/英，50.8 / 49.3 / 49.9 / 48.6 KB）。

二期仍为 `待开放`：判定明细（#9）、素材与图证（#11）、模板与投影位（#12）、规则与执行（#13）、字段注册（#14）、我的设置（#15）。其中 #13 卡在数据：`qa.doc.rule` 0 行、`qa.doc.rule_run` 0 行；#11 卡在 `qa.doc.source.slice` 0 行。

## 3. 前后端接口草案（一期）

| 方法 | 路径 | 用途 |
|---|---|---|
| POST | `/api/v1/docs/login` | 登录，返回 session + 用户信息 + 可见菜单 |
| GET | /api/v1/docs/dashboard | 工作台 4 个数字 + 待办列表 |
| GET | /api/v1/docs/documents?state=&doc_type=&product_id=&page= | 文档台账分页 |
| GET | /api/v1/docs/documents/{id} | 文档详情（含判定汇总、版本链） |
| POST | /api/v1/docs/documents/{id}/issue | 签发（服务端跑门禁） |
| POST | /api/v1/docs/documents/{id}/reissue · /void | 重发 / 作废 |
| GET | /api/v1/docs/check-summary | 待核汇总列表 |
| GET | /api/v1/docs/fields?entity_scope= | 字段注册（供动态表单） |
| GET/POST | `/api/v1/docs/facts` 、`/facts/{id}` | 事实查询 / 录入 / 作废 |
| GET | /api/v1/docs/banlists 、/banlists/{id}/lines?q= | 禁用清单版本与条目检索 |
| GET | /api/v1/docs/formulas 、/formulas/{id} | 配方列表（含命中数/缺 CAS 数）+ 成分逐行合规核对 |
| GET/POST | `/api/v1/docs/batches` | 批次作业单列表（stats + 步骤目录）/ 新建作业单（产品+批号 → 找或建 `qa.batch`） |
| GET | /api/v1/docs/batches/{id} | 作业单详情（五步 + 每步产物 + 全部产物） |
| POST | /api/v1/docs/batches/{id}/steps/{code} | 改步骤状态与结论（自动回写作业单状态） |
| POST | /api/v1/docs/batches/{id}/artifacts | 登记一个产物文件（步骤、去向、文件名、大小、类型、路径） |

以上均已实现（`qa_docs/controllers/api_v1.py`，契约见 `docs/contracts/module-api.md`）。
二期再补：sources/slices、templates/projections、rules/runs（只读）。

## 4. 分期与工作量（粗估）

| 期 | 内容 | 估时 |
|---|---|---|
| 一期 | 后端 `controllers/` + 契约文档；前端壳（登录/布局/路由/权限）+ 页面 1–8 | 3–4 个工作日 |
| 二期 | 页面 9–15 + 导出 PDF / 图片预览 | 2–3 个工作日 |
| 合并期 | 与胶囊部、香料部前端合并成一套壳（`/docs`、`/capsule`、`/flavor`） | 1 个工作日（三方约定路由与登录态后） |

## 5. 需要你确认的 4 件事

1. **技术栈**：默认 Vue 3 + Vite + Element Plus；若你要求 React + Ant Design 或纯 HTML/Bootstrap，现在说。
2. **一期范围**：是否就按上表 P1（工作台、文档台账、文档详情、待核汇总、事实录入、事实列表、禁用清单、登录）先做。
3. **界面风格**：偏"表格密集型后台"（像 Odoo 但干净）还是"卡片 + 大字号"（像移动端友好的业务系统）？有没有参考系统/截图。
4. **登录方式**：先用 Odoo 账号（admin/docs 这种）吗？还是要我做独立用户表（不推荐，会与三部门合并时打架）。

确认后我按"后端接口 → 前端壳 → 逐页"的顺序做，每完成一页给你截图核对，不一次性堆完。
