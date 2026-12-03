# AGENTS.md — docs/contracts

> 给 AI 编码 Agent 的目录说明。**修改本目录任何文件前，先读本文件 + 根目录 AGENTS.md。**

## 1. 本目录做什么

跨模块契约：责任矩阵、公开服务、事件、权限。责任矩阵见 [ownership.md](./ownership.md)；架构总览见 [系统技术架构-v1.md](../系统技术架构-v1.md)。

## 2. 文件清单

| 文件 | 作用 |
|---|---|
| ownership.md | 模块责任人、单库原则、跨模块与前端/后端边界、Git 规则。 |

## 3. 相关目录（跳转）

- 上级：[上级目录](../AGENTS.md)
- 下级：（无）
- 架构文档：[docs/系统技术架构-v1.md](../系统技术架构-v1.md)
- 责任矩阵：[ownership.md](./ownership.md)

## 4. 修改规则

1. 新增跨模块服务先写 `module-api.md`，新增事件先写 `events.md`，再改代码；
2. 契约变更与对应代码放在同一个 PR；
3. 共享层契约至少 2 人 review，部门契约至少 1 人 review。
