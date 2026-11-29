# AGENTS.md — addons/qa_flavor/models

> 给 AI 编码 Agent 的目录说明。**修改本目录任何文件前，先读本文件 + 根目录 AGENTS.md + 架构文档对应章节。**

## 1. 本目录做什么

香精模块模型：8 张 qa_fla_* 表，按《数据库架构 v1.1》第 6 章实现。

## 2. 文件清单

| 文件 | 作用 |
|---|---|
| qa_fla_utils.py | 名称/编号归一化键 normalize_key()。 |
| qa_fla_source.py | 资料版本 qa.fla.source（必须有原件、同公司同 SHA 不重复）。 |
| qa_fla_material.py | 物料主数据 + 别名 qa.fla.material / qa.fla.material.alias。 |
| qa_fla_standard.py | 标样 qa.fla.standard（公司+号段+标样号唯一；免出不在标样档）。 |
| qa_fla_receipt.py | 报检单头 qa.fla.receipt（整单一个号，行按单头+行号唯一）。 |
| qa_fla_production.py | 车间批次登记 qa.fla.production（1:1 扩展 qa.batch(batch_type=flavor)）。 |
| qa_fla_incoming.py | 来料报检行 qa.fla.incoming（平台序列发号、原号另存、物料自动匹配）。 |
| qa_fla_supplier_report_line.py | 厂家报告识别行（一行=工作表一个物理行，保留原文与单侧界限）。 |
| qa_fla_incoming_basis.py | 逐项取数依据（adopted 唯一，revision 递增）。 |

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
