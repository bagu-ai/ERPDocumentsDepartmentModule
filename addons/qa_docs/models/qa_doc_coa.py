# -*- coding: utf-8 -*-
"""第④步 CoA：两张记录表（胶囊检测记录表 + 标识管理记录表）→ 一份英文 CoA。

照工作台（src/coa.py + src/coa_ocr.py）：
   · 图二管身份/包装/日期（产品编号、生产批次、生产日期、小包装规格、保质期）；
   · 图一管指标（压力值、粒径、10 粒平均值、压陷量、粒形、颜色、检测员、检测日期）；
   · 模板 static/docx/coa.docx 是客户给的 HU-72164-2 那份版式，只换 25 处，别的一字不动；
   · 香型与粒径取作业单（「产品标识」同一套写法），编号按基础编号与作业单核对。

识别只用本地 PP-OCR（services/base_ocr.py，Odoo venv 里没装时走外部解释器），不联网。
"""

import hashlib
import io
import os
import re

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import BinaryBytes, config as odoo_config

from ..services import base_ocr, coa_ocr
from ..services.docx_writer import coa, naming

# 「CoA 上印什么」那张表用的人的字段名（原生表单里逐格编辑时显示）
COA_VALUE_LABELS = [
    ("product_code", "产品编号"), ("lot", "生产批次"), ("description", "品名（香型 + 剂型）"),
    ("appearance", "外观（颜色 + 剂型）"), ("odor", "气味"), ("mfg", "生产日期"),
    ("exp", "有效期"), ("retest", "复检日期"), ("shelf_life", "保质期"),
    ("packaging", "包装规格"), ("click_avg", "压力值均值"), ("click_spec", "压力值范围"),
    ("click_rate", "压力值合格率%"), ("break_spec", "压陷量范围"), ("break_result", "压陷量实测"),
    ("diameter_avg", "粒径均值"), ("diameter_spec", "粒径范围"), ("diameter_rate", "粒径合格率%"),
    ("weight_spec", "单粒重范围"), ("weight_result", "单粒重实测"),
    ("shape_spec", "粒形规格"), ("shape_result", "粒形实测"),
    ("issue", "签发日期"), ("lister", "制表人"), ("audit", "审核人"),
]

MIME_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_MODULE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(_MODULE_DIR, "static", "docx", "coa.docx")


class QaDocCoa(models.Model):
    """一份填好的 CoA：一张作业单一份（客户版式的英文单子）。"""

    _name = "qa.doc.coa"
    _description = "分析证书（CoA）"
    _order = "work_id desc, id desc"

    work_id = fields.Many2one(
        "qa.doc.batch", string="作业单", required=True, ondelete="cascade", index=True
    )
    name = fields.Char(compute="_compute_name", store=True)
    lab_name = fields.Char(string="图一（胶囊检测记录表）")
    ident_name = fields.Char(string="图二（标识管理记录表）")
    flavor = fields.Char(string="香型")
    product_code = fields.Char(string="产品编号（PRODUCT CODE）")
    lot = fields.Char(string="生产批次（LOT NUMBER）")
    issue = fields.Char(string="签发日期")
    values = fields.Json(string="填进去的值")
    template_text = fields.Char(string="版式", help="用的是哪份 CoA 版式：内置的，还是某客户/发货商的专用版式")
    parts = fields.Json(string="两图识别结果")
    trace = fields.Json(string="每个值从哪来")
    missing_text = fields.Char(string="没认到的字段")
    warn_text = fields.Text(string="提醒")
    file_name = fields.Char(string="文件名")
    file_size = fields.Integer(string="字节数")
    file_sha256 = fields.Char(string="SHA256")
    file_path = fields.Char(string="服务器路径")
    attachment_id = fields.Many2one("ir.attachment", string="附件", ondelete="set null")
    state = fields.Selection([("done", "已完成"), ("void", "已作废")], default="done", required=True)
    run_at = fields.Datetime(string="填表时间", default=fields.Datetime.now)
    operator_id = fields.Many2one("res.users", default=lambda self: self.env.user)
    company_id = fields.Many2one(related="work_id.company_id", store=True, index=True)
    lab_image = fields.Binary(string="图一（检测记录表）", attachment=True)
    ident_image = fields.Binary(string="图二（标识记录表）", attachment=True)
    value_ids = fields.One2many("qa.doc.coa.value", "coa_id", string="印上去的值")
    note = fields.Text()

    _uniq = models.Constraint("unique (work_id)", "一张作业单只留最近一份 CoA")

    @api.depends("work_id.name")
    def _compute_name(self):
        for rec in self:
            rec.name = "CoA / %s" % (rec.work_id.name or "?")

    def action_view_doc(self):
        """浏览器里看 CoA 文档（转 PDF）。"""
        self.ensure_one()
        return {"type": "ir.actions.act_url",
                "url": "/qa/docs/coa/%d/view" % self.id, "target": "self"}

    def action_download_doc(self):
        """下载 CoA 原文件（docx）。"""
        self.ensure_one()
        return {"type": "ir.actions.act_url",
                "url": "/qa/docs/download/coa/%d" % self.id, "target": "self"}

    def action_download_lab(self):
        self.ensure_one()
        return {"type": "ir.actions.act_url",
                "url": "/qa/docs/download/coa/%d/image/lab" % self.id, "target": "self"}

    def action_download_ident(self):
        self.ensure_one()
        return {"type": "ir.actions.act_url",
                "url": "/qa/docs/download/coa/%d/image/ident" % self.id, "target": "self"}

    def action_view_lab(self):
        self.ensure_one()
        return {"type": "ir.actions.act_url",
                "url": "/qa/docs/coa/%d/image/lab" % self.id, "target": "self"}

    def action_view_ident(self):
        self.ensure_one()
        return {"type": "ir.actions.act_url",
                "url": "/qa/docs/coa/%d/image/ident" % self.id, "target": "self"}

    def action_open_edit(self):
        """审核工作台 → 打开原单（那里可逐格改值并重出 docx）。"""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window", "res_model": self._name,
            "res_id": self.id, "view_mode": "form", "target": "current",
            "views": [(self.env.ref("qa_docs.view_qa_doc_coa_form").id, "form")],
            "name": "CoA（逐格改）",
        }

    def review_blocks(self):
        """审核工作台数据：原图 + 值（通用拼装逻辑在 agent_core / platform_core）。"""
        from odoo.addons.agent_core.tools import review as agent_review
        from odoo.addons.platform_core.tools import preview as platform_preview

        self.ensure_one()
        rows = self.value_ids.sorted(lambda r: r.seq)
        return agent_review.review_blocks(
            [
                ("图一 · 检测记录表", platform_preview.data_uri(self.lab_image)),
                ("图二 · 标识记录表", platform_preview.data_uri(self.ident_image)),
            ],
            [(r.label, r.value, r.source) for r in rows],
            title=self.name or "",
        )

    def _sync_value_lines(self):
        """把 values + trace 摊成可编辑明细行（原生表单里逐格改）。"""
        self.ensure_one()
        Line = self.env["qa.doc.coa.value"]
        Line.search([("coa_id", "=", self.id)]).unlink()
        vals = self.values or {}
        trace = self.trace or {}
        src_map = {"lab": "图一", "ident": "图二", "calc": "推算"}
        rows = []
        seq = 0
        for key, label in COA_VALUE_LABELS:
            if key not in vals:
                continue
            seq += 1
            rows.append({
                "coa_id": self.id, "seq": seq, "key": key, "label": label,
                "value": str(vals.get(key) or ""),
                "source": src_map.get(trace.get(key), "手填"),
            })
        if rows:
            Line.create(rows)

    def action_save_values(self):
        """明细改完 → 写回 values 并按新值重出 docx。"""
        self.ensure_one()
        patch = {line.key: line.value for line in self.value_ids}
        self.update_values(patch)
        self._sync_value_lines()
        return True

    @staticmethod
    def _safe(text):
        return re.sub(r"[^\w.\-]+", "-", str(text or "")).strip("-") or "doc"

    # ---- 填 -------------------------------------------------------------- #
    @api.model
    def _components_of(self, work):
        """成分百分比：第②步成分表里各成分占「壳层合计 / 香精合计」的比例。

        COA 的 Raw material Analysis 段逐个成分列百分比（Report Only），
        分子是成分浓度，分母是同一段的合计——Gellan 4.80 / 壳层 10.00 = 48.00%。

        返回 (成分 -> 百分比, 壳层成分名)。名字与条数都来自成分表：模板那两段
        （1. Shell / 2.Flavor Component Contents）的行数跟着它走，香精 6 个就印 6 行。
        """
        pct = self.env["qa.doc.pct"].search([("work_id", "=", work.id)], limit=1)
        if not pct:
            return {}, []
        base = sum(l.ratio or 0.0 for l in pct.line_ids if l.is_base)
        flav = sum(l.ratio or 0.0 for l in pct.line_ids if not l.is_base)
        out, shells = {}, []
        # 壳层在前、香精在后：模板印的两段就是这个顺序
        for line in [l for l in pct.line_ids if l.is_base] + [l for l in pct.line_ids if not l.is_base]:
            total = base if line.is_base else flav
            name = (line.name_en or "").strip()
            if not total or not name:
                continue
            out[name] = "%.2f" % ((line.ratio or 0.0) * 100.0 / total)
            if line.is_base:
                shells.append(name)
        return out, shells

    def run_for_work(self, work, lab_path, ident_path=None, interpreter=None,
                     issue=None, lister=None, audit=None,
                     lab_name=None, ident_name=None):
        """记录表图 → 一份 CoA（落库 + 附件 + 产物登记）。

        图一（胶囊检测记录表）必须有——指标都在它上面；图二（标识管理记录表）
        可有可无：客户只给一张检测记录表时，批号/生产日期从作业单与批次上取。
        """
        work.ensure_one()
        if not work.batch_id:
            raise UserError(
                "这张单还没有产品和香精编号：先在第①步导入成分表（产品从表里认），"
                "再拖这两张记录表——批号/生产日期要记到批次上。"
            )
        if not lab_path or not os.path.exists(str(lab_path)):
            raise UserError(
                "图一（胶囊检测记录表）没收到：这张必须有——粒径/压力/单粒重都在它上面。"
                "\n\n图二（标识管理记录表）可有可无，客户只给一张就只放图一。"
            )
        have_ident = bool(ident_path) and os.path.exists(str(ident_path))
        # 两张图各起一个识别进程，并行跑（每张要起一次 PP-OCR 模型，串行要等两遍）
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            fut_lab = pool.submit(base_ocr.read_tokens_any, lab_path, interpreter)
            fut_ident = pool.submit(base_ocr.read_tokens_any, ident_path, interpreter) if have_ident else None
            lab_tokens = fut_lab.result()
            ident_tokens = fut_ident.result() if fut_ident else []
        lab_sheet = coa_ocr.read_tokens(lab_tokens)
        ident_sheet = coa_ocr.read_tokens(ident_tokens) if have_ident else {
            "sheet": "", "raw": {}, "notes": [], "text": []}
        labels = {"lab": "胶囊检测记录表", "ident": "标识管理记录表", "": "没认出来"}
        if have_ident:
            # 两张放反了就自己换回来（页面上两个格子长得差不多，人会拖错）
            if lab_sheet.get("sheet") == "ident" and ident_sheet.get("sheet") == "lab":
                lab_sheet, ident_sheet = ident_sheet, lab_sheet
            if lab_sheet.get("sheet") != "lab":
                raise UserError(
                    "图一（%s）认出来的是「%s」，不是「胶囊检测记录表」。\n\n"
                    "标题要能看到这几个字；把两张图放正（图一检测记录表、图二标识管理记录表）再试。"
                    % (os.path.basename(str(lab_name or lab_path)),
                       labels.get(lab_sheet.get("sheet") or "", "没认出来"))
                )
            if ident_sheet.get("sheet") != "ident":
                raise UserError(
                    "图二认出来的是「%s」，不是「标识管理记录表」。\n\n"
                    "标题要能看到这几个字；只放一张检测记录表也可以。"
                    % labels.get(ident_sheet.get("sheet") or "", "没认出来")
                )
        elif lab_sheet.get("sheet") == "ident":
            raise UserError(
                "收到的这张是「标识管理记录表」（图二），指标不在它上面。\n\n"
                "把「胶囊检测记录表」（图一）放上来；图二可有可无。"
            )
        elif lab_sheet.get("sheet") != "lab":
            raise UserError(
                "这张图认不出是「胶囊检测记录表」（标题要能看到这几个字）。\n\n"
                "拍清楚点、放正了再试。"
            )
        flavor = str(work.flavor_name or "").strip()
        if not flavor:
            raise UserError(
                "作业单上的香型还空着——CoA 的 DESCRIPTION 与 Odor 印的就是它。"
                "把作业单香型填上（如 Apple 香 → Apple）再出 CoA。"
            )
        trace = {}
        data = coa_ocr.build(lab_sheet, ident_sheet, flavor=flavor,
                             diameter=work.particle_size or "", trace=trace)
        # 只有一张记录表时，图二本来负责的批号/生产日期/包装从作业单与批次上取
        if not data.get("lot") and work.lot_no:
            data["lot"] = work.lot_no
        if not data.get("mfg") and work.prod_date:
            data["mfg"] = work.prod_date
        comps, shells = self._components_of(work)
        if comps:
            data["components"] = comps
            data["components_shell"] = shells
        if issue:
            data["issue"] = issue
        elif not data.get("issue"):
            # 没让人选签发日期：用图上认到的「检测日期」，认不到再fallback 今天（writer 自己兜）
            raw_lab = lab_sheet.get("raw") or {}
            raw_ident = ident_sheet.get("raw") or {}
            inspect = str(raw_lab.get("inspect_date") or raw_ident.get("inspect_date") or "").strip()
            if inspect:
                data["issue"] = inspect
        if lister:
            data["lister"] = lister
        if audit:
            data["audit"] = audit
        # 编号核对：作业单的编号（基础编号）与图上认到的编号必须同一串
        product = work.product_id
        expected = (naming.code_of(product.default_code) or product.default_code
                    or naming.code_of(work.flavor_code) or "")
        got_code = str(data.get("product_code") or "")
        if expected and got_code and not naming.same_code(expected, got_code):
            raise UserError(
                "作业单上的编号是「%s」，两张记录表上认到的是「%s」——不是同一批货。\n\n"
                "批号和指标印在同一张 CoA 上，混了没人看得出来。" % (expected, got_code)
            )
        src, tpl_label, _tpl = self.env["qa.doc.template"].resolve("coa", work.customer_id)
        try:
            doc, vals, missing = coa.fill(src, data)
        except ValueError as exc:
            raise UserError("「%s」这份 CoA 填不了：%s" % (tpl_label, exc)) from exc
        # 页眉编码：跟 PCT/TDS/MSDS 一样加一行「Code：COA-…」（CoA 不分客户/海关与语言）
        coa_day = naming.day8(work.prod_date)
        coa_batch = naming.batch_of(vals.get("lot") or work.lot_no)
        naming.stamp(doc, "COA", naming.header_text(
            "COA", vals.get("product_code") or "", coa_day, coa_batch, ""))
        buf = io.BytesIO()
        doc.save(buf)
        payload = buf.getvalue()
        sha = hashlib.sha256(payload).hexdigest()

        # 文件名与 PCT/TDS/MSDS 同一套：COA-<编号>-<生产日期8位>-<批次尾号>.docx
        # （批号 201026-004 → 20261020-004；没日期/批次的老单退回 编号-批号）
        if coa_day and coa_batch:
            file_name = "COA-%s-%s-%s.docx" % (self._safe(vals.get("product_code")),
                                               coa_day, self._safe(coa_batch))
        else:
            file_name = "COA-%s-%s.docx" % (self._safe(vals.get("product_code")),
                                            self._safe(vals.get("lot")))
        dirname = os.path.join(odoo_config["data_dir"], "qa_docs", "coa")
        os.makedirs(dirname, exist_ok=True)
        path = os.path.join(dirname, file_name)
        with open(path, "wb") as fh:
            fh.write(payload)

        rec = self.search([("work_id", "=", work.id)], limit=1) or self
        try:
            # Odoo 20 的 Binary 字段只收 BinaryValue（不收裸 bytes）
            with open(lab_path, "rb") as fh:
                lab_bin = BinaryBytes(fh.read(), filename=os.path.basename(lab_path or ""))
            if have_ident:
                with open(ident_path, "rb") as fh:
                    ident_bin = BinaryBytes(fh.read(), filename=os.path.basename(ident_path or ""))
            else:
                ident_bin = False
        except OSError:
            lab_bin = ident_bin = False
        vals_rec = {
            "work_id": work.id,
            "lab_image": lab_bin, "ident_image": ident_bin,
            "lab_name": os.path.basename(str(lab_name or lab_path)),
            "ident_name": os.path.basename(str(ident_name or ident_path)) if have_ident else False,
            "flavor": str(vals.get("description") or "").replace(" Capsule", "") or flavor,
            "product_code": vals.get("product_code"), "lot": vals.get("lot"),
            "issue": vals.get("issue"),
            "values": vals, "parts": {"lab": lab_sheet, "ident": ident_sheet},
            "template_text": tpl_label,
            "trace": trace,
            "missing_text": "、".join(missing) or False,
            "warn_text": "\n".join(lab_sheet.get("notes") or [] + ident_sheet.get("notes") or []) or False,
            "file_name": file_name, "file_size": len(payload), "file_sha256": sha,
            "file_path": path, "state": "done", "run_at": fields.Datetime.now(),
        }
        if rec.id:
            rec.write(vals_rec)
        else:
            rec = self.create(vals_rec)
        rec._store_attachment(payload, file_name)
        rec._store_artifact(sha)
        # 批号/生产日期/粒径/单粒重：两张记录表认出来的直接回填，作业单上不用人再填
        work._fill_from_coa(vals)
        work._apply_coa_conclusion()
        # 追溯：记录表认出来的关键值落成事实（旧值作废、版本 +1）
        work._write_facts([
            ("F10", vals.get("lot"), "", vals.get("lot") or "", "none"),
            ("F11", vals.get("mfg"), "", vals.get("mfg") or "", "none"),
            ("F12", vals.get("issue"), "", vals.get("issue") or "", "none"),
            ("F20", vals.get("appearance_result"), "", vals.get("appearance") or "", "none"),
            ("F21", vals.get("odor_result"), "", vals.get("odor") or "", "none"),
            ("F22", vals.get("diameter_avg"), "mm", vals.get("diameter_spec") or "", "none"),
            ("F23", vals.get("diameter_spec"), "mm", "", "none"),
            ("F24", vals.get("diameter_rate"), "%", "", "none"),
            ("F25", vals.get("click_avg"), "N", vals.get("click_spec") or "", "none"),
            ("F26", vals.get("click_spec"), "N", "", "none"),
            ("F27", vals.get("click_rate"), "%", "", "none"),
            ("F28", vals.get("weight_result"), "mg", vals.get("weight_spec") or "", "none"),
            ("F90", vals.get("lister"), "", "", "none"),
            ("F91", vals.get("audit"), "", "", "none"),
        ])
        work._fact_doc_status("F63_DOC", file_name)
        try:
            rec._sync_value_lines()
        except Exception:  # noqa: BLE001
            pass
        return {
            "coa": self._as_result(rec, vals, missing, lab_sheet, ident_sheet, trace, file_name),
            "work": work,
        }

    def _as_result(self, rec, vals, missing, lab_sheet, ident_sheet, trace, file_name):
        return {
            "id": rec.id, "name": rec.name,
            "file_name": file_name, "file_size": rec.file_size, "sha256": rec.file_sha256,
            "product_code": vals.get("product_code"), "lot": vals.get("lot"),
            "issue": vals.get("issue"), "description": vals.get("description"),
            "values": vals, "missing": missing,
            "lab": {"sheet": lab_sheet.get("sheet"), "raw": lab_sheet.get("raw"),
                    "notes": lab_sheet.get("notes")},
            "ident": {"sheet": ident_sheet.get("sheet"), "raw": ident_sheet.get("raw"),
                      "notes": ident_sheet.get("notes")},
            "trace": trace,
        }

    def _store_attachment(self, data, file_name):
        Attachment = self.env["ir.attachment"]
        att = self.attachment_id or Attachment.search(
            [("res_model", "=", self._name), ("res_id", "=", self.id)], limit=1
        )
        vals = {"name": file_name, "raw": data, "mimetype": MIME_DOCX,
                "res_model": self._name, "res_id": self.id}
        if att:
            att.write(vals)
        else:
            att = Attachment.create(vals)
        self.attachment_id = att.id

    def _store_artifact(self, sha):
        Artifact = self.env["qa.doc.batch.artifact"]
        art = Artifact.search(
            [("work_id", "=", self.work_id.id), ("step_code", "=", "coa"),
             ("market", "=", "customer")], limit=1,
        )
        vals = {"work_id": self.work_id.id, "step_code": "coa", "market": "customer",
                "file_name": self.file_name, "file_size": self.file_size, "kind": "docx",
                "path": self.file_path, "file_sha256": sha,
                "generated_at": fields.Datetime.now()}
        if art:
            art.write(vals)
        else:
            Artifact.create(vals)

    def update_values(self, patch):
        """人在「CoA 上印什么」那张表里改的值：存回 values，并按新值重出一份 docx。"""
        self.ensure_one()
        vals = dict(self.values or {})
        for key, value in (patch or {}).items():
            vals[key] = "" if value is None else str(value).strip()
        src, _tpl_label, _tpl = self.env["qa.doc.template"].resolve("coa", self.work_id.customer_id)
        doc, _filled, _missing = coa.fill(src, vals)
        work = self.work_id
        day = naming.day8(work.prod_date)
        batch = naming.batch_of(vals.get("lot") or work.lot_no)
        if day and batch:
            file_name = "COA-%s-%s-%s.docx" % (self._safe(vals.get("product_code")),
                                               day, self._safe(batch))
        else:
            file_name = "COA-%s-%s.docx" % (self._safe(vals.get("product_code")),
                                            self._safe(vals.get("lot")))
        naming.stamp(doc, "COA", naming.header_text(
            "COA", vals.get("product_code") or "", day, batch, ""))
        buf = io.BytesIO()
        doc.save(buf)
        payload = buf.getvalue()
        sha = hashlib.sha256(payload).hexdigest()
        dirname = os.path.join(odoo_config["data_dir"], "qa_docs", "coa")
        os.makedirs(dirname, exist_ok=True)
        path = os.path.join(dirname, file_name)
        with open(path, "wb") as fh:
            fh.write(payload)
        self.write({
            "values": vals,
            "product_code": vals.get("product_code"),
            "lot": vals.get("lot"),
            "issue": vals.get("issue"),
            "flavor": str(vals.get("description") or "").replace(" Capsule", "") or self.flavor,
            "file_name": file_name, "file_size": len(payload),
            "file_sha256": sha, "file_path": path,
            "state": "done", "run_at": fields.Datetime.now(),
        })
        self._store_attachment(payload, file_name)
        self._store_artifact(sha)
        work._apply_coa_conclusion()
        try:
            self._sync_value_lines()
        except Exception:  # noqa: BLE001
            pass
        return self

    def export_bytes(self):
        """按库里存的值重填一份（不依赖磁盘上那份还在不在）。"""
        self.ensure_one()
        if not self.values:
            raise UserError("这份 CoA 库里没存填进去的值，重新跑一次第④步再来下载。")
        src, _tpl_label, _tpl = self.env["qa.doc.template"].resolve("coa", self.work_id.customer_id)
        doc, _vals, _missing = coa.fill(src, dict(self.values))
        # 下载这条路也要页眉编码（与生成时同源）
        vals = dict(self.values or {})
        work = self.work_id
        naming.stamp(doc, "COA", naming.header_text(
            "COA", vals.get("product_code") or self.product_code or "",
            naming.day8(work.prod_date) if work else "",
            naming.batch_of(vals.get("lot") or (work.lot_no if work else "")), ""))
        buf = io.BytesIO()
        doc.save(buf)
        return self.file_name or "COA.docx", buf.getvalue()

class QaDocCoaValue(models.Model):
    """CoA 一个印上去的值：原生表单里逐格改，存下就按新值重出 docx。"""

    _name = "qa.doc.coa.value"
    _description = "CoA 印上去的值"
    _order = "coa_id, seq"

    coa_id = fields.Many2one("qa.doc.coa", required=True, ondelete="cascade", index=True)
    seq = fields.Integer(default=1, required=True)
    key = fields.Char(string="字段键", required=True)
    label = fields.Char(string="记录表上那一项", required=True)
    value = fields.Char(string="印上去的值")
    source = fields.Char(string="从哪儿来")
