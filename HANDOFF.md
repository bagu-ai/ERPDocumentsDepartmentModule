# HANDOFF.md — 项目交接（2026-12-03）

> 给接手的 Agent：**先读本文件，再读 AGENTS.md 与 docs/contracts/ownership.md**。
> 本文件描述“现在能跑什么、在哪跑、下一步做什么”，避免重复摸索。

## 1. 项目是什么

食品/香精/胶囊品管（QA）系统，Odoo 20.0 CE 自定义模块 + 三部门协作开发。

| 模块 | 负责人 | 内容 | 版本 |
|---|---|---|---|
| `qa_docs` | 你（资料部） | 字段注册/事实/规则/投影/文档/禁用清单 | 20.0.1.5.0 |
| `qa_flavor` | 队友 A（香精部） | 来源版本/物料/批次登记/来料报检/标样 | 20.0.2.0.0 |
| `qa_capsule` | 队友 B（胶囊部） | 建批/物理指标/仪器图/判定/留样/台账 | 20.0.1.1.0 |
| `qa_base` | 共享层 | 批次/规格/检验/判定（三部门共用） | 20.0.1.1.0 |
| `platform_core` | 共享层 | 部门/字典/溯源/事件 outbox/账号 | 20.0.1.0.0 |
| `agent_core` | 共享层 | AI 助手会话/待确认操作 | 20.0.0.1.0 |
| `qa_integration` | 共享层 | 三部门联调测试，**不装生产库** | 20.0.1.0.0 |

规则：三个部门模块互不依赖，只依赖 `qa_base` + `platform_core`；跨部门只走共享事实 / 公开服务 / `plat.event`。详见 [docs/contracts/ownership.md](docs/contracts/ownership.md)。

## 2. 环境（已验证）

| 项 | 值 |
|---|---|
| 项目根 | `D:\odoo20` |
| 仓库 | `D:\odoo20\erp-qc`（git，分支 `feature/qa-docs-extensible`） |
| Odoo | 20.0 CE，`D:\odoo20\src\odoo-bin` |
| Python | `D:\odoo20\venv\Scripts\python.exe`（3.12.15） |
| PostgreSQL | 17.12，`D:\pg17\pgsql\bin`，数据目录 `D:\pg17\data`，端口 5432 |
| 数据库账号 | `odoo` / `odoo`（开发机本地） |
| 配置 | `D:\odoo20\odoo.conf`（日志 `D:\odoo20\logs\odoo.log`） |
| addons | `D:\odoo20\erp-qc\addons,D:\odoo20\src\addons` |
| 数据目录 | `D:\odoo20\data`（filestore） |

PostgreSQL 不是系统服务，需要手动启动：

```powershell
D:\pg17\pgsql\bin\pg_ctl.exe -D D:\pg17\data -l D:\pg17\server.log start
```

## 3. 可直接使用的数据库

交接快照：**`20261203_handoff_all_depts`**

- 数据库 `erp_qc_dev_all`：`platform_core` / `qa_base` / `qa_docs` / `qa_flavor` / `qa_capsule` / `agent_core` 全部已安装
- 数据：136 字段 / 34 事实 / 3 文档（r6 基线内容），禁用清单 RU/CN 已导入
- dump：`backups/erp_qc_dev_all_20261203_handoff_all_depts.dump`（SHA-256 `eab69a81…`）
- filestore：`backups/filestore_erp_qc_dev_all_20261203_handoff_all_depts.zip`

恢复到任意新库（推荐，安全）：

```powershell
powershell -ExecutionPolicy Bypass -File erp-qc\scripts\db_restore.ps1 -Label 20261203_handoff_all_depts -TargetDb erp_qc_dev
```

原地恢复会覆盖，先停 Odoo 再加 `-Force`。

## 4. 启动与测试

启动：

```powershell
D:\odoo20\venv\Scripts\python.exe D:\odoo20\src\odoo-bin -c D:\odoo20\odoo.conf `
  -d erp_qc_dev_all --addons-path D:\odoo20\erp-qc\addons,D:\odoo20\src\addons
```

升级单个模块（别升级别人的）：

```powershell
D:\odoo20\venv\Scripts\python.exe D:\odoo20\src\odoo-bin -c D:\odoo20\odoo.conf `
  -d erp_qc_dev_all --addons-path D:\odoo20\erp-qc\addons,D:\odoo20\src\addons `
  -u qa_docs --stop-after-init
```

三部门联调（自动建临时库、装 `qa_integration`、跑完删库）：

```powershell
powershell -ExecutionPolicy Bypass -File erp-qc\scripts\run_integration_tests.ps1 -BaseLabel 20261203_handoff_all_depts
```

静态检查：

```powershell
python erp-qc\scripts\check_cross_module.py   # 三部门边界
python erp-qc\scripts\check_agents.py         # AGENTS.md 齐备
python erp-qc\scripts\check_naming.py         # 表/字段命名
```

**最近一次验证：联调 4 个用例全部通过（0 failed, 0 error）。**

## 5. 目录速查

| 路径 | 内容 |
|---|---|
| `erp-qc/addons/` | 全部 Odoo 模块（业务代码） |
| `erp-qc/scripts/` | 建库/恢复/快照/联调/导入/检查脚本 |
| `erp-qc/backups/` | 数据库 dump + filestore + `manifest.csv` |
| `erp-qc/docs/contracts/ownership.md` | 责任矩阵、单库原则、跨模块与前后端边界 |
| `erp-qc/docs/qa-docs-extension-playbook.md` | 资料模块扩展配方（加字段/文档/规则） |
| `erp-qc/addons/*/AGENTS.md` | 每个模块的职责与修改规则 |
| `erp-qc/addons/qa_integration/tests/` | 三部门联调用例 |

## 6. 已知问题（接手须知）

1. **VS Code Copilot 会话恢复失败**：BYOK 模型 `customendpoint/bgmodel1m/bgmodel1m` 在恢复时未注册，导致 Agent 会话回退、历史显示变少。与项目代码无关；用 Auto 模型或修好 `local.bgmodel-byok` 即可。
2. `qa_flavor` 的物料别名唯一索引原来建在 `qa.fla.material.init()`，表还没建就建索引会让整个 registry 加载失败；已修到 `qa.fla.material.alias.init()`。
3. filestore GC 在 Windows 上偶发 `WinError 5` 拒绝访问，日志噪声，不影响测试结果。
4. `erp_qc_test` 原库只装了 `qa_docs`；做三部门联调请用 `erp_qc_dev_all` 或交接快照恢复。
5. 11-26 及更早的 Copilot 会话数据已不在本机，无法恢复。

## 7. 下一步（按优先级）

1. 三个部门各自在 `qa_docs` / `qa_flavor` / `qa_capsule` 上继续开发，开 `feat/docs|flavor|capsule/*` 分支。
2. 香精部：`qa_fla_*` 台账导入与来料报检页面；胶囊部：`qa_cap_*` 台账/物理指标导入页面。
3. 资料部：按 extension playbook 加字段/模板/规则；补齐 `docs/contracts/module-api.md`、`events.md`、`permissions.md`。
4. 每次合并前跑联调 + 三个静态检查；合并后打新快照并在 `manifest.csv` 留记录。
5. 生产/验收仍遵循单库多模块；如需分库先写同步契约（`custom-addons/etl_bridge`）。

## 8. Git

- 当前分支 `feature/qa-docs-extensible`，基线 commit `e3a802b`。
- 交接时工作区有未提交改动（AGENTS/责任矩阵/联调模块/检查脚本）。接手后建议先提交一次，再开新分支。
- `main` 受保护；共享层 PR 需 2 人 review，部门模块 1 人 review（CODEOWNERS 里是占位账号，需替换）。
