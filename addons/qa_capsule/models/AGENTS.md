# AGENTS.md — addons/qa_capsule/models

> 给 AI 编码 Agent 的目录说明。**修改本目录任何文件前，先读本文件 + 根目录 AGENTS.md + 架构文档对应章节。**

## 1. 本目录做什么

胶囊模块模型（表前缀 qa_cap_）：订单/排产/批次扩展/留样/标签/导入。

## 2. 文件清单

| 文件 | 作用 |
|---|---|
| qa_batch.py | 胶囊批次扩展字段（过渡期 _inherit，P2 收敛为 qa_cap.batch）。 |
| qa_cap_order.py | 订单信息入口 qa.cap.order（草稿→待建→已建批）。 |
| qa_cap_schedule.py | 生产排产 qa.cap.schedule，可一键生成批次。 |
| qa_cap_spec.py | 内控规格胶囊扩展字段（P2 收敛）。 |
| qa_cap_test.py | 检验单/明细/判定的胶囊扩展（order_id 引用）。 |
| qa_cap_retention.py | 留样台账 qa.cap.retention。 |
| qa_cap_label.py | 标签领用/标识核对 qa.cap.label.issue / check。 |
| qa_cap_particle_rule.py | 最少核算粒数规则 qa.cap.particle.rule。 |
| qa_cap_import.py | 排产/内控导入向导（香精台账导入已移出）。 |
| qa_cap_physical_import.py | 物理指标工作簿导入（50 行×2 组）。 |
| qa_cap_ledger_import.py | 胶囊台账（杨林 74 列）导入。 |
| qa_cap_image_import.py | 图片识别：预览/确认/准确率校验。 |
| ir_attachment.py | 附件图片识别状态扩展。 |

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
