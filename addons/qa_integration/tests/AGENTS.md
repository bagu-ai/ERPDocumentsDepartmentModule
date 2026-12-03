# AGENTS.md — addons/qa_integration/tests

> 给 AI 编码 Agent 的目录说明。**修改本目录任何文件前，先读本文件 + 上级 AGENTS.md。**

## 1. 本目录做什么

三部门联调测试用例：批次内核、文档签发、事件 outbox、权限组/模型可用性。架构文档见 [docs/系统技术架构-v1.md](../../../docs/系统技术架构-v1.md)。

## 2. 文件清单

| 文件 | 作用 |
|---|---|
| test_cross_department.py | 香精/胶囊/资料部端到端联调。 |
| __init__.py | 导入用例。 |

## 3. 相关目录（跳转）

- 上级：[上级目录](../AGENTS.md)
- 下级：（无）
- 架构文档：[docs/系统技术架构-v1.md](../../../docs/系统技术架构-v1.md)
- 责任矩阵：[docs/contracts/ownership.md](../../../docs/contracts/ownership.md)

## 4. 修改规则

1. 每个用例都要能单独跑通，不依赖其它用例的副作用；
2. 只用 `TransactionCase` + ORM；禁止 `self.env.cr.execute` 写业务表；
3. 断言跨部门结果，不要断言实现细节（字段顺序、内部方法名）。
