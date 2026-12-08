# -*- coding: utf-8 -*-
"""JSON 接口：五步产出——MSDS / CoA / TDS / PCT / 色素成分（基础料）。"""
import base64
import hashlib
import os
import sys
import tempfile
import uuid

from odoo import http
from odoo.exceptions import UserError
from odoo.http import request
from odoo.tools import config as odoo_config

from .common import API, _logger, api, body, dt, m2o, s, selection
from ..services import base_ocr as ocr_service
from ..services.docx_writer import pct as pct_service


class OutputsMixin:
    @staticmethod
    def _ser_msds(rec, with_rows=False):
        payload = {
            "id": rec.id,
            "name": s(rec.name),
            "scope": rec.scope,
            "scope_label": selection(rec, "scope"),
            "lang": rec.lang,
            "lang_label": selection(rec, "lang"),
            "state": rec.state,
            "state_label": selection(rec, "state"),
            "template_text": s(rec.template_text),
            "product_code": s(rec.product_code),
            "flavor": s(rec.flavor),
            "row_count": rec.row_count,
            "missing": rec.missing,
            "hazard_text": s(rec.hazard_text),
            "warnings": [w for w in (rec.warn_text or "").splitlines() if w.strip()],
            "run_at": dt(rec.run_at),
            "operator": m2o(rec.operator_id),
            "file": {
                "name": s(rec.file_name),
                "size": rec.file_size,
                "sha256": s(rec.file_sha256),
                "path": s(rec.file_path),
            }
            if rec.file_name
            else None,
        }
        if with_rows:
            payload["rows"] = rec.rows or []
            payload["tox"] = rec.tox or {}
            payload["hazard"] = rec.hazard_json or {}
        return payload

    @http.route(API + "/batches/<int:work_id>/msds", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_msds_run(self, work_id, **kw):
        """一次出四份 MSDS：客户版/海关版 × 中文/英文。

        第 9 部分那几个数（密度/溶解度/单粒胶囊重/外观/pH/制表人）随请求带上来，
        先存到作业单再填表——下次重出还用这套值。
        """
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        data = body()
        mapping = {
            "density": "msds_density",
            "solubility": "msds_solubility",
            "cap_mg": "msds_cap_mg",
            "appearance": "msds_appearance",
            "ph": "msds_ph",
            "maker": "msds_maker",
        }
        vals = {}
        if "date" in data:
            raw = str(data.get("date") or "").strip()
            vals["msds_date"] = raw or None
        for key, fld in mapping.items():
            if key in data:
                vals[fld] = (str(data.get(key) or "").strip() or None)
        if vals:
            work.write(vals)
        recs = request.env["qa.doc.msds"].run_for_work(work)
        return {
            "msds": [self._ser_msds(rec, with_rows=True) for rec in recs],
            "work": self._ser_work(work, with_steps=True),
        }

    @http.route(API + "/msds/<int:msds_id>", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def msds_detail(self, msds_id, **kw):
        rec = request.env["qa.doc.msds"].browse(msds_id).exists()
        if not rec:
            raise UserError("这份 MSDS 不存在或无权访问。")
        return self._ser_msds(rec, with_rows=True)

    @http.route(API + "/msds/<int:msds_id>/export", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def msds_export(self, msds_id, **kw):
        rec = request.env["qa.doc.msds"].browse(msds_id).exists()
        if not rec:
            raise UserError("这份 MSDS 不存在或无权访问。")
        file_name, data = rec.export_bytes()
        return {
            "file_name": file_name,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "content_base64": base64.b64encode(data).decode("ascii"),
        }

    @staticmethod
    def _ser_coa(rec, with_values=False):
        if not rec:
            return None
        payload = {
            "id": rec.id,
            "name": s(rec.name),
            "state": rec.state,
            "state_label": selection(rec, "state"),
            "lab_name": s(rec.lab_name),
            "ident_name": s(rec.ident_name),
            "flavor": s(rec.flavor),
            "product_code": s(rec.product_code),
            "lot": s(rec.lot),
            "issue": s(rec.issue),
            "missing": [w for w in (rec.missing_text or "").split("、") if w],
            "warnings": [w for w in (rec.warn_text or "").splitlines() if w.strip()],
            "run_at": dt(rec.run_at),
            "operator": m2o(rec.operator_id),
            "file": {
                "name": s(rec.file_name),
                "size": rec.file_size,
                "sha256": s(rec.file_sha256),
                "path": s(rec.file_path),
            }
            if rec.file_name
            else None,
        }
        if with_values:
            payload["values"] = rec.values or {}
            payload["parts"] = rec.parts or {}
            payload["trace"] = rec.trace or {}
        return payload

    @http.route(API + "/batches/<int:work_id>/coa", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_coa_run(self, work_id, **kw):
        """两张记录表（图一/图二）→ 一份英文 CoA。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        lab_path, lab_name = self._save_upload(field_name="lab")
        try:
            ident_path, ident_name = self._save_upload(field_name="ident")
        except Exception:
            try:
                os.remove(lab_path)
            except OSError:
                pass
            raise
        issue = (request.httprequest.form.get("issue") or "").strip() or None
        _lab_raw = _ident_raw = b""
        try:
            result = request.env["qa.doc.coa"].run_for_work(
                work, lab_path, ident_path, interpreter=self._ocr_python(),
                issue=issue, lab_name=lab_name, ident_name=ident_name,
            )
            # 先把两张原图读进来（下面的 finally 会把临时文件删掉）
            try:
                with open(lab_path, "rb") as fh:
                    _lab_raw = fh.read()
                with open(ident_path, "rb") as fh:
                    _ident_raw = fh.read()
            except OSError:
                _lab_raw = _ident_raw = b""
        except ValueError as exc:
            _lab_raw = self._read_file_bytes(lab_path)
            _ident_raw = self._read_file_bytes(ident_path)
            _why = "导入失败：%s" % str(exc).splitlines()[0][:120]
            self._archive_intake(work, "lab", lab_name, _lab_raw, marker=_why)
            self._archive_intake(work, "ident", ident_name, _ident_raw, marker=_why)
            raise UserError(str(exc)) from exc
        finally:
            for path in (lab_path, ident_path):
                try:
                    os.remove(path)
                except OSError:
                    pass
        _rec = work.coa_ids[:1]
        _parts = (_rec.parts or {}) if _rec else {}
        # CoA 记录里已经存了两张原图（coa.lab_image / ident_image），导入资料直接
        # 挂这两个现成附件，不再复制一份，省一半空间
        _att = request.env["ir.attachment"].sudo()
        _lab_att = _ident_att = _att.browse()
        if _rec:
            _lab_att = _att.search([
                ("res_model", "=", "qa.doc.coa"), ("res_id", "=", _rec.id),
                ("res_field", "=", "lab_image")], limit=1)
            _ident_att = _att.search([
                ("res_model", "=", "qa.doc.coa"), ("res_id", "=", _rec.id),
                ("res_field", "=", "ident_image")], limit=1)
        self._archive_intake(work, "lab", lab_name, _lab_raw,
                             parsed=_parts.get("lab"), marker="已生成 CoA",
                             attachment=_lab_att or None)
        self._archive_intake(work, "ident", ident_name, _ident_raw,
                             parsed=_parts.get("ident"), marker="已生成 CoA",
                             attachment=_ident_att or None)
        rec = work.coa_ids[:1]
        return {
            "coa": self._ser_coa(rec, with_values=True),
            "result": result["coa"],
            "work": self._ser_work(work, with_steps=True),
        }

    @classmethod
    def _coa_rows(cls, rec):
        """「CoA 上印什么」那张表：值 + 从哪儿来（记录表项 ↔ CoA 行）。"""
        vals = rec.values or {}
        trace = rec.trace or {}
        rows = []
        for key, item_label, line_label in cls.COA_FIELDS:
            if key not in vals:
                continue
            rows.append({
                "key": key,
                "item": item_label,
                "line": line_label,
                "value": s(vals.get(key)),
                "source": cls._COA_SOURCE.get(trace.get(key), "手填"),
            })
        return rows

    @http.route(API + "/coa/<int:coa_id>/values", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def coa_values(self, coa_id, **kw):
        """存「CoA 上印什么」表里改过的值，并按新值重出一份 docx。"""
        rec = request.env["qa.doc.coa"].browse(coa_id).exists()
        if not rec:
            raise UserError("这份 CoA 不存在或无权访问。")
        data = body()
        rec.update_values(data.get("values") or {})
        return {"coa": self._ser_coa(rec, with_values=True), "rows": self._coa_rows(rec)}

    @http.route(API + "/coa/<int:coa_id>", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def coa_detail(self, coa_id, **kw):
        rec = request.env["qa.doc.coa"].browse(coa_id).exists()
        if not rec:
            raise UserError("这份 CoA 不存在或无权访问。")
        payload = self._ser_coa(rec, with_values=True)
        payload["rows"] = self._coa_rows(rec)
        return payload

    @http.route(API + "/coa/<int:coa_id>/export", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def coa_export(self, coa_id, **kw):
        rec = request.env["qa.doc.coa"].browse(coa_id).exists()
        if not rec:
            raise UserError("这份 CoA 不存在或无权访问。")
        file_name, data = rec.export_bytes()
        return {
            "file_name": file_name,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "content_base64": base64.b64encode(data).decode("ascii"),
        }

    @staticmethod
    def _ser_tds(rec, with_lines=False):
        payload = {
            "id": rec.id,
            "name": s(rec.name),
            "market": rec.market,
            "market_label": selection(rec, "market"),
            "state": rec.state,
            "state_label": selection(rec, "state"),
            "template": {
                "id": rec.template_id.id if rec.template_id else None,
                "name": s(rec.template_id.name),
                "version": s(rec.template_id.version),
                "text": s(rec.template_text),
            },
            "coa_name": s(rec.coa_name),
            "flavor": s(rec.flavor),
            "product_code": s(rec.product_code),
            "lot": s(rec.lot),
            "issue": s(rec.issue),
            "header_date": s(rec.header_date),
            "qc_rows": rec.qc_rows,
            "ing_rows": rec.ing_rows,
            "ing_total": rec.ing_total,
            "warnings": [w for w in (rec.warn_text or "").splitlines() if w.strip()],
            "run_at": dt(rec.run_at),
            "operator": m2o(rec.operator_id),
            "file": {
                "name": s(rec.file_name),
                "size": rec.file_size,
                "sha256": s(rec.file_sha256),
                "path": s(rec.file_path),
            }
            if rec.file_name
            else None,
        }
        if with_lines:
            payload["components"] = rec.components or []
            payload["qc"] = rec.qc or []
        return payload

    @http.route(API + "/batches/<int:work_id>/tds", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_tds_run(self, work_id, **kw):
        """上传一份 CoA（docx）→ 客户版 + 海关版两份 TDS。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        path, file_name = self._save_upload(exts=(".docx",))
        try:
            if not file_name.lower().endswith(".docx"):
                raise UserError("TDS 要的是一份 CoA 的 .docx（.doc 请先另存为 .docx）。")
            result = request.env["qa.doc.tds"].run_for_work(work, path, coa_name=file_name)
        except ValueError as exc:
            raise UserError(str(exc)) from exc
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        recs = request.env["qa.doc.tds"].search([("work_id", "=", work.id)], order="market")
        return {
            "tds": [self._ser_tds(t, with_lines=True) for t in recs],
            "result": result,
            "work": self._ser_work(work, with_steps=True),
        }

    @http.route(API + "/batches/<int:work_id>/tds/from-coa", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_tds_from_coa(self, work_id, **kw):
        """第④步已经出过 CoA：直接拿那份出两份 TDS，不用人再拖一遍。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        coa = work.coa_ids[:1]
        if not coa:
            raise UserError("这张单还没出过 CoA：先去第④步把两张记录表拖进去，或在这里拖一份客户给的 CoA。")
        file_name, payload = coa.export_bytes()
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".docx")
        try:
            tmp.write(payload)
            tmp.close()
            result = request.env["qa.doc.tds"].run_for_work(work, tmp.name, coa_name=file_name)
        finally:
            try:
                os.remove(tmp.name)
            except OSError:
                pass
        recs = request.env["qa.doc.tds"].search([("work_id", "=", work.id)], order="market")
        return {
            "tds": [self._ser_tds(t, with_lines=True) for t in recs],
            "result": result,
            "work": self._ser_work(work, with_steps=True),
        }

    @http.route(API + "/tds/<int:tds_id>", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def tds_detail(self, tds_id, **kw):
        rec = request.env["qa.doc.tds"].browse(tds_id).exists()
        if not rec:
            raise UserError("这份 TDS 不存在或无权访问。")
        return self._ser_tds(rec, with_lines=True)

    @http.route(API + "/tds/<int:tds_id>/export", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def tds_export(self, tds_id, **kw):
        rec = request.env["qa.doc.tds"].browse(tds_id).exists()
        if not rec:
            raise UserError("这份 TDS 不存在或无权访问。")
        file_name, data = rec.export_bytes()
        return {
            "file_name": file_name,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "content_base64": base64.b64encode(data).decode("ascii"),
        }

    def _base_template_rows(self, market):
        """模板里那几行基础料 + 合计（页面「照模板」那一栏要显示的东西）。"""
        Pct = request.env["qa.doc.pct"]
        src, _label, _tpl = Pct._template_for(market)
        rows = pct_service.template_base_rows(src)
        return rows, round(sum(float(r["pct"] or 0) for r in rows), 3)

    def _ser_base_market(self, work, market):
        Base = request.env["qa.doc.base"]
        rec = Base.find_for(work, market)
        template_rows, template_total = self._base_template_rows(market)
        default = request.env["qa.doc.base.default"].find_for(work.product_id, market)
        default_payload = (
            {
                "id": default.id,
                "source": default.source,
                "source_label": selection(default, "source"),
                "note": s(default.note),
                "line_count": default.line_count,
                "total_ratio": default.total_ratio,
                "rows": default.rows(),
            }
            if default
            else None
        )
        payload = {
            "market": market,
            "market_label": dict(Base._fields["market"].selection).get(market, market),
            "saved": bool(rec),
            "source": rec.source if rec else None,
            "source_label": selection(rec, "source") if rec else None,
            "note": s(rec.note) if rec else None,
            "line_count": rec.line_count if rec else 0,
            "total_ratio": rec.total_ratio if rec else 0.0,
            "total_ok": bool(rec.total_ok) if rec else False,
            "rows": [
                {"seq": line.seq, "cn": s(line.name_cn), "en": s(line.name_en),
                 "pct": "%.3f" % (line.ratio or 0.0), "cas": s(line.cas_no)}
                for line in (rec.line_ids.sorted(lambda r: (r.seq, r.id)) if rec else [])
            ],
            "template_rows": template_rows,
            "template_total": template_total,
            # 产品默认值（新建作业单时会带出来这份）与「这一批跟默认值差在哪」
            "default": default_payload,
            "diff_from_default": self.env["qa.doc.base"].diff_from_default(work, market),
        }
        return payload

    def _base_payload(self, work):
        markets = [code for code, _label in request.env["qa.doc.base"]._fields["market"].selection]
        return {
            "markets": [self._ser_base_market(work, code) for code in markets],
            "work": self._ser_work(work, with_steps=True),
        }

    @http.route(API + "/batches/<int:work_id>/base", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def batch_base(self, work_id, **kw):
        """基础料（色素）成分：客户版/海关版各一份，另附模板里那几行。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        return self._base_payload(work)

    @http.route(API + "/batches/<int:work_id>/base", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_base_save(self, work_id, **kw):
        """整份替换某一口径的基础料；rows 传空 = 删掉，回到照模板。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        data = body()
        market = (data.get("market") or "").strip()
        if market not in dict(request.env["qa.doc.base"]._fields["market"].selection):
            raise UserError("适用版本不合法：%s" % market)
        request.env["qa.doc.base"].save_rows(
            work, market, data.get("rows") or [],
            source=(data.get("source") or "manual"),
            note=(data.get("note") or "").strip() or None,
        )
        return self._base_payload(work)

    @http.route(
        API + "/batches/<int:work_id>/base/<string:market>",
        type="http", auth="user", methods=["DELETE"], csrf=False,
    )
    @api
    def batch_base_clear(self, work_id, market, **kw):
        """删掉这一口径的基础料 → 那一份回到照模板。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        request.env["qa.doc.base"].save_rows(work, market, [], source="manual")
        return self._base_payload(work)

    @http.route(
        API + "/batches/<int:work_id>/base/promote",
        type="http", auth="user", methods=["POST"], csrf=False,
    )
    @api
    def batch_base_promote(self, work_id, **kw):
        """把这一单这一口径的基础料存成产品默认值（以后新作业单自动带出）。

        默认值只影响**新建**的作业单；已有的作业单保持自己的快照，不会被改写。
        """
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        data = body()
        market = (data.get("market") or "").strip()
        if market not in dict(request.env["qa.doc.base"]._fields["market"].selection):
            raise UserError("适用版本不合法：%s" % market)
        rec = request.env["qa.doc.base"].find_for(work, market)
        if not rec or not rec.line_ids:
            raise UserError("这一单这一版还没填基础料，先把行填好再存成默认值。")
        rows = [
            {"cn": line.name_cn, "en": line.name_en, "ratio": line.ratio, "cas_no": line.cas_no}
            for line in rec.line_ids.sorted(lambda r: (r.seq, r.id))
        ]
        request.env["qa.doc.base.default"].save_rows(
            work.product_id, market, rows, source=rec.source,
            note="来自作业单 %s（%s）" % (work.name or work.id, rec.note or ""),
        )
        return self._base_payload(work)

    def _save_upload(self, field_name="file", exts=(".png", ".jpg", ".jpeg", ".bmp", ".webp")):
        """把上传的文件落到临时目录，返回路径（调用方负责删）。"""
        upload = request.httprequest.files.get(field_name)
        if not upload:
            raise UserError("请先选一个文件再上传。")
        data = upload.read()
        if not data:
            raise UserError("这个文件是空的。")
        if len(data) > 12 * 1024 * 1024:
            raise UserError("文件太大（%d MB），上限 12 MB。" % (len(data) // (1024 * 1024)))
        name = (upload.filename or "").lower()
        ext = os.path.splitext(name)[1] or (exts[0] if exts else "")
        dirname = os.path.join(odoo_config["data_dir"], "qa_docs", "base_uploads")
        os.makedirs(dirname, exist_ok=True)
        # 文件名必须唯一：Odoo 的 Datetime.now() 微秒是 0，同一秒里连传两张会互相覆盖
        # （CoA 一次要传两张记录表，正好踩中这个坑）
        path = os.path.join(dirname, "%s%s" % (uuid.uuid4().hex, ext))
        with open(path, "wb") as fh:
            fh.write(data)
        digest = hashlib.sha256(data).hexdigest()[:12]
        _logger.info("upload %s: %s -> %s (%d B, sha %s)", field_name,
                     upload.filename, os.path.basename(path), len(data), digest)
        return path, (upload.filename or os.path.basename(path))

    @staticmethod
    def _archive_intake(work, kind, file_name, data, parsed=None, marker=None, attachment=None):
        """把这次导入的原文件与识别结果存进数据库（导入资料），回头能查、能下载。"""
        try:
            request.env["qa.doc.intake"].sudo().archive(
                work, kind, file_name, data, parsed=parsed, marker=marker,
                attachment=attachment)
        except Exception:                                    # noqa: BLE001
            _logger.exception("导入资料没存上：%s", file_name)

    @staticmethod
    def _read_file_bytes(path):
        try:
            with open(path, "rb") as fh:
                return fh.read()
        except OSError:
            return b""

    def _ocr_python(self):
        """外部识别解释器：先看系统参数 qa_docs.ocr_python；没配就自己找一个能用的，
        找到后写回系统参数（看得见、也改得动）。"""
        ICP = request.env["ir.config_parameter"].sudo()
        # Odoo 20 的取值接口是按类型分的（get_str/set_str），没有 get_param
        param = (ICP.get_str("qa_docs.ocr_python") or "").strip()
        if param:
            return param
        candidates = [sys.executable]
        # 本机上装了 PP-OCR 的解释器（工作台那套也在 py313 里），按常见位置试
        for root in (r"D:\python", os.path.expanduser("~")):
            if not os.path.isdir(root):
                continue
            for name in sorted(os.listdir(root), reverse=True):
                exe = os.path.join(root, name, "python.exe")
                if os.path.exists(exe):
                    candidates.append(exe)
        found = ocr_service.pick_interpreter(candidates)
        if found:
            ICP.set_str("qa_docs.ocr_python", found)
            return found
        return sys.executable

    @http.route(API + "/batches/<int:work_id>/base/enrich", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_base_enrich(self, work_id, **kw):
        """给前端的行补英文名/CAS（只算不存）。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        data = body()
        got = self._enrich_base_rows({"rows": data.get("rows") or []})
        return got

    @http.route(
        API + "/batches/<int:work_id>/base/ocr",
        type="http", auth="user", methods=["POST"], csrf=False,
    )
    @api
    def batch_base_ocr(self, work_id, **kw):
        """一张基础料（色素）截图/照片 → 几行「名字 + 百分比」。只认、不存，人看过再存。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        path, _name = self._save_upload()
        try:
            got = ocr_service.read_base_any(path, self._ocr_python())
        except ValueError as exc:
            self._archive_intake(work, "base", _name, self._read_file_bytes(path),
                                 marker="识别失败：%s" % str(exc).splitlines()[0][:120])
            raise UserError("这张图没认成：%s" % exc) from exc
        finally:
            try:
                with open(path, "rb") as fh:
                    _raw_img = fh.read()
            except OSError:
                _raw_img = b""
            try:
                os.remove(path)
            except OSError:
                pass
        got = self._enrich_base_rows(got)
        self._archive_intake(work, "base", _name, _raw_img,
                             parsed=got, marker="识别（未落库）")
        return got

    @staticmethod
    def _enrich_base_rows(got):
        """认出来的中文名 → 到成分库/配方里找英文名与 CAS 号补上。"""
        rows = (got or {}).get("rows") or []
        # 基础料（色素）的英文名/CAS 主要在已存的基础料行里（qa.doc.base.line /
        # qa.doc.base.default.line）；再加成分库、配方行兜底
        # (模型, 中文名字段)：配方行的中文名在 material_name_cn，不是 name_cn
        sources = (
            (request.env["qa.doc.base.line"], "name_cn"),
            (request.env["qa.doc.base.default.line"], "name_cn"),
            (request.env["qa.doc.additive"], "name_cn"),
            (request.env["qa.doc.ingredient"], "material_name_cn"),
        )
        miss = 0
        for row in rows:
            cn = (row.get("cn") or "").strip()
            if not cn:
                continue
            if row.get("en") and row.get("cas"):
                continue
            rec = None
            for model, field in sources:
                if field not in model._fields:
                    continue
                rec = model.search([(field, "=ilike", cn)], limit=1)
                if rec:
                    break
            if rec:
                en_field = "name_en" if "name_en" in rec._fields else "material_name_en"
                row["en"] = row.get("en") or (rec[en_field] or "") if en_field in rec._fields else row.get("en")
                row["cas"] = row.get("cas") or (rec.cas_no or "")
            if not row.get("en") and not row.get("cas"):
                miss += 1
        if miss:
            got["note"] = ((got.get("note") or "").strip()
                           + ("；" if got.get("note") else "")
                           + "有 %d 个名字库里没对上（英文名/CAS 空着，手填或换张更清楚的图）" % miss)
        return got

    @http.route(
        API + "/batches/<int:work_id>/base/excel",
        type="http", auth="user", methods=["POST"], csrf=False,
    )
    @api
    def batch_base_excel(self, work_id, **kw):
        """一份基础料 Excel（色素/组成表）→ 几行。只读、不存。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        path, _name = self._save_upload(exts=(".xlsx", ".xlsm"))
        try:
            rows, note = ocr_service.parse_base_sheet(path)
        except ValueError as exc:
            self._archive_intake(work, "base", _name, self._read_file_bytes(path),
                                 marker="识别失败：%s" % str(exc).splitlines()[0][:120])
            raise UserError("这个 Excel 没读成：%s" % exc) from exc
        finally:
            try:
                with open(path, "rb") as fh:
                    _raw_xlsx = fh.read()
            except OSError:
                _raw_xlsx = b""
            try:
                os.remove(path)
            except OSError:
                pass
        self._archive_intake(work, "base", _name, _raw_xlsx,
                             parsed={"rows": rows, "note": note},
                             marker="识别（未落库）")
        return {"rows": rows, "note": note, "blocks": len(rows)}

    @staticmethod
    def _ser_pct_line(line):
        return {
            "id": line.id,
            "seq": line.seq,
            "is_base": bool(line.is_base),
            "name_cn": s(line.name_cn),
            "name_en": s(line.name_en),
            "ratio": line.ratio,
            "cas_no": s(line.cas_no),
        }

    def _ser_pct(self, rec, with_lines=False):
        payload = {
            "id": rec.id,
            "name": s(rec.name),
            "market": rec.market,
            "market_label": selection(rec, "market"),
            "state": rec.state,
            "state_label": selection(rec, "state"),
            "formula": m2o(rec.formula_id),
            "template": {
                "id": rec.template_id.id if rec.template_id else None,
                "name": s(rec.template_id.name),
                "version": s(rec.template_id.version),
                "text": s(rec.template_text),
            },
            "ident": {
                "product": s(rec.product_text),
                "flavor": s(rec.flavor_name),
                "diameter": s(rec.particle_size),
                "weight": s(rec.unit_weight),
            },
            "doc_code": s(rec.doc_code),
            "base_text": s(rec.base_text),
            "totals": {
                "base_n": rec.base_n,
                "base_total": rec.base_total,
                "flavor_total": rec.flavor_total,
                "grand_total": rec.grand_total,
                "rows": rec.row_count,
            },
            "warnings": [w for w in (rec.warning_text or "").splitlines() if w.strip()],
            "run_at": dt(rec.run_at),
            "operator": m2o(rec.operator_id),
            "file": {
                "name": s(rec.file_name),
                "size": rec.file_size,
                "sha256": s(rec.file_sha256),
                "path": s(rec.file_path),
            }
            if rec.file_name
            else None,
        }
        if with_lines:
            payload["lines"] = [self._ser_pct_line(r) for r in rec.line_ids.sorted(lambda r: (r.seq, r.id))]
        return payload

    @http.route(API + "/batches/<int:work_id>/pct", type="http", auth="user", methods=["POST"], csrf=False)
    @api
    def batch_pct_run(self, work_id, **kw):
        """按版本填 PCT：库里的配方成分 → 两份固定版式 → 文件进附件并登记产物。"""
        work = request.env["qa.doc.batch"].browse(work_id).exists()
        if not work:
            raise UserError("批次作业单不存在或无权访问。")
        data = body()
        market = (data.get("market") or "").strip()
        # 色素成分（基础料）必须两版都填过才让出 PCT/进下一步
        Base = request.env["qa.doc.base"]
        missing_base = [m for m in ("customer", "customs")
                        if not Base.find_for(work, m).line_ids]
        if missing_base:
            raise UserError(
                "「色素成分」还没填（%s）：先在第①步点「色素成分填写」把基础料那几行填上，"
                "两版都填了才出 PCT。"
                % "、".join("客户版" if m == "customer" else "海关版" for m in missing_base)
            )
        recs = []
        Pct = request.env["qa.doc.pct"]
        if market:
            if market not in dict(Pct._fields["market"].selection):
                raise UserError("PCT 版本不合法：%s" % market)
            recs.append(Pct.run_for_work(work, market))
        else:
            # 不指定就两版都填：客户版、海关版各一份，缺哪版配方会说清楚缺哪版
            for code, _label in Pct._fields["market"].selection:
                recs.append(Pct.run_for_work(work, code))
        return {
            "pcts": [self._ser_pct(rec, with_lines=True) for rec in recs],
            "work": self._ser_work(work, with_steps=True),
        }

    @http.route(API + "/pct/<int:pct_id>", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def pct_detail(self, pct_id, **kw):
        rec = request.env["qa.doc.pct"].browse(pct_id).exists()
        if not rec:
            raise UserError("这份 PCT 不存在或无权访问。")
        return self._ser_pct(rec, with_lines=True)

    @http.route(API + "/pct/<int:pct_id>/export", type="http", auth="user", methods=["GET"], csrf=False)
    @api
    def pct_export(self, pct_id, **kw):
        """按库里存的成分行重新填一份，前端解 base64 直接下载。"""
        rec = request.env["qa.doc.pct"].browse(pct_id).exists()
        if not rec:
            raise UserError("这份 PCT 不存在或无权访问。")
        file_name, payload = rec.export_bytes()
        return {
            "file_name": file_name,
            "size": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
            "content_base64": base64.b64encode(payload).decode("ascii"),
        }
