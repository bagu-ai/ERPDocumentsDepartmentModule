# AGENTS.md — addons/qa_flavor/tests

> 给 AI 编码 Agent 的目录说明。**修改本目录任何文件前，先读本文件 + 根目录 AGENTS.md + 架构文档对应章节。**

## 1. 本目录做什么

香精模块测试：资料版本、物料匹配、1:1 批次、标样与依据唯一性。

## 2. 文件清单

| 文件 | 作用 |
|---|---|
| test_receipt.py | 资料版本必须带原件；同公司同 SHA 不重复。 |
| test_material.py | 物料编号保留前导零、名称归一化、别名唯一、来料自动匹配。 |
| test_production.py | 车间登记自动建香精批次、1:1 约束、标样号唯一、依据 adopted 唯一。 |
| test_receipt_lines.py | 一单十行共用单号、行号唯一、原单号保留、形态未识别可存草稿。 |
| test_conditions_and_calendar.py | 一个样品两项检测温度；生产业务日；18:00 排表口径。 |
| test_correction.py | 录错批号更正：保留原值/原件行/正确批次/确认人。 |

## 3. 相关目录（跳转）

- 上级：[上级目录](../AGENTS.md)
- 下级：无
- 架构文档：[docs/系统技术架构-v1.md](../../docs/系统技术架构-v1.md)
- 数据契约：[docs/数据库架构-v1.1.md](../../docs/数据库架构-v1.1.md)
- 契约目录：[docs/contracts/](../../docs/contracts/)
- 根目录说明：[AGENTS.md](../../AGENTS.md)

## 4. 修改规则

1. 改模型/字段前读架构 §6.5（命名规范）与数据库架构 v1.1，改完跑 \`scripts/check_naming.py\`；
2. 跨模块调用前读 \`docs/contracts/module-api.md\`；新增事件先登记 \`docs/contracts/events.md\`；
3. 权限相关读 \`docs/contracts/permissions.md\`；
4. 模块间只通过公开服务或事件交互，禁止直接读写别人表；
5. 改完跑测试与 CI 检查（check_naming / check_events / check_agents），再提交。
