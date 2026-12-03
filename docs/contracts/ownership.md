# 模块责任与协作契约（2026-12-01）

> 分工调整：三人各负责一个部门的**数据库 + 前端 + 后端**；共享层由三人共同维护。
> 修改本文件前先读根目录 AGENTS.md；本文件与 `addons/*/AGENTS.md` 冲突时，以本文件为准。

## 0. 已确认决策（2026-12-01）

| 决策 | 结论 |
|---|---|
| 前端形态 | **Odoo 原生**：`views/*.xml` + `web.assets_backend`，不做独立 SPA |
| 共享层 | `platform_core` / `qa_base` / `agent_core` 三人共同评审，**2 人批准** |
| 数据库 | **单库多模块**：生产/验收 1 个库，开发每人 1 个库 |
| 跨部门数据 | `qa_base` 共享事实 + 对方公开服务 + `plat.event` |


## 1. 责任矩阵

| 模块 | 负责人 | 业务范围 | 自有表前缀 | 前端/后端范围 |
|---|---|---|---|---|
| `qa_docs` | 你（资料部） | 资料：字段注册/事实/规则/投影/文档/禁用清单 | `qa_doc_*` | 本模块 views、static、controllers |
| `qa_flavor` | 队友 A（香精部） | 来源版本/物料/批次登记/来料报检/标样/厂家报告 | `qa_fla_*` | 本模块 views、static、controllers |
| `qa_capsule` | 队友 B（胶囊部） | 建批/物理指标/仪器图/判定/留样/台账 | `qa_cap_*` | 本模块 views、static、controllers |
| `platform_core` | 共享层（三人） | 部门/字典/溯源/事件 outbox/账号/菜单外壳 | `plat_*` | 共享 UI 外壳、公共组件、根菜单 |
| `qa_base` | 共享层（三人） | 批次/规格/检验/判定/取样（跨部门共享事实） | `qa_*`（base） | 共享看板、公共视图 |
| `agent_core` | 共享层（三人） | AI 会话/待确认操作/执行日志 | `agent_*` | 聊天页面与设置页 |
| `qa_integration` | 共享层（三人） | 三部门联调测试（**不装生产库**） | 无业务表 | tests |

- 共享层改动：**至少 2 人批准**；部门模块改动：**1 人批准**即可。
- 每人只在自己的模块内直接改代码；跨模块需求先改契约，再实现。

## 2. 数据库：单库多模块

- **生产/验收只有一个 PostgreSQL 库**（`erp_qc_test` / `erp_qc_acceptance`），三个部门模块装在同一库。
- 不要建三个独立生产库：资料部需要汇总香精/胶囊数据，分库后跨部门一致性无法保证；确需分库时先写同步契约（`custom-addons/etl_bridge`）。
- 开发库每人一个，均从同一基线恢复：`erp_qc_dev_docs` / `erp_qc_dev_flavor` / `erp_qc_dev_capsule`。
  - 建库/恢复：`scripts/db_restore.ps1`；快照：`scripts/db_snapshot.ps1`；基线 dump 在 `backups/`。
- 三部门联调基线：三个模块都装好后，打一个基线快照。当前可用：`20261203_handoff_all_depts`（库 `erp_qc_dev_all`，六模块已装）。
- 表归属：只允许在自有前缀建表/改表；共享表（`plat_*`、`qa_*` base）由共享层评审后修改。
- 迁移：放各自模块 `migrations/`，只包含自己的表；共享层迁移单独放 `qa_base/migrations`，并在 PR 中附升级 + 回滚步骤。

## 3. 跨模块规则

允许：`qa_docs` / `qa_flavor` / `qa_capsule` 依赖 `qa_base`、`platform_core`。
禁止：三个部门模块相互 `depends`；禁止直接 ORM/SQL 读写别人模块的表。

跨部门取数只走三条通道（新增通道要先写进 `docs/contracts/module-api.md`）：

1. **共享事实**：`qa_base` 的批次、规格、检验、判定、取样；
2. **公开服务**：对方模块暴露的方法（命名 `get_<consumer>_payload()` / `on_<event>()`）；
3. **事件**：`plat.event` 发布/订阅（新增事件先登记 `docs/contracts/events.md`）。

资料部汇总香精/胶囊数据时：只读，通过 `qa_base` + 对方公开服务；不得在 `qa_docs` 里 import `qa_fla` / `qa_cap` 的模型或表。

## 4. 前端/后端边界

- 每人负责自己模块的 `models/`、`controllers/`、`views/`、`static/`、`security/`、`tests/`。
- **Odoo 原生路线（已确认）**：业务页面用 `views/*.xml` + `web.assets_backend`；菜单挂在自己模块的 `views/menus.xml`，根菜单由 `platform_core` 提供。
- **外部前端（本期不做，预留）**：若以后做独立 SPA，统一一个外壳 + 按部门懒加载，不做三个独立站点；API 前缀固定：
  - `/api/v1/docs/...`、`/api/v1/flavor/...`、`/api/v1/capsule/...`
  - 鉴权、分页、错误码、时间格式先写进契约再开发；跨部门接口只走 `qa_base` 的公共端点。
- 共享 UI（登录、主题、顶栏、通用组件、权限组）放 `platform_core`；部门专属 JS/SCSS 只放自己模块。
- 前端资源不得跨模块引用 `static/`；共享组件放 `platform_core/static/src/`。

## 5. Git 与集成

- 分支：`feat/docs/<topic>`、`feat/flavor/<topic>`、`feat/capsule/<topic>`、`shared/<topic>`。
- `main` 受保护，禁止直接推送；共享层 PR 需 2 人 review，部门 PR 1 人 review。
- 含迁移的 PR 必须附：升级测试结果、回滚步骤、快照文件名。
- 版本号各自独立递增：`qa_docs` / `qa_flavor` / `qa_capsule` 改自己的 `__manifest__.py`；共享层变更单独记一条。
- 每周固定一次集成窗口：先合共享层，再合三个部门；合并后从基线做一次全量安装/升级 + 快照。
- 联调测试：`scripts/run_integration_tests.ps1` 从基线恢复临时库、安装 `qa_integration`，跑完默认删库；提交前至少跑一次。
- 边界静态检查：`python scripts/check_cross_module.py`，失败即禁止合并。

## 6. 待补契约（AGENTS.md 已引用，当前缺失）

- `docs/contracts/module-api.md`：跨模块公开服务清单（谁提供、谁消费、入参/出参、版本）。
- `docs/contracts/events.md`：事件清单（名称、载荷、发布方、订阅方、幂等键）。
- `docs/contracts/permissions.md`：部门权限组（`group_docs_*` / `group_flavor_*` / `group_capsule_*`）与记录规则。
- `docs/contracts/frontend-api.md`：仅在选择外部 SPA 时创建。

## 7. 落地清单

### 共同（本周）

- [ ] 三个开发库从最新基线 `20261130_banlists_r6` 恢复：
  `powershell -ExecutionPolicy Bypass -File erp-qc\scripts\db_restore.ps1 -Label 20261130_banlists_r6 -TargetDb erp_qc_dev_docs`（其他人换成 `_flavor` / `_capsule`）。
- [ ] 启动命令统一为：
  `d:\odoo20\venv\Scripts\python.exe d:\odoo20\src\odoo-bin -c d:\odoo20\odoo.conf -d <你的库> --addons-path d:\odoo20\erp-qc\addons,d:\odoo20\src\addons`
- [ ] 每人跑通一次 `-u <自己的模块> --stop-after-init` + 登录，确认只装/只改自己的模块。
- [ ] 把 CODEOWNERS 占位账号换成实际 GitHub 用户名，`main` 开分支保护。
- [ ] 跑通三部门联调：`powershell -ExecutionPolicy Bypass -File erp-qc\scripts\run_integration_tests.ps1`（从基线建临时库，跑完自动删除）。
- [ ] 三模块装好后打基线快照（已完成：`20261203_handoff_all_depts`，联调用 `-BaseLabel 20261203_handoff_all_depts`）。
- [ ] 建立每周集成窗口：先合共享层，再合三个部门。

### 你（qa_docs）

- [ ] 把当前分支 `feature/qa-docs-extensible` 合回 `main`，后续用 `feat/docs/*`。
- [ ] 按需新增 `controllers/`（HTTP 接口）与 `migrations/`（从 20.0.1.4.0 起）。
- [ ] 资料部页面按 `docs/qa-docs-extension-playbook.md` 扩展：字段 / 事实 / 规则 / 投影 / 文档 / 禁用清单。

### 队友 A（qa_flavor）

- [ ] 新分支 `feat/flavor/*`；`qa_flavor` 只依赖 `qa_base`。
- [ ] 香精部页面与数据导入；新增表统一 `qa_fla_*`。

### 队友 B（qa_capsule）

- [ ] 新分支 `feat/capsule/*`；`qa_capsule` 只依赖 `qa_base`。
- [ ] 胶囊部页面与台账导入；新增表统一 `qa_cap_*`。

### 共享层（三人）

- [ ] 只做加法；重命名/删除必须带迁移和回滚步骤。
- [ ] 共享层 PR 至少 2 人 review；每次合并后跑一次全量安装/升级测试。
