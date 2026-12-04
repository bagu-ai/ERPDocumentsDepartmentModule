# erp-qc · Odoo 品管资料部工作台（qa_docs）

一套跑在 Odoo 20 上的「成分合规工作台」：一个生产批次开一张作业单，五步依次产出 11 份文件，全部在系统内生成、可追溯。

## 五步 → 11 份文件

| 步骤 | 产出 | 说明 |
| --- | --- | --- |
| ① 成分表与核对 | 2 份 xlsx | 客户版（RU 禁限用）/ 海关版（中国禁用）两份核对表 |
| ② PCT | 2 份 docx | 客户版 / 海关版，基础料 + 香精配方 |
| ③ MSDS | 4 份 docx | 客户版 / 海关版 × 中文 / 英文 |
| ④ CoA | 1 份 docx | 两张记录表（检测 / 标识）OCR 后填制，可逐格改 |
| ⑤ TDS | 2 份 docx | 客户版 / 海关版，取 CoA 的质检值 |

文件命名统一：`<KIND>-<编号>-<yyyyMMdd>-<批次尾号>[-KH|HG][-CH|EN][-报关资料].docx`，页眉统一带「编码：…」。

## 目录

```
addons/qa_docs/        Odoo 模块：五步作业、文档生成、API、静态前端
addons/qa_docs/docs/   接口契约（contracts）、前端说明、截图、扩展指南
web/docs-web/          Vue 3 + Vite + Element Plus 前端源码（构建产物进 static/docs-web）
data-samples/          成分表、禁用清单、记录表样例
scripts/               导入与运维脚本
```

## 要求

- Odoo 20（Python 3.12）、PostgreSQL 17
- 服务器侧可选 LibreOffice（台账「查看」转 PDF 用；没有则退回网页渲染）
- OCR：外部 Python 3.13 + PaddleOCR（路径由系统参数 `qa_docs.ocr_python` 指定）

## 安装（开发）

```bash
# 1) 把 addons 加进 Odoo 的 addons_path，安装/升级模块
python odoo-bin -c odoo.conf -d <db> -u qa_docs --stop-after-init

# 2) 前端（构建产物已提交，改前端才需要）
cd web/docs-web && pnpm install && pnpm run build
```

访问 `http://<host>:8069/qa/docs`，用 Odoo 账号登录。

## API

所有接口在 `/api/v1/docs/*`，契约见 `addons/qa_docs/docs/contracts/module-api.md`。要点：

- 认证走 Odoo 会话 Cookie（`POST /web/session/authenticate`）
- 统一响应 `{ok, data}` / `{ok:false, error:{code,message}}`
- 主要端点：`POST /batches/blank`、`POST /batches/<id>/formula/import`、`/pct`、`/msds`、`/coa`、`/tds/from-coa`、`GET /artifacts`、`GET /artifacts/<id>/file|preview|pdf`

## 版本

当前 `20.0.1.80.0`；每次发版打 tag `qa_docs-20.0.1.<n>.0`，变更见 `CHANGELOG.md`，交接见 `HANDOFF.md`。

## 许可

内部业务系统代码，按 Odoo LGPL-3 兼容方式使用；业务数据与模板不属于代码库。
