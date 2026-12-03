# AGENTS.md — .github

> 给 AI 编码 Agent 的目录说明。**修改本目录任何文件前，先读本文件 + 根目录 AGENTS.md。**

## 1. 本目录做什么

GitHub 协作配置：CODEOWNERS（模块责任人）、后续的 PR/CI 模板。责任矩阵以 [docs/contracts/ownership.md](../docs/contracts/ownership.md) 为准。

## 2. 文件清单

| 文件 | 作用 |
|---|---|
| CODEOWNERS | 模块与共享层的评审人；占位账号需替换为实际 GitHub 用户名。 |

## 3. 相关目录（跳转）

- 上级：[上级目录](../AGENTS.md)
- 下级：（无）
- 架构文档：[docs/系统技术架构-v1.md](../docs/系统技术架构-v1.md)
- 责任矩阵：[docs/contracts/ownership.md](../docs/contracts/ownership.md)

## 4. 修改规则

1. 改 CODEOWNERS 前先改责任矩阵，两者保持一致；
2. 共享层（platform_core / qa_base / agent_core）至少 2 人 review；
3. 不在本目录放业务代码或构建产物。
