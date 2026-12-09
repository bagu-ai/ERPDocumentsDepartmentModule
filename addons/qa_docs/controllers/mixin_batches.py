# -*- coding: utf-8 -*-
"""JSON 接口：作业单、五步步骤、成分核对运行、屏幕核对。"""
import base64
import hashlib
import os
import re
import tempfile

from odoo import http
from odoo.exceptions import AccessError, UserError
from odoo.http import request

from .common import API, api, body, d, dt, err, m2o, ok, paging, s, selection
from ..services import formula_sheet


class BatchesMixin:
    @http.route(API + "/batches", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def batches(self, **kw):
        Work = request.env["qa.doc.batch"]
        args = request.httprequest.args
        domain = [("active", "=", True)]
        state = (args.get("state") or "").strip()
        if state:
            domain.append(("state", "=", state))
        # 作废单也留在列表里（数据库里保留，方便查看）；要只看作废就传 state=void
        q = (args.get("q") or "").strip()
        if q:
            domain += [
                "|", "|", "|",
                ("name", "ilike", q),
                ("lot_no", "ilike", q),
                ("flavor_name", "ilike", q),
                ("flavor_code", "ilike", q),
            ]
        page, limit, offset = paging(20)
        total = Work.search_count(domain)
        rows = Work.search(domain, order="id desc", limit=limit, offset=offset)
        all_works = Work.search([("active", "=", True)])
        return {
            "total": total,
            "page": page,
            "page_size": limit,
            "items": [self._ser_work(w) for w in rows],
            "steps_catalog": [
                {"code": c, "label": l}
                for c, l in request.env["qa.doc.batch.step"]._fields["code"].selection
            ],
            "stats": {
                "total": len(all_works),
                "running": len(all_works.filtered(lambda w: w.state == "running")),
                "done": len(all_works.filtered(lambda w: w.state == "done")),
                "draft": len(all_works.filtered(lambda w: w.state == "draft")),
                "artifacts": request.env["qa.doc.batch.artifact"].search_count(
                    [("work_id", "in", all_works.ids or [0])]
                ),
            },
        }

    @http.route(API + "/batches/<int:work_id>", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def batch_detail(self, work_id, **kw):
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        return self._ser_work(work, with_steps=True)

    @http.route(
        API + "/batches/<int:work_id>/conclude",
        type="http", auth="user", methods=["POST"], csrf=False,
    )
    @api
    def batch_conclude(self, work_id, **kw):
        """定论：五步全部完成或跳过才允许收口；少哪一步就报哪一步。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        result = work.conclude()
        return {"result": result, "work": self._ser_work(work, with_steps=True)}

    @http.route(API + "/batches/<int:work_id>/void", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_void(self, work_id, **kw):
        """作废作业单：状态置已作废，并释放生产批次（同批次可以重新开单）。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        work.void_now()
        return self._ser_work(work, with_steps=True)

    @http.route(API + "/batches/<int:work_id>/params", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_params(self, work_id, **kw):
        """手填/改作业单参数：香型、香精编号、粒径、单粒重、批号、生产日期。

        正常应由成分表与两张记录表自动带出；这一步是给人补/改的口子（PCT 报「还差…」时用）。
        """
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        data = body()
        wvals = {}
        for key in ("trade_name", "flavor_name", "flavor_code", "particle_size", "unit_weight"):
            if key in data:
                wvals[key] = (data.get(key) or "").strip() or None
        if "customer_id" in data:
            # 发货商换了，后面几步的版式也就跟着换；空值表示回到通用版式
            wvals["customer_id"] = int(data.get("customer_id") or 0) or None
        if wvals:
            work.write(wvals)
        bvals = {}
        lot = (data.get("lot_no") or "").strip()
        if "lot_no" in data and lot and lot != "-":
            bvals["lot_no"] = lot
        prod_date = (data.get("production_date") or "").strip()
        if "production_date" in data and prod_date:
            bvals["production_date"] = prod_date
        if bvals and work.batch_id:
            work.batch_id.sudo().write(bvals)
        return self._ser_work(work, with_steps=True)

    @http.route(API + "/batches/blank", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_blank(self, **kw):
        """开一张空白作业单：产品/批次等第①步导入成分表时自动认（不弹任何表单）。"""
        data = body()
        work = request.env["qa.doc.batch"].create({
            "customer_id": int(data.get("customer_id") or 0) or None,
            "flavor_name": (data.get("flavor_name") or "").strip() or None,
            "flavor_code": (data.get("flavor_code") or "").strip() or None,
            "particle_size": (data.get("particle_size") or "").strip() or None,
            "unit_weight": (data.get("unit_weight") or "").strip() or None,
            "note": (data.get("note") or "").strip() or None,
        })
        return self._ser_work(work, with_steps=True)

    @http.route(API + "/pending-batches", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def pending_batches(self, **kw):
        """还没开作业单的批次：资料部认领用（产品/批号/日期都是现成的，不用再打一遍）。"""
        args = request.httprequest.args
        q = (args.get("q") or "").strip()
        batches = request.env["qa.doc.batch"].pending_batches()
        if q:
            low = q.lower()
            batches = batches.filtered(
                lambda b: low in (b.name or "").lower()
                or low in (b.lot_no or "").lower()
                or low in (b.product_id.name or "").lower()
                or low in (b.product_id.default_code or "").lower()
            )
        items = []
        for b in batches[:100]:
            items.append(
                {
                    "id": b.id,
                    "name": s(b.name),
                    "lot_no": s(b.lot_no),
                    "production_date": d(b.production_date),
                    "qty": b.qty,
                    "state": b.state,
                    "state_label": selection(b, "state"),
                    "product": {
                        "id": b.product_id.id,
                        "name": s(b.product_id.name),
                        "code": s(b.product_id.default_code),
                    },
                }
            )
        return {"total": len(batches), "items": items}

    @http.route(API + "/batches", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_create(self, **kw):
        data = body()
        Work = request.env["qa.doc.batch"]
        raw_batch = data.get("batch_id")
        if raw_batch:
            # 从已有批次开单：批次是上游建好的，这里只建作业单
            batch = request.env["qa.batch"].browse(int(raw_batch)).exists()
            if not batch:
                raise UserError("批次不存在。")
            if Work.search_count([("batch_id", "=", batch.id)]):
                raise UserError("该批次已有作业单，请直接在列表里打开。")
            work = Work.create(
                {
                    "batch_id": batch.id,
                    "customer_id": int(data.get("customer_id") or 0) or None,
                    "flavor_name": (data.get("flavor_name") or "").strip() or None,
                    "flavor_code": (data.get("flavor_code") or "").strip() or None,
                    "particle_size": (data.get("particle_size") or "").strip() or None,
                    "unit_weight": (data.get("unit_weight") or "").strip() or None,
                    "note": (data.get("note") or "").strip() or None,
                }
            )
            payload = self._ser_work(work, with_steps=True)
            payload["product_created"] = False
            return payload
        raw_product = data.get("product_id")
        product_text = (data.get("product_text") or "").strip()
        created = False
        if product_text:
            # 操作人员自己填「编号 品名」；库里没有就建一个产品（不再逼人去下拉里挑）
            product, created = Work.resolve_product(product_text)
        elif raw_product:
            product = request.env["product.product"].browse(int(raw_product)).exists()
            if not product:
                raise UserError("产品不存在。")
        else:
            raise UserError("请填产品（编号 + 品名）。")
        lot_no = (data.get("lot_no") or "").strip() or None
        prod_date = (data.get("production_date") or "").strip() or None
        Batch = request.env["qa.batch"]
        batch = Batch.find_batch("capsule", product.id, lot_no, prod_date)
        if not batch:
            batch = Batch.create(
                {
                    "batch_type": "capsule",
                    "product_id": product.id,
                    "lot_no": lot_no or "-",
                    "production_date": prod_date,
                    "state": "running",
                }
            )
        if request.env["qa.doc.batch"].search_count([("batch_id", "=", batch.id)]):
            raise UserError("该批次已有作业单，请直接在列表里打开。")
        work = request.env["qa.doc.batch"].create(
            {
                "batch_id": batch.id,
                "customer_id": int(data.get("customer_id") or 0) or None,
                "flavor_name": (data.get("flavor_name") or "").strip() or None,
                "flavor_code": (data.get("flavor_code") or "").strip() or None,
                "particle_size": (data.get("particle_size") or "").strip() or None,
                "unit_weight": (data.get("unit_weight") or "").strip() or None,
                "note": (data.get("note") or "").strip() or None,
            }
        )
        payload = self._ser_work(work, with_steps=True)
        payload["product_created"] = created
        return payload

    @http.route(
        API + "/batches/<int:work_id>/steps/<string:code>",
        type="http", auth="user", methods=["POST"], csrf=False,
    )
    @api
    def batch_step_update(self, work_id, code, **kw):
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        step = work.step_ids.filtered(lambda r: r.code == code)
        if not step:
            raise UserError("没有这一步：%s" % code)
        data = body()
        vals = {}
        if data.get("state"):
            if data["state"] not in dict(
                request.env["qa.doc.batch.step"]._fields["state"].selection
            ):
                raise UserError("步骤状态不合法：%s" % data["state"])
            vals["state"] = data["state"]
        if "conclusion" in data:
            vals["conclusion"] = (data.get("conclusion") or "").strip() or None
        if "note" in data:
            vals["note"] = (data.get("note") or "").strip() or None
        if vals:
            step.write(vals)
        work._sync_state()
        return self._ser_work(work, with_steps=True)

    @http.route(
        API + "/batches/<int:work_id>/artifacts",
        type="http", auth="user", methods=["POST"], csrf=False,
    )
    @api
    def batch_artifact_add(self, work_id, **kw):
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        data = body()
        step_code = (data.get("step_code") or "").strip()
        if step_code not in dict(request.env["qa.doc.batch.step"]._fields["code"].selection):
            raise UserError("请指定产物属于哪一步。")
        file_name = (data.get("file_name") or "").strip()
        if not file_name:
            raise UserError("请填文件名。")
        request.env["qa.doc.batch.artifact"].create(
            {
                "work_id": work.id,
                "step_code": step_code,
                "market": data.get("market") or "none",
                "file_name": file_name,
                "file_size": int(data.get("file_size") or 0),
                "kind": data.get("kind") or "docx",
                "path": (data.get("path") or "").strip() or None,
                "file_sha256": (data.get("file_sha256") or "").strip() or None,
            }
        )
        return self._ser_work(work, with_steps=True)

    @staticmethod
    def _ser_screen_line(r):
        return {
            "id": r.id,
            "seq": r.seq,
            "variant": r.variant,
            "variant_label": selection(r, "variant"),
            "flavor_code_label": s(r.flavor_code_label),
            "product_text": s(r.product_text),
            "name_cn": s(r.name_cn),
            "name_en": s(r.name_en),
            "cas_no": s(r.cas_no),
            "cas_missing": bool(r.cas_missing),
            "pct": r.pct,
            "verdict": r.verdict,
            "verdict_label": selection(r, "verdict"),
            "entry": s(r.entry_display),
            "list_code": s(r.list_code),
            "basis": s(r.basis),
            "score": r.score,
            "score_pct": int(round((r.score or 0) * 100)) if r.verdict == "suspect" else None,
            "reason": s(r.reason),
            "severity": r.severity,
            "severity_label": selection(r, "severity"),
        }

    def _ser_screen(self, screen, with_lines=False):
        payload = {
            "id": screen.id,
            "name": s(screen.name),
            "market": screen.market,
            "market_label": selection(screen, "market"),
            "list_codes": s(screen.list_codes),
            "list_text": s(screen.list_text),
            "verdict_label": s(screen.verdict_label),
            "counts": {
                "total": screen.total_count,
                "hit": screen.hit_count,
                "suspect": screen.suspect_count,
                "clear": screen.clear_count,
                "cas_missing": screen.cas_missing_count,
            },
            "run_at": dt(screen.run_at),
            "operator": m2o(screen.operator_id),
            "formulas": [m2o(f) for f in screen.formula_ids],
            "file": {
                "name": s(screen.file_name),
                "size": screen.file_size,
                "sha256": s(screen.file_sha256),
                "path": s(screen.file_path),
            }
            if screen.file_name
            else None,
        }
        if with_lines:
            lines = screen.line_ids.sorted(lambda r: (r.seq, r.id))
            payload["lines"] = [self._ser_screen_line(r) for r in lines]
            suspects, order = {}, []
            for r in lines:
                if r.verdict != "suspect":
                    continue
                key = (r.canonical_name or r.name_cn, r.entry_display)
                got = suspects.get(key)
                if got is None:
                    got = suspects[key] = {
                        "name_cn": s(r.name_cn),
                        "cas_no": s(r.cas_no),
                        "pct": r.pct,
                        "entry": s(r.entry_display),
                        "score": r.score,
                        "score_pct": int(round((r.score or 0) * 100)),
                        "severity": r.severity,
                        "severity_label": selection(r, "severity"),
                        "reason": s(r.reason),
                        "rows": 0,
                        "flavors": [],
                    }
                    order.append(key)
                got["rows"] += 1
                if r.flavor_code_label not in got["flavors"]:
                    got["flavors"].append(r.flavor_code_label)
            payload["suspects"] = [suspects[k] for k in order]
        return payload

    @http.route(API + "/batches/<int:work_id>/screen", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_screen_run(self, work_id, **kw):
        """按口径跑核对：数据库配方成分 × 启用清单，落库并出表。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        data = body()
        markets = data.get("markets") or [m for m, _l in request.env["qa.doc.screen"]._fields["market"].selection]
        if not isinstance(markets, list) or not markets:
            raise UserError("请指定核对口径。")
        Screen = request.env["qa.doc.screen"]
        screens = []
        for market in markets:
            if market not in dict(Screen._fields["market"].selection):
                raise UserError("核对口径不合法：%s" % market)
            screens.append(Screen.run_for_work(work, market))
        return {
            "screens": [self._ser_screen(sc, with_lines=True) for sc in screens],
            "work": self._ser_work(work, with_steps=True),
        }

    @http.route(API + "/screens/<int:screen_id>", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def screen_detail(self, screen_id, **kw):
        screen = request.env["qa.doc.screen"].browse(screen_id).exists()
        if not screen:
            raise UserError("核对记录不存在或无权访问。")
        return self._ser_screen(screen, with_lines=True)

    @http.route(API + "/screens/<int:screen_id>/export", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def screen_export(self, screen_id, **kw):
        """按库里现存的结论重新出表，前端解 base64 直接下载。"""
        screen = request.env["qa.doc.screen"].browse(screen_id).exists()
        if not screen:
            raise UserError("核对记录不存在或无权访问。")
        file_name, data = screen.export_bytes()
        return {
            "file_name": file_name,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "content_base64": base64.b64encode(data).decode("ascii"),
        }

    @http.route(
        API + "/batches/<int:work_id>/formula/blocks", type="http", auth="user", methods=["POST"], csrf=False,
    )
    @api
    def batch_formula_blocks(self, work_id, **kw):
        """成分表里有哪些配方块：给「选配方」窗口列出来（只读，不写库）。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        path, file_name = self._save_upload(exts=(".xlsx", ".xlsm"))
        try:
            book = formula_sheet.load(path)
        except ValueError as exc:
            raise UserError(str(exc)) from exc
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        scope_label = {"customer": "客户", "customs": "海关"}
        blocks = []
        for b in book["blocks"]:
            blocks.append({
                "product": s(b.get("product_raw")),
                "code": s(b.get("code")),
                "flavor_raw": s(b.get("flavor_raw")),
                "scope": b.get("scope") or "",
                "scope_label": scope_label.get(b.get("scope") or "", b.get("scope") or "未标口径"),
                "rows": b.get("count") or 0,
                "pct_finished_sum": b.get("pct_finished_sum"),
                "pct_flavor_sum": b.get("pct_flavor_sum"),
            })
        return {"file_name": file_name, "sheet": book.get("sheet"), "blocks": blocks}

    @http.route(
        API + "/batches/<int:work_id>/formula/import",
        type="http", auth="user", methods=["POST"], csrf=False,
    )
    @api
    def batch_formula_import(self, work_id, **kw):
        """上传调香师的成分表 → 读成客户版/海关版配方行。

        默认只预览（dry run），表单字段 apply=1 才真落库。落库是整份替换：
        同一产品+香精编号+版本的旧行会被新的替代，kind（载体）沿用。
        """
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        path, file_name = self._save_upload(exts=(".xlsx", ".xlsm"))
        raw = (request.httprequest.form.get("apply") or "").strip().lower()
        apply = raw in ("1", "true", "yes", "on")
        lot_no = (request.httprequest.form.get("lot_no") or "").strip() or None
        prod_date = (request.httprequest.form.get("production_date") or "").strip() or None
        # 第①步那张「作业单参数」卡：导入前先把香精编号/名称、粒径、单粒重写进作业单
        force_product = (request.httprequest.form.get("block_product") or "").strip() or None
        # 上传页填的「香精编号」是写作业单用的，不是用来挑成分表区块的（挑区块用 product_raw/code 只有当用户明确选了区块）
        force_code = (request.httprequest.form.get("block_code") or "").strip() or None
        params = {}
        for key, fld in (("flavor_code", "flavor_code"), ("flavor_name", "flavor_name"),
                         ("particle_size", "particle_size"), ("unit_weight", "unit_weight")):
            val = (request.httprequest.form.get(key) or "").strip()
            if val:
                params[fld] = val
        if params:
            work.write(params)
        try:
            summary = work.import_formula_sheet(
                path, apply=apply, file_name=file_name,
                lot_no=lot_no, production_date=prod_date,
                force_product=force_product, force_code=force_code,
            )
            try:
                with open(path, "rb") as fh:
                    _raw_formula = fh.read()
            except OSError:
                _raw_formula = b""
            self._archive_intake(work, "formula", file_name, _raw_formula,
                                 parsed=summary,
                                 marker="已写入配方" if apply else "仅预览")
        except UserError as exc:
            msg = str(exc)
            # 失败的导入也留一条，回头知道当时传的是哪份表、报的什么错
            self._archive_intake(work, "formula", file_name,
                                 self._read_file_bytes(path),
                                 marker="导入失败：%s" % msg.splitlines()[0][:120])
            # 「成分表里有 N 套配方」：把候选块带回去，让页面点选后重传（同一份文件）
            if "认不准用哪一套" in msg:
                blocks = list(work.formula_candidates or [])
                if not blocks:                       # 老代码路径：从报错文本里抠
                    for line in msg.splitlines():
                        line = line.strip()
                        if not line.startswith("·"):
                            continue
                        m = re.match(r"^·\s*(.*?)\s*→\s*(.*?)（(\d+) 行）$", line)
                        if m:
                            blocks.append({"product": m.group(1).strip(),
                                           "code": m.group(2).strip(),
                                           "rows": int(m.group(3))})
                # 走正常返回（@api 装饰器会把 dict 包成 {"ok": true, "data": ...}），
                # 页面据 data.ambiguous_blocks 渲染候选列表
                return {"ambiguous_blocks": blocks, "ambiguous_message": msg}
            raise
        except ValueError as exc:
            self._archive_intake(work, "formula", file_name,
                                 self._read_file_bytes(path),
                                 marker="导入失败：%s" % str(exc).splitlines()[0][:120])
            raise UserError(str(exc)) from exc
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        return {
            "summary": summary,
            "work": self._ser_work(work, with_steps=True),
        }

    @http.route(
        API + "/batches/<int:work_id>/formula/fill-cas",
        type="http", auth="user", methods=["POST"], csrf=False,
    )
    @api
    def batch_fill_cas(self, work_id, **kw):
        """配方行缺 CAS 的，按许可添加剂名录（YQ 52/53）按名字补；默认只预览。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        data = body()
        raw = data.get("apply")
        apply = raw in (True, 1, "1", "true", "yes", "on")
        result = work.fill_missing_cas(apply=apply)
        return {"result": result, "work": self._ser_work(work, with_steps=True)}

    @staticmethod
    def _ser_formula_brief(rec):
        """配方在作业单上的摘要：哪一版、多少行（界面显示已导入用）。"""
        if not rec:
            return None
        return {
            "id": rec.id,
            "name": s(rec.name),
            "variant": rec.variant,
            "variant_label": selection(rec, "variant"),
            "rows": len(rec.ingredient_ids),
            "flavor_code": s(rec.flavor_code),
        }

    @http.route(API + "/batches/<int:work_id>/base/import", type="http", auth="user", methods=["POST"], csrf=False)
    def base_import(self, work_id, **kw):
        """色素成分：拖一张图/一份 xlsx → 认出基础料行 → 写入指定版本（客户版/海关版）。"""
        import os
        import tempfile

        user = request.env.user
        if not (
            user.has_group("qa_docs.group_docs_user")
            or user.has_group("qa_docs.group_docs_manager")
            or user.has_group("base.group_system")
        ):
            raise AccessError("色素成分上传只对资料组开放。")
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("作业单不存在或已删除。")
        upload = request.httprequest.files.get("file")
        if not upload:
            return err("没收到文件：把色素成分的图或 xlsx 拖进框里再点上传。")
        market = (request.httprequest.form.get("market") or "customer").strip()
        if market not in ("customer", "customs"):
            market = "customer"
        raw = upload.read()
        suffix = os.path.splitext(upload.filename or "")[1] or ".png"
        fd, path = tempfile.mkstemp(suffix=suffix)
        os.close(fd)
        try:
            with open(path, "wb") as fh:
                fh.write(raw)
            try:
                result = work.import_base_file(path, market=market, apply=True)
            except UserError as exc:
                self._archive_intake(work, "base", upload.filename or "基础料文件", raw,
                                     marker="导入失败：%s" % str(exc).splitlines()[0][:120])
                return err("识别失败：%s" % exc)
            except ValueError as exc:
                self._archive_intake(work, "base", upload.filename or "基础料文件", raw,
                                     marker="导入失败：%s" % str(exc).splitlines()[0][:120])
                return err("识别失败：%s" % exc)
            self._archive_intake(work, "base", upload.filename or "基础料文件", raw,
                                 parsed=result, marker="已写入基础料")
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        return ok(result)
