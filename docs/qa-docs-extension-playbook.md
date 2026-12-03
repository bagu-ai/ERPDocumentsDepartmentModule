# 资料模块扩展 playbook（qa_docs 20.0.1.2.0）

> 目标：以后新增字段、文档、版本、规则、来源时，**先判断类型，再按配方加数据**；核心表不改。
> 原则：稳定核心不动；已发布版本不改，新版本 + supersede；每次只做一个真实需求，不做假设设计。

## 0. 先判断属于哪一类

| 新增内容 | 放哪 | 现在要改代码吗 |
|---|---|---|
| 一个字段 | `qa.doc.fact` + `qa.doc.field` | 否 |
| 一份文档/模板 | `qa.doc.template` + `qa.doc.projection` + `qa.doc.document` | 用现有 `doc_type` 否；全新 `doc_type` 要 |
| 一个客户版/海关版 | `variant` + `qa.doc.formula/ingredient` | 新 `variant` 要 |
| 一条规则 | `qa.doc.rule` + `qa.doc.rule.run` | 规则函数要 |
| 一类来源 | `qa.doc.source.kind` + 导入适配器 | 新 kind 要 |
| 一个产品编号体系 | `plat.product.alias.system` | 新 system 要 |

## 1. 新增一个字段（零代码）

1. 在 **字段注册** 里加一行：`code / name / data_type / unit / entity_scope / owner / effective_version`。
2. 导入映射把源列映射到 `field_code`；`F61–F67` 的 doc 行用 `F61_DOC`…`F67_DOC`，成分行保留 `F61`…`F67`。
3. 在 **投影位** 加锚点：`source_kind=fact`、`field_code=新字段`。
4. 测试：事实能创建、投影能取到、旧文档不变。

> 现在 `qa.doc.fact.field_code` 和 `qa.doc.projection.field_code` 会校验注册表；未注册的编码会被拒绝。

## 2. 新增一份文档/模板（用现有 doc_type 零代码）

1. 在 **模板** 加一条：`doc_type / version / anchor_schema`。
2. 在 **投影位** 加锚点：`template_id`、`anchor_part`、`anchor_field`、`source_kind`。
3. 建 **文档** 实例，跑判定、签发、重发。
4. 测试：新模板能出文档，旧模板/旧文档不受影响。

> 当前 `doc_type` 还是 Selection；新增一个**全新的文档类型**要改代码。下一步把它改成 `Many2one` 字典表后，新类型也只加一行。

## 3. 新增一个客户版/海关版

1. 配方 `qa.doc.formula` 建新 `variant` + `version`。
2. 成分 `qa.doc.ingredient` 按版本各存一份，成品%/香精内% 都存。
3. 文档 `variant` 同步；`variant` 已在 fact/formula/ingredient 唯一键里。
4. 测试：两版行数不同、合计 90/100、不可互推。

> 当前 `variant` 是 Selection；新增“分销版/欧盟版”要加代码值。下一步字典化。

## 4. 新增一条规则

1. `qa.doc.rule` 加 `code + effective_version`；旧版本不改。
2. 代码里加规则函数；`qa.doc.rule.run` 记录输入/输出。
3. 文档存 `rule_version_set`；旧文档按旧版本回查。
4. 测试：同一输入新旧版本结果可对比。

## 5. 新增一类来源

1. `qa.doc.source.kind` 加值（新 kind 暂时要改代码）。
2. 导入适配器写 `qa.doc.source` + `qa.doc.source.slice` + `qa.doc.fact`。
3. 必带：`file_sha256`、页码/bbox、`null_reason`。
4. 测试：同一文件重复导入幂等；OCR 低置信度进 `source.slice.state=low`。

## 6. 当前硬编码清单（下一步字典化）

| 字段 | 位置 | 新增值现在要改代码 |
|---|---|---|
| `doc_type` | document / template / projection | 是 |
| `variant` | fact / formula / ingredient / document | 是 |
| `source.kind` | source | 是 |
| `plat.product.alias.system` | alias | 是 |

目标：改成 `Many2one` 字典表（或 `plat.dictionary` + 校验），新增值只加一行。

## 7. Definition of Done（每次扩展六件套）

- [ ] 字段注册 / 字典值已加
- [ ] 导入映射已加
- [ ] 投影位/模板已加
- [ ] 测试：黄金样本 + 新增项
- [ ] 旧文档/旧版本仍可渲染
- [ ] 负责人签字
