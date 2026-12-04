# CHANGELOG — erp-qc（品管 ERP · 三部门协作仓库）

## 0. 版本可追溯约定

| 项 | 约定 |
|---|---|
| 模块版本 | `addons/<module>/__manifest__.py` 的 `version`，格式 `20.0.<主>.<次>.<修订>` |
| 版本标签 | 每个版本一个 annotated tag：`qa_docs-<完整版本>`（如 `qa_docs-20.0.1.5.0`） |
| 分支 | `main` = 发布线（只合已验收版本）；`feature/*` = 工作线（日常提交） |
| 提交粒度 | 一个版本内按 `feat/fix/docs/test/chore` 分提交，版本号在最后一个提交里改 |
| 数据库快照 | 每个版本对应一份 dump 标签（见 §3）；`backups/*` 不进 git，只保留标签与 SHA-256 |
| 谁能改 | 部门模块由本部门改；共享层（`qa_base`/`platform_core`）需两人 review（见 `docs/contracts/ownership.md`） |

**追溯起点 = 20.0.1.2.0（上上个版本）**：commit `cb1cbd5`，tag `qa_docs-20.0.1.2.0`（2026-11-29）。

- 在此之前只有导入基线 `baseline-2026-11-28`（commit `fce119d`，交接包原样导入，无本部门改动）。
- 再往前的交付包（`ERP品管数据库-交接包-20261130` 等）没有 git 历史，**不补造**；需要追溯就查那份压缩包。
- 从 20.0.1.2.0 起，每个版本的代码、文档、数据库快照三者一一对应，可回滚。

## 1. 版本历史

### [20.0.1.104.0] — 2026-12-05 — 修色素成分识图 500（OCR 解释器没找到）

- 现象：上传 image.png 返回「失败：500」
- 原因：识图用的 _ocr_python 定义在控制器上，模型里 hasattr 判定不到 → interpreter=None → ValueError
- 改：模型自带 _base_ocr_python()（读系统参数 qa_docs.ocr_python；没配就探测 D:\python 下装了 rapidocr 的解释器并写回）；OCR 失败返回 JSON 错误而非 500

### [20.0.1.103.0] — 2026-12-05 — 色素成分支持拖拽/粘贴识图（OCR）

- 用户一直用拖图/粘贴识图来填色素成分，之前只有手填表单
- 新增按钮「① 拖拽识别色素成分」→ 独立页（kind=base）：拖图片或 xlsx，也可 Ctrl+V 粘贴截图，选客户版/海关版 → OCR 认出行写入基础料
- 新接口 POST /api/v1/docs/batches/<id>/base/import（file + market）；work.import_base_file() 图片走 base_ocr，xlsx 走 parse_base_sheet

### [20.0.1.102.0] — 2026-12-05 — 出 PCT 前先填色素成分（基础料）

- 用户问：不填色素成分，PCT 怎么填
- 新增头按钮「① 填写色素成分（基础料）」：自动备好客户版/海关版两条记录，打开可逐行编辑（主要成分/英文名/CAS/浓度%）
- 出 PCT 前置校验：缺哪一版基础料就报错提示先填

### [20.0.1.101.0] — 2026-12-05 — 出完 PCT/MSDS/TDS 直接打开产物列表，可「查看」「下载」

- 用户点「② 出 PCT」后只在表单里，看不到文件
- action_pct/action_msds/action_tds 跑完返回 act_window：产物列表（按步骤过滤）
- 产物列表与页签都加「查看」按钮：/qa/docs/view/artifact/<id> 转 PDF 在浏览器内看（同一缓存）
- 表单头加「查看产物文件」

### [20.0.1.100.0] — 2026-12-05 — 成分核对跑完直接进明细窗口

- 用户点「① 成分核对」只看到 tab 里两行汇总，感觉没进窗口
- action_screen 跑完返回 act_window：打开本品类的核对明细列表（客户版/海关版，点进去是逐行结论）
- 头按钮新增「查看核对明细」（已有核对记录时才显示）

### [20.0.1.99.0] — 2026-12-05 — 作业单头加「① 拖两张记录表（带出批号/日期）」

- 用户问：标识表/检测表怎么拖、批号与生产日期靠什么确定
- 新增按钮打开同一拖拽页（kind=coa），文案说明「图二带出批号/生产日期 + 出 CoA」；批号/生产日期字段加提示「由记录表自动带出」

### [20.0.1.98.0] — 2026-12-05 — 修「成分核对」前置校验用了不存在字段（Oops 弹窗）

- action_screen 里用 qa.doc.formula 的 work_id 字段查配方行 → 该模型无此字段，点按钮弹 Oops（KeyError: work_id）
- 改用 self._ensure_formulas() 判断有没有配方行

### [20.0.1.97.0] — 2026-12-05 — 「香精编号」格里填产品编号（HU-72260-2）也能认

- 现象：用户把产品编号填在香精编号格里，导入匹配不到块
- 改：若填的值去掉尾缀等于本单产品基础编号，则按产品挑块（不再当香精编号较真），并把成分表里的香精编号写回作业单

### [20.0.1.96.0] — 2026-12-05 — 成分表导入：产品认出来就收，编号以表为准

- 现象：产品认出 2 块（客户/海关）但作业单编号 HU-72260-2 与表里 SS-102398-5 对不上 → 直接报错卡死
- 改：产品匹配且只有一种香精编号时，直接采用表里的编号（并写回作业单），不再拦；多种编号才报错让人选

### [20.0.1.95.0] — 2026-12-05 — 修「成分表里找不到这一块」：香精编号被当成区块选择器

- 上传页把用户填的香精编号以 code 参数提交，后端当作成分表区块匹配键 → 「找不到这一块（任意 / HU-72260-2）」
- 改为提交 flavor_code（只写作业单）；区块选择改用 block_product/block_code
### [20.0.1.94.0] — 2026-12-05 — 先保存资料（编号）再核对

- 拖拽导入页新增「香精编号」输入，导入时一并保存；表单「资料参数」组新增「保存资料参数」按钮
- 「① 成分核对」前置校验：没导入成分表 → 提示先导入；没编号/商品名 → 提示先填香精编号并保存
- 修 PAGE_TEMPLATE 常量被误插入真实换行导致语法错误（改为从 page_template.html 整体重建）

### [20.0.1.93.0] — 2026-12-05 — 拖拽页加「已就绪」标识与文件卡片

- 拖入成功后虚线框变绿、标题显示「已就绪」，副标题显示已选文件数
- 文件显示为卡片：槽位（成分表/图一/图二）、文件名、大小、绿色 ✓、可点 × 移除
- 数量不齐时提示"还差 N 个"，「上传并执行」按钮保持禁用

### [20.0.1.92.0] — 2026-12-05 — 去掉表单里拖不进去的附件块，只保留「拖拽上传」按钮

- 表单上残留的「① 导入成分表 / ④ CoA 附件」两块（原生附件控件看着像拖拽区但实际只能点）移除
- 上传统一走头按钮「① 拖拽导入成分表」「④ 拖拽出 CoA」→ 独立拖拽页（虚线框可拖可点）

### [20.0.1.91.0] — 2026-12-05 — 拖拽上传改成独立网页（不动主界面 JS）

- 原生 many2many_binary 控件只给「添加文件」按钮，不是拖拽区；自写 OWL 控件又曾致白屏
- 新增独立上传页 GET /qa/docs/upload/batch/<id>?kind=formula|coa：整页拖拽区 + 批号/日期 + 上传并执行，完成后跳回作业单
- 作业单头按钮改为「① 拖拽导入成分表」「④ 拖拽出 CoA」（打开该页）；原附件控件保留作备用
- 页面与主界面 JS 完全隔离，出错只影响单页

### [20.0.1.90.0] — 2026-12-05 — 拖拽上传改用 Odoo 自带附件控件（修白屏）

- 1.88 自写 qa_drop_file JS 控件导致 /web 整页白屏（客户区没渲染），先回滚到 1.89（纯字段上传）
- 改用 Odoo 原生 many2many_binary 控件（自带拖拽 + 选择文件），不写任何 JS
- 新字段：import_attachment_ids / lab_attachment_ids / ident_attachment_ids；_pick_upload() 兼容附件与旧二进制字段
- 表单两块改为：成分表附件 + 批量上传区；CoA 图一/图二附件各一个上传区

### [20.0.1.88.0] — 2026-12-05 — 成分表/记录表支持拖动上传

- 新增字段控件 qa_drop_file：继承 Odoo 标准 binary 控件，加 HTML5 drag & drop（拖进来自动读文件并写字段）
- 应用：① 导入成分表（xlsx）、④ 图一/图二两张记录表
- 静态资源：static/src/js/drop_binary_field.js + static/src/xml/drop_binary_field.xml（web.assets_backend）

### [20.0.1.87.0] — 2026-12-05 — 上传改成表单就地做（不再依赖弹窗向导）

- 现象：点「① 导入成分表」没弹出向导（动作/视图服务端都正常，客户端没开窗）
- 改成就地：表单顶部两块 —— 「① 导入成分表」选 xlsx + 批号/生产日期 + 导入按钮；「④ CoA 两张记录表上传」两个文件 + 识别并出 CoA
- 新字段 import_file/import_filename/import_lot/import_date/lab_upload/ident_upload + action_import_inline/action_coa_inline
- 向导仍保留（接口路径不受影响）

### [20.0.1.86.0] — 2026-12-05 — 打印作业单改走 LibreOffice 转 PDF（无 wkhtmltopdf）

- winget 无 wkhtmltopdf 包、GitHub release 资产 404（项目已归档），本机装不了 PDF 引擎
- 新增 `GET /qa/docs/print/batch/<id>`：QWeb 渲染 HTML → LibreOffice 转 PDF → 直接返回（带资料组校验）
- 作业单表单按钮改为「打印作业单（PDF）」（object 方法 act_url）
- CoA 生成时把两张记录表原图存库（lab_image/ident_image，Odoo 20 需 BinaryBytes）；work 1 已重跑补齐
- 修复事实写入撞唯一键：qa_doc_fact_dim_uniq 不看 entity_type，按 batch 清旧值并 flush；旧 pilot 的 test/document 类事实也一并作废

### [20.0.1.85.0] — 2026-12-05 — 清理旧菜单 / SPA 下线 / 审核工作台 + 组件归属

- 资料模块菜单只留五步作业相关（批次作业/新建/成分核对/文档台账/待核汇总/CoA/审核工作台/配方与成分/禁用清单/字段注册/文档模板）；旧 pilot 菜单下线（数据保留）
- /qa/docs 旧 Vue 页面改为 303 跳转 Odoo 后台批次作业（未登录跳登录页）
- 审核工作台（§9.3）：CoA 新增 lab_image/ident_image（原图入库），并排显示「原图 + 印上去的值」，可一键打开原单逐格改
- 组件归属：platform_core/tools/preview.py（图片 data URI）、agent_core/tools/review.py（原文+表单块拼装），qa_docs 调用

### [20.0.1.84.0] — 2026-12-05 — 打印报表改为 QWeb HTML（服务器无 wkhtmltopdf）

- 1.83 的 qweb-pdf 报「Unable to find the pdf engine」：本机没装 wkhtmltopdf
- 报告类型改为 qweb-html：「打印作业单」打开排版好的页面，浏览器 Ctrl+P 可另存 PDF
- 如后续装 wkhtmltopdf（需管理员），把 report_type 改回 qweb-pdf 即可

### [20.0.1.83.0] — 2026-12-05 — 对齐《系统技术架构-v1》§9 三条硬要求

- §9.2「不能知道 URL 就能进」：JSON 接口统一校验资料组（group_docs_user/manager 或系统管理员），否则 403；产物直下路由同
- §9.2「列表默认按时间倒序」：产物 _order 改为 generated_at desc
- §9.1「打印 QWeb 报表 → PDF」：新增 paperformat + ir.actions.report + QWeb 模板（作业单：基本信息/五步/产物），表单头加「打印作业单」
- Odoo 20 适配：ir.actions.report 无 report_file 字段（已移除），改用 report_name

### [20.0.1.82.0] — 2026-12-05 — 原生视图补齐：成分核对 / 文档台账 / 待核汇总 / CoA 逐格改

- ① 成分核对：新增「成分核对」菜单（list/form，逐行禁用/疑似/不在名单里）+ 作业单表单「成分核对」页签 + 头按钮「① 成分核对」
- 文档台账：产物 list（作业单/步骤/去向/文件/大小/生成时间 + 下载按钮）
- 待核汇总：作业单 list，domain 过滤「没走完五步」的单
- ④ CoA：qa.doc.coa.value 明细模型（label/value/source），CoA 表单页签逐格编辑 →「存下（按新值重出）」
- 新增工作方法 action_screen（客户版+海关版各跑一次核对）

### [20.0.1.81.0] — 2026-12-05 — 原生视图（Odoo 标准 list/form）承接五步作业

- 按《系统技术架构-v1》§9「能用 Odoo 标准视图就不用自定义前端」：新增 资料模块 → 批次作业（list/form）+ 新建作业单
- 表单头按钮：① 导入成分表（向导）② 出 PCT ③ 出 MSDS ④ 出 CoA（两张记录表向导）⑤ 出 TDS 定论 作废
- 页签：步骤、基础料（色素）、产物文件（含「下载」按钮）、MSDS 第9部分参数
- 新增模型方法 action_new_blank / action_pct / action_msds / action_tds / action_*_wizard；产物下载走 /qa/docs/download/artifact/<id>
- 向导：qa.doc.formula.import.wizard、qa.doc.coa.wizard（TransientModel + ACL）
- Odoo 20 语法：视图用 <list>（非 tree），条件用 invisible= 表达式（非 states/attrs）

### [20.0.1.80.0] — 2026-12-04 — 修 title 快照：create 定义被后面的 create 覆盖

- qa_doc_batch 里有两个 create（我们新加的在前、原来的建步骤在后），后定义覆盖前定义 → 快照代码根本没跑
- 删掉重复 create，把快照放进真正那个 create（建步骤 + 铺基础料之后）

### [20.0.1.79.0] — 2026-12-04 — title 快照改成不依赖计算字段时序

- 1.78 在 create/write 里读 rec.name 时计算字段可能还没算出来（False）→ title 存不上
- 改成用 _batch_title() 自行拼「批次名 / 批号」，create 与 write(batch_id) 两条路都稳

### [20.0.1.78.0] — 2026-12-04 — 修 title 快照在 create 路径没生效

- 1.77 只在 write(batch_id) 里存 title；新建时直接带 batch_id 的路径（create）不会走 write → 作废仍丢名字
- 补 create 覆写：建单时若已挂批次，补存 title

### [20.0.1.77.0] — 2026-12-04 — 作废后保留单据名

- 新增 title：绑批次时把「批次 / 批号」快照下来，作废释放批次后 name 仍显示原名字（不再变“未命名作业单 #N”）
- 附带：D:\odoo20\pg服务安装.cmd —— 把 PostgreSQL 注册成 Windows 服务（需管理员运行，防再次被控制台进程连带杀掉）

### [20.0.1.76.0] — 2026-12-04 — 修事实实体键冲突（同批号两张单互相覆盖）

- 缺陷：_write_fact 用批号做 entity_key，B/2026/0002 与 B/2026/0007 都是 261126-001 → 两张单的事实混一起、互相作废
- 改为用作业单编号做键；/work-todos 的待核事实计数同步改
- 生产库已回填：batch_id=1 → 27 条、batch_id=7 → 32 条迁移到各自作业单名下

### [20.0.1.75.0] — 2026-12-04 — LibreOffice 转 PDF 打通（补 UCRT + 固定 profile）

- 本机 System32 缺 api-ms-win-crt-*（UCRT），soffice 启动报 0xC0000135：把一套 UCRT 放在 D:\odoo20\lo_ucrt，调用时塞 PATH
- 转换时固定 -env:UserInstallation=<data_dir>/qa_docs/lo_profile，避免无桌面会话建不了用户配置
- 实测：COA docx → PDF 216,021 B（Writer 导出）

### [20.0.1.74.0] — 2026-12-04 — 修 PDF 接口 500（ir.config_parameter 取参数写法）

- Odoo 20 的 ir.config_parameter 没有 get_param：改成 search([(key,=,…)]).value
- /artifacts/<id>/pdf 现在能正常返回「服务器没装 LibreOffice」的可读提示（装好后自动转）

### [20.0.1.73.0] — 2026-12-04 — 台账预览走 LibreOffice 转 PDF（整份文档 1:1）

- 新增 `GET /artifacts/<id>/pdf`：soffice --headless 转 PDF，按 sha256 缓存在 data_dir/qa_docs/pdf_cache
- office 路径可用系统参数 `qa_docs.soffice_path` 指定，默认找 Program Files 下 soffice.exe
- 前端「查看」优先走 PDF（iframe 内嵌浏览器 PDF 阅读器），转不了再退回 docx-preview 渲染
- 本机已装 LibreOffice 26.8.3（winget: TheDocumentFoundation.LibreOffice）

### [20.0.1.72.0] — 2026-12-04 — 台账预览按整份文档渲染（docx-preview / SheetJS）

- 原先只抽正文文字，看着像摘要；现在 docx 用 docx-preview 按页渲染（版式/表格/字体），xlsx 用 SheetJS 渲染成表格
- docx-preview 不渲染页眉页脚 → /preview 增加 header/footer 抽取，预览顶部单独显示「页眉：编码：…」
- 依赖新增 docx-preview 0.4.1、xlsx 0.18.5

### [20.0.1.71.0] — 2026-12-04 — 修预览 500：api_v1 漏 import io

- /artifacts/<id>/preview 报「解析失败：name 'io' is not defined」，补 import io

### [20.0.1.70.0] — 2026-12-04 — 文档台账可点开查看、可下载

- 新增 `GET /artifacts/<id>/file`：返回文件名/大小/sha256/base64，前端直接存盘下载
- 新增 `GET /artifacts/<id>/preview`：docx 抽段落与表格、xlsx 抽前 60 行，网页里直接看
- 台账每行加「查看 / 下载」，文件名也可点；预览弹窗内可再下载

### [20.0.1.69.0] — 2026-12-04 — 文档台账按 PCT/MSDS/CoA/TDS/核对表 + 客户版/海关版细分

- /artifacts 支持 step_code 与 market 过滤，并返回 by_step / by_market 计数
- 台账加类型页签（带条数）+ 去向下拉（客户版/海关版/通用，带条数）+ 作业单状态过滤

### [20.0.1.68.0] — 2026-12-04 — 工作台改为以批次作业为主（原先只看得到旧 pilot）

- 问题：工作台首页统计全是旧 pilot（文档 3 / 核对 15），看不到批次作业与五步产物，整体像「前后端对不上」
- /dashboard 新增 batches 段：作业单总数/进行中/完成/作废、产物数、未走完步骤的单数、最近 6 张单
- 工作台：统计卡改为「作业单 / 待走步骤（含产物数）」；新增「最近作业单」卡片；旧 pilot 的待核与文档列表收进「历史登记文档」

### [20.0.1.67.0] — 2026-12-04 — 待核汇总与文档台账对齐

- 问题：文档台账已有「批次产物」页签，但待核汇总只统计旧 pilot 的登记文档（qa.doc.check.summary），两者对不上
- 新增 `GET /work-todos`：还没走完五步的作业单 + 未完成步骤 + 产物数 + 待核事实数
- 待核汇总页加页签：「批次作业待核」（默认，来自五步作业）与「登记文档核对」（原内容）

### [20.0.1.66.0] — 2026-12-04 — 事实带口径（F61–F67_DOC 按客户版/海关版分开）

- _fact_doc_status(..., variant) 支持口径；PCT 客户/海关、TDS 客户/海关、MSDS 客户版/海关版各记各的
- 实测 work15 重跑 PCT：F61_DOC variant=customer、F62_DOC variant=customs，关键值 F01/F04–F07/F10/F11 同时落库

### [20.0.1.65.0] — 2026-12-04 — 五步产物自动落事实（追溯打通）

- 口径（用户选 B）：五步生成文件时把关键值写成 qa.doc.fact，台账可回答「这个值从哪来、谁确认、几版」
- 新增 `qa.doc.batch._write_fact()`：同批次同字段旧值作废、版本 +1；失败不影响出文件
- PCT：商品名/香精编号/香型/粒径/单粒重/批号/生产日期 + 文档状态（F61/F62_DOC）
- CoA：批号/生产日/签发日/外观/气味/粒径实测规格通过率/压破力实测规格通过率/单粒重实测/检测人/审核人 + 文档状态（F63_DOC）
- TDS：商品名/批号/签发日 + 文档状态（F64/F65_DOC）；MSDS：文档状态（F66/F67_DOC）

### [20.0.1.64.0] — 2026-12-04 — 禁用清单可自助导入新版本 + 产品主数据

- 新增 `POST /banlists/import`（multipart xlsx）：登记素材（sha256/大小/版本）+ 建清单版本 + 逐行入库；表头按 CAS / 中文名称 / 英文名称 / 说明 认列，无 CAS 走名称匹配
- 禁用清单页加「导入清单版本」：填名称/代码/版本/生效日，选 xlsx 即导入
- 产品主数据：4 个产品补中文名（芳香胶囊（Apple/Cherry）、Cherry胶囊、Apricot胶囊）；默认基础料补到 6 条（HU-72260-2B 借同基础编号的 HU-72260-2）

### [20.0.1.63.0] — 2026-12-04 — 主数据：模板挂附件 + 产品默认基础料自动带出

- 模板记录补齐并挂上内置 docx：coa / tds_customer / tds_customs（新建）/ pct_customer / pct_customs / msds_cn / msds_en（后两个新建，注明内置四份）
- qa.doc.base 来源新增「产品默认基础料」（default）
- 新增 `_apply_default_base()`：作业单绑定产品后，若这一版没有基础料，自动从产品默认基础料带出（客户版 + 海关版）
- 补数据：HU-72260-2 的客户版（6 行）/ 海关版（5 行）默认基础料，从 B/2026/0007 那单回填

### [20.0.1.62.0] — 2026-12-04 — ④ CoA 加「CoA 上印什么」可核表格

- 口径（用户）：像成分合规工作台那张表——记录表上那一项 / CoA 上的行 / 印上去的值 / 从哪儿来，可改可存
- 新增 `GET /coa/<id>` 返回 `rows`（25 个字段的对照 + 值 + 来源：图一/图二/推算）
- 新增 `POST /coa/<id>/values`：改过的值存回 values，并按新值重出 docx（页眉/文件名/附件/产物同步更新）
- ④ CoA 卡片底部新增可编辑表 + 「存下」按钮

### [20.0.1.61.0] — 2026-12-04 — 作废仓库 + 文档台账看批次产物

- 批次列表默认不显示作废单；状态筛选选「已作废（作废仓库）」才看这些单
- 作废不再删文档/产物（void_now 只释放批次）；旧调试单被清掉的是历史，之后的作废单会留着
- 新增 `GET /artifacts`：所有批次产物（docx/xlsx），带作业单名/状态；作废单的产物标「已作废」
- 文档台账加页签「批次产物（含作废单）」：文件名、作业单、步骤、去向、大小、生成时间

### [20.0.1.60.0] — 2026-12-04 — CoA 页眉加编码（生成与下载两条路）

- 口径（用户）：CoA 页眉也要有编码，和 PCT/TDS/MSDS 一致
- CoA 页眉是 2×2 表格（logo + 公司名），stamp 的 COA 分支复用 TDS 的「表格加一行」逻辑：`Code：COA-<编号>-<生产日期>-<批次>`
- 生成（run_for_work）与下载（export_bytes）都补 stamp

### [20.0.1.59.0] — 2026-12-04 — 基础料 CAS 号格式校验（防两段粘一起）

- 现象：MSDS 组分表里「亮蓝」的 CAS 变成 `3844-45915-67-3-9`（两个 CAS 粘一起，还折行）
- 原因：基础料那几行是人填/导入的，CAS 列被混进了下一行（苋菜红 915-67-3），保存时不校验
- 修：`parse_rows` 校验 CAS（`^\d{2,7}-\d{2}-\d$`，空着可以），格式不对直接 422 指出第几行、正确写法
- 生产库已修：work 15 两版基础料里「亮蓝」CAS 恢复 3844-45-9（苋菜红 915-67-3 单独一行）

### [20.0.1.58.0] — 2026-12-04 — MSDS 下载也印页眉编码（含制表人/日期）

- 现象：磁盘上生成的 MSDS 页眉有「编码：MSDS-…」，页面「下载 docx」拿到的没有
- 原因：下载走 `export_bytes()` 重新填表，没调 `naming.stamp()`，也没带制表人/制表日期
- 修：export_bytes 填完补 stamp + sign；与生成路径同源（header_text / file_name）

### [20.0.1.57.0] — 2026-12-04 — 修：点「填四份 MSDS」HTTP 500

- 现象：POST /batches/<id>/msds → 500，前端提示「后端处理出错（HTTP 500）」
- 原因：1.43 加「MSDS 制表日期」时把 `vals["msds_date"]` 写在了 `vals = {}` 之前 → UnboundLocalError
- 修：调整赋值顺序；日志里 UnboundLocalError 那条即为根因

### [20.0.1.56.0] — 2026-12-04 — CoA 文件名补齐生产日期与批次段

- 口径（用户）：四类导出统一为 `<类型>-<编号>-<生产日期8位>-<批次尾号>[-KH|HG][-CH|EN][-报关资料].docx`
- CoA 原来只有 `COA-<编号>-<批号>.docx`（如 COA-HU-72164-2-201026-004），改成 `COA-<编号>-20261020-004.docx`；没日期/批次的老单退回旧写法

### [20.0.1.55.0] — 2026-12-04 — 文件名/页眉也跟着「商品名或俗名」走

- 口径（用户）：第①步把「商品名或俗名」改成 HU-72260-2B，导出的文件名也要变
- 新增 `naming.doc_code_of(trade_name, fallback)`：手填了商品名就用它（取里面的编号串；没编号就把整串清成合法文件名），否则用兜底编号
- PCT / TDS / MSDS 的文件名、页眉编码都走它；CoA 文件名仍取 CoA 上的 PRODUCT CODE（那是记录表认出来的实物编号）

### [20.0.1.54.0] — 2026-12-04 — 点「填 PCT」先自动保存界面上的参数

- 现象：第①步界面上粒径/单粒重已经填了，点「填 PCT」还是报「还差：粒径 / 单粒重」，并弹出旧的填写窗口
- 原因 1：界面上的参数要手动点「保存参数」才落库，PCT 读的是库里的值
- 原因 2：PCT 报缺字段时代码会打开一个遗留的弹窗（参数已在①界面，早该删）
- 修：runPct 先把 `paramDialog.form` 存一次再出表；删掉遗留弹窗与 openParams；只留界面里的直接填写

### [20.0.1.53.0] — 2026-12-04 — 修：色素识图报「Invalid field qa.doc.ingredient.name_cn」

- 现象：填色素成分识图后弹 Invalid field qa.doc.ingredient.name_cn in condition (…, '苋菜红')
- 原因：补英文名/CAS 的兜底查询把配方行（qa.doc.ingredient）也当成分库搜，那颗模型的中文名字段是 material_name_cn
- 修：每个来源单独声明中文字段；字段不存在就跳过；英文名同样按 name_en / material_name_en 取

### [20.0.1.52.0] — 2026-12-04 — 修：点「作废」报 qa.batch 无读权限

- 现象：张展豪点作废 → AccessError「doesn't have read access to 批次 (qa.batch)」
- 原因：void_now() 读 batch.name、作业单 name 计算读 batch.name、序列化 batch 都按用户身份读批次；录入员没有 qa.batch 读权
- 修：三处都走 `batch.sudo()`（批次名只用于显示/留痕，不涉及写权限）

### [20.0.1.51.0] — 2026-12-04 — 作业单加「作废」

- 口径（用户）：碰见「这一批已经开过单了」时，得有作废按钮才能重开
- 详情页头部新增红色「作废」（已作废的隐藏），二次确认后：状态置「已作废」、批次释放（`batch_id` 清空，同批次可重新开单）、步骤重置
- 新增 `POST /batches/<id>/void` 与 `qa.doc.batch.void_now()`；原批次名/批号记进备注

### [20.0.1.50.0] — 2026-12-04 — 修：重复批次导入记录表 500 + 前端把 5xx 当成"登录过期"

- 现象：用户导入记录表/存单时看到「登录状态过期或后端刚重启」红字；日志里其实是 500（duplicate key qa_doc_batch_uniq）
- 原因 1：`_bind_draft_batch()` 找到的批次已经有作业单（同一生产批次 B/2026/0001），还去改 batch_id → 撞唯一约束 500
- 原因 2：前端把 5xx 的 HTML 错误页交给 explainNotJson，最后按未登录处理 → 误导成登录过期
- 修：绑定前查「这个批次是否已有作业单」→ 有就 422「这一批已经开过单了：<单名>」；前端 5xx 直接报「后端处理出错（HTTP 500）」不再说登录

### [20.0.1.49.0] — 2026-12-04 — 色素成分（基础料）没填不准进下一步

- 口径（用户）：色素成分不填，不能进入下一步
- 前端：点左侧步骤条切到 ②~⑤ 时检查两版基础料；没填就提示「先把色素成分填上（客户版/海关版）」并留在第①步
- 后端：`qa.doc.pct.run_for_work` 守卫——两版基础料缺任一版 → 422，不再"不填就照模板"
- 作业单返回新增 `base`：{customer: bool, customs: bool}

### [20.0.1.48.0] — 2026-12-04 — 作业单加「商品名或俗名」，可手改

- 第①步参数区新增「商品名或俗名（可改）」，默认空 = 用产品编号（HU-72165-2）
- 填了就印它：PCT 表 0「商品名或俗名」那一格取 `work.trade_name`；文件名/页眉仍用编号（免得文件名带空格/中文）
- 新增字段 `qa.doc.batch.trade_name`；POST /batches/<id>/params 可存

### [20.0.1.47.0] — 2026-12-04 — TDS 下载（重新生成那条路）也印页眉编码

- 现象：磁盘上生成的 TDS 页眉有「Code：TDS-…」，但从页面「下载 docx」拿到的文件没有
- 原因：下载走 `export_bytes()` 重新填表，这条路没调 `naming.stamp()`
- 修：export_bytes 填完页眉再加编码；stamp 的 TDS 分支在表结构特殊时退回「页眉末尾加一段」，不再悄悄失败

### [20.0.1.46.0] — 2026-12-04 — MSDS 每页页眉加「编码：MSDS-…」

- 现象：导出的 MSDS 页眉没有编码；工作台那份每页都有「编码：MSDS-HU-72260-2B-20261126-001-HG-CH」/「Code ：…-EN」
- 修：生成完用 `naming.stamp(doc, "MSDS", naming.header_text(...))` 把编码写进页眉（与 PCT/TDS 同一套 helper，section header 每页都印）

### [20.0.1.45.0] — 2026-12-04 — 同一生产批次不许开两张单

- 现象：作业单 10 识别出「201026-004 / 2026-10-20」后想改批次日期，撞唯一约束（该批次已存在 = B/2026/0001 那张单）
- 根因：空白单导入记录表时先建了个占位批次（批号 -、日期今天），识别出真批号后没检查是否已有同批次的单
- 修：`_fill_from_coa()` 识别出「同一产品 + 同一批号 + 同一生产日期」时：
  - 那条批次还没开过单 → 把本单改挂过去（不留重复批次）
  - 已经开过单 → 422「这一批已经开过单了：<作业单名>（批次/批号/生产日期）」

### [20.0.1.44.0] — 2026-12-04 — 记录表认完就显示结果，签发日期不再人填

- 拖进两张记录表后：显示缩略图 + 「胶囊检测记录表 —— 认过了；再拖一张就重认」，出完 CoA 显示「认完了，该有的都到了 —— 批号 / 签发 / 文件名」
- 删掉「签发日期」输入：CoA 的 Issue Date 取图上认到的「检测日期」（inspect_date），认不到才印今天

### [20.0.1.43.0] — 2026-12-04 — 日期只剩「MSDS 制表日期」要人填

- 口径（用户）：唯一要填的日期是 MSDS 的制表日期；生产日期/批号以两张记录表为准
- 修 `_fill_from_coa()`：批号与生产日期**一律按记录表覆盖**（之前只在空着时写，出现「批号 201026-004 + 生产日期今天」这种对不上的组合）
- 新增作业单字段 `msds_date`（MSDS 制表日期）+ ③ MSDS 卡片「制表日期」选择框；不填照今天印

### [20.0.1.42.0] — 2026-12-04 — MSDS 文件名跟 PCT/TDS 统一

- 用户口径：导出文件名要 `MSDS-HU-72260-2B-20261126-001-HG-EN-报关资料.docx` 这种，不是 `MSDS-HU-72164-2-海关版-CH.docx`
- 改用 `naming.file_stem("MSDS", 编号, 生产日期8位, 批次尾号, 客户|海关, ch|en)`：海关版自动带 `-报关资料`

### [20.0.1.41.0] — 2026-12-04 — ⑤ TDS 直接用第④步出的 CoA

- 口径（用户）：④ 已经出了 CoA，⑤ 不该再让人拖一遍
- 新增 `POST /batches/<id>/tds/from-coa`：取这张单最新 CoA 的 docx 内容直接出客户版+海关版 TDS
- ⑤ 页面：有 CoA 时显示绿色条「第④步已有 CoA：文件名」+ 按钮「用这份 CoA 出 TDS」；没 CoA 才显示拖区（客户另给的 CoA 仍可拖）

### [20.0.1.40.0] — 2026-12-04 — 修：④ CoA 提交 403（读 qa.batch 也要 sudo）

- 现象：拖两张记录表后提交 CoA → 403，前端原来误报「登录过期」；现在直接显示服务端原话
- 原因：录入员对 qa.batch **连读权限都没有**；`_fill_from_coa()` 里读 `batch.lot_no` 就 AccessError
- 修：`batch = self.batch_id.sudo()`（读和写都走 sudo）
- 附带：`@api` 包装器把 AccessError 记进 Odoo 日志；前端 403 显示真实权限报文，不再套「登录过期」

### [20.0.1.39.0] — 2026-12-04 — 香型取值修正：产品名括号里的词

- 「芳香胶囊（Apple）」这种产品名，1.38.0 推出的香型是「芳香胶囊（Apple） 香」——错
- 改成：有括号就取括号里那个词（Apple → Apple 香）；没有括号才剥「胶囊/香精/粉末/颗粒」后缀

### [20.0.1.38.0] — 2026-12-04 — 香型按产品名推、粒径/单粒重沿用上一张单

- 现象：新单第①步「香型」一直空着，粒径/单粒重也空，PCT 印不出来
- 修：新增 `_fill_spec_defaults()`：香型按产品名推（Apricot胶囊 → Apricot 香）；粒径/单粒重沿用同一产品最近一张单的值；都在字段为空时才填
- 触发点：成分表落库后、草稿单绑定批次后

### [20.0.1.37.0] — 2026-12-04 — 基础料识图后自动补英文名与 CAS

- 现象：色素成分填写认出的 4 行只有中文名和百分比，英文名/CAS 空着（图上本来就只印中文），看着像"识别不准"
- 修：`/batches/<id>/base/ocr` 认出中文名后，到 `qa.doc.additive` / `qa.doc.ingredient` 里按中文名找英文名与 CAS 号补上；对不上的在提示里说「有 N 个名字库里没对上」

### [20.0.1.36.0] — 2026-12-04 — 步骤状态跟着产物自动推进

- 现象：PCT / MSDS 文件都生成了，左侧五步栏还显示「未开始」，人以为没跑
- 修：新增 `_auto_progress()`（在 `_sync_state()` 里跑，产物入库时也会触发）
  - 有产物的步骤 → 「进行中」
  - 该有的齐了 → 「已完成」：① 两个口径核对表 / ② 客户版+海关版 PCT / ③ 四份 MSDS / ④ CoA / ⑤ 客户版+海关版 TDS
  - 只往上推，不覆盖人工点的「完成 / 跳过」

### [20.0.1.35.0] — 2026-12-04 — 修：保存参数 / CoA 回填批号日期 403（qa.batch 写权）

- 现象：点「保存参数」→ 403（前端误报登录过期）
- 原因：批号、生产日期存在生产批次（qa.batch）上，资料组·录入没有 qa.batch 写权；写作业单本身没问题
- 修：`/batches/<id>/params` 写批次字段与 `_fill_from_coa()` 回填批号/日期都走 `sudo()`（批次是系统维护的主数据）

### [20.0.1.34.0] — 2026-12-04 — 作业单参数填写窗口（PCT 报「还差…」时自动弹出）

- 第①步卡片头新增「编辑参数」按钮：香型、香精编号、粒径、单粒重、批号、生产日期都能手填/改（正常由成分表 + 两张记录表自动带出）
- PCT 报「这份 PCT 还差：香型 / 粒径 / 单粒重」时，直接弹出填写窗口，不用再找入口
- 新增 `POST /batches/<id>/params`：写作业单字段（香型/香精编号/粒径/单粒重）与批次字段（批号/生产日期）

### [20.0.1.33.0] — 2026-12-04 — 修：录入员点「确认导入」报 403（权限）

- 现象：张展豪（资料组 · 录入）确认导入成分表 → 403，前端提示「登录状态过期或后端刚重启」
- 原因：草稿单落库时要自动建产品（product.product）和生产批次（qa.batch），录入员没有这两个模型的建权 → AccessError 403；预览（dry run）不建，所以只有确认时挂
- 修：`_bind_draft_batch()` 用 `sudo()` 建产品/批次（系统按成分表补的主数据），不给用户开产品/批次写权限

### [20.0.1.32.0] — 2026-12-04 — 导入状态可见 + 防止不同产品串配方

- 作业单返回 `formulas`（客户版/海关版行数），第①步顶部显示「配方已导入：客户版 26 行 / 海关版 12 行（再拖一份就整份替换）」
- 修：已绑产品的单导入另一个产品的配方块时，原来会悄悄写成「A 产品的单 + B 产品的配方」；现在直接 422「这张单的产品是 X，您选的是 Y——不是同一个产品」
- 选配方窗口按产品合并一行（客户版/海关版一起导入）

### [20.0.1.31.0] — 2026-12-04 — 选配方窗口（编号及英文品名 / 香精编号）

- 新增 `POST /batches/<id>/formula/blocks`：把成分表里的配方块列出来（产品原文 / 香精编号 / 口径 / 行数 / 成品合计），只读
- 第①步拖成分表后：只有一块 → 直接出预览；多块（整本目录）→ 弹「选配方」窗口：按「编号及英文品名」或「香精编号」搜（如 TB-71149、Spearmint / SS-102398-5），点一行选中再导入
- 导入接口支持 `product_raw` / `code` 指定那一块，不再靠猜（`import_formula_sheet(force_product=, force_code=)`）
- 用例 106 个 0 failed / 0 error（新增：指定块时按它认产品/香精编号）

### [20.0.1.30.0] — 2026-12-04 — 两张记录表挪到第①步

- 口径（用户）：成分表 + 两张记录表都在第①步导入，除粒径/单粒重外其余信息（产品、香精编号、批号、生产日期）全部自动带出；粒径/单粒重也从图一认出来回填
- 第①步「成分表」下面新增「两张记录表」区块（图一胶囊检测记录表 / 图二标识管理记录表 + 签发日期 + 填这份 CoA），与成分表一起先导
- ④ CoA 只保留结果与下载；未生成时提示「两张记录表在第①步导入」
- `qa.doc.coa.run_for_work` 增加守卫：作业单还没有批次（成分表没导）→ 422「先在①导入成分表」
- 用例 105 个 0 failed / 0 error（新增：记录表需要批次）

### [20.0.1.29.0] — 2026-12-04 — 作业单参数不再手填：成分表 + 两张记录表自动带出

- 口径（用户）：新建作业单不要让人填批号 / 生产日期 / 香精编号 / 粒径 / 单粒重，按工作台逻辑先导入文件，这些自动就有
- 第①步参数盒改成**只读摘要**（产品 / 香精编号 / 批号 / 生产日期 / 粒径 / 单粒重），下面只留成分表拖区（含 Ctrl+V）
- 新增 `qa.doc.batch._fill_from_coa()`：CoA 跑完把记录表认出的批号、生产日期写回批次（空着或占位「-」才写），粒径取名义值（3.50±0.10mm → 3.50mm）、单粒重取规格（21.00±1.50 → 21.00±1.50mg）写回作业单（空着才写）
- 用例 104 个 0 failed / 0 error（新增 2 个：回填生效、已有值不被覆盖）

### [20.0.1.28.0] — 2026-12-04 — 成分表预览零副作用（dry run 不再建批次）

- 草稿单导入拆成 `_draft_choice()`（只读认产品/香精编号）与 `_bind_draft_batch()`（apply 时才建批次绑单）
- 修：预览也会建批次、把单绑上（复现时在单 3 上真实发生过一次，已保留该绑定）
- 用例 102 个 0 failed / 0 error（新增：dry run 不建批次不绑单）

### [20.0.1.27.0] — 2026-12-04 — 新建作业单 = 直接开一张空白五步单

- 口径（用户选 A）：点「新建作业单」不再进「开单页」，直接建一张**没有批次的草稿作业单**并进入五步界面；第①步就是把成分表拖进来
- `qa.doc.batch.batch_id` 改为可空；名字在无批次时显示「未命名作业单 #id」
- 新增 `POST /batches/blank`；`POST /batches/<id>/formula/import` 多收 `lot_no` / `production_date`
- 新增 `_bind_draft_batch()`：草稿单第一次导入成分表时，若表里只有一套配方（产品 + 香精编号）→ 自动 resolve 产品、建批次并挂上；多套 → 422「认不准用哪一套」，不猜
- 前端：批次页按钮直接开空白单并跳五步界面；第①步在无批次时显示「批号 / 生产日期 + 拖成分表」区块（带拖拽与 Ctrl+V）
- 用例 101 个 0 failed / 0 error（新增 2 个：草稿单绑定批次、多套配方拒绝）

### [20.0.1.26.0] — 2026-12-04 — 第③步接通：一次出四份 MSDS

- 新增 `qa.doc.msds`（作业单 × 客户/海关 × 中/英 四条）与 `POST /batches/<id>/msds`：组分取②基础料（未填退回模板）+ 这一版配方，分类/毒性查 ECHA（文件缓存），第 2 部分按 CLP 加和，第 9 部分六个值随请求写回作业单
- 作业单新增六列：`msds_density / msds_solubility / msds_cap_mg / msds_appearance / msds_ph / msds_maker`
- 文件落 `data/qa_docs/msds/MSDS-<编号>-<客户版|海关版>-<CH|EN>.docx`，进附件 + 登记产物（step_code=msds）+ 写第③步结论
- 前端第③步：六个输入框 + 「填四份 MSDS」+ 四份下载（显示组分行数/缺项/第 2 部分结论）
- 用例 99 个 0 failed / 0 error（新增 `tests/test_msds_model.py` 2 个：四份出齐与重导出、香型空着拦截）

### [20.0.1.25.0] — 2026-12-04 — MSDS 四份版式写入器（与工作台 0 差异）

- 新增 `services/docx_writer/msds.py`：工作台 `msds.py`（69,038 B）原样搬入，只改三处——`import yaml` 去掉（版式改为扫 `static/docx/msds/`）、hazard 引用改 `from .. import hazard`、模板/象形图目录改到模块 `static`
- 覆盖第 1 部分（其他名称按商品名）、第 2 部分（按判定重排 CLP 表 + 象形图/信号词/H 码/预防-响应-处置 P 码）、第 3 部分（逐行组分表）、第 9 部分（密度/溶解度/单粒胶囊重/外观/pH/气味）、第 11/12 部分（毒性/生态，ECHA 卷宗优先、库补缺）、第 16 部分（制表人/日期）
- 等价性验证：工作台 `msds.py` 与移植版喂**同一套输入**（5 行组分 + 同一份 tox + 同一 hazard 结果 + 物理常数 + 标识 + 签署）→ 输出 **段落 0 差异（34/34）/ 表格行 0 差异（17 张表）**
- 新增 `toxlib.merge_records()`：合成 msds 要的 `{cas: {oral_ch, oral_en, …}}`（ECHA 优先、毒理库补缺，中英各一套）
- 用例 97 个 0 failed / 0 error（新增 `tests/test_msds_writer.py` 2 个：四份版式都在、填一份客户版中文并校验第 1/2/3/11 部分）
- 下一步：`qa.doc.msds` 模型 + `POST /batches/<id>/msds`（一次出四份）+ 第③步前端（密度/溶解度/单粒胶囊重/外观/pH/制表人 输入框 + 下载）

### [20.0.1.24.0] — 2026-12-04 — MSDS 第 2 部分判定引擎（CLP 加和）

- 新增 `services/hazard.py`：工作台 `hazard.py` 原样搬入（37,007 B，纯 stdlib）——CLP 附件一加和规则、SCL 按危类卡（harmonized/all/off）、M 因子、象形图/信号词/预防-响应-处置 P 码、H 码中英文字
- 验证：用 HU-72164-2 客户版配方（13 行、成品占比）同时跑工作台与移植版，**verdicts / H 码 / 象形图 / 信号词 / P 码 / notes / 中英 summary 逐项一致**（皮肤刺激2 + 皮肤致敏1 + 眼损伤1，GHS05+GHS07，信号词 danger）
- 用例 95 个 0 failed / 0 error（新增 `tests/test_hazard.py` 4 个：完整配方快照、SCL 只卡挂的那一类、CLP 解析与 M 因子、未分类）
- 下一步：`msds.py` 四份填表（客户/海关 × 中/英），先客户版中文对照金标 `HU-72164-2 MSDS CH.docx`

### [20.0.1.23.0] — 2026-12-04 — MSDS 数据口径：ECHA 优先、毒理库补缺

- 口径（用户）：**先查 ECHA 卷宗，没有的再用毒理库补；客户版/海关版、中/英四份都同一套规则**（不再沿用工作台「海关版以库为准、客户版以 ECHA 为准」的分裂做法）
- `services/echa.py` 增 `toxicity(cas)`：移植工作台 `tox.py`——CAS→物质号→卷宗→目录→章节 HTML，读第 7.2.1/7.2.2/7.2.3（经口/吸入/经皮）与第 6.1.1/6.1.3/6.1.5（鱼/甲壳/藻）+ 5.2.1 生物降解；单位折算 g/kg→mg/kg、种属中英写法、无数据写法照原样
- 新增 `services/toxlib.py`：毒理库加载（62 条 CAS）与 `merge` / `merge_all`（ECHA 先、库补缺、中英各一套）
- 与工作台自己的 ECHA 缓存逐项比对：分类 EC/`clp_en`/SCL 全同；毒性六项除 1 处（乙酸异戊酯吸入，我们多印了种属「猫」）外全同
- 用例 91 个 0 failed / 0 error（新增 `tests/test_toxlib.py` 6 个）
- 运维：生产 Odoo 改独立进程启动；升级只杀 odoo-bin 的 python，避免 `schtasks /End` 连 PostgreSQL 一起停（当天触发过一次 PG 崩溃恢复，数据无损）

### [20.0.1.22.0] — 2026-12-04 — MSDS 数据源：ECHA 客户端 + 毒理库 + 四份版式

- 新增 `services/echa.py`：照工作台 `msds.py` 的 ECHA 部分移植——CAS → 物质号 → 统一分类（CLP 附件六）+ 标定业界分类（并集）、SCL、M 因子；500 重试 2/4/6/8 秒、403 直接报错（不把「连不上」当「未分类」）
- 新增 `scripts/check_echa.py`：连通性自检（默认查 4940-11-8 / 78-70-6 / 9002-18-0）
- 版式入仓：`static/docx/msds/` 四份（客户/海关 × 中/英）+ GHS05/06/07/08/09 象形图
- 毒理库入仓：`data-samples/组分毒性库.csv`（62 条 CAS、六格：经口/经皮/吸入/鱼/甲壳/藻）
- 实测（用户给的网址 chem.echa.europa.eu）：生产配方 16 个 CAS **16/16 拿到 EC 号**；例：芳樟醇 201-134-4、SCL「30.0 % ≤ C < 100.0 %」、分类 皮肤刺激2/眼刺激2/皮肤致敏1B；乙基麦芽酚 225-582-5、急性毒性4(经口)H302
- 说明：这一步只备数据源与版式，**MSDS 的 4 份生成还没接**（下一步：`tox.py` 卷宗第 11/12 章 → `hazard.py` 分类汇总 → `msds.py` 四份填表）

### [20.0.1.21.0] — 2026-12-04 — CoA 两处修正（上传覆盖 / 图放反）

- 修：`_save_upload` 的临时文件名用 `Datetime.now()` 拼毫秒，而 Odoo 的 `Datetime.now()` 微秒恒为 0 —— 同一秒里连传两张（CoA 正好一次两张）会落到同一个文件名上，后一张把前一张顶掉，表现为「图一认出来的是标识管理记录表」
- 改：文件名改用 `uuid4().hex`；上传时记一条日志（字段名 / 原始文件名 / 大小 / sha 前 12 位），以后同类问题一眼能看出来
- 加：两张记录表放反时自动换回来；真认错时错误信息带上文件名与「这张认出来的是哪张表」

### [20.0.1.20.0] — 2026-12-04 — 第④步 CoA（两张记录表 → 一份英文 CoA）

- 新增 `services/coa_ocr.py`：移植工作台 `coa_ocr.py`（两张记录表按标签找值、模糊对标签、生产日期左右两行找、颜色中英对照、压陷量规格随粒径）
- 新增 `services/docx_writer/coa.py`：移植工作台 `coa.py`（模板 25 处替换、日期/有效期、规格列一格两用、署名英文名）
- `base_ocr.py` 增加 `--tokens` CLI 与 `read_tokens_external/read_tokens_any`（CoA 要字块坐标，不是成分表那套行）
- 新增 `qa.doc.coa` 与 `POST /batches/<id>/coa`（multipart：lab / ident / issue）；前端第④步两个拖图区 + 填 CoA + 下载 + 缺项显示
- 校验：两图放反、编号与作业单不是同一串（按基础编号）、香型空着，都直接拦
- 用工作台样例两张记录表跑：与 `HU-72164-2 Certificate of Analyse.docx` **段落 0 差异 / 表格行 0 差异 / 缺字段 []**
- 用例 85 个 0 failed / 0 error（新增 `tests/test_coa.py` 4 个：字块识别、两图合并与数值换算、填模板逐格、缺项上报）

### [20.0.1.19.0] — 2026-12-04 — 第⑤步 TDS（客户版 / 海关版）搬进 ERP

- 新增 `services/docx_writer/tds.py`：移植工作台 `tds.py`（读 CoA 的编号/批号/描述/质检/签发日；填标题、LOT NUMBER、表头 Name/PRODUCT number、质检行按项目名对、六段说明里的香型、Product ingredients 组分、页眉 Date）
- 新增 `qa.doc.tds`：一份作业单 × 版本一条，存组分/质检/页眉日期/文件/附件，产物登记到第⑤步
- 新增 `POST /batches/<id>/tds`（上传 CoA docx）、`GET /tds/<id>`、`GET /tds/<id>/export`；前端第⑤步是「把 CoA 拖进来」+ 下载
- 组分的来路：第②步基础料（没填就用模板那几行）+ 这一版配方；基础料与配方合计必须接近 100%，否则提醒
- 编号核对：作业单编号与 CoA 上的 PRODUCT CODE 必须同一串（带 A/B/C 后缀按基础编号认），对不上直接拦
- 与工作台真产物比对：段落 0 差异、表格 0 差异、页眉只多我们加的 `Code：TDS-…` 那一行（工作台流水线也加，那两份输出是先存下来没盖章的）
- 用例 81 个 0 failed / 0 error（新增 `tests/test_tds.py` 3 个：两版填出与合计、编号不一致拦截、香型空着拦截）

### [20.0.1.18.0] — 2026-12-04 — 新建作业单进入「全屏五步流程」，走完才能定论

- 口径（用户）：新建作业单应当打开一个和成分合规工作台一模一样的空白界面，一整套流程走完才能定论
- 新增路由 `/qa/docs/batches/<id>/flow`（同一 BatchView 的 flow 模式）：隐藏列表与统计，左栏五步竖排（状态/结论/产物数）、右栏当前步，底部 上一步 / 完成本步并继续 / 下一步，顶部 返回列表 + 进度 + **定论**
- 新建/认领成功后直接跳进流程界面，从第①步开始（空白状态，不动别人的数据）
- 新增 `POST /batches/<id>/conclude` 与 `qa.doc.batch.conclude()`：五步全部完成或跳过才允许收口，少哪几步就报哪几步（不替人跳过）
- 用例 78 个 0 failed / 0 error（新增 `tests/test_conclude.py` 3 个：未走完被拦、全部完成、跳过算完成）

### [20.0.1.17.0] — 2026-12-04 — 开作业单改成「从批次认领」，不再手打产品/批号/日期

- 口径（用户）：批次是上游建的，产品 / 批号 / 生产日期都在批次上；作业单只是资料部的作业过程，**不该让人再录一遍**
- 新增 `qa.doc.batch.pending_batches()` 与 `GET /pending-batches`：列出还没开作业单的胶囊批次（批号/产品/日期，可搜索）
- `POST /batches` 支持 `batch_id` 认领：只建作业单；该批次已有作业单仍报 422；手工建批次（`product_text`）保留为次要入口
- 前端「新建批次作业单」默认页签 = **从已有批次开单**（表格点一行 → 认领开单）；「批次还没进 ERP：手工建」收成第二个页签
- 用例 75 个 0 failed / 0 error（新增 `tests/test_pending_batch.py` 3 个：胶囊批次待开单、开单后消失、非胶囊批次不列）

### [20.0.1.16.0] — 2026-12-04 — 编号后缀口径：HU-72260-2B 按 HU-72260-2 认

- 口径（用户明确）：`HU-72260-2B` 是 `HU-72260-2` 的另一批生产，成分与 `HU-72260-2` 完全一致；因此凡是「对编号」的地方，尾部 A/B/C/D 一律削掉按基础编号比
- 新增 `naming.base_code()`（`HHU-72260-2B` → `HU-72260-2`；`TB-71149`、`SS-102203-4` 这种不是后缀的不动）
- 建单产品字段改名「产品名」、占位改 `如 HU-72260-2B`；只填一串编号时，产品名与编号都用这串（不再拼「编号 + 品名」）
- 成分表导入的产品匹配改成按基础编号：作业单产品 `HU-72260-2B` 能对上成分表里的 `HU-72260-2` 那一块
- `_ensure_formulas()`：本产品没配方时，向「同一基础编号」的兄弟产品借配方（**借来的不回填作业单字段**，作业单自己的配方仍要人确认）
- 用例 72 个 0 failed / 0 error（新增 `tests/test_suffix_code.py` 5 个：base_code 削后缀与不误削、只填编号建产品名、兄弟产品借配方；test_formula_import 加 1 个：带后缀产品匹配基础块）

### [20.0.1.15.0] — 2026-12-04 — 建作业单的产品改由操作人员手填

- 前端「新建批次作业单」的产品字段：下拉选择 → **手填「编号 品名」**（`el-autocomplete`：填的时候给已有产品建议，点一下可复用；也可以直接填库里没有的）
- 后端 `qa.doc.batch.resolve_product()`：先按 `default_code =ilike` 找、再按品名找，都没有才 `product.product` 建一个；多重空格/全角空格归一化，不会建出重复产品；空值报错
- `POST /batches` 接受 `product_text`（`product_id` 仍兼容）；返回增加 `product_created`，前端据此提醒「库里原来没有，已新建」
- 产品主数据仍属共享层（`product.product`），资料部只建单子、按需建产品
- 用例 68 个 0 failed / 0 error（新增 `tests/test_batch_product.py` 6 个：按编号命中、按品名命中、多空格不重复、带编号新建、不带编号新建、空值拒绝）

### [20.0.1.14.0] — 2026-12-04 — 产品默认基础料（色素）：新建作业单自动带出

- 新增 `qa.doc.base.default` / `.line`：一个产品一个口径一份默认基础料，建作业单时**复制**成 `qa.doc.base` 快照（note 记「按产品默认值带出」）——复制不是引用，改默认值不动历史单，批次能复现当年印的是什么
- `qa.doc.batch.create()` 里自动带出；`qa.doc.base.diff_from_default()` 比「这一批 vs 默认值」，填 PCT 时把差异写进 warnings（只提示，不拦）
- 接口：`GET /batches/<id>/base` 增加 `default` 与 `diff_from_default[]`；新增 `POST /batches/<id>/base/promote`（把这一单这一份存成默认值）
- 前端「色素成分填写」窗口：显示产品默认值、差异逐条提示、新增「存为产品默认值」按钮
- 回填脚本 `scripts/promote_base_to_default.py`（只补没有默认值的，已有默认值不动）
- 前端入口整改（同日修订，仅前端、不需升级模块）：工作台加「常用入口」卡（批次作业/配方成分/禁用清单/文档台账/录入事实）；批次作业页在作业单抬头直接放「导入成分表 / 色素成分填写 / 填 PCT」三个按钮，不用滚到下面找
- 生产库实测：回填 2 份（HU-72164-2 客户 5 行/10.0%、海关 4 行/10.0%），作业单 1 的 `diff_from_default` 0 条、重填 PCT 41,397 B / 41,009 B 且 `warnings=[]`；用例 62 个 0 failed / 0 error（新增 `tests/test_base_default.py` 4 个）

### [20.0.1.13.0] — 2026-12-04 — 添加剂名录（YQ 52/53—2015）+ 按名录补 CAS

- 新增 `qa.doc.additive.list` / `qa.doc.additive`：把两份中国烟草总公司企业标准的「附录 A」搬进库
  - YQ 52—2015 烟草制品许可使用的添加剂名单：**797 条**（附录 A.1，序号 1..797）
  - YQ 53—2015 烟草制品临时许可使用的添加剂名单：**184 条**（表 A.1 178 条 + 表 A.2 关注物质 6 条）
  - 合计 981 条；有 CAS 892 条，本来就没有 CAS 的 89 条（天然提取物/混合物，格子里写「－」），CAS 校验位对不上 17 条（原样存 `cas_raw`，`cas_ok=false`，不参与自动填）
- 解析脚本 `scripts/parse_yq_additives.py`（PDF 文本层 → `data-samples/additives/*.json`，可重跑换版）+ 导入脚本 `scripts/import_additives.py`（幂等，整份替换条目）
- 新增 `qa.doc.additive.cas_for()`：**只做确定性匹配**（名录里一格写多个别名时按「；、/」拆开逐个比，**不按 ASCII 逗号拆**——「D,L-薄荷醇」不是「L-薄荷醇」，拆错就会填出别的物质的 CAS）；`suggest()` 只给人看候选，不自动填
- 新增 `POST /batches/<id>/formula/fill-cas`：配方行缺 CAS 的按名录补，默认预览、`apply=1` 才写；查不到的连候选一起返回
- 实测（生产库 erp_qc_test，导入后抽查）：2-甲基丁酸乙酯 → 7452-79-1、叶醇 → 928-96-1（名录里写作「顺式-3-己烯-1-醇；叶醇」）、乙酸异戊酯 → 123-92-2、留兰香油 → 8008-79-5；L-薄荷醇、辛癸酸甘油酯**不自动填**（名录里只有 D,L-薄荷醇 / 辛癸酸甘油三酯，不是同一物质）
- 测试 58 个用例 **0 failed / 0 error**（新增 `tests/test_additive.py` 5 个：别名匹配、异构体不许混淆、坏校验位不参与自动填、干跑/落库）

### [20.0.1.12.0] — 2026-12-04 — 成分表导入（配方行的来路）

- 新增 `services/formula_sheet.py`：读调香师的成分表（汇总 / 成分明细 / 最终三张表），移植工作台 `ingredients.py` 的块状读取——编号与香精编号只在块首行（要前填充）、列按表头名定位、最终表两列「成分比例」（第一列成品占比）、碰到「合计」停
- 新增 `qa.doc.batch.import_formula_sheet()` 与 `POST /batches/<id>/formula/import`（multipart）：默认只预览，`apply=1` 落库；客户版 / 海关版各一套，整份替换，`kind` 沿用（载体 MCT 不会被冲回 aroma）；块上没写客户/海关就报错让人补，不猜
- 前端批次页第①栏新增「导入成分表」按钮：选文件 → 预览（各版本行数 / 成品合计 / 缺项 / 新建还是替换）→ 确认导入
- 实测：真实成分表（`成分表-20261113.xlsx` 594,131 B）解析出 459 个配方块 / 3,989 行；作业单 1 取到客户版 10 行、海关版 7 行（成品合计都 90.0%、原料 100.0%），导入后重填 PCT 与工作台真产物**逐格 0 差异**

### [20.0.1.11.0] — 2026-12-04 — 基础料（色素）成分 + 图片识别

- 新增 `qa.doc.base` / `qa.doc.base.line`：一份表单一份基础料（客户版 / 海关版各一份），没有记录 = 照模板；填 PCT 时替掉模板里那几行
- 新增 `services/base_ocr.py`：移植工作台 `src/ocr.py`（PP-OCR / rapidocr，离线、模型随包），一张截图 → 几行「名字 + 百分比」；同一份文件两种跑法（Odoo 的 Python 有 rapidocr 就就地跑，没有就换解释器跑），解释器自动探测并写进系统参数 `qa_docs.ocr_python`
- 新增 5 个接口：`GET/POST /batches/<id>/base`、`DELETE /batches/<id>/base/<market>`、`POST /batches/<id>/base/ocr`、`POST /batches/<id>/base/excel`（Excel 按表头认列，读到「合计」停）
- 前端批次页第②栏新增「色素成分填写」窗口：上传图片识别 / 导入 Excel / 把模板那几行摆进来 / 手改 / 恢复照模板，合计不等于 10% 会标红
- 实测：样例截图认出 4 行、3,293 ms（琼脂 6.233 / 洁冷胶 3.681 / 亮蓝 0.016 / 卡拉胶 0.5，口径「客户」）；Excel 3 行带英文与 CAS

### [20.0.1.10.0] — 2026-12-04 — ② PCT（产品成分分析表）在 ERP 里直接出

- 新增 `services/docx_writer/`（`cells.py` 逐格写入保住格式、`naming.py` 英文名/文件名/页眉编码、`pct.py` 填表）：移植工作台 `fill_form.py`，两处判断原样照搬——浓度直接取配方「成品 %」不重算、基础料照模板（行从样式行 clone，字体/行高/底纹跟着走）
- 新增 `qa.doc.pct` / `qa.doc.pct.line` 与 3 个接口：`POST /batches/<id>/pct`、`GET /pct/<id>`、`GET /pct/<id>/export`；docx 在 Odoo 进程内用 python-docx 生成，进 `ir.attachment` 并登记产物
- 版式用工作台那两份 docx 的**字节副本**（`static/docx/pct_customer.docx` / `pct_customs.docx`）；文件名与页眉 `PCT-<产品编号>-<生产日期>-<批次>-KH|HG`（海关版文件名另带「-报关资料」）；表里「商品名或俗名」与页眉同一串，香型末尾的「香」不跟空格
- 实测：作业单 1 客户版 41,318 B / 海关版 40,978 B，合计都 100%；与工作台真产物逐格比对 **0 差异**

### [20.0.1.9.0] — 2026-12-03 — ① 成分表与核对（配方成分 × 禁用清单）

- 新增 `qa.doc.screen` / `qa.doc.screen.line`：按口径（客户版核 RU+RU92、海关版核 CN）逐行判定「禁用 / 疑似 / 不在名单」，缺 CAS 的行单独标出
- 新增接口 `POST /batches/<id>/screen`、`GET /screens/<id>`、`GET /screens/<id>/export`；核对表 xlsx 由 `services/screen_xlsx.py` 生成并登记产物
- 实测：作业单 1 客户版成分 10 行、命中 3 行（乙酸异戊酯 / 乙酸己酯 / 留兰香油）

### [20.0.1.8.0] — 2026-12-03 — 批次作业（五步流水线骨架）

- 新增 `qa.doc.batch` / `.step` / `.artifact`：一个批次一张作业单，固定五步（① 核对 / ② PCT / ③ MSDS / ④ CoA / ⑤ TDS），每步留结论与产物登记
- 新增接口 `GET/POST /batches`、`GET /batches/<id>`、`POST /batches/<id>/steps/<code>`、`POST /batches/<id>/artifacts`
- 前端新增「批次作业」页（第 10 页）

### [20.0.1.7.0] — 2026-12-03 — JSON API 与资料部前端（SPA）

- 新增 `controllers/api_v1.py`（`/api/v1/docs/*`，统一 `{ok,data}/{ok,error}` 包装、Odoo 原生会话认证、权限走 ORM）
- 新增 `web/docs-web`（Vue 3 + Vite + Element Plus）与构建产物 `addons/qa_docs/static/docs-web`；页面壳 `/qa/docs`
- 契约 `docs/contracts/module-api.md` 起版

> **提交粒度说明**：20.0.1.7.0–20.0.1.13.0 是在同一条工作线上连续做出来的，期间仓库停在 20.0.1.6.0 未提交（工作树里累积）。本次按「版本记录 / 代码 / 构建产物 + 文档 / 契约补记」拆成 5 个提交，并打 `qa_docs-20.0.1.13.0` 一个版本标签；**逐版变更以上表为准**，从 20.0.1.14.0 起恢复「一版一提交 + 一 tag」的约定。

### [20.0.1.6.0] — 2026-12-03 — 商品入口：从产品表单进入事实录入

- 继承 `product.template` 表单：新增「资料事实」智能按钮（仅 `qa_docs.group_docs_user` 可见），显示该商品的事实条数，点击进入该商品的事实列表（`domain=[('product_id.product_tmpl_id','=',id)]`）
- 单变体商品自动带 `default_product_id`；`default_entity_key` 取商品编码，无编码退回商品名；**不预填任何事实值**——口径见 `docs/contracts/events.md` §3.2（值必须真实测算后由使用者录入，商品名由使用者选定）
- 新增动作 `action_qa_doc_fact_entry`（事实录入）与菜单项「事实录入」；事实搜索新增「商品 / 批次」分组
- 非资料组用户（其他部门）在产品页看到的计数恒为 0、点入口被 `AccessError` 拒绝，不会抛权限栈
- 测试 27 个用例（新增 `tests/test_entry.py` 3 个）**0 failed / 0 error**；`qa_docs` 版本 20.0.1.6.0，tag `qa_docs-20.0.1.6.0`

### [20.0.1.5.0] — 2026-12-03 — 前端补全：资料部页面全量可用

- **视图 39 个**（14 list / 11 form / 14 search）：新增 `qa.doc.template`、`qa.doc.rule`、`qa.doc.projection`、`qa.doc.rule.run` 的表单；14 个模型全部具备列表 + 搜索（分组/过滤）。`qa.doc.banlist.line`、`qa.doc.source.slice` 目前只有列表（在父表单内联维护），未做独立表单
- **菜单 14 项**：新增 禁用清单行、来源切片、规则执行、模板版本
- **动作 14 个** `act_window`
- **契约**：新增 `docs/contracts/events.md`（6 个事件的 payload 目录、投递与幂等机制、资料部订阅口径）与 `docs/contracts/ownership.md`（责任矩阵、前端口径 = Odoo 原生视图、不用 SPA）
- **工具**：`scripts/check_cross_module.py`（三部门边界检查）、`scripts/check_events.py`（事件目录检查）、`scripts/run_integration_tests.ps1`
- **测试模块** `addons/qa_integration`（联调用，**不装生产库**）
- 校验：`qa_docs` 24 个用例 0 failed / 0 error；`check_naming.py` 0 错 0 警；`check_cross_module.py` 通过；`check_events.py` 2 used / 6 catalog / 0 missing

### [20.0.1.4.0] — 2026-11-30 — 版本化禁用清单（RU / CN）

- 新增 `qa.doc.banlist` / `qa.doc.banlist.line`：按 `(list_code, version_label)` 多版本并存，保留来源 SHA-256
- 匹配策略 **CAS 优先、名称兜底**；命中结果在签发时给出拦截理由
- 导入脚本 `scripts/import_banlists.py`（幂等、带校验和）+ 样本 `data-samples/banlists/*.xlsx`
- 新增测试 `tests/test_banlist.py`

### [20.0.1.3.0] — 2026-11-30 — 可配置签署人 + 壳式配方

- 文档签发人可每次选择或手填，并留痕（不再写死）
- 配方引入 `formula_type`（`aroma` / `shell` / `mixed`），壳式配方与香精配方分开表达
- 新增测试 `tests/test_formula.py`

### [20.0.1.2.0] — 2026-11-29 — 结构收口 + 字段注册表（追溯起点）

- 字段注册表 `qa.doc.field`：136 个字段入库（`data/qa_doc_field_data.xml`），事实与投影写入时校验未注册字段
- 判定汇总 SQL 视图 `qa.doc.check.summary`（每份文档的总数/已测/合格/不合格/待核）
- 文档版本链（`revision` / `supersedes_id` / 作废）与签发门禁收口
- 新增测试 `tests/test_fact_document.py`；新增扩展手册 `docs/qa-docs-extension-playbook.md`

## 2. 未单独发版的中间提交（同属上面的版本区间，列出便于回溯）

| commit | 日期 | 内容 |
|---|---|---|
| `99c2a71` | 2026-11-29 | 试点数据导入快照 HU-72164-2 / 201026-004（tag `pilot-hu72164-2-20261129`） |
| `fb0f856` | 2026-11-29 | 测试与试点数据隔离 |
| `2b7a232` … `96675ba` | 2026-11-29 | 数据库快照/恢复脚本与 VS Code 任务（tag `db-backup-tools-20261129`） |
| `5438f64` | 2026-12-03 | 契约补齐：`docs/contracts/module-api.md`（16 个服务方法逐条核对）、`permissions.md`（`ir.access` 权限矩阵）、`events.md` §3 订阅口径 |
| `1e4a4d0` | 2026-12-03 | `events.md` §3.2 定论：`qa.test.completed` 不自动落事实（值由使用者测算后录入），对应前端待办 |

## 3. 数据库快照与版本的对应

| 版本 | 数据库标签 | commit |
|---|---|---|
| 20.0.1.3.0 | `db-snapshot-20261129-pilot-r5` | `2f160dd` |
| 20.0.1.4.0 | `db-snapshot-20261130-banlists-r6` | `e3a802b` |
| 20.0.1.5.0 | `20261203_handoff_docs`（资料部单部门库）/ `20261203_handoff_all_depts`（三部门合并库） | 见本版本 tag |
| 20.0.1.11.0 | `erp_qc_test ` 升级前转储`（scratch） | 见本版本 tag |
| 20.0.1.12.0 | `D:\odoo20\wb_scratch\erp_qc_test_pre_20_0_1_12.dump`（3,331,880 B，sha256 `d22cc50d…27d5`） | 见本版本 tag |
| 20.0.1.13.0 | `D:\odoo20\wb_scratch\erp_qc_test_pre_20_0_1_13.dump`（3,330,831 B，sha256 `a90bebad…3dbe`） | 见本版本 tag |

dump 文件在 `backups/`（`.gitignore` 排除，只留标签与 SHA-256），恢复用 `scripts/db_restore.ps1`。

## 4. 怎么用（常用命令）

```powershell
cd D:\\odoo20\\erp-qc
git log --oneline --decorate        # 看版本线，tag 会直接标在提交旁
git tag -n1                          # 列版本标签与说明
git show qa_docs-20.0.1.4.0          # 看某个版本改了什么
git diff qa_docs-20.0.1.4.0..main    # 两个版本之间的差异
```
