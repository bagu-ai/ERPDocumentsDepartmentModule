# qa_docs 交接说明（资料部，2026-12-04）

> 接手资料部开发时先读本文件，再读 `AGENTS.md` 与 `docs/qa-docs-extension-playbook.md`。

## 1. 模块定位

品管资料：把来源文件变成**事实**，事实经**规则/模板/投影**生成**文档**，支持判定、签发、重发、作废与回查。
负责人：资料部。只维护 `qa_doc_*` 表；依赖 `qa_base`、`platform_core`，**不得依赖** `qa_flavor` / `qa_capsule`。

- 版本：20.0.1.90.0（`__manifest__.py`）
- 依赖：`qa_base`；Python 依赖 `python-docx`（`import docx`，缺了模块装不上）
- 识别依赖：PP-OCR（`rapidocr_onnxruntime`）**不装在 Odoo 的 venv 里**——跑不起来时自动找一个装了它的解释器（本机 `D:\python\python3.13.12\python.exe`，与工作台打包内置同一套），选中的写进系统参数 `qa_docs.ocr_python`
- 数据：`data/qa_doc_field_data.xml`（136 个字段注册）、`data/qa_doc_pct_data.xml`（PCT 两份版式登记）、`security/`（资料组权限）
- 有 controllers：`controllers/api_v1.py`（`/api/v1/docs/*`，契约见 `docs/contracts/module-api.md`）+ 已构建前端 `static/docs-web/`
- 无 migrations：从 20.0.1.5.0 起加列/改约束时新建，并写升级 + 回滚步骤

## 2. 模型一览（28 个）

| 模型 | 说明 |
|---|---|
| `qa.doc.source` / `qa.doc.source.slice` | 来源文件与切片（SHA-256、页码/bbox、低置信度标记） |
| `qa.doc.field` | 字段注册表（code/类型/单位/归属/生效版本）；事实与投影会校验 |
| `qa.doc.fact` | 事实（variant 进唯一键；作废可重落；`null_reason` 保留缺失原因） |
| `qa.doc.formula` / `qa.doc.ingredient` | 配方与成分（customer/customs 两版各自成行） |
| `qa.doc.rule` / `qa.doc.rule.run` | 规则与执行记录（版本化，输入/输出留痕） |
| `qa.doc.template` / `qa.doc.projection` | 模板版本与投影锚点（字段→文档位置） |
| `qa.doc.document` / `qa.doc.check` | 文档与判定（签发门禁、版本链、判定明细） |
| `qa.doc.check.summary` | SQL 视图：每份文档的总数/已测/合格/不合格/待核 |
| `qa.doc.banlist` / `qa.doc.banlist.line` | 禁用清单多版本（RU/CN，CAS 规范化，来源 SHA-256） |
| `qa.doc.batch` / `.step` / `.artifact` | 批次作业单（五步状态机）、五个步骤行、产物文件登记 |
| `qa.doc.screen` / `.line` | 第①步成分核对：逐行结论（禁用/疑似/不在名单）+ 核对 xlsx |
| `qa.doc.pct` / `.line` | 第②步 PCT：客户版/海关版填好的 docx，合计与逐行成分留痕 |
| `qa.doc.base` / `.line` | 基础料（色素）成分：一份表单一份，可手填/Excel 导入/截图识别；无记录=照模板 |
| `qa.doc.additive.list` / `qa.doc.additive` | 许可添加剂名录（YQ 52/53—2015，981 条）：按名字查 CAS，给配方补缺 |
| `qa.doc.base.default` / `.line` | 产品默认基础料（色素）：建新作业单时复制成 `qa.doc.base` 快照；改默认值不动历史单 |

## 3. 已有能力

- 字段注册校验：未注册的 `field_code` 在事实/投影写入时被拒绝。
- 事实唯一性：`(entity_type, entity_key, field_code, variant)` 非作废唯一；作废后释放键。
- 文档版本：`revision` 递增、`supersedes_id` 链、作废；重发生成新草稿。
- 签发门禁：存在 `fail` / `pending` / 技术失败的判定，或未审批的 `na` 项时禁止签发；签发人可每次选择或手填并留痕。
- 判定汇总：`qa.doc.check.summary` 直接给前端“待核/覆盖”视图用。
- 禁用清单：按版本导入，CAS 优先/名称兜底；导入脚本 `scripts/import_banlists.py`（幂等，带校验和）。
- 配方：客户版/海关版分别成行，成品% 与香精内% 都落库。
- 第①步成分核对：库里的配方成分 × 启用禁用清单逐行判，出 xlsx 并登记产物；缺 CAS 的行会标出来（只按名字比对，不等于已排除风险）。
- 添加剂名录：YQ 52/53—2015 附录 A 入 `qa.doc.additive`（981 条），`cas_for()` 按别名查 CAS、`suggest()` 给候选；接口 `POST /batches/<id>/formula/fill-cas` 补配方行缺的 CAS。解析 `scripts/parse_yq_additives.py`、导入 `scripts/import_additives.py`。
- ③ MSDS 写入器：`services/docx_writer/msds.py`（工作台 69,038 B 原样搬入，只改「版式/象形图路径」与「hazard 引用」）——`msds.fill(template, rows, out, hazard_res=, physical=, tox=, ident=, sign=)` 出四份中的一份；`msds.templates()` 给四份固定版式。
- ③ MSDS 判定：`services/hazard.py`（工作台 hazard.py 原样搬入，37,007 B）——`classify(comps)` 出第 2 部分（verdicts / H 码 / 象形图 / 信号词 / P 码 / notes）。
- ③ MSDS 数据口径（用户 2026-12-04）：**先查 ECHA 卷宗，缺的用毒理库补，四份（客户/海关 × 中/英）同一套规则**；`services/echa.py` 的 `toxicity()` 已移植卷宗第 11/12 部分，`services/toxlib.py` 是合并规则。
- ③ MSDS（**数据源已备、生成尚未接**）：`services/echa.py` 查 ECHA（EC 号/分类/SCL/M 因子）、`data-samples/组分毒性库.csv`（62 条 CAS 的经口/经皮/吸入/鱼/甲壳/藻）、`static/docx/msds/` 四份版式（客户/海关 × 中/英）+ GHS 象形图；`scripts/check_echa.py` 可自检连通性。
- 第④步 CoA：`services/coa_ocr.py` + `services/docx_writer/coa.py` + `qa.doc.coa` + `POST /batches/<id>/coa`（两张记录表图 → 一份英文 CoA）；④ 那一栏是两个拖图区 + 签发日期 + 下载。
- 第⑤步 TDS：`services/docx_writer/tds.py` + `qa.doc.tds` + `POST /batches/<id>/tds`（上传 CoA docx → 客户版/海关版）；⑤ 那一栏是拖 CoA 的区，出完可下载。
- 全屏作业流程：`/qa/docs/batches/<id>/flow`（同 BatchView，flow 模式：左五步竖排 + 右当前步 + 上一步/下一步/完成本步并继续 + 定论）。新建/认领后直接进这个界面，一整套走完才能定论（`qa.doc.batch.conclude()`，少步报少哪几步）。
- 开单方式：默认**从「还没开单的胶囊批次」认领**（`pending_batches()` + `GET /pending-batches`）；批次还没进 ERP 时才手工建（产品名 + 批号 + 日期）。作业单与批次 1:1，但作业单单独成表（资料部作业过程，不写进共享批次表）。
- **编号后缀口径**（用户 2026-12-04 明确）：`HU-72260-2B` 是 `HU-72260-2` 的另一批生产，成分一模一样；对编号、认成分表配方时一律按基础编号 `HU-72260-2` 比（`naming.base_code()` 削掉尾部 A/B/C/D）。
- 建作业单的产品由操作人员手填「编号 品名」或只填一串编号（此时产品名=编号）（`qa.doc.batch.resolve_product()`：先按编号找、再按品名找，都没有才建产品，多重空格不产生重复）；产品主数据仍归共享层。
- 产品默认基础料：`qa.doc.base.default`（产品 × 口径）；新建作业单自动带出快照，与默认值不一致时 PCT 会提醒；`POST /batches/<id>/base/promote` 把当前这一份存成默认值；回填脚本 `scripts/promote_base_to_default.py`。
- 成分表导入：把调香师的成分表（汇总/成分明细/最终）读成 `qa.doc.formula/ingredient`，客户版与海关版各一套；干跑预览、整份替换、`kind` 沿用，缺英文/CAS/口径会明说。代码在 `services/formula_sheet.py` + `qa.doc.batch.import_formula_sheet()`。
- 前端批次页第①栏有「导入成分表」按钮（选文件 → 预览各版本行数/合计/缺项 → 确认导入），第②栏有「② PCT」卡片和「色素成分填写」窗口。
- 基础料（色素）成分：按口径存 `qa.doc.base`，截图走 PP-OCR 认「名字 + 百分比」、Excel 按表头认列，填 PCT 时替掉模板里那几行；前端「色素成分填写」窗口在批次页第②步那一栏。
- 前端：`web/docs-web`（Vue 3 + Vite + Element Plus）源码，构建产物在 `static/docs-web`；构建命令见 `web/docs-web/package.json`（`pnpm run build`，vite 的 outDir 直接写到 `addons/qa_docs/static/docs-web`，构建即部署）。
- 第②步 PCT：库里的配方成分直接填进两份固定版式的 docx（客户版/海关版），版式字节与桌面工作台一致；文件名/页眉 `PCT-<编号>-<生产日期>-<批次>-KH|HG`（海关版文件名另带 `-报关资料`），填完进附件 + 登记产物，重跑覆盖。

## 4. 当前数据（交接快照 `20261203_handoff_docs`）

- 数据库 `erp_qc_test` 的副本：`platform_core` + `qa_base` + `qa_docs` 已装，其他部门模块未装
- 136 字段 / 34 事实 / 3 文档；禁用清单 RU+CN（r6）
- 版本参数：`erp_qc.db_version=qa_docs-20.0.1.4.0-banlists-r6`

恢复与启动：

```powershell
D:\pg17\pgsql\bin\pg_ctl.exe -D D:\pg17\data -l D:\pg17\server.log start
powershell -ExecutionPolicy Bypass -File erp-qc\scripts\db_restore.ps1 -Label 20261203_handoff_docs -TargetDb erp_qc_docs_dev
D:\odoo20\venv\Scripts\python.exe D:\odoo20\src\odoo-bin -c D:\odoo20\odoo.conf `
  -d erp_qc_docs_dev --addons-path D:\odoo20\erp-qc\addons,D:\odoo20\src\addons
```

## 5. 测试

```powershell
# 只跑资料部测试（168 个用例，最近一次 0 failed / 0 error，2026-12-09，版本 20.0.1.213.0）
D:\odoo20\venv\Scripts\python.exe D:\odoo20\src\odoo-bin -c D:\odoo20\odoo.conf `
  -d erp_qc_docs_dev --addons-path D:\odoo20\erp-qc\addons,D:\odoo20\src\addons `
  -u qa_docs --test-enable --test-tags /qa_docs --stop-after-init
```

```powershell
python erp-qc\scripts\check_naming.py       # 表/字段命名
python erp-qc\scripts\check_cross_module.py # 三部门边界
```

## 6. 扩展方式

按 `docs/qa-docs-extension-playbook.md`：

| 加什么 | 改哪 | 要代码吗 |
|---|---|---|
| 一个字段 | `qa.doc.field` + 事实/投影 | 否 |
| 一份文档/模板（已有 doc_type） | `qa.doc.template` + `qa.doc.projection` | 否 |
| 某客户/发货商单独一套版式 | `qa.doc.template`（`doc_type` + `partner_id` + 附件） | 否 |
| 加一个客户/发货商 | 资料模块 →「客户/发货商」建一条（或作业单客户下拉里直接建，会自动勾上「客户/发货商」） | 否 |
| 这一家少出几份（不出 MSDS 英文等） | 客户表单 →「文档路线」页，把不要的那几行取消勾选；一行不配 = 全量 10 份 | 否 |
| 客户版/海关版 | `qa.doc.formula/ingredient` + `variant` | 新 variant 要 |
| 一条规则 | `qa.doc.rule` + 规则函数 | 是 |
| 一类来源 | `qa.doc.source.kind` + 导入适配器 | 新 kind 要 |
| 禁用清单新版本 | `scripts/import_banlists.py` + `qa.doc.banlist` | 否 |

## 7. 已知缺口 / 下一步

1. `doc_type`、`variant`、`source.kind`、产品别名 `system` 仍是 Selection——新增值要改代码；目标改成字典表/`Many2one`。
2. ③MSDS **已接**（`services/echa.py` 查 ECHA、`services/toxlib.py` 合并毒理库、`hazard.py` 分类汇总 → `msds.py` 四份填表，`static/docx/msds/` 四份内置版式）。五步（成分核对 / PCT / MSDS / CoA / TDS）全通。
3. 前端「色素成分填写」窗口已上（`web/docs-web/src/components/BaseMaterialDialog.vue`，已构建进 `static/docs-web`）：图片识别 / Excel 导入 / 手改 / 恢复照模板；改前端后必须重新构建才生效。
4. `docs/contracts/events.md`、`module-api.md` 已就位；`permissions.md` 仍缺，跨模块前先补。
5. 前端 39 个视图集中在 `views/qa_doc_views.xml`（43 KB），复杂交互再拆 `static/`。
6. **按客户/发货商分版式的「版式内容」还缺样例**（20.0.1.206.0 起客户本身可维护：预置菲莫国际 / 韩国-友民，
   资料模块 →「客户/发货商」可增删改）：机制已就位（`qa.doc.template.partner_id` +
   `resolve()` 三级回退 + 作业单 `customer_id`），但各家的真实 docx 样例还没拿到，锚点尚未按样例核对。
   样例到手后：按样例的锚点（表1 / 表2 成分区 / 页眉）对 `anchor_schema` / `qa.doc.projection`，
   绑到对客户的模板记录，再补一条「样例进 → 产物出」的回归测试。
   **CoA 已按友民样例落地（20.0.1.211.0，见第 7 条第 7 款）**；友民的 MSDS 中文/英文、
   PCT（Product Composition Table）样例还没核过。
7. **客户的「文档路线」已就位（20.0.1.207.0）**：`qa.doc.route.line` 一客户一份文档一行开关；
   **「新建作业单」从 20.0.1.208.0 起直接开客户选择页**（`action_qa_doc_partner_pick`，一家一张卡片，
   卡上写「N 份」+ 路线摘要，卡底「按这一家开始」/「带批次开单」），207.0 的弹框向导退为次要入口
   （客户表单上的按钮、卡片上的「带批次开单」仍能进）；
   路线里没有的步骤会标"不适用"、按钮藏起来、生成也跳过（`_require_route_step()` 拦截）。没配路线=全量 10 份。
    友民出哪几份已定（20.0.1.209.0）：只出客户版、不做 TDS → 5 份（核对表 / PCT 客户版 / MSDS 客户版中英 / CoA），
    TDS 那一步整步不适用、⑧TDS 按钮隐藏；种子 `data/qa_doc_route_data.xml` 与
    `migrations/20.0.1.209.0/pre-migrate.py` 都是这个口径。再要精简（例如 MSDS 只要中文）就在
    客户表单的「文档路线」页把那一行取消勾选。
    **从 20.0.1.210.0 起**，路线行一改（勾/取消/增删）就会回头刷这一家名下的作业单：
    没勾的步骤标「不适用」，重新勾上的恢复「未开始」；已经做完（done）的步骤不动。
    老库由 `migrations/20.0.1.210.0/post-migrate.py` 一次性补课。
    **从 20.0.1.211.0 起**，客户专属版式不用改代码也能落地：`static/docx/partners/coa_woomin.docx`
    （友民那份 43 行版式）装/升级时自动挂成 `qa.doc.template`（coa × 韩国-友民 × v1；
    `hooks.post_init_hook` + `migrations/20.0.1.211.0/post-migrate.py`，两处都幂等），
    `resolve()` 命中就按这份印。写入器 `services/docx_writer/coa.py` 改成**认模板上印的标签**
    （`LABEL_RULES` 一张正则表：标签 → 值落第几格，`0`=标签格 / `1`=规格格 / `-1`=末格），
    所以两条粒径（第二组落 `diameter_spec2`/`diameter_rate2`）、每公斤粒数、`Raw material Analysis`
    的逐成分百分比、包装原文（bottle/bag 不跟着改）都能对上；一个标签都认不出才退回老的 29 行兜底。
    只给一张「胶囊检测记录表」也能出（图二标识管理记录表可有可无，缺了批号/生产日期从作业单与批次取）。

  **从 20.0.1.212.0 起**成分段的行数是活的：`coa.py` 的 `_component_groups()` 按段标题
  `Shell component contents` / `Flavor component contents` 把成分行分两组，
  `_fit_rows()` 段内多则删、少则深拷贝最后一行补（边框/字号/底纹跟着走），
  `_write_comp_rows()` 名字归一后只换末格百分比（模板的大小写与 `Report Only` 都保留）。
  所以同一份 43 行友民版式，6 个香精成分出 40 行、12 个出 45 行，都对。
    坑：`resolve()` 给的模板是 `io.BytesIO`（附件流），打开模板一律走 `_open()`——
    `Document(str(流))` 会把流拼成 `<_io.BytesIO object at ...>` 报 `Package not found`。
8. **入口页的「多套配方」是点选，不是报错（20.0.1.213.0）**：草稿单拖整本成分表时
   `_draft_choice()` 认不出唯一一套 → 控制器把 `formula_candidates` 当 `ambiguous_blocks` 返回，
   页面（`controllers/page_templates.py` 的 `CHOOSE_PAGE`）用 `showBlocks()` 渲染成按钮
   （`产品 → 香精编号（N 行）`），点一下用**同一份文件**重传、带 `block_product`/`block_code`，
   后端走 `_pick_blocks()` 的 force 分支精确挑。137.0–212.0 这段里 `showBlocks()` 只有调用没有
   定义，所以一点就是 `ReferenceError: showBlocks is not defined`（被外层 `catch` 吞成「网络错误」）。
   改 `CHOOSE_PAGE` 之后必须验语法：把 `<script>` 抠出来跑 `node --check`（本机 node 在
   `C:\Users\HP\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe`）。

## 8. 边界（必须遵守）

- 只改 `qa_docs`；共享层（`qa_base` / `platform_core`）改动需 2 人 review。
- 需要香精/胶囊数据时，只用 `qa_base` 共享事实或对方公开只读服务（`get_*` / `ledger_*`），禁止 import 或直查对方表。
- 不把 `qa_integration` 或任何测试模块装进生产库。
- 生产/验收保持单库多模块。

## 9. 运维注意（2026-12-04）

- 生产 Odoo 现在是 `Start-Process` 起的**独立进程**（不在计划任务 “QA-ERP” 的进程树里）。升级时按 `CommandLine like '*odoo-bin*'` 挑出 python 进程杀，**不要只 `schtasks /End`**：2026-12-04 那次 `/End` 把 PostgreSQL 一起停掉，触发了一次崩溃恢复（数据无损，但有几分钟不可用）。
- 停 Odoo 时 PostgreSQL 可以照常跑：`pg_isready` 确认在 → `-u qa_docs --stop-after-init` 升级 → `Start-Process` 起 Odoo → 轮询 8069。
- 每次升级前 `pg_dump -Fc` 备份到 `D:\odoo20\wb_scratch\`（本轮 `erp_qc_test_pre_20_0_1_23.dump`，3,443,933 B）。
