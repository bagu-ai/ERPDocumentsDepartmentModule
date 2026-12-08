# -*- coding: utf-8 -*-
"""网页入口：/qa/docs/* 上传页、选择页、查看/下载/打印。"""
import hashlib
import os
import re

from odoo import fields, http
from odoo.exceptions import AccessError, UserError
from odoo.http import request
from odoo.tools import config as odoo_config

from .common import _attachment_bytes, _binary_content_bytes
from .page_templates import BASE_PAGE, BATCH_PAGE, CHOOSE_PAGE, COA_PAGE, HELP_PAGE, MSDS_PAGE, PAGE_TEMPLATE


class PagesMixin:
    @http.route("/qa/docs/msds/section9/<int:work_id>", type="http", auth="user", methods=["GET"])
    def msds_section9_page(self, work_id, **kw):
        user = request.env.user
        if not (
            user.has_group("qa_docs.group_docs_user")
            or user.has_group("qa_docs.group_docs_manager")
            or user.has_group("base.group_system")
        ):
            raise AccessError("这个页面只对资料组开放。")
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("作业单不存在或已删除。")
        fields = [
            ("msds_density", "密度", "g/cm3", work.msds_density or "", "如 1.02"),
            ("msds_solubility", "溶解度", "g/100gH2O", work.msds_solubility or "", "如 4.10"),
            ("msds_appearance", "外观", "颜色 + 剂型", work.msds_appearance or "", "如 青绿色胶囊"),
            ("msds_ph", "pH 值", "", work.msds_ph or "", "如 7.1"),
            ("msds_cap_mg", "单粒胶囊重", "mg", work.msds_cap_mg or "", "如 21.61"),
            ("msds_maker", "制表人", "", work.msds_maker or "",
             "如 李国澳；要英文写法可写 李国澳(Guoao,Li)"),
            ("msds_date", "制表日期", "", work.msds_date or "", "如 2026.11.26"),
        ]
        rows = []
        for name, label, unit, value, placeholder in fields:
            kind = "date" if name == "msds_date" else "text"
            rows.append(
                '<div class="row"><label>%s%s</label>'
                '<input type="%s" name="%s" value="%s" placeholder="%s"></div>'
                % (label, ('（%s）' % unit) if unit else "", kind, name,
                   value if not hasattr(value, "isoformat") else value.isoformat(),
                   placeholder)
            )
        back = "/web#id=%d&model=qa.doc.batch&view_type=form" % work.id
        html = (MSDS_PAGE
                .replace("__WORK__", work.name or "")
                .replace("__CSRF__", request.csrf_token())
                .replace("__ROWS__", "\n".join(rows))
                .replace("__BACK__", back))
        return request.make_response(html, headers=[("Content-Type", "text/html; charset=utf-8"),
                                                     ("Cache-Control", "no-store, max-age=0")])

    @http.route("/qa/docs/msds/section9/<int:work_id>", type="http", auth="user",
                methods=["POST"], csrf=True)
    def msds_section9_save(self, work_id, **kw):
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("作业单不存在或已删除。")
        vals = {}
        for name in ("msds_density", "msds_solubility", "msds_appearance",
                     "msds_ph", "msds_cap_mg", "msds_maker", "msds_date"):
            if name in kw:
                vals[name] = (kw.get(name) or "").strip() or False
        if vals.get("msds_date") and isinstance(vals["msds_date"], str):
            try:
                vals["msds_date"] = fields.Date.to_date(vals["msds_date"])
            except Exception:                                    # noqa: BLE001
                vals.pop("msds_date")
        work.write(vals)
        return request.redirect("/web#id=%d&model=qa.doc.batch&view_type=form" % work.id)

    @http.route("/qa/docs/coa/<int:coa_id>/image/<string:which>", type="http", auth="user", methods=["GET"])
    def coa_image(self, coa_id, which, **kw):
        """CoA 的两张记录表原图（审核时对着看）。"""
        coa = request.env["qa.doc.coa"].browse(coa_id).exists()
        if not coa:
            raise UserError("CoA 不存在或已删除。")
        if which == "lab":
            data, mime, name = coa.lab_image, "image/png", coa.lab_name or "lab.png"
        else:
            data, mime, name = coa.ident_image, "image/png", coa.ident_name or "ident.png"
        raw = _binary_content_bytes(data)
        if not raw:
            raise UserError("这张图没存下来（可能是老记录），重新传一次记录表即可。")
        return request.make_response(raw, headers=[
            ("Content-Type", mime),
            ("Content-Disposition", "inline; filename=\"%s\"" % name),
        ])

    @http.route("/qa/docs/coa/<int:coa_id>/view", type="http", auth="user", methods=["GET"])
    def coa_view(self, coa_id, **kw):
        """CoA 文档 → PDF 在浏览器里看（和产物「查看」同一套缓存）。"""
        coa = request.env["qa.doc.coa"].browse(coa_id).exists()
        if not coa:
            raise UserError("CoA 不存在或已删除。")
        if not coa.file_path or not os.path.exists(coa.file_path):
            raise UserError("CoA 文件不在磁盘上了，点「查看/审核 CoA」里的「重新生成」或重新上传两张记录表。")
        art = request.env["qa.doc.batch.artifact"].search([
            ("work_id", "=", coa.work_id.id), ("file_name", "=", coa.file_name)], limit=1)
        if art:
            return self.artifact_view(art.id)
        raise UserError("找不到这份 CoA 的产物记录；到「查看产物文件」里看。")

    @http.route("/qa/docs/download/coa/<int:coa_id>", type="http", auth="user", methods=["GET"])
    def coa_download(self, coa_id, **kw):
        """下载 CoA 原文件（docx）。"""
        coa = request.env["qa.doc.coa"].browse(coa_id).exists()
        if not coa:
            raise UserError("CoA 不存在或已删除。")
        path = coa.file_path
        if not path or not os.path.exists(path):
            raise UserError("CoA 文件不在磁盘上了，请重新上传两张记录表生成。")
        with open(path, "rb") as fh:
            data = fh.read()
        name = coa.file_name or os.path.basename(path)
        ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", name) or "coa.docx"
        from urllib.parse import quote
        cd = "attachment; filename=\"%s\"; filename*=UTF-8''%s" % (ascii_name, quote(name))
        return request.make_response(data, headers=[
            ("Content-Type", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
            ("Content-Disposition", cd),
        ])

    @http.route("/qa/docs/download/coa/<int:coa_id>/image/<string:which>", type="http", auth="user", methods=["GET"])
    def coa_download_image(self, coa_id, which, **kw):
        """下载两张记录表原图。"""
        coa = request.env["qa.doc.coa"].browse(coa_id).exists()
        if not coa:
            raise UserError("CoA 不存在或已删除。")
        if which == "lab":
            data, name = coa.lab_image, coa.lab_name or "lab.png"
        else:
            data, name = coa.ident_image, coa.ident_name or "ident.png"
        raw = _binary_content_bytes(data)
        if not raw:
            raise UserError("这张图没存下来，请重新上传记录表。")
        ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", name) or "image"
        return request.make_response(raw, headers=[
            ("Content-Type", "application/octet-stream"),
            ("Content-Disposition", "attachment; filename=\"%s\"" % ascii_name),
        ])

    @http.route("/qa/docs/choose/<int:work_id>/<string:group>", type="http", auth="user", methods=["GET"])
    def choose_page(self, work_id, group, **kw):
        """一个入口按钮 → 这页里再选具体动作（Odoo 表头不支持嵌套分组）。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("作业单不存在或已删除。")
        if group != "docs":
            # 色素成分已合并成一页式编辑页，旧的入口页 / 旧书签统一跳过去
            return request.redirect("/qa/docs/base/page/%d" % work.id)
        # 每一项：(标题, 说明, 上传页链接, 直接上传的接口或空, 提示行)
        if group == "docs":
            title = "① 成分表 / 记录表"
            extra = ('<div class="row"><label>香精编号（必填）</label>'
                     '<input id="code" value="%s" placeholder="如 SS-102398-5" ' % (work.flavor_code or "") +
                     'style="flex:1;padding:8px;border:1px solid #ccd2da;border-radius:6px"></div>'
                     '<div class="row"><label>批号</label>'
                     '<input id="lot" placeholder="可留空，如 261126-001" '
                     'style="flex:1;padding:8px;border:1px solid #ccd2da;border-radius:6px"></div>'
                     '<div class="row"><label>生产日期</label>'
                     '<input id="date" type="date" '
                     'style="flex:1;padding:8px;border:1px solid #ccd2da;border-radius:6px"></div>'
                     '<div class="row"><label>导入方式</label>'
                     '<label style="font-size:13px;color:#555"><input id="preview" type="checkbox"> '
                     '只预览不落库（不建批次、不改数据）</label></div>')
            items = [
                ("拖拽导入成分表", "把 xlsx 直接拖到这张卡片上，或点进去上传",
                 "/qa/docs/upload/batch/%d?kind=formula" % work.id,
                 "/api/v1/docs/batches/%d/formula/import" % work.id,
                 "支持拖入 .xlsx"),
                ("拖两张记录表", "把两张图拖到下面两个框里（左图一检测记录表、右图二标识记录表），或点卡片进入大页面",
                 "/qa/docs/upload/batch/%d?kind=coa" % work.id,
                 "/api/v1/docs/batches/%d/coa" % work.id, ""),
            ]
        else:
            title = "① 色素成分（基础料）"
            extra = ('<div class="hint" style="margin-bottom:6px">截图后在这页按 Ctrl+V 可直接粘贴识别</div>'
                     '<div class="row"><label>识图写到哪一版</label>'
                     '<select id="market" style="padding:6px 8px;border:1px solid #ccd2da;border-radius:6px">'
                     '<option value="customer">客户版</option><option value="customs">海关版</option>'
                     '</select></div>')
            items = [
                ("识图填色素成分", "把色素成分的图拖到这张卡片上，或点进去上传/粘贴",
                 "/qa/docs/upload/batch/%d?kind=base" % work.id,
                 "/api/v1/docs/batches/%d/base/import" % work.id,
                 "支持拖入图片 / xlsx"),
                ("手填 / 改色素成分", "打开基础料列表逐行改（主要成分 / 英文名 / CAS / 浓度%）",
                 "/qa/docs/base/prepare/%d" % work.id, "", ""),
                ("补英文名 / CAS", "按成分表同名原料 + 内置对照表把英文名和 CAS 补上",
                 "/qa/docs/base/enrich/%d" % work.id, "", ""),
            ]
        cards = []
        for label, desc, url, upload, od in items:
            attrs = ' data-link="%s"' % url
            if upload:
                attrs += ' data-upload="%s"' % upload
            hint = ('<div class="drop">%s</div>' % od) if od else ""
            cards.append('<div class="item"%s><div class="t">%s</div><div class="d">%s</div>%s</div>'
                         % (attrs, label, desc, hint))
        html = (CHOOSE_PAGE.replace("__TITLE__", title)
                .replace("__WORK__", work.name or "")
                .replace("__EXTRA__", extra)
                .replace("__ITEMS__", "".join(cards))
                .replace("__ID__", str(work.id)))
        return request.make_response(html, headers=[("Content-Type", "text/html; charset=utf-8"),
                                                     ("Cache-Control", "no-store, max-age=0")])

    @http.route("/qa/docs/batches", type="http", auth="user", methods=["GET"])
    def batches_page(self, **kw):
        """批次查询已并回列表界面（列表自带筛选/分组），旧地址直接跳回去。"""
        return request.redirect("/web#action=218&model=qa.doc.batch&view_type=list")
        Work = request.env["qa.doc.batch"]
        q = (kw.get("q") or "").strip()
        state = (kw.get("state") or "").strip()
        product_id = (kw.get("product_id") or "").strip()
        date_from = (kw.get("date_from") or "").strip()
        date_to = (kw.get("date_to") or "").strip()
        domain = []
        if q:
            domain += ["|", "|", "|", "|",
                       ("name", "ilike", q), ("lot_no", "ilike", q),
                       ("trade_name", "ilike", q), ("flavor_name", "ilike", q),
                       ("product_id.name", "ilike", q)]
        if state:
            domain.append(("state", "=", state))
        if product_id.isdigit():
            domain.append(("product_id", "=", int(product_id)))
        if date_from:
            domain.append(("prod_date", ">=", date_from))
        if date_to:
            domain.append(("prod_date", "<=", date_to))
        works = Work.search(domain, order="id desc", limit=500)
        labels = dict(Work._fields["state"].selection)
        rows = []
        for w in works:
            rows.append(
                '<tr><td><a href="/web#id=%d&amp;model=qa.doc.batch&amp;view_type=form">%s</a></td>'
                '<td>%s</td><td>%s</td><td>%s</td><td>%s</td>'
                '<td><span class="tag %s">%s</span></td><td>%d</td></tr>'
                % (w.id, w.name or "", (w.product_id.display_name or ""), w.lot_no or "",
                   w.prod_date or "", w.trade_name or "", w.state, labels.get(w.state, w.state),
                   len(w.artifact_ids))
            )
        states = "".join('<option value="%s"%s>%s</option>' % (k, " selected" if k == state else "", v)
                         for k, v in (Work._fields["state"].selection or []))
        products = "".join('<option value="%s"%s>%s</option>' % (p.id, " selected" if str(p.id) == product_id else "", p.display_name)
                            for p in request.env["product.product"].search([], limit=300))
        html = (BATCH_PAGE.replace("__Q__", q).replace("__STATES__", states)
                .replace("__PRODUCTS__", products).replace("__DATE_FROM__", date_from)
                .replace("__DATE_TO__", date_to).replace("__ROWS__", "".join(rows) or '<tr><td colspan="7" style="color:#8a94a3">没有符合条件的作业单</td></tr>')
                .replace("__COUNT__", str(len(works)))
                .replace("__FILTER_TXT__", "、".join([x for x in [
                    ("关键词：" + q) if q else "",
                    ("状态：" + labels.get(state, state)) if state else "",
                    ("日期：" + date_from + " ~ " + date_to) if (date_from or date_to) else "",
                ] if x]) or "全部"))
        return request.make_response(html, headers=[("Content-Type", "text/html; charset=utf-8"),
                                                     ("Cache-Control", "no-store, max-age=0")])

    @http.route("/qa/docs/help", type="http", auth="user", methods=["GET"])
    def help_page(self, **kw):
        return request.make_response(HELP_PAGE, headers=[("Content-Type", "text/html; charset=utf-8"),
                                                         ("Cache-Control", "no-store, max-age=0")])

    @http.route("/qa/docs/about", type="http", auth="user", methods=["GET"])
    def about_page(self, **kw):
        """系统信息：各模块版本、数据库、Odoo 版本——升级/排查时先看这里。"""
        import odoo.release

        names = ["qa_docs", "qa_base", "platform_core", "qa_capsule", "qa_flavor"]
        mods = request.env["ir.module.module"].sudo().search([("name", "in", names)])
        by_name = {m.name: m for m in mods}
        rows = []
        for name in names:
            mod = by_name.get(name)
            rows.append(
                "<tr><td>%s</td><td>%s</td><td>%s</td></tr>"
                % (name,
                   mod.latest_version if mod else "未安装",
                   "已安装" if mod and mod.state == "installed" else (mod.state if mod else "—")))
        html = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>系统信息</title><style>
body{font-family:system-ui,"Microsoft YaHei",sans-serif;max-width:760px;margin:40px auto;padding:0 16px;color:#1f2d3d}
h1{font-size:22px}table{border-collapse:collapse;width:100%%;margin:12px 0}
td,th{border:1px solid #dde3ea;padding:8px 10px;text-align:left;font-size:14px}
th{background:#f5f7fa}code{background:#f2f4f7;padding:1px 5px;border-radius:4px}
.note{background:#fff8e6;border:1px solid #ffe1a8;padding:10px 12px;border-radius:8px;font-size:14px}
</style></head><body>
<h1>成分合规工作台 · 系统信息</h1>
<table>
<tr><th>模块</th><th>版本</th><th>状态</th></tr>
%s
</table>
<p>Odoo 版本：<code>%s</code>　数据库：<code>%s</code></p>
<div class="note">
升级方法：停 Odoo → 用新版 <code>addons</code> 覆盖 → 
<code>python odoo-bin -c odoo.conf -d %s -u qa_docs --stop-after-init</code> → 启动。
</div>
<p style="margin-top:18px"><a href="/web">← 返回系统</a></p>
</body></html>""" % (
            "".join(rows), odoo.release.version, request.env.cr.dbname, request.env.cr.dbname)
        return request.make_response(html, headers=[("Content-Type", "text/html; charset=utf-8"),
                                                    ("Cache-Control", "no-store, max-age=0")])

    @http.route("/qa/docs/base/page/<int:work_id>", type="http", auth="user", methods=["GET"])
    def base_page(self, work_id, **kw):
        """色素成分一页式编辑（识图 + 手改 + 补英文名 + 保存，不跳页）。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("作业单不存在或已删除。")
        html = (BASE_PAGE.replace("__WORK__", work.name or str(work.id))
                .replace("__ID__", str(work.id))
                .replace("__BACK__", "/web#id=%d&model=qa.doc.batch&view_type=form" % work.id))
        return request.make_response(html, headers=[("Content-Type", "text/html; charset=utf-8"),
                                                     ("Cache-Control", "no-store, max-age=0")])

    @http.route("/qa/docs/base/prepare/<int:work_id>", type="http", auth="user", methods=["GET"])
    def base_prepare(self, work_id, **kw):
        """备好客户版/海关版两条基础料记录，然后打开列表页。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("作业单不存在或已删除。")
        Base = request.env["qa.doc.base"]
        for market in ("customer", "customs"):
            if not Base.find_for(work, market):
                Base.create({"work_id": work.id, "market": market, "source": "manual"})
        return request.redirect("/web#model=qa.doc.base&view_type=list")

    @http.route("/qa/docs/base/enrich/<int:work_id>", type="http", auth="user", methods=["GET"])
    def base_enrich(self, work_id, **kw):
        """补英文名/CAS，然后回基础料列表。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("作业单不存在或已删除。")
        try:
            work.action_enrich_base()
        except Exception:                                        # noqa: BLE001
            pass
        return request.redirect("/web#model=qa.doc.base&view_type=list")

    @http.route("/qa/docs/template/<int:tpl_id>/download", type="http", auth="user", methods=["GET"])
    def template_download(self, tpl_id, **kw):
        tpl = request.env["qa.doc.template"].browse(tpl_id).exists()
        if not tpl:
            raise UserError("模板不存在或已删除。")
        att = tpl.attachment_id
        if not att:
            raise UserError("这个模板没有附件文件。")
        data = _attachment_bytes(att)
        if not data:
            raise UserError("模板附件是空的。")
        return request.make_response(data, headers=[
            ("Content-Type", "application/octet-stream"),
            ("Content-Disposition", 'attachment; filename="%s"' % (att.name or "template.docx")),
        ])

    @http.route("/qa/docs/template/<int:tpl_id>/view", type="http", auth="user", methods=["GET"])
    def template_view(self, tpl_id, **kw):
        """模板文件转 PDF 在浏览器里看（和产物查看同一套缓存）。"""
        import shutil
        import tempfile

        tpl = request.env["qa.doc.template"].browse(tpl_id).exists()
        if not tpl:
            raise UserError("模板不存在或已删除。")
        att = tpl.attachment_id
        data = _attachment_bytes(att) if att else b""
        if not data:
            raise UserError("这个模板没有附件文件。")
        name = att.name or "template.docx"
        sha = hashlib.sha256(data).hexdigest()
        cache_dir = os.path.join(odoo_config["data_dir"], "qa_docs", "pdf_cache")
        os.makedirs(cache_dir, exist_ok=True)
        cached = os.path.join(cache_dir, sha + ".pdf")
        if os.path.exists(cached):
            with open(cached, "rb") as fh:
                payload = fh.read()
        else:
            payload = self._to_pdf(data, name, "qa_docs_tpl_")
            with open(cached, "wb") as fh:
                fh.write(payload)
        from urllib.parse import quote

        base = os.path.splitext(name)[0]
        ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", base) or "template"
        cd = 'inline; filename="%s.pdf"; filename*=UTF-8\'\'%s.pdf' % (ascii_name, quote(base))
        return request.make_response(payload, headers=[
            ("Content-Type", "application/pdf"),
            ("Content-Disposition", cd),
        ])

    @http.route("/qa/docs/view/artifact/<int:art_id>", type="http", auth="user", methods=["GET"])
    def artifact_view(self, art_id, **kw):
        """在浏览器里直接看产物：转成 PDF 内联返回（docx/xlsx 都走这条路）。"""
        import shutil
        import tempfile

        user = request.env.user
        if not (
            user.has_group("qa_docs.group_docs_user")
            or user.has_group("qa_docs.group_docs_manager")
            or user.has_group("base.group_system")
        ):
            raise AccessError("这个查看地址只对资料组开放。")
        art = request.env["qa.doc.batch.artifact"].browse(art_id).exists()
        if not art:
            raise UserError("这个产物不存在或已删除。")
        if not self._soffice_path():
            raise UserError("服务器没有 LibreOffice，无法预览；请先下载。")
        data = self._artifact_bytes(art)
        if data is None:
            raise UserError("磁盘上的文件不在了，请在对应步骤重新生成。")
        # 已经缓存过就直接给
        sha = hashlib.sha256(data).hexdigest()
        cache_dir = os.path.join(odoo_config["data_dir"], "qa_docs", "pdf_cache")
        os.makedirs(cache_dir, exist_ok=True)
        cached = os.path.join(cache_dir, sha + ".pdf")
        if os.path.exists(cached):
            with open(cached, "rb") as fh:
                payload = fh.read()
        else:
            payload = self._to_pdf(data, art.file_name, "qa_docs_view_")
            with open(cached, "wb") as fh:
                fh.write(payload)
        # 头字段只能是 latin-1：中文文件名走 RFC 5987 的 filename*，另给一个 ASCII 兜底名
        from urllib.parse import quote

        base_name = os.path.splitext(art.file_name or "file")[0]
        ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", base_name) or "file"
        cd = "inline; filename=\"%s.pdf\"; filename*=UTF-8''%s.pdf" % (ascii_name, quote(base_name))
        return request.make_response(payload, headers=[
            ("Content-Type", "application/pdf"),
            ("Content-Disposition", cd),
        ])

    @http.route("/qa/docs/download/artifact/<int:art_id>", type="http", auth="user", methods=["GET"])
    def artifact_raw(self, art_id, **kw):
        """原生视图里点「下载」直接拿到文件（不经过 JSON）。"""
        user = request.env.user
        if not (
            user.has_group("qa_docs.group_docs_user")
            or user.has_group("qa_docs.group_docs_manager")
            or user.has_group("base.group_system")
        ):
            raise AccessError("这个下载地址只对资料组开放。")
        art = request.env["qa.doc.batch.artifact"].browse(art_id).exists()
        if not art:
            raise UserError("这个产物不存在或已删除。")
        data = self._artifact_bytes(art)
        if data is None:
            raise UserError("磁盘上的文件不在了，请在对应步骤重新生成。")
        from urllib.parse import quote

        file_name = art.file_name or "file"
        base, ext = os.path.splitext(file_name)
        ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", base) or "file"
        cd = "attachment; filename=\"%s%s\"; filename*=UTF-8''%s" % (
            ascii_name, ext, quote(file_name))
        return request.make_response(
            data,
            headers=[
                ("Content-Type", "application/octet-stream"),
                ("Content-Disposition", cd),
            ],
        )

    @http.route("/qa/docs/print/batch/<int:work_id>", type="http", auth="user", methods=["GET"])
    def print_batch_pdf(self, work_id, **kw):
        """作业单打印：QWeb HTML → LibreOffice 转 PDF（本机没有 wkhtmltopdf）。"""
        import pathlib
        import shutil
        import subprocess
        import tempfile

        user = request.env.user
        if not (
            user.has_group("qa_docs.group_docs_user")
            or user.has_group("qa_docs.group_docs_manager")
            or user.has_group("base.group_system")
        ):
            raise AccessError("打印只对资料组开放。")
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("作业单不存在或已删除。")
        html, _kind = request.env["ir.actions.report"]._render_qweb_html(
            "qa_docs.report_qa_doc_batch", [work.id])
        soffice = self._soffice_path()
        if not soffice:
            raise UserError("服务器没有 LibreOffice，无法转 PDF。")
        payload = self._to_pdf(html, "print.html", "qa_docs_print_")
        return request.make_response(payload, headers=[
            ("Content-Type", "application/pdf"),
            ("Content-Disposition", 'inline; filename="print-%s.pdf"' % (work.name or work.id)),
        ])

    @http.route("/qa/docs/upload/batch/<int:work_id>", type="http", auth="user", methods=["GET"])
    def upload_page(self, work_id, **kw):
        """独立的拖拽上传页（不让自定义 OWL 控件碰主界面）：成分表 / 两张记录表。"""
        user = request.env.user
        if not (
            user.has_group("qa_docs.group_docs_user")
            or user.has_group("qa_docs.group_docs_manager")
            or user.has_group("base.group_system")
        ):
            raise AccessError("这个上传页只对资料组开放。")
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("作业单不存在或已删除。")
        kind = (kw.get("kind") or "formula").strip()
        if kind == "base":
            action_url = "/api/v1/docs/batches/%d/base/import" % work.id
            title = "① 拖色素成分的图/表进来 → 认出基础料（主要成分 / CAS / 浓度%）"
            fields = """
              <div class="row"><label>写到哪一版</label>
                <select id="market" style="flex:1;padding:8px;border:1px solid #ccd2da;border-radius:6px">
                  <option value="customer">客户版</option>
                  <option value="customs">海关版</option>
                </select></div>
              <div class="row"><label>也可以贴图</label>
                <span style="font-size:12px;color:#777">截图后在这页直接 Ctrl+V 粘贴图片</span></div>"""
        elif kind == "coa":
            action_url = "/api/v1/docs/batches/%d/coa" % work.id
            title = "拖两张记录表进来：带出批号/生产日期 + 出 CoA"
            # 两张图都从上面的拖拽区进（先放图一、再放图二），这里不再放重复的"选择文件"行
            fields = """
              <div class="row"><label>说明</label>
                <span style="font-size:12px;color:#777">先把检测记录表（图一）拖进上面的框，再拖标识记录表（图二）；两张齐了按钮才可点。生成后回作业单查看。</span></div>"""
        else:
            action_url = "/api/v1/docs/batches/%d/formula/import" % work.id
            title = "① 把成分表（xlsx）拖进来 → 导入"
            fields = """
              <div class="row"><label>成分表（xlsx）</label>
                <input type="file" id="xls" accept=".xlsx,.xls"></div>
              <div class="row"><label>香精编号</label>
                <input type="text" id="code" placeholder="如 SS-102398-5（表里认不出时必填）"></div>
              <div class="row"><label>批号（可选）</label>
                <input type="text" id="lot" placeholder="如 261126-001"></div>
              <div class="row"><label>生产日期（可选）</label>
                <input type="date" id="date"></div>"""
        if kind == "coa":
            html = (COA_PAGE.replace("__WORK__", work.name or str(work.id))
                    .replace("__ACTION__", action_url)
                    .replace("__BACK__", "/web#id=%d&model=qa.doc.batch&view_type=form" % work.id))
            return request.make_response(html, headers=[("Content-Type", "text/html; charset=utf-8"),
                                                     ("Cache-Control", "no-store, max-age=0")])
        html = (PAGE_TEMPLATE.replace("__TITLE__", title)
                .replace("__ACTION__", action_url)
                .replace("__KIND__", kind)
                .replace("__FIELDS__", fields)
                .replace("__WORK__", work.name or str(work.id))
                .replace("__BACK__", "/web#id=%d&model=qa.doc.batch&view_type=form" % work.id))
        return request.make_response(html, headers=[("Content-Type", "text/html; charset=utf-8"),
                                                     ("Cache-Control", "no-store, max-age=0")])
