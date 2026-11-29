# AGENTS.md — addons/qa_flavor/migrations

> 给 AI 编码 Agent 的目录说明。**修改本目录任何文件前，先读本文件 + 根目录 AGENTS.md + 架构文档对应章节。**

## 1. 本目录做什么

香精模块数据库迁移脚本；只在升级时执行一次，必须幂等。

## 2. 文件清单

| 文件 | 作用 |
|---|---|
| 20.0.2.0.0/pre-migrate.py | 去掉旧单号唯一与旧别名唯一，改为单头+行、别名按厂家唯一。 |

## 3. 相关目录（跳转）

- 上级：[上级目录](../AGENTS.md)
- 架构文档：[docs/系统技术架构-v1.md](../../../docs/系统技术架构-v1.md)
- 数据库架构：[docs/数据库架构-v1.1.md](../../../docs/数据库架构-v1.1.md)
- 契约目录：[docs/contracts/](../../../docs/contracts/)
- 根目录说明：[AGENTS.md](../../../AGENTS.md)

## 4. 修改规则

1. 迁移只写幂等 SQL（IF EXISTS / IF NOT EXISTS），不依赖 ORM；
2. 改表结构前核对《数据库架构 v1.1》，并同步更新该文档；
3. 迁移脚本不删业务数据，只做重命名/补列/回填；
4. 上线前在克隆库跑一遍并核对行数；
5. 改完跑测试与 CI 检查（check_naming / check_events / check_agents），再提交。
