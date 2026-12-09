# HANDOFF.md — 项目交接（2026-12-09 更新）

> 给接手的 Agent / 另一个大模型：**先读本文件**，再读 `AGENTS.md`、`CHANGELOG.md`。
> 上一版交接是 2026-12-03（qa_docs 1.5.0、旧分支、旧库名），已过期——以本文件为准。

## 0. 接手 5 分钟（照抄即可跑起来）

```powershell
# 1) 自检：看 PostgreSQL / Odoo / 8069 状态（加 -Smoke 顺便核对 27 条页面/接口指纹）
powershell -ExecutionPolicy Bypass -File D:\odoo20\erp-qc\scripts\dev_check.ps1 -Smoke

# 2) 起环境（自动起 PG、停旧 Odoo、起 8069、打开浏览器）
powershell -ExecutionPolicy Bypass -File D:\odoo20\erp-qc\scripts\dev_start.ps1

# 3) 停 Odoo（不动数据库）
powershell -ExecutionPolicy Bypass -File D:\odoo20\erp-qc\scripts\dev_stop.ps1
```

打开 `http://127.0.0.1:8069/web/login`，登录后：左上角九宫格 →「品管」→ 资料模块 → 批次作业。
版本自查：资料模块 → **系统信息（版本）**，应为 **qa_docs 20.0.1.213.0**。

## 1. 项目现状（2026-12-09）

- 模块：`qa_docs` **20.0.1.213.0**（依赖 qa_base 20.0.1.3.0 / platform_core）
- 功能：一张作业单五步生成 11 份文件（成分核对 xlsx ×2 / PCT ×2 / MSDS ×4 / CoA ×1 / TDS ×2），
  另有文档台账、审核工作台、配方与成分、导入资料归档、系统信息页。
- 仓库：`D:\odoo20\erp-qc`，分支 **main**，GitHub：
  https://github.com/bagu-ai/ERPDocumentsDepartmentModule
- 最近提交：213.0「修入口页：成分表多套配方时是红条报错，不是让你点」（版本线：204.0 控制器拆分、205.0 按客户分版式、206.0 客户主数据、207.0 客户文档路线、208.0 开单选客户页、209.0 友民只出 5 份、210.0 改路线刷已有单、211.0 友民 CoA 版式、212.0 成分行数跟着成分表）
- 测试：**168 项，0 失败**（命令见 §3；2026-12-09 在 `erp_qc_docs_dev` 上跑 Upgrade + 全量测试）

### 1.1 接手复核记录（2026-12-08 16:20 实测，可直接对照）

| 检查项 | 复核结果 |
|---|---|
| `dev_check.ps1` | PostgreSQL 运行中 / Odoo 2 进程 / 8069 可访问 / 登录页 HTTP 200 / qa_docs 20.0.1.203.0 |
| 自动化测试 | `erp_qc_docs_dev` **118 项 0 失败**（连跑 3 次一致；日志 `D:\odoo20\logs\odoo.log` 搜 `odoo.tests.result`） |
| 桌面三包 | 升级包 v203.0 / 完整部署包 / 离线包 均与 `acea4d7` **逐字节一致**（272 个文件，0 差异、0 缺漏） |
| 分支 | 本地 `main` 已快进到 `acea4d7` 并跟踪 `origin/main`；旧工作线 `feature/qa-docs-extensible` 与之同一提交，已删除 |
| 版本自检页 | http://127.0.0.1:8069/qa/docs/about → 20.0.1.203.0（当时） |

### 1.2 20.0.1.204.0 控制器拆分（2026-12-08 16:45 实测）

| 项 | 结果 |
|---|---|
| 拆分 | `controllers/api_v1.py` 3319 行 / 195 KB → **10 个文件**：page_templates 35、common 172、serializers 117、mixin_pages 559、mixin_documents 910、mixin_batches 618、mixin_outputs 804、mixin_tools 68、api_v1 62（只做组合） |
| 路由 | 82 条与拆分前**逐条相同**（函数名 + route 参数 + kwargs 全比对） |
| HTTP 回归 | `scripts/smoke_routes.py`：27 个 GET 端点指纹，拆分前后**全部一致**；只有 `/api/v1/docs/bootstrap` 因版本号 203→204 变化 |
| 测试 | `erp_qc_docs_dev` **118 项 0 失败**（拆分后连跑 2 次） |
| 交付包 | 升级包 v204.0 / 完整部署包 / 离线包 均已重打，**281 个 addons 文件与当前 HEAD 逐字节一致**（含 `controllers/AGENTS.md`） |
| 组合方式 | 只有一个 `http.Controller` 子类，其余 5 个是普通 mixin（原文件 0 处 `super()`，路由不会重复注册） |
| 目录说明 | `addons/qa_docs/controllers/AGENTS.md`（改哪块去哪个文件、拆分硬约束、改完要跑的检查） |

### 1.3 20.0.1.205.0 按客户/发货商分版式（2026-12-09 实测）

| 项 | 结果 |
|---|---|
| 一句话 | 同一类文档（PCT/TDS/CoA/MSDS）可以给不同客户/发货商各挂一套版式；没挂的继续用通用版式或内置版式 |
| 回退顺序 | 这一家的专属版式 → 通用版式（`partner_id` 为空）→ 模块内置 `static/docx/`；**谁都不绑时输出与 204.0 逐字节相同** |
| 唯一约束 | `qa_doc_template_uniq_partner` = `unique(doc_type, version, COALESCE(partner_id, 0))`（旧的 `unique(doc_type, version)` 已在迁移里删掉） |
| 模板类型 | MSDS 拆成 4 个：`msds_customer_ch` / `msds_customer_en` / `msds_customs_ch` / `msds_customs_en`（旧的 `msds_cn`/`msds_en` 仍保留兼容） |
| 可追溯 | PCT / TDS / CoA / MSDS 记录上新增 `template_text`，例：`「客户甲」专用版式 CoA 客户甲版（v1）`、`内置版式（coa.docx）` |
| 作业单 | `qa.doc.batch.customer_id` 跟随生产批次的客户，可手改；列表/表单/搜索与接口都多了这一维 |
| 升级 | `migrations/20.0.1.205.0/pre-migrate.py` 删旧约束（带回滚步骤）；老库升级不用手工动 SQL |
| 测试 | `erp_qc_docs_dev` **126 项 0 失败**（新增 8 项，见 `tests/test_template_partner.py`） |

> 还差一步才算「齐了」：**各家的版式样例 docx 还没拿到**。样例到手后按样例里的锚点（表1 / 表2 成分区 / 页眉）逐个对锚点、
> 绑到对客户的模板记录上，再补一条「样例进、产物出」的回归测试。在这一步之前，功能是「能按客户分版式」，但**版式内容仍是同一套**。

### 1.4 20.0.1.206.0 客户/发货商成为可维护的主数据（2026-12-09 实测）

| 项 | 结果 |
|---|---|
| 一句话 | 「这批文档给谁」从"在作业单里临时敲一个名字"变成一张能查、能改、能看配了几套版式的客户列表 |
| 新菜单 | 资料模块 → **客户/发货商**（只列 `qa_doc_is_shipper` 勾上的伙伴，不混 OdooBot / 我的公司；从这里新建默认勾上） |
| 两个新字段 | `qa_doc_is_shipper`（是否客户/发货商）、`qa_doc_template_count`（专用版式数，带 `search`，可筛「配了专用版式」） |
| 预置 | **菲莫国际**（现行全量路线）、**韩国-友民**（版式待样例），`noupdate="1"`，界面改名/停用不被升级覆盖 |
| 权限 | 资料主管组有 `res.partner` 的 create/write（无删除）：主管自建客户不用找管理员 |
| 联系人表单 | 勾了「客户/发货商」的伙伴，表单上多一个「专用版式」计数按钮，点进去只列这家的版式 |
| 作业单上的客户框 | 就地新建的联系人自动勾「客户/发货商」（`default_qa_doc_is_shipper`）；**不加 `domain`**——老库里的客户没这个勾，一过滤就会从下拉里消失 |
| 测试 | `erp_qc_docs_dev` **130 项 0 失败**（新增 4 项：预置两家、菜单只列客户、计数与按钮过滤、两家版式互不串台） |

> 仍然差的那一步没变：**版式内容**要等各家的样例 docx。206.0 只解决"客户在系统里怎么存在、怎么维护"，
> 不改变任何一份文档长什么样。

> 另外：206.0 只让客户"存在"，**谁定这一批出哪几份**还是写死的全量 10 份——这一条由 207.0 补上（见 §1.5）。

### 1.5 20.0.1.207.0 按客户分「文档路线」：新建作业单先选客户（2026-12-09 实测）

| 项 | 结果 |
|---|---|
| 一句话 | 「新建作业单」现在先弹框选客户/发货商，选完当场列出这一家出哪几份、走哪几步，再建单 |
| 路线 vs 版式 | 路线（新）= 出**不出**这份（客户级开关，一行一份）；版式（205.0）= 这份**长什么样**。两件事分开 |
| 新模型 | `qa.doc.route.line`：`partner_id` × `kind`（10 种）× `enabled` + `note`，唯一 `unique(partner_id, kind)` |
| 没配路线 | **全量 10 份**——老库升级行为不变（这是刻意选的兼容口径） |
| 配了路线 | 只出勾上的；路线里没有的步骤在作业单上标"不适用"（结论前缀「客户路线不含此步」），按钮也藏起来 |
| 生成也过滤 | PCT 只跑路线里的市场、MSDS 只跑「口径 × 语言」、TDS 只跑路线里的市场；五步动作都带 `_require_route_step()` 拦截，不会静默出空文件 |
| 完成度 | 按路线算：只要客户版的客户，出一份客户版 PCT 就算第②步完成；没配路线仍是老口径（两份/四份） |
| 客户表单 | 新增「文档路线」页（可增删行 + 「按全量 10 份补齐」/「清空」）；客户列表多一列可选的路线摘要 |
| 预置 | 菲莫国际、韩国-友民 各 10 行全开（`data/qa_doc_route_data.xml`，`noupdate="1"`）；友民要精简就把不要的行取消勾选 |
| 代价（如实记） | `qa.doc.batch.customer_id` 由 `related` 改成普通字段（related 在 `batch_id` 为空时静默写不进去，见 CHANGELOG 207.0）。**后果：改批次上的客户不再回头改已有作业单** |
| 测试 | `erp_qc_docs_dev` **143 项 0 失败**（新增 13 项，见 `tests/test_route_per_customer.py`） |

### 1.6 20.0.1.208.0 「新建作业单」= 客户选择**页面**（卡片版，2026-12-09 实测）

| 项 | 结果 |
|---|---|
| 一句话 | 「新建作业单」不再先弹框，而是**直接开一页客户/发货商卡片**，点卡片上的按钮建单；207.0 的弹框退到次要入口 |
| 页面地址 | `/odoo/action-qa_docs.action_qa_doc_partner_pick`（菜单：资料模块 → 作业单 → **新建作业单**） |
| 卡片上有什么 | 客户名 / 国家 / 文档路线摘要（这一家出哪几份）/ **「N 份」徽标**（`qa_doc_route_count`）/ 专用版式数 |
| 卡片上能做什么 | **「按这一家开始」**= 直接建一张带客户的作业单并进表单；**「带批次开单」**= 进向导，可同时挑生产批次 |
| 列表视图 | 同一份记录换成列表，行上也有「按这一家开始」；搜索视图两个字段 + 「只看客户/发货商」筛选 |
| 别处也能起单 | 客户/发货商表单上加了「按这一家开始作业单」「带批次 / 柜号开单」两个按钮 |
| 作业单那头 | 客户框后面多了「看 / 改这一家的文档路线」按钮，一键跳到这家的路线页；没选客户时明确提示，不静默跳错 |
| 老做法还在 | `action_qa_doc_batch_new` 服务器动作、`action_new_blank()`、`action_qa_doc_full_work()` 全部保留（脚本/测试照旧） |
| 测试 | `erp_qc_docs_dev` **148 项 0 失败**（新增 5 项：选择页是 res.partner 看板且只列发货商、卡片建单带路线、份数徽标 2 vs 10、空白单不带客户、作业单跳自己的路线） |
| 踩坑 | Odoo 20 search view 不接受 `<group expand="0">`（`RELAXNG_ERR_INVALIDATTR: Invalid attribute expand for element group`），别再加回去 |
| 安装包 | **本轮没重打**（用户明确「先不管安装包的事情」），桌面三个包仍是 207.0 的内容；发版前记得补 `make_packs.py` |

> 注意：菲莫国际与韩国-友民现在**都是 10 行全开**，所以在选择页上两家卡片看着一样（都写「10 份」）。
> 要让两家真的「出不同的表单」，得先把友民不要的路线行取消勾选——这一步在等用户确认友民到底要哪几份。

### 1.7 20.0.1.209.0 韩国-友民：只出客户版、不做 TDS（2026-12-09 实测）

| 项 | 结果 |
|---|---|
| 用户口径 | 「步骤基本相同，注意不分客户版和海关版，制作的所有按照客户版来就行了，另外不做 TDS 表」 |
| 出哪 5 份 | 核对表（③成分核对）/ PCT 客户版 / MSDS 客户版·中文 / MSDS 客户版·英文 / CoA |
| 关掉的 5 份 | PCT 海关版、MSDS 海关版 × 中/英、TDS 客户版、TDS 海关版 |
| TDS 那一步 | 整步「不适用」：⑧TDS 按钮隐藏、步骤行结论「客户路线不含此步（韩国-友民）」、点老链接被 `_require_route_step("tds")` 拦下并提示去哪勾 |
| MSDS 完成度 | 只要求客户版中/英两份，出两份即算第③步做完（不再要求海关版） |
| 卡片/列表 | 选择页上友民那张卡现在显示「5 份」，菲莫国际仍是「10 份」——两家终于不一样了 |
| 新库 | 种子 `data/qa_doc_route_data.xml` 直接是这 5 份（10 行都在，另外 5 行不勾） |
| 老库 | `migrations/20.0.1.209.0/pre-migrate.py` 把 5 行关掉（幂等；先按 xmlid `partner_woomin` 找，找不到按名字兜底） |
| 测试 | `erp_qc_docs_dev` **152 项 0 失败**（新增 4 项：种子=5 份、按友民开单的市场/口径过滤、TDS 被拦、MSDS 两份即完成） |
| 踩坑 | 迁移里 `kind IN %s` 传 list 会被 psycopg2 拼成 `ARRAY[...]` 报语法错，必须 `kind = ANY(%s)` |

> 还想再少一份（例如 MSDS 只要中文）就在「客户/发货商 → 韩国-友民 → 文档路线」里取消勾选，
> 卡片上的份数会跟着变；作业单建单时按新口径落步骤。

### 1.8 20.0.1.210.0 改路线 → 已有作业单跟着变（2026-12-09 实测）

| 项 | 结果 |
|---|---|
| 起因 | 209.0 改的只是客户主数据；在那之前开出来的友民单子（生产库 #61），第⑤步 TDS 还挂在「未开始」 |
| 现在的行为 | 在「客户/发货商 → 文档路线」勾/取消任意一行（或增删行）→ 这一家名下所有作业单立刻按新路线刷步骤：该标的标「不适用」、重新勾上的自动恢复成「未开始」 |
| 实现 | `qa.doc.route.line` 的 create / write（管 `kind``enabled`）/ unlink → `res.partner._qa_doc_reapply_route()` → 逐单 `qa.doc.batch._apply_route()` |
| 保护 | `_apply_route()` 只动 **todo / running** 的步骤：已经 done 的不会被改路线抹成「不适用」 |
| 老库补课 | `migrations/20.0.1.210.0/post-migrate.py` 给所有配过路线的客户刷一遍（幂等；生产库 #61 的 TDS 就是这一步变成「不适用」的） |
| 测试 | `erp_qc_docs_dev` **156 项 0 失败**（新增 4 项：新加路线刷到已有单、取消勾选同等生效、清空路线恢复未开始并清结论、done 不被抹） |
| 冒烟基线 | `scripts/smoke-baseline-20.0.1.210.0.txt`（版本页变了；另因库里多了友民单 #61，batches / dashboard / work-todos 三条指纹随数据变化） |

### 1.9 20.0.1.211.0 CoA 认标签不认行号 + 友民版式落地（2026-12-09 实测）

| 项 | 结果 |
|---|---|
| 起因 | 友民那份 CoA 是 43 行（两条粒径、每公斤粒数、逐成分百分比、没有 Expiration Date 行），内置/菲莫那份是 29 行；老写入器按「第几行第几格」硬编码，换版式必错位 |
| 现在的行为 | `services/docx_writer/coa.py` 改成**认模板上印的标签**：`LABEL_RULES` 一张「正则 → 值落第几格」的表（`0`=标签格 / `1`=规格格 / `-1`=末格），标签先归一（小写、全角括号转半角、空白压一格）再匹配；一个标签都对不上才退回老的 29 行兜底 |
| 友民专有 | 两条粒径（第二个「粒径」标签落 `diameter_spec2`/`diameter_rate2`）、每公斤粒数（`≥71000`/`70175`，单粒重 14.25 推 `1e6/14.25`）、`Raw material Analysis` 逐成分百分比（成分浓度 ÷ 同段合计：Gellan 4.80/壳层 10.00 = 48.00%）、`Food grade bottle containing 2kg capsules` 保留模板原文（bottle 不会被改成 bag）、没有 Expiration Date 行就不写也不报缺 |
| 模板随模块走 | `static/docx/partners/coa_woomin.docx` 装/升级时挂成 `qa.doc.template`（coa × 韩国-友民 × v1）：`hooks.post_init_hook` + `migrations/20.0.1.211.0/post-migrate.py`（都幂等，附件按内容哈希刷新） |
| 只给一张记录表 | 图一（胶囊检测记录表）必须有；图二（标识管理记录表）可有可无——缺了批号/生产日期从作业单与批次上取，签发日期用图上认到的「检测日期」 |
| 踩坑 1 | `resolve()` 命中模板记录时给的是 `io.BytesIO`（附件流），`Document(str(src))` 会把它拼成 `<_io.BytesIO object at ...>` 报 `Package not found`；打开模板统一走 `_open()`（路径 / 流 / 已开的 Document 都吃） |
| 踩坑 2 | `run_for_work()` 返回的是 `{"coa": {...}, "work": ...}` 字典，测试要 `browse(res["coa"]["id"])` 才拿得到记录 |
| 测试 | `erp_qc_docs_dev` **164 项 0 失败**（新增 8 项：43 行版式逐格比对、两张表/只一张表的 OCR 取值与回填、模板种子幂等、两家版式互不干扰） |
| 冒烟基线 | 版本号变了 → `scripts/smoke-baseline-20.0.1.211.0.txt` |

### 1.10 20.0.1.212.0 CoA 成分行数跟着成分表走（2026-12-09 实测）

| 项 | 结果 |
|---|---|
| 起因 | 211.0 认了标签，但**成分段的行数仍照模板来**；友民四个样例里 43 行只对应 9 个香精成分，另外三个是 6/7/8 个，多一个就压到 `Report Only` 那格 |
| 分段 | `_component_groups()` 按段标题 `Shell component contents` / `Flavor component contents`（容许 `1.` `1、` `1)` 编号前缀）切组；认不出段标题就退成「全部成分行一组」 |
| 行数 | `_fit_rows()`：段内多则从末尾删、少则深拷贝最后一行 `addnext`（边框/字号/底纹跟着走）；`_fill_components()` 某段没有对应成分就整段不动，**绝不删到 0 行** |
| 落位 | `_write_comp_rows()` 名字归一后比对（`_comp_key`）：模板印 `Gellan Gum` / `D,L-Menthol` 就保持客户大小写，只换末格百分比；`Report Only` 不碰 |
| 保质期/签名 | `_shelf_text()` 模板印 `One Year` 就保留原文，天数对不上才写 `365 Days`；`_sig_text()` 从模板格子取前缀，`Lister：`（全角）与 `Lister:`（半角）各按各的 |
| 数据口径 | `qa.doc.coa._components_of()` → `(成分, 壳层名单)`，壳层在前香精在后（PCT 行序）；`normalize()` 的 `lister`/`audit` 是纯英文名（不再带 `Lister:` 前缀） |
| 保真 | 友民 43 行版式独立跑 vs 真实 `TB-72370`：43 行 0 缺，仅 2 处数据差（爆破率 100.00 记录表真值 vs 样例 99.00；Lister 当前检验员 vs 样例 Guoao,Li）；香精 6 个成分 → 40 行、12 个 → 46 行（生产库实测同此规律）|
| 细节差 | 四份样例里 TB-71997-1 / TB-72182-1 在 `Heavy Metals` 前多一行空行（另两份没有），属手工排版，不复制；`Aerobic Bacterial Count（CFU/g）` 全角括号也只跟模板原文 |
| 待定 | 模板印的 `Capsule Weight 14.00±1.50` 是 TB-72370 的公差，同系列别的是 18.50±1.50 / 20.50±1.50；`qa.doc.batch.unit_weight` 只有 HU 两档、`coa_ocr` 也没有 `weight_spec` 标签 —— 暂时**模板印的规格优先**，等定「公差以谁为准」再改 |
| 测试 | `erp_qc_docs_dev` **166 项 0 失败**（新增 2 项：香精 6 个成分 → 40 行且不留旧成分、模板外多 2 个成分 → 45 行） |
| 冒烟基线 | 版本号变了 → `scripts/smoke-baseline-20.0.1.212.0.txt` |

### 1.11 20.0.1.213.0 入口页「多套配方 → 点一套继续」（2026-12-09 实测）

| 项 | 结果 |
|---|---|
| 起因 | 作业单 #66 拖成分表弹红条「网络错误: ReferenceError: showBlocks is not defined」——137.0 撤掉候选块列表时把函数删了、调用还留着；ReferenceError 被外层 `catch` 吞成「网络错误」，于是「多套配方 → 点一套继续」这条路整条是死的 |
| 修法 | `CHOOSE_PAGE` 补回 `showBlocks(list)`：按 `data.ambiguous_blocks` 渲染按钮（`产品 → 香精编号（N 行）`），点一下用**同一份文件**重传并带 `block_product` / `block_code`，走 `_pick_blocks` 的 force 分支精确挑；候选 >8 条给过滤框、最多渲染 200 条；没有产品/香精编号的块只给一句提示 |
| 文案 | `_draft_choice()` 分三种说明：没填编号 / 编号对上多套（产品不同）/ 编号根本不在表里（点名用户填的那个编号），三种都含「认不准用哪一套」——控制器靠这句把候选块转给页面 |
| 坑（测试） | Odoo 的 `assertRaises` 会开 savepoint 并在异常时回滚，`_draft_choice` 落在作业单上的 `formula_candidates` 会一起丢；要断言候选块就用 `try/except UserError`，别用 `assertRaises` |
| 验证 | 内联脚本用 node `--check` 过语法（以后改 `CHOOSE_PAGE` 都这么验一次）；`erp_qc_docs_dev` **168 项 0 失败**；生产库升级 + 8069 重启后冒烟 27 条全绿 |
| 测试 | 新增 2 项（编号对不上 → 报错点名编号 + 候选块 2 条；编号对上两个产品 → 「对上 2 套配方」） |
| 冒烟基线 | 版本号变了 → `scripts/smoke-baseline-20.0.1.213.0.txt` |

## 2. 环境（这台机器已验证）

| 项 | 值 |
|---|---|
| Odoo | 20.0 CE，`D:\odoo20\src\odoo-bin` |
| Python | `D:\odoo20\venv\Scripts\python.exe` |
| PostgreSQL | `D:\pg17\pgsql\bin`，端口 5432，数据目录 `D:\pg17\data`（不是系统服务，用 pg_ctl 起） |
| 数据库账号 | odoo / odoo |
| **生产库** | **erp_qc_test**（日常开发与验收都用它） |
| 测试库 | erp_qc_dev_dev / erp_qc_docs_dev（跑自动化测试用） |
| 配置 | `D:\odoo20\odoo.conf` |
| addons | `D:\odoo20\erp-qc\addons,D:\odoo20\src\addons` |
| 数据目录 | `D:\odoo20\data`（filestore） |
| 日志 | `D:\odoo20\logs\web_8069.log`（dev_start 用这个；老日志 web_161.log 是历史） |
| 端口 | **8069** |

> 旧 HANDOFF 里的 `erp_qc_dev_all`、`feature/qa-docs-extensible`、`base commit e3a802b` 都已过期。

## 3. 常用命令

```powershell
$py  = "D:\odoo20\venv\Scripts\python.exe"
$bin = "D:\odoo20\src\odoo-bin"
$addons = "D:\odoo20\erp-qc\addons,D:\odoo20\src\addons"

# 升级模块（改完代码必须做）
& $py $bin -c D:\odoo20\odoo.conf -d erp_qc_test --addons-path $addons -u qa_docs --stop-after-init --http-port 8072

# 跑全部测试（用测试库，别用生产库）
& $py $bin -c D:\odoo20\odoo.conf -d erp_qc_docs_dev --addons-path $addons --test-enable --test-tags "/qa_docs" --stop-after-init --http-port 8073
```

```powershell
# 改了控制器（巡检 HTTP 层，模型测试覆盖不到）：抓 27 个端点做指纹比对
& $py D:\odoo20\erp-qc\scripts\smoke_routes.py --url http://127.0.0.1:8069 --db erp_qc_test --out $env:TEMP\before.txt   # 改之前
& $py D:\odoo20\erp-qc\scripts\smoke_routes.py --url http://127.0.0.1:8069 --db erp_qc_test --out $env:TEMP\after.txt --baseline $env:TEMP\before.txt  # 改之后，要求「与基线一致」
```

```powershell
# 更省事：自检里带指纹比对（默认只警告；-Strict 不一致就退出 1，适合脚本/发布前）
powershell -ExecutionPolicy Bypass -File D:\odoo20\erp-qc\scripts\dev_check.ps1 -Smoke -Strict
```

改代码后固定动作：**升级 → 起服务 → 打开页面验证 → 跑测试**，不要只改不升级。

基线怎么维护（`scripts/smoke-baseline-<版本号>.txt`，`dev_check.ps1 -Smoke` 默认取与版本号同名的那份）：

- 改了页面/接口**且确认是有意的** → 重存基线：`python scripts\smoke_routes.py --out scripts\smoke-baseline-<新版本号>.txt`，并删掉旧的那份；
- 数据变了（新增批次、批次 52 不再是第一条）→ 指纹必然漂移，同样重存基线；
- 换库/换机器 → 用 `-Baseline` 指定文件，或重存（基线里带记录 id，跨库不可复用）；
- 退出码：0=一致，1=指纹不一致，2=登录/连接失败（`-Strict` 时原样透出）。

## 4. 版本与打包（给别的电脑用）

- 改完代码：`__manifest__.py` 与 `controllers/api_v1.py` 里的 `module_version` 一起加版本号（当前 20.0.1.213.0）。
- 交付包都放桌面（发微信/拷 U 盘）：
  - `成分合规工作台-升级包-v20.0.1.207.0.zip`（1.67 MB，已部署的电脑用，一键升级）
  - `成分合规工作台-完整部署包-20261207.zip`（1.67 MB，新电脑联网部署）
  - `成分合规工作台-离线安装包-20261207.zip`（773 MB，含 Odoo + PostgreSQL 安装程序）
- 打包方式：`python scripts/make_packs.py` —— 以桌面旧包为模板，把包内 `addons/` 换成**当前仓库 HEAD**
  的 5 个模块（qa_docs / qa_base / platform_core / qa_capsule / qa_flavor，跳过 `__pycache__` / `.pyc`），
  重写 `版本信息.txt` 与 `升级说明.md`，顶层脚本与安装程序沿用旧包原文（大安装程序按原压缩方式原样搬运）。
- 打完核对：`python scripts/make_packs.py --check`（逐文件 sha256 比对包内 addons 与仓库，三个包应各 291 个文件全一致）。
- 注意：离线包 / 完整包文件名里的 `20261207` 是历史命名，**不随打包日改**（脚本里的 `PACK_DATE`）。

## 5. 接手必须知道的坑（都踩过）

1. **Odoo 20 的表单标签是 `<list>` 不是 `<tree>`**；`invisible=` 用表达式。
2. **权限表叫 `ir_access`**（不是 ir_model_access）；ACL 在 `security/ir.access.csv`，
   新模型要同时给 `qa_docs.group_docs_user/manager` 和 `base.group_system` 加行，否则管理员打不开。
3. **search view 不能用非存储计算字段**做 domain。
4. **二进制字段/附件**：Odoo 20 用 `BinaryBytes`/`raw`；`attachment.raw` 是 LocalBinaryFile，取内容用 `.content`。
5. **英文名标题式大写**：`services/docx_writer/naming.en_name`——实词首字母大写，to/of/and 等小词小写；
   PCT/TDS/MSDS 三条出文档路径都走它，改规则要一起看。
6. **页眉编号防呆**：`naming.code_conflict` 在 PCT/MSDS/TDS 生成前比对产品编号，不一致直接报错。
7. **导入资料**：`qa.doc.intake` 存每次导入的原文件与识别结果；CoA 的图复用 coa 字段附件，不要再存一份。
8. **filestore GC 偶发 WinError 5**：日志噪声，不影响功能/测试。
9. **LibreOffice**：查看/打印转 PDF 需要；路径可写系统参数 `qa_docs.soffice_path`。
10. **中文乱码**：PowerShell 输出中文可能显示乱码，文件本身是 UTF-8；判断内容用 read 工具/编辑器。
11. **`controllers/` 是 10 个文件（20.0.1.204.0 起拆的）**：覆盖升级必须**整目录覆盖**，只覆盖 `api_v1.py`
    会让 82 条路由全丢（页面全 404）。硬约束：全模块只能有一个 `http.Controller` 子类、mixin 里不写 `super()`，
    详见 `addons/qa_docs/controllers/AGENTS.md`；动控制器前后用 `scripts\dev_check.ps1 -Smoke` 或 `scripts/smoke_routes.py` 比对响应。
12. **改 `.ps1` 必须保留 UTF-8 BOM**（本仓库脚本都带 BOM）：存成不带 BOM 的 UTF-8，Windows PowerShell 5.1 会按 GBK 解码，中文全乱 + 报 `Unexpected token` / 字符串没结束。
    改完自检：`[IO.File]::ReadAllBytes($path)[0..2] -join ' '` 应输出 `EF BB BF`。

## 6. 常见“运行失败”排查顺序

| 现象 | 先查什么 | 处理 |
|---|---|---|
| 浏览器打不开 8069 | `dev_check.ps1`：Odoo 进程 0 个、端口不通 | 跑 `dev_start.ps1`；看 `D:\odoo20\logs\web_8069.log` |
| 启动报数据库连不上 | PostgreSQL 进程是否在 | `pg_ctl -D D:\pg17\data start` |
| 页面能开但报权限错 | 当前用户不在资料组 | 管理员账号加到「资料组·录入」，或检查 ACL 的 system 行 |
| 改的代码没生效 | 忘了 `-u qa_docs` | 升级后再起服务，浏览器 Ctrl+Shift+R |
| 模板/打印报错 | LibreOffice 是否装了 | 装 LO 或配 `qa_docs.soffice_path` |
| 端口 8069 被占 | 旧 Odoo 进程没停 | `dev_stop.ps1` 再启动 |

## 7. 下一步（按优先级）

1. 桌面版「成分合规工作台」exe 的源码不在本机，HIU 编号防呆等修复同步不过去——需要源工程。
2. 把「导入资料」的历史（升级前）补录脚本（可选）。
3. ~~控制器 `api_v1.py` 仍 3000+ 行~~ → 已在 20.0.1.204.0 拆分完成（10 个文件，见 §1.2 与 `addons/qa_docs/controllers/AGENTS.md`）。下一个可动的点：`mixin_outputs.py`（804 行）与 `mixin_documents.py`（910 行）还能按「MSDS / CoA / TDS / PCT」再分。
4. 每次合并前跑全部测试（当前 168 项）；发包前更新版本号 + 重打三个包。

## 8. Git

- 分支 `main`，远端 https://github.com/bagu-ai/ERPDocumentsDepartmentModule
- 推拉如果代理没开：`git -c http.proxy= -c https.proxy= push`（本机 Clash 在 127.0.0.1:7897）
- 生产库 `erp_qc_test` 的数据不要随便清；测试用独立测试库。
