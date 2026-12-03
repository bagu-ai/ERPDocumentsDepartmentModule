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

dump 文件在 `backups/`（`.gitignore` 排除，只留标签与 SHA-256），恢复用 `scripts/db_restore.ps1`。

## 4. 怎么用（常用命令）

```powershell
cd D:\\odoo20\\erp-qc
git log --oneline --decorate        # 看版本线，tag 会直接标在提交旁
git tag -n1                          # 列版本标签与说明
git show qa_docs-20.0.1.4.0          # 看某个版本改了什么
git diff qa_docs-20.0.1.4.0..main    # 两个版本之间的差异
```
