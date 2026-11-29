# AGENTS.md — addons/qa_flavor/migrations/20.0.2.0.0

> 给 AI 编码 Agent 的目录说明。**修改本目录任何文件前，先读本文件 + 根目录 AGENTS.md + 架构文档对应章节。**

## 1. 本目录做什么

香精 v20.0.2.0.0 迁移：报检单改单头+行，别名唯一按厂家区分。

## 2. 文件清单

| 文件 | 作用 |
|---|---|
| pre-migrate.py | DROP CONSTRAINT IF EXISTS（幂等），旧唯一键在新结构下会让一单多行冲突。 |

## 3. 相关目录（跳转）

- 上级：[上级目录](../AGENTS.md)
- 架构文档：[docs/系统技术架构-v1.md](../../../../docs/系统技术架构-v1.md)
- 数据库架构：[docs/数据库架构-v1.1.md](../../../../docs/数据库架构-v1.1.md)
- 契约目录：[docs/contracts/](../../../../docs/contracts/)
- 根目录说明：[AGENTS.md](../../../../AGENTS.md)

## 4. 修改规则

1. 迁移只写幂等 SQL，不依赖 ORM；
2. 改表结构前核对《数据库架构 v1.1》，并同步更新该文档；
3. 迁移脚本不删业务数据；
4. 上线前在克隆库跑一遍并核对行数；
5. 改完跑测试与 CI 检查（check_naming / check_events / check_agents），再提交。
