# AGENTS.md — addons/qa_flavor/views

> 给 AI 编码 Agent 的目录说明。**修改本目录任何文件前，先读本文件 + 根目录 AGENTS.md + 架构文档对应章节。**

## 1. 本目录做什么

香精模块视图：8 张表的列表/表单与菜单。

## 2. 文件清单

| 文件 | 作用 |
|---|---|
| qa_fla_views.xml | 资料版本/物料/标样/车间登记/来料报检/报告行/依据的视图与动作。 |
| menus.xml | 香精模块菜单：来料报检/车间批次登记/标样/物料/报告行/依据/资料版本。 |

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
