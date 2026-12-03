# qa_docs 交接说明（资料部，2026-12-03）

> 接手资料部开发时先读本文件，再读 `AGENTS.md` 与 `docs/qa-docs-extension-playbook.md`。

## 1. 模块定位

品管资料：把来源文件变成**事实**，事实经**规则/模板/投影**生成**文档**，支持判定、签发、重发、作废与回查。
负责人：资料部。只维护 `qa_doc_*` 表；依赖 `qa_base`、`platform_core`，**不得依赖** `qa_flavor` / `qa_capsule`。

- 版本：20.0.1.5.0（`__manifest__.py`）
- 依赖：`qa_base`
- 数据：`data/qa_doc_field_data.xml`（136 个字段注册）、`security/`（资料组权限）
- 无 controllers、无 migrations：需要 HTTP 接口或加列时自行新建目录并写迁移

## 2. 模型一览（12 个）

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

## 3. 已有能力

- 字段注册校验：未注册的 `field_code` 在事实/投影写入时被拒绝。
- 事实唯一性：`(entity_type, entity_key, field_code, variant)` 非作废唯一；作废后释放键。
- 文档版本：`revision` 递增、`supersedes_id` 链、作废；重发生成新草稿。
- 签发门禁：存在 `fail` / `pending` / 技术失败的判定，或未审批的 `na` 项时禁止签发；签发人可每次选择或手填并留痕。
- 判定汇总：`qa.doc.check.summary` 直接给前端“待核/覆盖”视图用。
- 禁用清单：按版本导入，CAS 优先/名称兜底；导入脚本 `scripts/import_banlists.py`（幂等，带校验和）。
- 配方：客户版/海关版分别成行，成品% 与香精内% 都落库。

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
# 只跑资料部测试（24 个用例，最近一次 0 failed / 0 error）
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
| 客户版/海关版 | `qa.doc.formula/ingredient` + `variant` | 新 variant 要 |
| 一条规则 | `qa.doc.rule` + 规则函数 | 是 |
| 一类来源 | `qa.doc.source.kind` + 导入适配器 | 新 kind 要 |
| 禁用清单新版本 | `scripts/import_banlists.py` + `qa.doc.banlist` | 否 |

## 7. 已知缺口 / 下一步

1. `doc_type`、`variant`、`source.kind`、产品别名 `system` 仍是 Selection——新增值要改代码；目标改成字典表/`Many2one`。
2. 没有 `controllers/`：如果要做外部接口，按 `/api/v1/docs/...` 前缀新建，并先写契约。
3. 没有 `migrations/`：从 20.0.1.5.0 起加列/改约束时新建，并写升级 + 回滚步骤。
4. `docs/contracts/events.md` 已就位；`module-api.md`、`permissions.md` 仍缺，跨模块前先补。
5. 前端 39 个视图集中在 `views/qa_doc_views.xml`（43 KB），复杂交互再拆 `static/`。

## 8. 边界（必须遵守）

- 只改 `qa_docs`；共享层（`qa_base` / `platform_core`）改动需 2 人 review。
- 需要香精/胶囊数据时，只用 `qa_base` 共享事实或对方公开只读服务（`get_*` / `ledger_*`），禁止 import 或直查对方表。
- 不把 `qa_integration` 或任何测试模块装进生产库。
- 生产/验收保持单库多模块。
