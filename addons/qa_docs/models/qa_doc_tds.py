# -*- coding: utf-8 -*-
"""第⑤步 TDS：拿一份 CoA + 这一批的组分，填客户版 / 海关版两份技术数据表。

流程照工作台（src/tds.py 文件头）：TDS 上只有两样东西是这一批独有的——
   · 批号与 12 行质检（项目 / 规格 / 实测）—— 来自 CoA；
   · 组分那一段（基础料 + 香精，成品占比）—— 来自第②步基础料 + 第①步配方。
其余是模板里的固定文字。

所以这一步入参只有一份 CoA（docx）：④ 出的那份，或客户给的那份都行。
编号/香型以作业单上的「产品标识」为准（与 PCT、MSDS 同一套写法）；CoA 上的编号
跟作业单对不上就报错——批号和成分印在同一张表上，混了没人看得出来。
"""

import hashlib
import io
import os

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import config as odoo_config

from ..services.docx_writer import naming, pct, tds

MARKETS = [("customer", "客户版"), ("customs", "海关版")]
MARKET_LABEL = dict(MARKETS)
DOC_TYPES = {"customer": "tds_customer", "customs": "tds_customs"}
SCOPES = {"customer": "客户", "customs": "海关"}
MIME_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

_MODULE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class QaDocTds(models.Model):
    """一份填好的 TDS：作业单 × 版本。"""

    _name = "qa.doc.tds"
    _description = "技术数据表（TDS）"
    _order = "work_id, market"

    work_id = fields.Many2one(
        "qa.doc.batch", string="作业单", required=True, ondelete="cascade", index=True
    )
    market = fields.Selection(MARKETS, string="版本", required=True, index=True)
    name = fields.Char(compute="_compute_name", store=True)
    template_id = fields.Many2one("qa.doc.template", string="模板")
    template_text = fields.Char(string="用的哪份版式")
    coa_name = fields.Char(string="CoA 文件")
    flavor = fields.Char(string="香型")
    product_code = fields.Char(string="编号")
    lot = fields.Char(string="批号")
    issue = fields.Char(string="签发日（CoA）")
    header_date = fields.Char(string="页眉日期")
    qc_rows = fields.Integer(string="质检行数")
    ing_rows = fields.Integer(string="组分行数")
    ing_total = fields.Float(string="组分合计%", digits=(10, 3))
    components = fields.Json(string="组分")
    qc = fields.Json(string="质检行")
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
    note = fields.Text()

    _uniq = models.Constraint("unique (work_id, market)", "同一作业单的同一版本只留最近一次")

    @api.depends("work_id.name", "market")
    def _compute_name(self):
        for rec in self:
            rec.name = "%s / %s" % (rec.work_id.name or "?", MARKET_LABEL.get(rec.market, ""))

    # ---- 模板 ------------------------------------------------------------ #
    @api.model
    def _template_for(self, market):
        tpl = self.env["qa.doc.template"].search(
            [("doc_type", "=", DOC_TYPES[market]), ("state", "=", "active"),
             ("company_id", "=", self.env.company.id)],
            order="version desc, id desc", limit=1,
        )
        if tpl and tpl.attachment_id and tpl.attachment_id.raw:
            return io.BytesIO(tpl.attachment_id.raw), "%s（%s）" % (tpl.name, tpl.version), tpl
        path = os.path.join(_MODULE_DIR, "static", "docx", "tds_%s.docx" % market)
        if not os.path.exists(path):
            raise UserError(
                "找不到%s TDS 的模板文件：%s\n\n"
                "要么在「文档模板」里给 %s 型模板挂上附件，要么把工作台那份版式放到这个路径。"
                % (MARKET_LABEL[market], path, DOC_TYPES[market])
            )
        return path, "内置版式（%s）" % os.path.basename(path), tpl or self.env["qa.doc.template"]

    # ---- 组分 ------------------------------------------------------------ #
    def _components(self, work, market):
        """TDS 的组分：基础料（这一版的那几行）+ 香精成分（这一版配方）。

        基础料没在作业单上填过就退回模板里那几行——两份表印的壁材比例必须一样，
        不能一边照模板、一边自己凑。
        """
        rows = []
        base = self.env["qa.doc.base"].form_rows_for(work, market)
        if not base:
            src, _label, _tpl = self._template_for(market)
            base = [
                pct.FormRow(r["cn"], r["en"], float(r["pct"] or 0), r["cas"])
                for r in pct.template_base_rows(src)
            ]
        for row in base:
            rows.append((naming.en_name(row.name_en) or row.name_cn, row.ratio))
        formulas = work._ensure_formulas()
        formula = formulas.get(market)
        if not formula:
            raise UserError(
                "%s还没有配方，TDS 的组分那一段填不出来：先在「配方成分」里录入这一版。"
                % MARKET_LABEL[market]
            )
        for line in formula.ingredient_ids.sorted(lambda r: (r.seq, r.id)):
            name = line.material_name_en or line.material_name_cn
            rows.append((naming.en_name(name), line.pct_finished or 0.0))
        return rows

    # ---- 填 -------------------------------------------------------------- #
    @api.model
    def run_for_work(self, work, coa_path, coa_name=None):
        """一份 CoA → 客户版 + 海关版两份 TDS，落库 + 附件 + 产物登记。"""
        work.ensure_one()
        coa = tds.parse_coa(coa_path)
        if not coa.ok:
            raise UserError(
                "「%s」里没读全：%s\n\n要能读到 PRODUCT CODE、LOT NUMBER、DESCRIPTION"
                " 和「项目 / 规格 / 实测」三列的质检表，缺一样都填不出完整的 TDS。"
                % (coa_name or os.path.basename(str(coa_path)), "；".join(coa.warnings))
            )
        product = work.product_id
        code = naming.doc_code_of(work.trade_name, "") or (
            naming.code_of(product.default_code)
            or naming.code_of(work.flavor_code)
            or product.default_code
            or work.flavor_code
            or coa.product_code
        )
        conflict = naming.code_conflict(code, (product.default_code or "").strip())
        if conflict:
            raise UserError(conflict)
        if not naming.same_code(code, coa.product_code):
            raise UserError(
                "作业单上的编号是「%s」，这份 CoA 上是「%s」——不是同一批货。\n\n"
                "批号和成分印在同一张 TDS 上，混了没人看得出来。" % (code, coa.product_code)
            )
        flavor = str(work.flavor_name or "").strip()
        if flavor.endswith("香"):
            flavor = flavor[:-1].strip()
        if not flavor:
            raise UserError(
                "作业单上的「香型」还空着——TDS 抬头和 Name 那格印的就是它。\n\n"
                "先把作业单的香型填上（如 Apple 香 → Apple）再出 TDS。"
            )
        day, batch = naming.day8(work.prod_date), naming.batch_of(work.lot_no)
        result = {"coa": coa_name or "", "flavor": flavor, "product_code": code,
                  "lot": coa.lot, "issue": coa.issue, "variants": []}
        for market in MARKET_LABEL:
            items = self._components(work, market)
            src, src_label, tpl = self._template_for(market)
            try:
                doc, res = tds.fill(src, items, coa, flavor=flavor, code=code)
            except ValueError as exc:
                raise UserError("「%s」这份 TDS 填不了：%s" % (src_label, exc)) from exc
            header = naming.header_text("TDS", code, day, batch, SCOPES[market])
            naming.stamp(doc, "TDS", header)
            buf = io.BytesIO()
            doc.save(buf)
            data = buf.getvalue()

            rec = self.search([("work_id", "=", work.id), ("market", "=", market)], limit=1) or self
            file_name = naming.file_stem("TDS", code, day, batch, SCOPES[market]) + ".docx"
            dirname = os.path.join(odoo_config["data_dir"], "qa_docs", "tds")
            os.makedirs(dirname, exist_ok=True)
            path = os.path.join(dirname, file_name)
            with open(path, "wb") as fh:
                fh.write(data)
            sha = hashlib.sha256(data).hexdigest()

            vals = {
                "work_id": work.id, "market": market,
                "template_id": tpl.id if tpl else False, "template_text": src_label,
                "coa_name": os.path.basename(str(coa_name or coa_path)),
                "flavor": flavor, "product_code": code, "lot": coa.lot, "issue": coa.issue,
                "header_date": res.header_date, "qc_rows": res.qc_rows,
                "ing_rows": res.ing_rows, "ing_total": res.ing_total,
                "components": [[n, v] for n, v in items],
                "qc": [list(r) for r in coa.qc],
                "warn_text": "\n".join(res.warnings + coa.warnings) or False,
                "file_name": file_name, "file_size": len(data), "file_sha256": sha,
                "file_path": path, "state": "done", "run_at": fields.Datetime.now(),
            }
            if rec.id:
                rec.write(vals)
            else:
                rec = self.create(vals)
            rec._store_attachment(data, file_name)
            rec._store_artifact(sha)
            work._write_facts([
                ("F01", code, "", "", "none"),
                ("F10", coa.lot, "", coa.lot or "", "none"),
                ("F12", coa.issue, "", coa.issue or "", "none"),
            ])
            work._fact_doc_status("F64_DOC" if market == "customer" else "F65_DOC", file_name,
                                  variant=market)
            result["variants"].append(
                {"market": market, "market_label": MARKET_LABEL[market],
                 "file_name": file_name, "file_size": len(data), "sha256": sha,
                 "qc_rows": res.qc_rows, "ing_rows": res.ing_rows, "ing_total": res.ing_total,
                 "warnings": res.warnings + coa.warnings, "header": header}
            )
        work._apply_tds_conclusion()
        return result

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
            [("work_id", "=", self.work_id.id), ("step_code", "=", "tds"), ("market", "=", self.market)],
            limit=1,
        )
        vals = {"work_id": self.work_id.id, "step_code": "tds", "market": self.market,
                "file_name": self.file_name, "file_size": self.file_size, "kind": "docx",
                "path": self.file_path, "file_sha256": sha,
                "generated_at": fields.Datetime.now()}
        if art:
            art.write(vals)
        else:
            Artifact.create(vals)

    def export_bytes(self):
        """按库里存的组分与质检重填一份（不依赖磁盘上那份还在不在）。"""
        self.ensure_one()
        if not self.components:
            raise UserError("这份 TDS 库里没存组分，重新跑一次第⑤步再来下载。")
        src, _label, _tpl = self._template_for(self.market)
        coa = tds.Coa(product_code=self.product_code or "", lot=self.lot or "",
                      description="", flavor=self.flavor or "", qc=[tuple(r) for r in (self.qc or [])],
                      issue=self.issue or "")
        try:
            doc, _res = tds.fill(src, [(n, v) for n, v in self.components], coa,
                                 flavor=self.flavor or "", code=self.product_code or "")
        except ValueError as exc:
            raise UserError("这份 TDS 重新生成失败：%s" % exc) from exc
        # 下载这条路也要印页眉编码：之前只在生成时加，导出的文件没有「Code：…」
        work = self.work_id
        header = naming.header_text(
            "TDS", self.product_code or "",
            naming.day8(work.prod_date) if work else "",
            naming.batch_of(self.lot or (work.lot_no if work else "")),
            SCOPES[self.market],
        )
        naming.stamp(doc, "TDS", header)
        buf = io.BytesIO()
        doc.save(buf)
        return self.file_name or ("TDS-%s.docx" % (self.product_code or "doc")), buf.getvalue()
