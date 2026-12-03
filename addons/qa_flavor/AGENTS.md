# AGENTS.md — addons/qa_flavor

> 给 AI 编码 Agent 的目录说明。**修改本目录任何文件前，先读本文件 + 根目录 AGENTS.md + 架构文档对应章节。**

## 1. 本目录做什么

业务模块：香精（来源版本/物料/批次登记/来料报检/标样/厂家报告/取数依据）。表前缀 qa_fla_。负责人：队友 A（香精部，数据库 + 前端 + 后端）。

## 2. 文件清单

| 文件 | 作用 |
|---|---|
| __init__.py | 见文件内容 |
| __manifest__.py | 模块清单：依赖 qa_base，加载权限/视图/菜单。 |

## 3. 相关目录（跳转）

- 上级：[上级目录](../AGENTS.md)
- 架构文档：[docs/系统技术架构-v1.md](../docs/系统技术架构-v1.md)
- 数据库架构：[docs/数据库架构-v1.1.md](../docs/数据库架构-v1.1.md)
- 契约目录：[docs/contracts/](../docs/contracts/)
- 根目录说明：[AGENTS.md](../AGENTS.md)

下级目录：

- [models/AGENTS.md](models/AGENTS.md)
- [security/AGENTS.md](security/AGENTS.md)
- [views/AGENTS.md](views/AGENTS.md)
- [tests/AGENTS.md](tests/AGENTS.md)

## 4. 修改规则

1. 改模型/字段前读架构 §6.5（命名规范）与数据库架构 v1.1，改完跑 \`scripts/check_naming.py\`；
2. 跨模块调用前读 \`docs/contracts/module-api.md\`；新增事件先登记 \`docs/contracts/events.md\`；
3. 权限相关读 \`docs/contracts/permissions.md\`；
4. 模块间只通过公开服务或事件交互，禁止直接读写别人表；
5. 改完跑测试与 CI 检查（check_naming / check_events / check_agents），再提交。
