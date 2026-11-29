# AGENTS.md — addons/platform_core/models

> 给 AI 编码 Agent 的目录说明。**修改本目录任何文件前，先读本文件 + 根目录 AGENTS.md + 架构文档对应章节。**

## 1. 本目录做什么

平台内核模型：部门/字典/序列/溯源/事件/账号扩展。

## 2. 文件清单

| 文件 | 作用 |
|---|---|
| plat_department.py | 部门/车间树模型。 |
| plat_dictionary.py | 数据字典模型。 |
| plat_sequence.py | 业务单据序列 plat.sequence（统一发号，ir.sequence 底座）。 |
| plat_event.py | 事件 outbox、订阅、消费日志、emit/dispatch。 |
| plat_trace.py | 数据溯源模型与混入。 |
| res_users.py | 账号扩展：部门/岗位/职级/密级。 |

## 3. 相关目录（跳转）

- 上级：[上级目录](../AGENTS.md)
- 架构文档：[docs/系统技术架构-v1.md](../../docs/系统技术架构-v1.md)
- 数据库架构：[docs/数据库架构-v1.1.md](../../docs/数据库架构-v1.1.md)
- 契约目录：[docs/contracts/](../../docs/contracts/)
- 根目录说明：[AGENTS.md](../../AGENTS.md)

## 4. 修改规则

1. 改模型/字段前读架构 §6.5（命名规范）与数据库架构 v1.1，改完跑 \`scripts/check_naming.py\`；
2. 跨模块调用前读 \`docs/contracts/module-api.md\`；新增事件先登记 \`docs/contracts/events.md\`；
3. 权限相关读 \`docs/contracts/permissions.md\`；
4. 模块间只通过公开服务或事件交互，禁止直接读写别人表；
5. 改完跑测试与 CI 检查（check_naming / check_events / check_agents），再提交。
