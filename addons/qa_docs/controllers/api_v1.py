# -*- coding: utf-8 -*-
"""资料部前端接口层：/api/v1/docs/* 与 /qa/docs/* 的入口组合。

拆分后的结构（改哪块去哪个文件）：
  common.py 基础设施（响应/参数/附件）  serializers.py 通用序列化  page_templates.py HTML 模板
  mixin_pages.py 网页入口  mixin_documents.py 台账/核对/禁用清单/配方/产物
  mixin_batches.py 作业单/步骤/屏幕核对  mixin_outputs.py 五步产出  mixin_tools.py 附件与 PDF

约定
----
1. 一律 JSON：成功 {"ok": true, "data": ...}；失败 {"ok": false, "error": {"code", "message"}}。
2. 认证走 Odoo 原生会话；权限完全走 ORM（ACL + 记录规则），本层不放行任何越权读取。
3. 契约文档：docs/contracts/module-api.md。改接口先改契约。
"""
import os

from odoo import http
from odoo.http import request

from .common import API, api
from .mixin_batches import BatchesMixin
from .mixin_documents import DocumentsMixin
from .mixin_outputs import OutputsMixin
from .mixin_pages import PagesMixin
from .mixin_tools import ToolsMixin


class QaDocsApi(PagesMixin, DocumentsMixin, BatchesMixin, OutputsMixin, ToolsMixin, http.Controller):
    @http.route(API + "/bootstrap", type="http", auth="public", csrf=False, save_session=False)
    @api
    def bootstrap(self, **kw):
        return {
            "db": request.db,
            "app": "资料部工作台",
            "module_version": "20.0.1.207.0",
            "uid": request.session.uid or None,
            "logged_in": bool(request.session.uid),
        }

    @http.route(["/qa/docs", "/qa/docs/<path:subpath>"], type="http", auth="public", csrf=False)
    def docs_spa(self, subpath=None, **kw):
        # 前端已改为 Odoo 原生视图（架构文档 §9），旧 Vue 页面只做跳转
        if request.session.uid:
            action_id = request.env.ref("qa_docs.action_qa_doc_batch").id
            return request.redirect("/web#action=%d&model=qa.doc.batch&view_type=list" % action_id, 303)
        return request.redirect("/web/login?redirect=/web", 303)

    def _docs_spa_legacy(self, subpath=None, **kw):
        index = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "static", "docs-web", "index.html",
        )
        if not index or not os.path.exists(index):
            return request.make_response(
                "<meta charset='utf-8'><h2>资料部前端尚未构建</h2>"
                "<p>请先构建 web/docs-web 并把产物放进 qa_docs/static/docs-web/。</p>",
                headers=[("Content-Type", "text/html; charset=utf-8")],
                status=200,
            )
        with open(index, "rb") as fh:
            payload = fh.read()
        return request.make_response(payload, headers=[("Content-Type", "text/html; charset=utf-8")])
