# AGENTS.md — addons/qa_integration

> 给 AI 编码 Agent 的目录说明。**修改本目录任何文件前，先读本文件 + 根目录 AGENTS.md。**

## 1. 本目录做什么

三部门联调测试模块（共享层维护）：验证香精、胶囊、资料部在同一数据库里能串起来。本模块只放测试，**不装生产库**。架构总览见 [docs/系统技术架构-v1.md](../../docs/系统技术架构-v1.md)。

联调范围：香精车间登记 → `qa.batch(flavor)`；胶囊订单 → `qa.batch(capsule)`；资料部 CoA → 挂批次 + 判定 + 签发；共享 `plat.event` 投递。

## 2. 文件清单

| 文件 | 作用 |
|---|---|
| __manifest__.py | 依赖三个部门模块 + 共享层；`auto_install: False`。 |
| tests/test_cross_department.py | 三部门联调用例（批次、文档、事件、权限组）。 |

## 3. 相关目录（跳转）

- 上级：[上级目录](../AGENTS.md)
- 下级：[tests/AGENTS.md](./tests/AGENTS.md)
- 架构文档：[docs/系统技术架构-v1.md](../../docs/系统技术架构-v1.md)
- 责任矩阵：[docs/contracts/ownership.md](../../docs/contracts/ownership.md)
- 契约目录：[docs/contracts/](../../docs/contracts/)

## 4. 修改规则

1. 只通过公开模型/公开服务断言，禁止在测试里写 SQL 直连业务表；
2. 新增跨部门流程时，先在 `docs/contracts/module-api.md` 或 `events.md` 登记契约，再加用例；
3. 运行：`scripts/run_integration_tests.ps1`（从基线恢复临时库，跑完自动删除）；
4. 测试模块不得被生产部署清单引用。
