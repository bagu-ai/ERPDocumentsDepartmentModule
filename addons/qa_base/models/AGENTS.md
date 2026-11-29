# AGENTS.md — addons/qa_base/models

> 给 AI 编码 Agent 的目录说明。**修改本目录任何文件前，先读本文件 + 根目录 AGENTS.md + 架构文档对应章节。**

## 1. 本目录做什么

质量内核模型：批次/样品/检验/测点/判定/规格/测量项。

## 2. 文件清单

| 文件 | 作用 |
|---|---|
| qa_measure.py | 测量项字典 qa.measure（13 项初始数据在 data/qa_measure_data.xml）。 |
| qa_spec.py | 内控规格表头 qa.spec（版本化、state/批准/有效期）。 |
| qa_spec_line.py | 规格行 qa.spec.line（按测量项限值 + gate_release）。 |
| qa_batch.py | 批次 qa.batch（batch_type + 统一唯一键 + 占位符 + find_batch/get_batch_summary）。 |
| qa_sample.py | 样品/抽样 qa.sample。 |
| qa_test.py | 检验单 qa.test（test_type/test_seq/替代链/判定/只读摘要）。 |
| qa_test_line.py | 样品行 qa.test.line（兼容旧宽列，写入自动生成测点值）。 |
| qa_test_value.py | 测点值 qa.test.value（唯一实测事实源）。 |
| qa_judgement.py | 判定 qa.judgement（按测量项 × revision，限值与规格版本快照）。 |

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
